# Reproduce the checks

Verified on 2026-12-12 on **macOS 27.2.1, arm64**. All 46 discovered tests passed with **CPython 3.9.6** and **3.15.2**. The unchanged XML fixtures were previously checked with **xmllint using libxml2 2.9.13**. Other operating systems and interpreter versions were not tested. No live portal or private manuscript was used.

## Run offline

From the repository root, run each command separately.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B tests/acceptance.py -v
python3 byline.py examples/authors.csv examples/changed.xml --json
python3 byline.py examples/authors.csv examples/matching.xml
```

| Check | Observed result |
| --- | --- |
| [Original tests](../tests/test_byline.py) and [CLI](../tests/test_cli.py), [input](../tests/test_inputs.py) and [metadata](../tests/test_metadata.py) regressions | 17 + 8 + 11 + 10 passed on each interpreter |
| [Independent CLI checks](../tests/acceptance.py) | All 101 invocations passed on the original commit. The complete sweep was not repeated on the final snapshot. |
| Changed export | Exit 1 and five issues, including two `order`, one `affiliations`, one `corresponding` and one `orcid_changed` |
| Matching export | Exit 0 and `Match (3 authors)` |

The independent checks invoke the script in a fresh directory with Python's isolated mode and site imports disabled. They compare the input directory before and after each invocation. The cases include all 64 nonempty ordered selections of four people, five insertions, five equivalent representations, eight field changes, three identity cases and 16 inputs where a comparison must stop. The last group expects exit 2 and a JSON error message.

## Changes measured against the original CLI

On local commit `2bc7105` an unlinked article-level affiliation and a blank CSV affiliation could produce a match. The same synthetic case now stops with exit 2 and identifies the author whose link needs review. A clipped quoted record now identifies CSV lines 3–4. Missing arguments with `--json` now produce a parseable error. The pipe test uses a closed output descriptor. The interrupt test simulates a keyboard interrupt during input.

The XML parser now retains the article metadata while checking the full XML document. One paired run on CPython 3.9.6 used the [benchmark](../tests/benchmark.py) mixed-content fixture with 1,000 authors and 32,768 paragraphs. The 4 MiB body made a 4,435,732-byte XML file. Both commands returned a match and preserved the input hashes.

| Local version | Peak RSS | CPU time | Elapsed time |
| --- | ---: | ---: | ---: |
| `2bc7105` | 77.9 MiB | 637 ms | 3.75 s |
| Updated CLI | 34.6 MiB | 453 ms | 2.42 s |

These are individual observations on a busy machine. They include interpreter startup. To collect repeated measurements, run `python3 -B tests/benchmark.py --baseline /path/to/old/byline.py` with a trusted copy of the original script. The optional benchmark alternates versions, excludes one warm-up per case and reports the median times and maximum RSS of seven runs. The full repeated benchmark was not run for this release.

## Optional XML validation

Both shipped examples passed the [NLM Journal Publishing 1.2 DTD](https://jats.nlm.nih.gov/publishing/1.2/dtd.html). This separate check shows why a valid XML document can still disagree with the approved byline. The CLI does not run DTD validation.

To reproduce this step on a machine with `xmllint`, obtain the [NLM MathML2 DTD archive](https://public.nlm.nih.gov/projects/jats/publishing/1.2/JATS-Publishing-1-2-MathML2-DTD.zip) and extract it to a scratch directory. The tested ZIP had SHA-256 `273640059fb262a850732af14d94a854cda01f00edddbcbba5c635cf0e087bda`. Point `dtd_dir` at the extracted folder containing `JATS-journalpublishing1.dtd`. These commands use copies so the relative DOCTYPE resolves locally.

```sh
dtd_dir=/path/to/JATS-Publishing-1-2-MathML2-DTD
cp examples/matching.xml examples/changed.xml "$dtd_dir/"
xmllint --noout --nonet --valid "$dtd_dir/matching.xml" "$dtd_dir/changed.xml"
```

A successful validation exits with 0.

## 验收复现

本次在 macOS 27.2.1（arm64）上使用 CPython 3.9.6 和 3.15.2，各通过 46 项测试。旧版通过 101 个独立命令行场景，最终快照未重新跑完整套场景。两份原有合成样例保持不变。相同的 1,000 人、4 MiB 混合正文样本下，新旧版本各运行一次，峰值内存从 77.9 MiB 降至 34.6 MiB。机器同时执行其他任务，单次耗时仅供参考。未连接真实投稿平台，也未验证其他操作系统。
