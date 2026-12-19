import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.parsers.expat import ExpatError

import byline


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
HEADER = ",".join(byline.HEADER) + "\n"
FIRST = "9999-0000-0000-0019"
SECOND = "9999-0000-0000-006X"
THIRD = "9999-0000-0000-0027"
NAME = "<name><surname>Orvell</surname><given-names>Teo</given-names></name>"


def person(name="Orvell", identifier=""):
    return byline.Author((name, "Teo"), identifier, [], "no")


def codes(before, after):
    return [item["code"] for item in byline.compare(before, after)]


def contrib(content=NAME, attrs=""):
    return f'<contrib contrib-type="author" {attrs}>{content}</contrib>'


def article(group, meta=""):
    return (f"<article><front><article-meta><contrib-group>{group}</contrib-group>"
            f"{meta}</article-meta></front></article>")


def authors(group, meta=""):
    return list(byline.read_xml(article(group, meta)))


class IdentityTests(unittest.TestCase):
    def test_swapped_identifiers_preserve_name_pairs(self):
        before = [person("Orvell", FIRST), person("Yunori", SECOND)]
        after = [person("Orvell", SECOND), person("Yunori", FIRST)]
        self.assertEqual(codes(before, after), ["orcid_changed", "orcid_changed"])

    def test_rename_only_when_identifier_matches(self):
        self.assertEqual(codes([person(identifier=FIRST)], [person("Yunori", FIRST)]), ["name"])
        self.assertEqual(codes([person()], [person("Yunori")]), ["missing_author", "extra_author"])

    def test_insertion_and_deletion_do_not_change_order(self):
        a, b, c, d = map(person, ["Orvell", "Yunori", "Avelune", "Timori"])
        self.assertEqual(codes([a, b, c], [d, a, b]), ["missing_author", "extra_author"])
        self.assertEqual(codes([a, b, c], [d, b, a]),
                         ["order", "order", "missing_author", "extra_author"])

    def test_namesakes(self):
        a, b, c = (person(identifier=value) for value in (FIRST, SECOND, THIRD))
        self.assertEqual(codes([a, b], [b, a]), ["order", "order"])
        for other in ([person(), person()], [a, c], [a, a], [a, person()]):
            with self.subTest(other=other), self.assertRaises(ValueError):
                codes([a, b], other)

    def test_duplicate_orcid_distinct_names(self):
        with self.assertRaisesRegex(ValueError, "Duplicate ORCID"):
            codes([person("Yunori", FIRST), person("Orvell", FIRST)], [person()])

    def test_identifier_differences(self):
        for old, new, result in [
            (FIRST, "", "orcid_missing"), ("", SECOND, "orcid_added"),
            (SECOND, FIRST, "orcid_changed"), (FIRST, FIRST[:-1] + "0", "orcid_invalid"),
            ("bad", "bad", "orcid_invalid"), (FIRST, "https://example.org/" + FIRST, "orcid_invalid")
        ]:
            with self.subTest(old=old, new=new):
                self.assertEqual(codes([person(identifier=old)], [person(identifier=new)]), [result])

    def test_url_and_check_digit(self):
        for prefix in ("", "http://orcid.org/", "https://orcid.org/"):
            row = f"Orvell,Teo,{prefix}{SECOND},,no"
            self.assertEqual(list(byline.read_csv(HEADER + row)), [person(identifier=SECOND)])

    def test_orcid_url_case_preserves_namesake_pairing(self):
        rows = f"Orvell,Teo,HtTp://ORCID.org/{FIRST},,no\nOrvell,Teo,{SECOND},,no"
        group = "".join(contrib(f'<contrib-id contrib-id-type="orcid">{value}</contrib-id>' + NAME)
                        for value in (FIRST, "HTTPS://OrCiD.Org/" + SECOND))
        self.assertEqual(codes(list(byline.read_csv(HEADER + rows)), authors(group)), [])

    def test_only_the_ascii_url_prefix_is_case_insensitive(self):
        for value in ("https://orcİd.org/" + SECOND, "HTTPS://orcid.org.example/" + SECOND,
                      "HTTPS://ORCID.ORG/" + SECOND.lower()):
            with self.subTest(value=value):
                invalid = person(identifier=value)
                self.assertEqual(invalid.orcid, value)
                self.assertEqual(codes([person(identifier=SECOND)], [invalid]), ["orcid_invalid"])

    def test_csv_shape(self):
        for raw in ("wrong\n", HEADER + "a,b,,,no,", HEADER + "a,b,,,true", HEADER + "a,,,,no",
                    HEADER + "a,b,,foo||bar,no", HEADER + '"open,b,,,no', HEADER + "a,b"):
            with self.subTest(raw=raw), self.assertRaises((ValueError, byline.csv.Error)):
                list(byline.read_csv(raw))
        with self.assertRaises(ValueError):
            codes([], [person()])


class JatsTests(unittest.TestCase):
    def test_multiple_groups_namespace_and_editors(self):
        editor = '<contrib contrib-type="editor"><collab>Board</collab></contrib>'
        other = contrib(NAME.replace("Orvell", "Yunori"))
        xml = article(editor + contrib(), f"<contrib-group>{other}</contrib-group>")
        xml = xml.replace("<article>", '<article xmlns="urn:example">')
        xml = xml.replace("</article>", f"<back><contrib-group>{other}</contrib-group></back></article>")
        self.assertEqual(list(byline.read_xml(xml)), [person(), person("Yunori")])

    def test_unicode_mixed_content_and_affiliation_set(self):
        aff = ('<aff id="a"><label>1</label>Tide  <institution-wrap>'
               '<institution-id>1234</institution-id><institution>Lab</institution>'
               '</institution-wrap>, Glassbay</aff>')
        group = contrib(NAME.replace("Teo", "Te\u0301o") + '<aff>Moss</aff>'
                        '<xref ref-type="aff" rid="a b"/>')
        actual = authors(group, aff + '<aff id="b">Moss</aff>')
        expected = list(byline.read_csv(HEADER + 'Orvell,Téo,,"Tide Lab, Glassbay|Moss",no'))
        self.assertEqual(codes(expected, actual), [])

    def test_affiliation_break_separates_words_without_splitting_inline_text(self):
        unit = "<aff>Ocean<break/><institution>North<italic>bay</italic></institution></aff>"
        actual = authors(contrib(NAME + unit))
        expected = list(byline.read_csv(HEADER + "Orvell,Teo,,Ocean Northbay,no"))
        self.assertEqual(codes(expected, actual), [])
        joined = list(byline.read_csv(HEADER + "Orvell,Teo,,OceanNorthbay,no"))
        self.assertEqual(codes(joined, actual), ["affiliations"])

    def test_group_affiliation(self):
        aff = '<aff id="a">Moss</aff>'
        self.assertEqual(authors(contrib() + aff)[0].affiliations, ["Moss"])
        ref = '<xref ref-type="aff" rid="a"/>'
        self.assertEqual(authors(contrib(NAME + ref) + aff)[0].affiliations, ["Moss"])
        with self.assertRaises(ValueError):
            authors(contrib() + aff + "<aff>Tide Lab</aff>")

    def test_bad_references_and_correspondence(self):
        ref = '<xref ref-type="corresp" rid="c"/>'
        notes = '<author-notes><corresp id="c">Contact</corresp></author-notes>'
        self.assertEqual(authors(contrib(NAME + ref), notes)[0].corresponding, "yes")
        self.assertEqual(authors(contrib(attrs='corresp="yes"'))[0].corresponding, "yes")
        for group in (contrib(NAME + ref, 'corresp="no"'), contrib(attrs='corresp="true"'),
                      contrib(NAME + '<xref ref-type="aff" rid="c"/>'),
                      contrib(NAME + '<xref ref-type="aff"/>'), contrib() + '<aff id="c">A</aff>'):
            with self.subTest(group=group), self.assertRaises(ValueError):
                authors(group, notes)
        with self.assertRaises(ValueError):
            authors(contrib(NAME + ref))

    def test_unsupported_authors(self):
        for group in (contrib("<collab>Board</collab>"), contrib(NAME + NAME),
                      f"<contrib>{NAME}</contrib>", contrib(NAME + '<aff-alternatives/>'),
                      contrib(NAME + '<contrib-id contrib-id-type="orcid"/>')):
            with self.subTest(group=group), self.assertRaises(ValueError):
                authors(group)

    def test_attribute_types(self):
        identifier = f'<contrib-id contrib-id-type=" OrCiD ">{FIRST}</contrib-id>'
        group = contrib(identifier + NAME + '<xref ref-type=" AFF " rid="a"/>')
        group = group.replace('"author"', '" Author "')
        record, = authors(group, '<aff id="a">Moss</aff>')
        self.assertEqual((record.orcid, record.affiliations), (FIRST, ["Moss"]))
        for fragment, meta in [
            ('<xref rid="a"/>', '<aff id="a">Moss</aff>'),
            ('<xref ref-type="fn" rid="c"/>', '<author-notes><corresp id="c"/></author-notes>'),
            ('<contrib-id/>', ""),
        ]:
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                authors(contrib(NAME + fragment), meta)

    def test_xml_boundaries(self):
        body = article(contrib())
        external = '<!DOCTYPE article SYSTEM "https://example.invalid/missing.dtd">'
        self.assertEqual(list(byline.read_xml(external + body)), [person()])
        self.assertEqual(list(byline.read_xml("<!--合成-->" + external + body)), [person()])
        for xml in ("<broken>", external + external + body,
                    external + body.replace('"author"', '"&unknown;author"'), '<!DOCTYPE article [<!ENTITY x "bad">]>' + body,
                    external + body.replace("Teo", "T&unknown;eo"),
                    '<?xml version="1.0" encoding="ISO-8859-1"?>' + body,
                    "<a>" * 129 + "</a>" * 129):
            with self.subTest(xml=xml), self.assertRaises((ValueError, ExpatError)):
                list(byline.read_xml(xml))


class CommandTests(unittest.TestCase):
    def invoke(self, code, *args):
        result = subprocess.run([sys.executable, str(ROOT / "byline.py"), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_examples(self):
        csv = EXAMPLES / "authors.csv"
        result = self.invoke(0, csv, EXAMPLES / "matching.xml", "--json")
        self.assertEqual(json.loads(result.stdout), {"status": "match", "issues": []})
        result = self.invoke(1, csv, EXAMPLES / "changed.xml", "--json")
        issues = json.loads(result.stdout)["issues"]
        self.assertEqual([i["code"] for i in issues],
                         ["order", "order", "affiliations", "corresponding", "orcid_changed"])
        self.assertEqual((issues[-1]["expected_position"], issues[-1]["actual_position"]), (2, 1))
        self.assertEqual((issues[-1]["expected"], issues[-1]["actual"]), (SECOND, THIRD))

    def test_bad_files_bom_and_terminal_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "byline.csv"
            xml = EXAMPLES / "matching.xml"
            for data in (None, b"\xff", b"x" * (byline.MAX_BYTES + 1)):
                if data is not None:
                    path.write_bytes(data)
                result = self.invoke(2, path, xml, "--json")
                self.assertEqual(json.loads(result.stdout)["status"], "error")
            raw = (EXAMPLES / "authors.csv").read_text(encoding="utf-8")
            path.write_text(raw, encoding="utf-8-sig")
            self.invoke(0, path, xml)
            path.write_text(raw.replace("Teo", "Teo\x1b[2J"), encoding="utf-8")
            self.assertNotIn("\x1b", self.invoke(1, path, xml).stdout)


if __name__ == "__main__":
    unittest.main()
