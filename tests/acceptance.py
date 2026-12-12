"""Exercise the public CLI in isolated subprocesses without importing byline."""

import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


TOOL = Path(__file__).resolve().parents[1] / "byline.py"
HEADER = "surname,given_names,orcid,affiliations,corresponding\r\n"
FIRST = "9999-0000-0000-006X"
SECOND = "9999-0000-0000-0019"
ROW = f'林,Zoë,{FIRST},"A & B, Pier|C",yes\r\n'
CHECKLIST = "\ufeff" + HEADER + ROW
ORCID = f'<contrib-id contrib-id-type="orcid">https://orcid.org/{FIRST}</contrib-id>'
PERSON = (
    f'<contrib contrib-type="author">{ORCID}'
    '<name><surname>林</surname><given-names>Zoe\u0308</given-names></name>'
    '<xref rid="cc" ref-type="corresp"/><xref rid="w v" ref-type="aff"/></contrib>'
)
NOTES = (
    '<aff id="v"><label>1</label>A &amp; <institution-wrap><institution-id>12</institution-id>'
    '<institution>B</institution></institution-wrap>, Pier</aff><aff id="w"> C </aff>'
    '<author-notes><corresp id="cc">office</corresp></author-notes>'
)
DOCTYPE = '<!DOCTYPE article SYSTEM "https://example.invalid/stub.dtd">'


def article(people, notes=""):
    return (
        f"<article><front><article-meta><contrib-group>{people}</contrib-group>"
        f"{notes}</article-meta></front></article>"
    )


XML = DOCTYPE + article(PERSON, NOTES)


def byline(letters):
    return article("".join(
        f'<contrib contrib-type="author"><name><surname>{letter}</surname>'
        '<given-names>沐</given-names></name></contrib>'
        for letter in letters
    ))


def snapshot(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


class Acceptance(unittest.TestCase):
    def check(self, csv, xml, codes=(), *, error=False):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            inputs = [folder / "清单 author.csv", folder / "导出 article.xml"]
            for path, data in zip(inputs, [csv, xml]):
                path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
            before = snapshot(folder)
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", TOOL, "--json", *inputs],
                capture_output=True, text=True, timeout=10, cwd=folder,
            )
            self.assertEqual(snapshot(folder), before)
            self.assertEqual(result.returncode, 2 if error else int(bool(codes)), result)
            self.assertEqual(result.stderr, "")
            report = json.loads(result.stdout)
            status = "error" if error else "differences" if codes else "match"
            self.assertEqual(report["status"], status)
            self.assertCountEqual([i["code"] for i in report["issues"]], codes)
            if error:
                self.assertTrue(report["error"])
            return report["issues"]

    def test_order_and_membership(self):
        agreed = "ABCD"
        csv = HEADER + "".join(f"{s},沐,,,no\r\n" for s in agreed)
        for length in range(1, 5):
            for order in itertools.permutations(agreed, length):
                with self.subTest(order=order):
                    common = sorted(order)
                    moved = sum(x != y for x, y in zip(common, order))
                    codes = ["order"] * moved + ["missing_author"] * (4 - length)
                    issues = self.check(csv, byline(order), codes)
                    for issue in issues:
                        letter = issue["author"].split(",")[0]
                        self.assertEqual(issue["expected_position"], agreed.index(letter) + 1)
                        if letter in order:
                            self.assertEqual(issue["actual_position"], order.index(letter) + 1)
                            self.assertEqual(issue["expected"], common.index(letter) + 1)
                            self.assertEqual(issue["actual"], order.index(letter) + 1)
        for pos in range(5):
            with self.subTest(insert=pos):
                order = agreed[:pos] + "E" + agreed[pos:]
                issue, = self.check(csv, byline(order), ["extra_author"])
                self.assertEqual(issue["actual_position"], pos + 1)

    def test_equivalent_representations(self):
        renumbered = XML.replace('"w v"', '"x1 z2"').replace('id="v"', 'id="z2"')
        for label, xml in [
            ("BOM, CRLF, NFC, X check digit and multiple references", XML),
            ("local IDs", renumbered.replace('id="w"', 'id="x1"')),
            ("mixed case", XML.replace('"author"', '" Author "')),
            ("namespace", XML.replace("<article>", '<article xmlns="urn:test">')),
            ("back matter", XML.replace("</article>", f"<back>{PERSON}</back></article>")),
        ]:
            with self.subTest(label=label):
                self.check(CHECKLIST, xml)

    def test_field_changes(self):
        invalid = FIRST[:-1] + "7"
        for code, csv, xml in [
            ("orcid_missing", CHECKLIST, XML.replace(ORCID, "")),
            ("orcid_added", CHECKLIST.replace(FIRST, ""), XML),
            ("orcid_invalid", CHECKLIST.replace(FIRST, invalid), XML.replace(FIRST, invalid)),
            ("orcid_changed", CHECKLIST, XML.replace(FIRST, SECOND)),
            ("name", CHECKLIST, XML.replace("林", "白")),
            ("name", CHECKLIST, XML.replace("Zoe", "zoe")),
            ("corresponding", CHECKLIST.replace(",yes", ",no"), XML),
        ]:
            with self.subTest(code=code):
                self.check(csv, xml, [code])
        issue, = self.check(CHECKLIST, XML.replace('rid="w v"', 'rid="v"'), ["affiliations"])
        self.assertEqual(issue["actual"], ["A & B, Pier"])
        self.assertEqual(issue["expected"], ["A & B, Pier", "C"])

    def test_identity(self):
        other = PERSON.replace(FIRST, SECOND)
        namesakes = CHECKLIST + ROW.replace(FIRST, SECOND)
        self.check(namesakes, article(PERSON + other, NOTES))
        self.check(namesakes, article(other + PERSON, NOTES), ["order", "order"])
        distinct = CHECKLIST + ROW.replace(FIRST, SECOND).replace("林", "郗")
        swapped = article(other + PERSON.replace("林", "郗"), NOTES)
        self.check(distinct, swapped, ["orcid_changed", "orcid_changed"])

    def test_incomplete_comparisons(self):
        group = '<contrib contrib-type="author"><collab>Group</collab></contrib>'
        for label, csv, xml in [
            ("ambiguous", CHECKLIST, article(PERSON + PERSON.replace(ORCID, ""), NOTES)),
            ("duplicate", CHECKLIST, article(PERSON + PERSON.replace("林", "郗"), NOTES)),
            ("missing type", CHECKLIST, XML.replace('contrib-type="author"', "")),
            ("collective", CHECKLIST, article(PERSON + group, NOTES)),
            ("wrong type", CHECKLIST, XML.replace('ref-type="aff"', 'ref-type="fn"')),
            ("dangling", CHECKLIST, XML.replace('rid="w v"', 'rid="w gone"')),
            ("contradiction", CHECKLIST, XML.replace('<contrib ', '<contrib corresp="no" ')),
            ("attribute entity", CHECKLIST, XML.replace('rid="w v"', 'rid="w &bad;v"')),
            ("text entity", CHECKLIST, XML.replace("Zoe", "Zoe&bad;")),
            ("internal DTD", CHECKLIST, XML.replace(DOCTYPE, '<!DOCTYPE article [<!ENTITY x "y">]>')),
            ("encoding", b"\xff\x01", XML),
            ("size limit", CHECKLIST, " " * (8 * 1024 * 1024 + 1)),
            ("header", CHECKLIST.replace("surname,", "extra,surname,"), XML),
            ("malformed", CHECKLIST, XML[:-2]),
            ("empty CSV list", HEADER, XML),
            ("empty XML list", CHECKLIST, article("")),
        ]:
            with self.subTest(label=label):
                self.check(csv, xml, error=True)


if __name__ == "__main__":
    unittest.main()
