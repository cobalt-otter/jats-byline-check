"""First-run guidance and failure modes of the public command."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import byline


ROOT = Path(__file__).resolve().parents[1]
COMMAND = [sys.executable, "-B", "-S", "byline.py"]
CSV = "examples/authors.csv"
XML = "examples/matching.xml"


class CliTests(unittest.TestCase):
    def invoke(self, code, *args, **kwargs):
        result = subprocess.run([*COMMAND, *args], cwd=ROOT, text=True,
                                capture_output=True, timeout=10, **kwargs)
        self.assertEqual(result.returncode, code, result)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def json_error(self, *args):
        result = self.invoke(2, *args)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "error")
        self.assertEqual(report["issues"], [])
        return report["error"]

    def test_first_run_and_help(self):
        first = self.invoke(2)
        help_text = self.invoke(0, "--help")
        self.assertEqual((first.stdout, help_text.stderr), ("", ""))
        for text in (first.stderr, help_text.stdout):
            self.assertIn(f"python3 byline.py {CSV} {XML}", text)
            self.assertIn(f"python3 byline.py {CSV} examples/changed.xml", text)
            for term in ("UTF-8", "JATS", "0 match", "1 differences", "2 error"):
                self.assertIn(term, text)
        self.assertEqual(self.invoke(0, CSV, XML).stdout, "Match (3 authors)\n")
        changed = self.invoke(1, CSV, "examples/changed.xml").stdout
        self.assertIn("Differences found (5)", changed)
        self.assertIn("CSV #2 -> JATS #1  Orvell, Teo  affiliations", changed)
        self.assertNotIn("check digit", changed)

    def test_single_author_and_invalid_orcid_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            checklist = Path(tmp) / "one.csv"
            export = Path(tmp) / "one.xml"
            export.write_text(
                '<article><front><article-meta><contrib-group><contrib contrib-type="author">'
                '<name><surname>Lake</surname><given-names>Bo</given-names></name>'
                '</contrib></contrib-group></article-meta></front></article>', encoding="utf-8")
            header = ",".join(byline.HEADER) + "\n"
            checklist.write_text(header + "Lake,Bo,,,no\n", encoding="utf-8")
            with self.subTest(case="match"):
                self.assertEqual(self.invoke(0, checklist, export).stdout, "Match (1 author)\n")
            checklist.write_text(header + "Lake,Bo,9999-0000-0000-0018,,no\n", encoding="utf-8")
            text = self.invoke(1, checklist, export).stdout
            self.assertIn("orcid_invalid", text)
            self.assertIn("hyphen", text)
            self.assertIn("check digit", text)
            report = json.loads(self.invoke(1, checklist, export, "--json").stdout)
            self.assertEqual(set(report), {"status", "issues"})
            self.assertEqual([issue["code"] for issue in report["issues"]], ["orcid_invalid"])

    def test_json_usage_errors_do_not_echo_arguments(self):
        for args in [("--json",), (CSV, "--json"), ("--json", CSV, XML, "private"),
                     (CSV, XML, "--private", "--json"), ("--json=private", CSV, XML)]:
            with self.subTest(args=args):
                message = self.json_error(*args)
                for term in ("CSV", "XML", "--help"):
                    self.assertIn(term, message)
                self.assertNotIn("private", message)

    def test_exact_options_and_literal_filenames(self):
        for args in [("--j", CSV, XML), (CSV, XML, "private"), ("--", "--json")]:
            with self.subTest(args=args):
                result = self.invoke(2, *args)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("private", result.stderr)
                self.assertTrue(result.stderr)
                if args[0] == "--j":
                    self.assertIn("option", result.stderr)

    def test_file_errors_identify_input_and_remedy_without_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private"
            for args, kind in [((path, XML), "CSV"), ((CSV, tmp), "JATS")]:
                with self.subTest(args=args):
                    message = self.json_error("--json", *args)
                    self.assertIn(kind, message)
                    self.assertIn("path", message.lower())
                    self.assertNotIn(tmp, message)
            path.write_bytes(b"\xff")
            for args, kind in [((path, XML), "CSV"), ((CSV, path), "JATS")]:
                with self.subTest(kind=kind):
                    message = self.json_error(*args, "--json")
                    self.assertIn(kind, message)
                    self.assertIn("UTF-8", message)
                    self.assertNotIn("0xff", message)
            path.write_text("<article>\n", encoding="utf-8")
            broken = self.invoke(2, CSV, path)
            self.assertEqual(broken.stdout, "")
            self.assertIn("JATS", broken.stderr)
            self.assertIn("line 2", broken.stderr)
            self.assertIn("export", broken.stderr.lower())
            self.assertNotIn(tmp, broken.stderr)

    def test_non_ascii_report_on_ascii_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.csv"
            rows = (ROOT / CSV).read_text(encoding="utf-8").replace("Teo", "沐")
            path.write_text(rows, encoding="utf-8")
            report = self.invoke(1, path, XML, env=dict(os.environ, PYTHONIOENCODING="ascii"))
            self.assertIn(r"\u6c90", report.stdout)
            self.assertIn("  name  ", report.stdout)

    def test_interrupt(self):
        with patch.object(sys, "argv", ["byline.py", CSV, XML]), \
             patch.object(sys, "stderr", io.StringIO()) as errors, \
             patch.object(sys, "stdout", io.StringIO()) as output, \
             patch.object(byline, "read_text", side_effect=KeyboardInterrupt):
            try:
                self.assertEqual(byline.main(), 130)
            except KeyboardInterrupt:
                self.fail("The simulated interruption escaped from the command")
        self.assertIn("interrupt", errors.getvalue().lower())
        self.assertEqual(output.getvalue(), "")

    def test_closed_output_pipe(self):
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd, "wb") as closed_pipe:
            for args in [(CSV, XML), ("--help",)]:
                with self.subTest(args=args):
                    result = subprocess.run([*COMMAND, *args], cwd=ROOT, timeout=10,
                                            stdout=closed_pipe, stderr=subprocess.PIPE)
                    self.assertEqual(result.returncode, 2, result)
                    self.assertEqual(result.stderr, b"")
