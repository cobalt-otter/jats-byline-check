"""Opt-in CLI benchmark. Run python3 -B tests/benchmark.py [--baseline old/byline.py]."""

import argparse
import hashlib
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


TOOL = Path(__file__).resolve().parents[1] / "byline.py"
RUNS = 7
PARAGRAPHS = 32768
PLAIN = ("We took a sample from each site and repeated the measurement once a week. "
         "The summaries below refer to these readings.")
MIXED = ('For a summary see <italic>Table A</italic>. The <xref ref-type="bibr" rid="r">'
         'reference</xref> describes each sample.')


def orcid(number):
    digits = f"99990000{number:07d}"
    total = 0
    for digit in digits:
        total = (total + int(digit)) * 2
    return f"9999-0000-{digits[8:12]}-{digits[12:]}{'0123456789X'[(12 - total) % 11]}"


def write_inputs(folder, authors, paragraph):
    rows = ["surname,given_names,orcid,affiliations,corresponding\n"]
    people = []
    for i in range(1, authors + 1):
        flag = "yes" if i == 1 else "no"
        identifier = orcid(i)
        rows.append(f"Test{i},Ari,{identifier},Lab|School,{flag}\n")
        people.append(
            f'<contrib contrib-type="author" corresp="{flag}">'
            f'<contrib-id contrib-id-type="orcid">https://orcid.org/{identifier}</contrib-id>'
            f'<name><surname>Test{i}</surname><given-names>Ari</given-names></name>'
            '<xref ref-type="aff" rid="s l"/></contrib>'
        )
    (folder / "authors.csv").write_bytes("".join(rows).encode())
    with (folder / "article.xml").open("wb") as xml:
        xml.write(b'<!DOCTYPE article SYSTEM "JATS-journalpublishing1.dtd">'
                  b'<article><front><journal-meta><journal-id journal-id-type="publisher-id">'
                  b'synthetic</journal-id><issn>0000-0000</issn></journal-meta>'
                  b'<article-meta><title-group><article-title>Example</article-title></title-group>'
                  b'<contrib-group>')
        xml.write("".join(people).encode())
        xml.write(b'</contrib-group><aff id="l">Lab</aff><aff id="s">School</aff>'
                  b'<pub-date date-type="pub"><year>2026</year></pub-date></article-meta></front>')
        if paragraph:
            xml.write(b"<body>")
            xml.write(f"<p>{paragraph:<120}</p>\n".encode() * PARAGRAPHS)  # 4 MiB
            xml.write(b'</body><back><ref-list><ref id="r"><mixed-citation>Example</mixed-citation>'
                      b'</ref></ref-list></back>')
        xml.write(b"</article>")


def snapshot(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in folder.iterdir()}


def measure(tool, folder, count, before):
    cmd = [sys.executable, "-I", "-S", "-B", tool, "authors.csv", "article.xml"]
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        start = time.perf_counter()
        with subprocess.Popen(cmd, cwd=folder, stdout=output, stderr=errors) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.perf_counter() - start
        output.seek(0)
        errors.seek(0)
        stdout, stderr = output.read(200), errors.read(200)
    if snapshot(folder) != before:
        raise RuntimeError("The CLI changed the input directory")
    if child.returncode or stderr or stdout != f"Match ({count} authors)\n".encode():
        raise RuntimeError(f"Unexpected exit {child.returncode} or output {stdout!r} {stderr!r}")
    # wait4 reports each child's maximum RSS in bytes on macOS, KiB on Linux.
    rss = usage.ru_maxrss / (1048576 if sys.platform == "darwin" else 1024)
    return elapsed * 1000, (usage.ru_utime + usage.ru_stime) * 1000, rss


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", nargs="?", type=Path, default=TOOL)
    parser.add_argument("--baseline", type=Path, help="alternate with this earlier CLI")
    args = parser.parse_args()
    if sys.platform not in ("darwin", "linux"):
        parser.error("This benchmark measures child RSS on macOS or Linux")
    tools = [("current", args.tool.resolve())]
    if args.baseline:
        tools.insert(0, ("baseline", args.baseline.resolve()))
    print(f"1 warm-up + {RUNS} measured CLI runs per case, including interpreter startup", flush=True)
    for count, body in [(100, ""), (1000, ""), (1000, PLAIN), (1000, MIXED)]:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_inputs(folder, count, body)
            before = snapshot(folder)
            label = {PLAIN: "plain", MIXED: "mixed", "": "none"}[body]
            samples = {name: [] for name, _ in tools}
            for run in range(RUNS + 1):
                for name, tool in (reversed(tools) if run % 2 else tools):
                    sample = measure(tool, folder, count, before)
                    if run:
                        samples[name].append(sample)
            for name, values in samples.items():
                wall, cpu, rss = zip(*values)
                print(f"{name:8} {count:4} authors  body={label:5}  "
                      f"median wall {statistics.median(wall):6.1f} ms  "
                      f"median CPU {statistics.median(cpu):6.1f} ms  "
                      f"peak RSS {max(rss):5.1f} MiB", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
