"""Boundary checks for the checklist and the metadata-only XML reader."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.parsers.expat import ExpatError

import byline


HEADER = "surname,given_names,orcid,affiliations,corresponding\r\n"
ROW = "Vey,Rae,,,no\r\n"
NAME = "<name><surname>Vey</surname><given-names>Rae</given-names></name>"
FRONT = ('<front><article-meta><contrib-group><contrib contrib-type="author">'
         f'{NAME}</contrib></contrib-group></article-meta></front>')
ARTICLE = "<article>" + FRONT + "</article>"


class ChecklistTests(unittest.TestCase):
    def test_quoted_newline_and_escaped_quote(self):
        row = 'Vey,Rae,,"The ""River"" Lab,\r\nPier 6|South",no\r\n'
        person, = byline.read_csv(HEADER + row)
        self.assertEqual(person.affiliations, ["South", 'The "River" Lab, Pier 6'])

    def test_truncated_multiline_record_locates_start_and_end(self):
        damaged = HEADER + ROW + 'Vay,Bo,,"The Lab,\r\nPier 6,no'
        with self.assertRaisesRegex(ValueError, r"CSV lines 3-4.*quot"):
            list(byline.read_csv(damaged))

    def test_wrong_column_count_explains_embedded_comma(self):
        with self.assertRaisesRegex(ValueError, r"CSV line 2.*6.*quote"):
            list(byline.read_csv(HEADER + "Vey,Rae,,The Lab, Pier 6,no"))

    def test_header_only_is_not_a_checklist(self):
        with self.assertRaisesRegex(ValueError, "CSV.*at least one"):
            list(byline.read_csv(HEADER))

    def test_ambiguous_rows_point_to_positions_without_echoing_details(self):
        identifier = "9999-0000-0000-006X"
        duplicate = ROW.replace(",,,", f",{identifier},,")
        for data, label in [(ROW * 2, "Ambiguous name"), (duplicate * 2, "Duplicate ORCID")]:
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, label + r".*CSV.*#1.*#2") as failure:
                    byline.compare(list(byline.read_csv(HEADER + data)), list(byline.read_xml(ARTICLE)))
                self.assertNotIn(identifier, str(failure.exception))
                self.assertNotIn("Vey", str(failure.exception))

    def test_each_record_checks_its_identifier_once(self):
        with patch.object(byline, "orcid_valid", wraps=byline.orcid_valid) as validate:
            examples = Path(__file__).resolve().parents[1] / "examples"
            csv = list(byline.read_csv(byline.read_text(examples / "authors.csv")))
            xml = list(byline.read_xml(byline.read_text(examples / "matching.xml")))
            self.assertEqual(byline.compare(csv, xml), [])
            self.assertLessEqual(validate.call_count, len(csv) + len(xml))

    def test_invalid_file_does_not_expose_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            for data in [b"test\x00", b"x" * (byline.MAX_BYTES + 1)]:
                path.write_bytes(data)
                with self.assertRaises(ValueError) as failure:
                    byline.read_text(path)
                self.assertNotIn(str(path), str(failure.exception))


class ArticleReaderTests(unittest.TestCase):
    def test_irrelevant_sections_are_not_retained(self):
        body = "<body>" + "<p>A <italic>sample</italic>.</p>" * 512 + "</body>"
        front = FRONT.replace("<front>", "<front><journal-meta><journal-id>J</journal-id></journal-meta>")
        xml = "<article>" + front + body + "<back><ref-list/></back></article>"
        self.assertEqual(len(list(byline.read_xml(xml))), 1)
        tree = byline.parse_xml(xml)
        self.assertIsNotNone(tree.find("front/article-meta/contrib-group/contrib/name"))
        self.assertIsNone(tree.find("body"))
        self.assertIsNone(tree.find("back"))
        self.assertIsNone(tree.find("front/journal-meta"))

    def test_discarded_content_still_must_parse(self):
        for tail in [
            "<body><p>incomplete",
            '<body><p id="u"/></body><back><ref id="u"/></back></article>',
            "<body>" + "<sec>" * 127 + "</sec>" * 127 + "</body></article>",
        ]:
            with self.subTest(tail=tail), self.assertRaises((ValueError, ExpatError)):
                list(byline.read_xml("<article>" + FRONT + tail))

    def test_external_doctype_keeps_original_error_position(self):
        prefix = '<!-- 题 -->\r\n<!DOCTYPE article SYSTEM\r\n"unused.dtd">'
        bad = ARTICLE.replace("</article>", "<body></wrong>")
        with self.assertRaises(ExpatError) as failure:
            list(byline.read_xml(prefix + bad))
        self.assertEqual(failure.exception.lineno, 3)
        self.assertEqual(failure.exception.offset, (prefix + bad).splitlines()[-1].index("wrong"))

    def test_conflicting_doctype_name(self):
        with self.assertRaisesRegex(ValueError, "DOCTYPE.*article"):
            list(byline.read_xml('<!DOCTYPE book SYSTEM "unused.dtd">' + ARTICLE))


if __name__ == "__main__":
    unittest.main()
