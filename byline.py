#!/usr/bin/env python3
"""Compare a manuscript byline CSV with an exported JATS article, offline."""

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
import os
import stat
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat


HEADER = ["surname", "given_names", "orcid", "affiliations", "corresponding"]
MAX_BYTES = 8 * 1024 * 1024
VERSION = "1.1.0"
ORCID_URL_PREFIX = re.compile(r"^https?://orcid\.org/", re.ASCII | re.IGNORECASE)


def clean(value):
    return unicodedata.normalize("NFC", " ".join(value.split()))


def read_text(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Expected a regular file at the supplied path")
        with os.fdopen(fd, "rb") as source:
            fd = -1
            data = source.read(MAX_BYTES + 1)
    finally:
        if fd >= 0:
            os.close(fd)
    if len(data) > MAX_BYTES:
        raise ValueError("File exceeds the 8 MiB limit")
    text = data.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError("Unexpected NUL character. Save the file as UTF-8")
    return text


def orcid_valid(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]", value):
        return False
    total = 0
    for digit in value[:-1].replace("-", ""):
        total = (total + int(digit)) * 2
    return value[-1] == "0123456789X"[(12 - total % 11) % 11]


@dataclass
class Author:
    name: tuple
    orcid: str
    affiliations: list
    corresponding: str
    has_valid_orcid: bool = field(init=False, repr=False)

    def __post_init__(self):
        # Keep invalid input verbatim for the report. Validate once per record.
        bare = ORCID_URL_PREFIX.sub("", self.orcid)
        self.has_valid_orcid = bool(bare) and orcid_valid(bare)
        if self.has_valid_orcid:
            self.orcid = bare

    def values(self):
        return dict(zip(HEADER, (*self.name, self.orcid, self.affiliations, self.corresponding)))


def author(name, identifier, units, flag, location):
    if not all(name):
        raise ValueError(f"{location} needs both surname and given names")
    if flag not in ("yes", "no"):
        raise ValueError(f"{location} needs yes or no for corresponding")
    if any(not unit for unit in units):
        raise ValueError(f"{location} has an empty affiliation")
    return Author(name, identifier, sorted(set(units)), flag)


def csv_location(first, last):
    return f"CSV line {first}" if first == last else f"CSV lines {first}-{last}"


def read_csv(text):
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    first = 1
    has_author = False
    try:
        if next(rows, None) != HEADER:
            raise ValueError("Expected CSV header " + ",".join(HEADER))
        first = rows.line_num + 1
        for row in rows:
            location = csv_location(first, rows.line_num)
            if len(row) != len(HEADER):
                raise ValueError(
                    f"{location} has {len(row)} fields. Use five columns and quote fields containing commas"
                )
            surname, given, identifier, affiliations, flag = map(clean, row)
            units = [clean(unit) for unit in affiliations.split("|")] if affiliations else []
            yield author((surname, given), identifier, units, flag, location)
            has_author = True
            first = rows.line_num + 1
    except csv.Error as exc:
        where = csv_location(first, rows.line_num)
        raise ValueError(f"{where} could not be read ({exc}). Check field lengths and quotes") from exc
    if not has_author:
        raise ValueError("CSV needs at least one author below the header")


def parse_xml(text):
    """Check the complete document, retaining only the article metadata tree."""
    tree = ET.TreeBuilder()
    depth = 0
    skipped = 0
    ids = set()
    seen_doctype = False

    def start(tag, attrs):
        nonlocal depth, skipped
        depth += 1
        if depth > 128:
            raise ValueError("XML nesting exceeds 128 levels")
        if "id" in attrs:
            key = attrs["id"]
            if not key or key.split() != [key] or key in ids:
                raise ValueError(
                    f"Invalid or duplicate XML id on line {parser.CurrentLineNumber}. "
                    "Use unique IDs without spaces"
                )
            ids.add(key)
        if skipped:
            return
        tag = tag.rsplit("}", 1)[-1]
        if (depth == 2 and tag != "front") or (depth == 3 and tag != "article-meta"):
            # Expat continues checking every element, even in a long body or back matter.
            skipped = depth
            parser.CharacterDataHandler = None
            return
        tree.start(tag, attrs)

    def end(tag):
        nonlocal depth, skipped
        if not skipped:
            tree.end(tag.rsplit("}", 1)[-1])
        elif depth == skipped:
            skipped = 0
            parser.CharacterDataHandler = tree.data
        depth -= 1

    class ExternalDoctype(Exception):
        pass

    def doctype(name, system, public, internal):
        nonlocal seen_doctype
        if seen_doctype:
            raise ValueError("Multiple DOCTYPE declarations")
        seen_doctype = True
        if name.rsplit(":", 1)[-1] != "article":
            raise ValueError("Expected a DOCTYPE for a JATS article")
        if internal:
            raise ValueError("Internal DTD subsets and entity declarations are unsupported")

    def declaration(version, encoding, standalone):
        if encoding and encoding.lower() != "utf-8":
            raise ValueError("XML must declare UTF-8 or omit the encoding")

    def end_doctype():
        # Expat can silently drop unknown entities in attributes if a DTD is
        # declared. Parse the remaining document without that declaration.
        raise ExternalDoctype(parser.CurrentByteIndex, parser.CurrentLineNumber, parser.CurrentColumnNumber)

    def new_parser():
        reader = expat.ParserCreate(namespace_separator="}")
        reader.StartElementHandler = start
        reader.EndElementHandler = end
        reader.CharacterDataHandler = tree.data
        reader.StartDoctypeDeclHandler = doctype
        reader.EndDoctypeDeclHandler = end_doctype
        reader.XmlDeclHandler = declaration
        return reader

    raw = text.encode("utf-8")
    parser = new_parser()
    try:
        parser.Parse(raw, True)
    except ExternalDoctype as event:
        offset, line, column = event.args
        # Preserve diagnostic coordinates without copying the entire article body.
        parser = new_parser()
        parser.Parse(b"\n" * (line - 1) + b" " * (column + 1), False)
        parser.Parse(memoryview(raw)[offset + 1:], True)
    return tree.close()


def content(element):
    def parts(node):
        yield node.text or ""
        for child in node:
            if child.tag == "break":
                yield " "
            if child.tag not in ("label", "institution-id"):
                yield from parts(child)
            yield child.tail or ""
    return clean("".join(parts(element)))


def one(node, tag, location):
    items = node.findall(tag)
    if len(items) != 1:
        raise ValueError(f"{location} needs exactly one {tag}")
    return items[0]


def read_orcid(item, location):
    kind = item.get("contrib-id-type", "").strip().lower()
    if not kind:
        raise ValueError(f"{location} needs contrib-id-type for each contrib-id")
    value = content(item)
    if kind == "orcid":
        return value
    # Other ID schemes can have the same digit pattern. Never infer an ORCID from it.
    if kind in ("ocrid", "orid") or ORCID_URL_PREFIX.match(value):
        raise ValueError(f'{location} has a possible ORCID under another type. '
                         'Check contrib-id-type="orcid"')
    return None


def check_placement(node, location):
    # Only follow byline formatting, never authors quoted in citations or abstracts.
    for child in node:
        if ((child.tag == "contrib" and node.tag != "contrib-group") or
                (child.tag == "contrib-group" and node.tag != "article-meta")):
            raise ValueError(f"{location} has a misplaced {child.tag}. "
                             "Use article-meta/contrib-group/contrib")
        if child.tag == "contrib-id" and node.tag != "contrib":
            if read_orcid(child, location) is not None:
                raise ValueError(f"{location} needs the ORCID directly inside its author's contrib")
        if child.tag == "xref" and node.tag != "contrib":
            kind = child.get("ref-type", "").strip().lower()
            if kind in ("aff", "corresp"):
                raise ValueError(f"{location} needs the {kind} xref directly inside its "
                                 "author's contrib")
        if child.tag in ("name", "surname", "given-names", "sup", "sub",
                         "italic", "bold", "styled-content"):
            check_placement(child, location)


def references(node, targets, contacts, location):
    units = []
    linked = False
    for ref in node.findall("xref"):
        kind = ref.get("ref-type")
        if not kind:
            raise ValueError(f"{location} needs ref-type on each xref")
        keys = ref.get("rid", "").split()
        if kind in ("aff", "corresp") and not keys:
            raise ValueError(f"{location} has a {kind} xref without rid")
        for key in keys:
            if key in targets:
                if kind != "aff":
                    raise ValueError(f"{location} needs ref-type aff for {key[:64]!r}")
                units.append(targets[key])
            elif key in contacts:
                if kind != "corresp":
                    raise ValueError(f"{location} needs ref-type corresp for {key[:64]!r}")
                linked = True
            elif kind in ("aff", "corresp"):
                raise ValueError(f"{location} has unresolved {kind} rid {key[:64]!r}")
    return units, linked


def read_xml(text):
    root = parse_xml(text)
    if root.tag != "article":
        raise ValueError("Expected a JATS article root")
    meta = one(one(root, "front", "article"), "article-meta", "front")
    check_placement(meta, "JATS article-meta")
    groups = meta.findall("contrib-group")
    article_units = meta.findall("aff")
    shared = article_units + meta.findall("contrib-group/aff")
    # A contributor can be unaffiliated even when other people reference shared units.
    # An unlinked unit leaves that omission ambiguous. Count editor links as well.
    unlinked = {a.get("id") for a in shared}
    for node in meta.findall("contrib-group/contrib"):
        node.set("contrib-type", node.get("contrib-type", "").strip().lower())
        for ref in node.findall("xref"):
            ref.set("ref-type", ref.get("ref-type", "").strip().lower())
            if unlinked and ref.get("ref-type") == "aff":
                unlinked.difference_update(ref.get("rid", "").split())
    unlinked_article = any(a.get("id") in unlinked for a in article_units)
    targets = {a.get("id"): content(a) for a in shared if a.get("id")}
    contacts = {c.get("id") for c in meta.findall("author-notes/corresp") if c.get("id")}
    if meta.find("aff-alternatives") is not None:
        raise ValueError("Unsupported article-meta aff-alternatives")

    position = 0
    expanded = 0
    for number, group in enumerate(groups, 1):
        check_placement(group, f"JATS contrib-group {number}")
        if group.find("aff-alternatives") is not None:
            raise ValueError("Unsupported group aff-alternatives")
        group_units = group.findall("aff")
        unlinked_group = any(a.get("id") in unlinked for a in group_units)
        mapped = group.find("contrib/aff") is not None or group.find(
            "contrib/xref[@ref-type='aff']") is not None
        fallback = content(group_units[0]) if len(group_units) == 1 and not mapped else None
        for node in group.findall("contrib"):
            if not node.get("contrib-type"):
                raise ValueError(f"Missing contrib-type on a contributor in JATS contrib-group {number}")
            if node.get("contrib-type") != "author":
                continue
            position += 1
            loc = f"JATS author {position}"
            check_placement(node, loc)
            for tag in ("collab", "anonymous", "string-name", "name-alternatives",
                        "collab-alternatives", "aff-alternatives"):
                if node.find(tag) is not None:
                    raise ValueError(f"{loc} uses unsupported {tag}")
            name = one(node, "name", loc)
            if name.find("prefix") is not None or name.find("suffix") is not None:
                raise ValueError(f"{loc} has unsupported prefix or suffix")
            fields = tuple(content(one(name, tag, loc)) for tag in ("surname", "given-names"))
            identifiers = []
            for item in node.findall("contrib-id"):
                identifier = read_orcid(item, loc)
                if identifier is not None:
                    identifiers.append(identifier)
            if len(identifiers) > 1 or identifiers == [""]:
                raise ValueError(f"{loc} has multiple or empty ORCID fields")
            units, linked = references(node, targets, contacts, loc)
            units.extend(content(a) for a in node.findall("aff"))
            if not units and group_units:
                if fallback is not None:
                    units.append(fallback)
                elif unlinked_group or not mapped:
                    raise ValueError(f"{loc} needs explicit affiliation references")
            if not units and unlinked_article:
                raise ValueError(f'{loc} has no affiliation and article-meta has an unlinked aff. '
                                 'Check xref ref-type="aff" and rid')
            expanded += sum(map(len, units))
            if expanded > MAX_BYTES:
                raise ValueError("Expanded affiliations exceed 8 million characters")
            flag = node.get("corresp", "yes" if linked else "no")
            if flag == "no" and linked:
                raise ValueError(f"{loc} has contradictory corresponding markers")
            yield author(fields, identifiers[0] if identifiers else "", units, flag, loc)


def index_authors(authors, source):
    if not authors:
        raise ValueError(f"No authors found in {source}")
    names = defaultdict(list)
    ids = {}
    for pos, person in enumerate(authors, 1):
        names[person.name].append(pos)
        if person.has_valid_orcid:
            if person.orcid in ids:
                raise ValueError(
                    f"Duplicate ORCID in {source} for authors #{ids[person.orcid]} and #{pos}. "
                    "Check which author owns this identifier"
                )
            ids[person.orcid] = pos
    for positions in names.values():
        if len(positions) < 2:
            continue
        for pos in positions:
            if not authors[pos - 1].has_valid_orcid:
                other = positions[0] if pos != positions[0] else positions[1]
                a, b = sorted((pos, other))
                raise ValueError(
                    f"Ambiguous name in {source} for authors #{a} and #{b}. "
                    "Supply distinct valid ORCIDs for namesakes"
                )
    return names, ids


def pair_authors(expected, actual):
    left, left_ids = index_authors(expected, "CSV")
    right, right_ids = index_authors(actual, "JATS")
    # Unique names take priority so swapped ORCIDs are reported as ID changes.
    pairs = {rows[0]: right[name][0] for name, rows in left.items()
             if len(rows) == 1 and len(right.get(name, ())) == 1}
    used = set(pairs.values())
    for identifier, old in left_ids.items():
        new = right_ids.get(identifier)
        if old not in pairs and new and new not in used:
            pairs[old] = new
            used.add(new)
    for name in left:
        if name not in right:
            continue
        i = next((p for p in left[name] if p not in pairs), None)
        if i is not None:
            j = next((p for p in right[name] if p not in used), None)
            if j is not None:
                raise ValueError(
                    f"Ambiguous pairing for namesakes at CSV #{i} and JATS #{j}. Check their ORCIDs"
                )
    return pairs


def compare(expected, actual):
    pairs = pair_authors(expected, actual)
    old_ranks = {pos: rank for rank, pos in enumerate(sorted(pairs), 1)}
    new_ranks = {pos: rank for rank, pos in enumerate(sorted(pairs.values()), 1)}
    issues = []

    def check(i, j):
        old = expected[i - 1] if i else None
        new = actual[j - 1] if j else None

        def add(code, before, after):
            issues.append(dict(code=code, author=", ".join((old or new).name),
                               expected_position=i, actual_position=j,
                               expected=before, actual=after))

        if not new:
            add("missing_author", old.values(), None)
        elif not old:
            add("extra_author", None, new.values())
        else:
            if old_ranks[i] != new_ranks[j]:
                add("order", old_ranks[i], new_ranks[j])
            if old.name != new.name:
                add("name", list(old.name), list(new.name))
            if old.affiliations != new.affiliations:
                add("affiliations", old.affiliations, new.affiliations)
            if old.corresponding != new.corresponding:
                add("corresponding", old.corresponding, new.corresponding)

        before = old.orcid if old else None
        after = new.orcid if new else None
        if (before and not old.has_valid_orcid) or (after and not new.has_valid_orcid):
            add("orcid_invalid", before, after)
        elif old and new and before != after:
            code = "orcid_changed" if before and after else (
                "orcid_missing" if before else "orcid_added")
            add(code, before, after)

    for i in range(1, len(expected) + 1):
        check(i, pairs.get(i))
    for j in range(1, len(actual) + 1):
        if j not in new_ranks:
            check(None, j)
    return issues


def safe_text(value):
    return "".join(ascii(c)[1:-1] if unicodedata.category(c) in ("Cc", "Cf", "Cs")
                   else c for c in value)


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's diagnostic can echo arbitrary text, including private paths.
        raise ValueError("Supply two paths in order, CSV then JATS XML. "
                         "Quote paths with spaces. See --help for examples.")


def load_authors(path, kind, reader):
    try:
        return list(reader(read_text(path)))
    except UnicodeDecodeError:
        detail = "Save or export this file as UTF-8."
    except OSError as exc:
        detail = f"{exc.strerror or 'Cannot read file'}. Check the file path and read access."
    except expat.ExpatError as exc:
        detail = f"Invalid XML ({exc}). Check the indicated location or export again."
    except ValueError as exc:
        if str(exc).startswith(kind + " input - "):
            raise
        detail = str(exc)
    raise ValueError(f"{kind} input - {detail}") from None


def report_error(problem, as_json):
    message = safe_text(str(problem))
    if as_json:
        print(json.dumps(dict(status="error", issues=[], error=message)))
    else:
        print("Error -", message, file=sys.stderr)
    return 2


def run_command(argv):
    parser = CommandParser(
        description=__doc__, allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Try both examples from the folder containing byline.py
  python3 byline.py examples/authors.csv examples/matching.xml
  python3 byline.py examples/authors.csv examples/changed.xml

Exit codes    0 match    1 differences    2 error""")
    parser.add_argument("csv", type=Path, metavar="CHECKLIST.csv",
                        help="approved author list in UTF-8, in byline order")
    parser.add_argument("xml", type=Path, metavar="EXPORT.xml",
                        help="JATS article exported as UTF-8")
    parser.add_argument("--json", action="store_true", help="write one JSON object to stdout")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("--summary", action="store_true",
                        help="with --json, also include issue counts grouped by code")
    if not argv:
        parser.print_help(file=sys.stderr)
        return 2
    try:
        args = parser.parse_args(argv)
    except ValueError as exc:
        options = argv[:argv.index("--")] if "--" in argv else argv
        as_json = any(arg.partition("=")[0] == "--json" for arg in options)
        if any(arg.startswith("-") and arg != "--json" for arg in options):
            return report_error("Invalid option. Use --json without a value or --help. "
                                "Put -- before both paths if a CSV or XML filename starts with '-'.",
                                as_json)
        return report_error(exc, as_json)

    if args.summary and not args.json:
        return report_error("--summary requires --json.", False)
    try:
        expected = load_authors(args.csv, "CSV", read_csv)
        actual = load_authors(args.xml, "JATS", read_xml)
        issues = compare(expected, actual)
    except ValueError as exc:
        return report_error(exc, args.json)

    if args.json:
        by_code = {}
        for issue in issues:
            code = issue["code"]
            by_code[code] = by_code.get(code, 0) + 1
        summary = {"total": len(issues), "by_code": dict(sorted(by_code.items()))}
        payload = dict(status="differences" if issues else "match", issues=issues)
        if args.summary:
            payload["summary"] = summary
        print(json.dumps(payload))
    elif not issues:
        noun = "author" if len(expected) == 1 else "authors"
        print(f"Match ({len(expected)} {noun})")
    else:
        print(f"Differences found ({len(issues)})")
        for issue in issues:
            start = issue["expected_position"] or "-"
            end = issue["actual_position"] or "-"
            values = [json.dumps(issue[key], ensure_ascii=False) for key in ("expected", "actual")]
            print(safe_text(f"CSV #{start} -> JATS #{end}  {issue['author']}  "
                            f"{issue['code']}  {values[0]} -> {values[1]}"))
        if any(issue["code"] == "orcid_invalid" for issue in issues):
            print("Check each invalid ORCID against the approved iD, including "
                  "hyphens and the final check digit (0-9 or X).")
    return int(bool(issues))


def main():
    try:
        try:
            return run_command(sys.argv[1:])
        finally:
            # Include buffered writes and argparse's --help exit in pipe handling.
            sys.stdout.flush()
    except KeyboardInterrupt:
        print("Interrupted. Discard any partial output and rerun.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    try:
        sys.exit(main())
    except BrokenPipeError:
        # Prevent the interpreter from retrying the failed flush on shutdown.
        sys.stdout = None
        sys.exit(2)
