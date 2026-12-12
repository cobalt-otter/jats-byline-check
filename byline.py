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
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat


HEADER = ["surname", "given_names", "orcid", "affiliations", "corresponding"]
MAX_BYTES = 8 * 1024 * 1024


def clean(value):
    return unicodedata.normalize("NFC", " ".join(value.split()))


def read_text(path):
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path} exceeds 8 MiB")
    text = data.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError(f"Unexpected NUL in {path}. Use UTF-8")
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

    def values(self):
        return dict(zip(HEADER, (*self.name, self.orcid, self.affiliations, self.corresponding)))


def author(name, identifier, units, flag, location):
    if not all(name):
        raise ValueError(f"{location} needs both surname and given names")
    if flag not in ("yes", "no"):
        raise ValueError(f"{location} needs yes or no for corresponding")
    if any(not unit for unit in units):
        raise ValueError(f"{location} has an empty affiliation")
    bare = re.sub(r"^https?://orcid\.org/", "", identifier)
    return Author(name, bare if orcid_valid(bare) else identifier, sorted(set(units)), flag)


def read_csv(text):
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    if next(rows, None) != HEADER:
        raise ValueError("Expected CSV header " + ",".join(HEADER))
    for row in rows:
        location = f"CSV line {rows.line_num}"
        if len(row) != len(HEADER):
            raise ValueError(f"{location} needs five fields")
        surname, given, identifier, affiliations, flag = map(clean, row)
        units = [clean(unit) for unit in affiliations.split("|")] if affiliations else []
        yield author((surname, given), identifier, units, flag, location)


def parse_xml(text, allow_doctype=True):
    # Build only the element tree. Expat never receives an external entity loader.
    parser = expat.ParserCreate(namespace_separator="}")
    tree = ET.TreeBuilder()
    depth = 0
    ids = set()

    def start(tag, attrs):
        nonlocal depth
        depth += 1
        if depth > 128:
            raise ValueError("XML nesting exceeds 128 levels")
        if "id" in attrs:
            key = attrs["id"]
            if not key or key.split() != [key] or key in ids:
                raise ValueError(f"Invalid or duplicate XML id {key!r}")
            ids.add(key)
        tree.start(tag.split("}")[-1], attrs)

    def end(tag):
        nonlocal depth
        tree.end(tag.split("}")[-1])
        depth -= 1

    class ExternalDoctype(Exception):
        pass

    def doctype(name, system, public, internal):
        if not allow_doctype:
            raise ValueError("Multiple DOCTYPE declarations")
        if internal:
            raise ValueError("Internal DTD subsets and entity declarations are unsupported")

    def declaration(version, encoding, standalone):
        if encoding and encoding.lower() != "utf-8":
            raise ValueError("XML must declare UTF-8 or omit the encoding")

    def end_doctype():
        # Expat can silently drop unknown entities in attributes if a DTD is
        # declared. Parse the remaining document without that declaration.
        raise ExternalDoctype(parser.CurrentByteIndex, parser.CurrentLineNumber)

    parser.EndDoctypeDeclHandler = end_doctype
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = tree.data
    parser.StartDoctypeDeclHandler = doctype
    parser.XmlDeclHandler = declaration
    try:
        parser.Parse(text, True)
    except ExternalDoctype as event:
        offset, line = event.args
        tail = text.encode("utf-8")[offset + 1:]
        padding = " " + "\n" * (line - 1)
        return parse_xml(padding + tail.decode("utf-8"), allow_doctype=False)
    return tree.close()


def content(element):
    def parts(node):
        yield node.text or ""
        for child in node:
            if child.tag not in ("label", "institution-id"):
                yield from parts(child)
            yield child.tail or ""
    return clean("".join(parts(element)))


def one(node, tag, location):
    items = node.findall(tag)
    if len(items) != 1:
        raise ValueError(f"{location} needs exactly one {tag}")
    return items[0]


def references(node, kind, targets, location):
    for ref in node.findall(f"xref[@ref-type='{kind}']"):
        keys = ref.get("rid", "").split()
        if not keys:
            raise ValueError(f"{location} has a {kind} xref without rid")
        for key in keys:
            if key not in targets:
                raise ValueError(f"{location} has unresolved {kind} rid {key!r}")
            yield targets[key]


def read_xml(text):
    root = parse_xml(text)
    if root.tag != "article":
        raise ValueError("Expected a JATS article root")
    meta = one(one(root, "front", "article"), "article-meta", "front")
    groups = meta.findall("contrib-group")
    for node in meta.findall("contrib-group/contrib"):
        node.set("contrib-type", node.get("contrib-type", "").strip().lower())
        for ref in node.findall("xref"):
            ref.set("ref-type", ref.get("ref-type", "").strip().lower())
    shared = meta.findall("aff") + meta.findall("contrib-group/aff")
    targets = {a.get("id"): content(a) for a in shared if a.get("id")}
    contacts = {c.get("id"): c for c in meta.findall("author-notes/corresp") if c.get("id")}
    if meta.find("aff-alternatives") is not None:
        raise ValueError("Unsupported article-meta aff-alternatives")

    position = 0
    expanded = 0
    for group in groups:
        if group.find("aff-alternatives") is not None:
            raise ValueError("Unsupported group aff-alternatives")
        group_units = group.findall("aff")
        mapped = group.find("contrib/aff") is not None or group.find(
            "contrib/xref[@ref-type='aff']") is not None
        for node in group.findall("contrib"):
            if not node.get("contrib-type"):
                raise ValueError("Missing contrib-type on a contributor")
            if node.get("contrib-type") != "author":
                continue
            position += 1
            loc = f"JATS author {position}"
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
                kind = item.get("contrib-id-type", "").strip().lower()
                if not kind:
                    raise ValueError(f"{loc} needs contrib-id-type for each contrib-id")
                if kind == "orcid":
                    identifiers.append(content(item))
            if len(identifiers) > 1 or identifiers == [""]:
                raise ValueError(f"{loc} has multiple or empty ORCID fields")
            for ref in node.findall("xref"):
                for key in ref.get("rid", "").split():
                    if key in targets and ref.get("ref-type") != "aff":
                        raise ValueError(f"{loc} needs ref-type aff for {key!r}")
                    if key in contacts and ref.get("ref-type") != "corresp":
                        raise ValueError(f"{loc} needs ref-type corresp for {key!r}")
            units = [content(a) for a in node.findall("aff")]
            units.extend(references(node, "aff", targets, loc))
            if not units and group_units:
                if mapped or len(group_units) != 1:
                    raise ValueError(f"{loc} needs explicit affiliation references")
                units.append(content(group_units[0]))
            expanded += sum(map(len, units))
            if expanded > MAX_BYTES:
                raise ValueError("Expanded affiliations exceed 8 million characters")
            linked = list(references(node, "corresp", contacts, loc))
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
        if orcid_valid(person.orcid):
            if person.orcid in ids:
                raise ValueError(f"Duplicate ORCID {person.orcid} in {source}")
            ids[person.orcid] = pos
    for name, positions in names.items():
        if len(positions) > 1 and any(
            not orcid_valid(authors[p - 1].orcid) for p in positions
        ):
            raise ValueError(f"Ambiguous name {name!r} in {source}. Supply distinct valid ORCIDs")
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
        if any(i not in pairs for i in left[name]) and any(j not in used for j in right[name]):
            raise ValueError(f"Ambiguous pairing for namesakes {name!r}. Check ORCIDs")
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
        if any(value and not orcid_valid(value) for value in (before, after)):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("xml", type=Path)
    parser.add_argument("--json", action="store_true", help="write JSON to stdout")
    args = parser.parse_args()
    try:
        expected = list(read_csv(read_text(args.csv)))
        actual = list(read_xml(read_text(args.xml)))
        issues = compare(expected, actual)
    except (ValueError, OSError, csv.Error, expat.ExpatError) as exc:
        if args.json:
            print(json.dumps(dict(status="error", issues=[], error=str(exc))))
        else:
            print("Error -", safe_text(str(exc)), file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(dict(status="differences" if issues else "match", issues=issues)))
    elif not issues:
        print(f"Match ({len(expected)} authors)")
    else:
        print(f"Differences found ({len(issues)})")
        for issue in issues:
            start = issue["expected_position"] or "-"
            end = issue["actual_position"] or "-"
            values = [json.dumps(issue[key], ensure_ascii=False) for key in ("expected", "actual")]
            print(safe_text(f"CSV #{start} -> JATS #{end}  {issue['author']}  "
                            f"{issue['code']}  {values[0]} -> {values[1]}"))
    return int(bool(issues))


if __name__ == "__main__":
    sys.exit(main())
