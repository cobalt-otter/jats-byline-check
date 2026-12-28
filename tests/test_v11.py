"""Tests for --version, JSON summary counts and non-blocking file reads."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import byline

ROOT = Path(__file__).resolve().parents[1]


class V11Tests(unittest.TestCase):
    def test_version_flag_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as cm:
                byline.run_command(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("1.1.0", out.getvalue())

    def test_json_summary_for_match_differences_and_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code_match = byline.run_command([
                    str(ROOT / "examples/authors.csv"),
                    str(ROOT / "examples/matching.xml"), "--json", "--summary",
                ])
            data = json.loads(out.getvalue())
            self.assertEqual(code_match, 0)
            self.assertEqual(data["status"], "match")
            self.assertEqual(data["summary"], {"total": 0, "by_code": {}})

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code_diff = byline.run_command([
                    str(ROOT / "examples/authors.csv"),
                    str(ROOT / "examples/changed.xml"), "--json", "--summary",
                ])
            data = json.loads(out.getvalue())
            self.assertEqual(code_diff, 1)
            self.assertEqual(data["summary"]["total"], len(data["issues"]))
            self.assertEqual(sum(data["summary"]["by_code"].values()), len(data["issues"]))

            bad = Path(tmp) / "bad.csv"
            bad.write_text("wrong,header\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code_err = byline.run_command([
                    str(bad), str(ROOT / "examples/matching.xml"), "--json", "--summary",
                ])
            edata = json.loads(out.getvalue())
            self.assertEqual(code_err, 2)
            self.assertEqual(edata["status"], "error")
            self.assertNotIn("summary", edata)

    def test_fifo_rejected_without_blocking(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO unsupported")
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "fifo"
            os.mkfifo(fifo)
            with self.assertRaises(ValueError):
                byline.read_text(fifo)

    def test_cli_version_subprocess(self):
        run = subprocess.run([sys.executable, "-B", str(ROOT / "byline.py"), "--version"],
                             capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 0)
        self.assertIn("1.1.0", run.stdout)


if __name__ == "__main__":
    unittest.main()


def test_default_json_keys_unchanged_and_summary_requires_json():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = byline.run_command([
            str(ROOT / "examples/authors.csv"), str(ROOT / "examples/matching.xml"), "--json",
        ])
    assert code == 0 and set(json.loads(out.getvalue())) == {"status", "issues"}
    with contextlib.redirect_stderr(io.StringIO()):
        assert byline.run_command([
            str(ROOT / "examples/authors.csv"), str(ROOT / "examples/matching.xml"), "--summary",
        ]) == 2
