"""Regression checks for incomplete JATS bylines, using only synthetic data."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import byline


TOOL = Path(__file__).resolve().parents[1] / "byline.py"
NAME = "<name><surname>Zim</surname><given-names>Ada</given-names></name>"
ID = "9999-0000-0000-0019"
AFF = '<aff id="lab"><label>1</label>Lab A</aff>'
LINK = '<xref ref-type="aff" rid="lab">1</xref>'
NOTES = '<author-notes><corresp id="mail">Office</corresp></author-notes>'


def person(extra="", surname="Zim"):
    return f'<contrib contrib-type="author">{NAME.replace("Zim", surname)}{extra}</contrib>'


def article(group, meta=""):
    return (f"<article><front><article-meta><contrib-group>{group}</contrib-group>"
            f"{meta}</article-meta></front></article>")


def identifier(kind, value):
    return f'<contrib-id contrib-id-type="{kind}">{value}</contrib-id>'


class MetadataTests(unittest.TestCase):
    def test_unusable_author_links(self):
        for link in ('<xref>1</xref>', '<xref ref-type=" " rid="gone"/>',
                     f'<sup>{LINK}</sup>', '<sup><xref ref-type="corresp" rid="mail"/></sup>'):
            with self.subTest(link=link), self.assertRaisesRegex(ValueError, "JATS author 1.*xref"):
                list(byline.read_xml(article(person(link), AFF + NOTES)))

    def test_unresolved_id_error_has_context_and_bounded_length(self):
        link = '<xref ref-type="aff" rid="' + "missing" * 100 + '"/>'
        with self.assertRaisesRegex(ValueError, "JATS author 1.*aff.*missing") as error:
            list(byline.read_xml(article(person(link))))
        self.assertLess(len(str(error.exception)), 200)

    def test_other_identifiers_and_footnotes_are_not_byline_fields(self):
        ids = identifier("isni", ID) + identifier("publisher-id", "ABC123")
        note = '<xref ref-type="fn" rid="equal">*</xref>'
        meta = '<author-notes><fn id="equal"><p>Equal contributions</p></fn></author-notes>'
        author, = byline.read_xml(article(person(ids + note), meta))
        self.assertEqual((author.orcid, author.affiliations, author.corresponding), ("", [], "no"))

    def test_mislabeled_orcids_require_review(self):
        for kind, value in (("publisher-id", "https://orcid.org/" + ID),
                            ("publisher-id", "HTTPS://OrCiD.org/" + ID),
                            ("other", "http://orcid.org/" + ID),
                            (" oCrId ", ID), ("orid", ID)):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "JATS author 1.*ORCID"):
                list(byline.read_xml(article(person(identifier(kind, value)))))

    def test_incomplete_author_list_and_misplaced_byline_fields(self):
        other = person(surname="Ouk")
        for group, meta, reason in [
            (person(), other, "contrib"),
            (person() + f"<contrib-group>{other}</contrib-group>", "", "contrib"),
            (person(other), "", "contrib"),
            (person() + identifier("orcid", ID), "", "ORCID"),
            (person() + LINK, AFF, "xref"),
        ]:
            with self.subTest(group=group, meta=meta), self.assertRaisesRegex(ValueError, reason):
                list(byline.read_xml(article(group, meta)))

    def test_quoted_and_non_author_contributors_are_ignored(self):
        editor = '<contrib contrib-type="editor"><collab>Editorial board</collab></contrib>'
        quote = f'<abstract><p><mixed-citation>{person()}</mixed-citation></p></abstract>'
        meta = f"<contrib-group>{editor}</contrib-group>{quote}"
        authors = list(byline.read_xml(article(person(), meta)))
        self.assertEqual([a.name for a in authors], [("Zim", "Ada")])

    def test_explicitly_mapped_units_do_not_apply_to_everyone(self):
        authors = list(byline.read_xml(article(person() + person(LINK, "Ouk"), AFF)))
        self.assertEqual([a.affiliations for a in authors], [[], ["Lab A"]])
        editors = f'<contrib contrib-type="editor">{LINK}</contrib>'
        author, = byline.read_xml(article(person() + editors, AFF))
        self.assertEqual(author.affiliations, [])

    def test_group_units_with_complete_references_allow_an_unaffiliated_author(self):
        lab_b = '<aff id="b">Lab B</aff>'
        for link, units, expected in [
            (LINK, AFF, ["Lab A"]),
            (LINK.replace('rid="lab"', 'rid="lab b"'), AFF + lab_b, ["Lab A", "Lab B"]),
        ]:
            with self.subTest(units=units):
                group = person() + person(link, "Ouk") + units
                authors = list(byline.read_xml(article(group)))
                self.assertEqual([a.affiliations for a in authors], [[], expected])

    def test_unresolved_group_mapping_requires_review(self):
        lab_b = '<aff id="b">Lab B</aff>'
        for group in (
            person() + AFF + lab_b,
            person() + person(LINK, "Ouk") + AFF + lab_b,
            person(LINK.replace('rid="lab"', 'rid="gone"')) + AFF,
        ):
            with self.subTest(group=group), self.assertRaisesRegex(ValueError, "JATS author 1.*aff"):
                list(byline.read_xml(article(group)))

    def test_cli_missing_affiliation_link_is_inconclusive(self):
        with tempfile.TemporaryDirectory() as directory:
            csv = Path(directory) / "authors.csv"
            xml = Path(directory) / "portal.xml"
            csv.write_text(",".join(byline.HEADER) + "\nZim,Ada,,,no\n", encoding="utf-8")
            for unit in (AFF, "<aff>Lab A</aff>"):
                with self.subTest(unit=unit):
                    xml.write_text(article(person(), unit), encoding="utf-8")
                    result = subprocess.run([sys.executable, "-I", "-S", "-B", TOOL,
                                             csv, xml, "--json"], capture_output=True,
                                            text=True, timeout=10, cwd=directory)
                    self.assertEqual(result.returncode, 2, result)
                    report = json.loads(result.stdout)
                    self.assertEqual(report["status"], "error")
                    self.assertRegex(report["error"], "JATS author 1.*aff")


if __name__ == "__main__":
    unittest.main()
