# Reproduce the checks

Verified on 2026-12-12 on **macOS 27.2.1, arm64**, with **CPython 3.9.6** and **xmllint using libxml2 2.9.13**. Other operating systems and Python versions were not tested. No live portal or private manuscript was used.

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
| [Unit and command tests](../tests/test_byline.py) | 17 passed |
| [Independent CLI checks](../tests/acceptance.py) | Five groups passed, covering 101 process invocations |
| Changed export | Exit 1 and five issues, including two `order`, one `affiliations`, one `corresponding` and one `orcid_changed` |
| Matching export | Exit 0 and `Match (3 authors)` |

The independent checks invoke the script in a fresh directory with Python's isolated mode and site imports disabled. They compare the input directory before and after each invocation. The cases include all 64 nonempty ordered selections of four people, five insertions, five equivalent representations, eight field changes, three identity cases and 16 inputs where a comparison must stop. The last group expects exit 2 and a JSON error message.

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

本次在 macOS 27.2.1（arm64）、CPython 3.9.6 上运行。第一条命令执行 17 项测试，第二条命令独立启动 101 次程序，核对退出码、JSON 内容以及输入文件是否保持原样。两份合成 XML 都使用 NLM 的 JATS Publishing 1.2 DTD 在本地通过结构校验。未连接真实投稿平台，也未验证其他操作系统。
