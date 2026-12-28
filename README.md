# JATS Byline Check

Compare the author list agreed by coauthors with a JATS XML export before submitting a manuscript. The command reports who moved, whose ORCID changed, which affiliation is linked to the wrong person and which corresponding-author flags differ.

[中文快速上手](#中文快速上手) · [Input rules](#input-rules) · [Related tools](docs/alternatives.md) · [Verification](docs/verification.md) · [MITNC-1.0](LICENSE)

## Quick start

Use Python 3.9 or later, with only the standard library. Download and unpack this repository. Open a terminal in the folder containing [byline.py](byline.py). Run the two commands separately.

```sh
python3 byline.py --help
python3 byline.py examples/authors.csv examples/matching.xml
python3 byline.py examples/authors.csv examples/changed.xml
```

After the help screen, the matching example prints `Match (3 authors)` and exits with **0**. The changed example deliberately exits with **1**. It finds five differences. Two people switched places. Teo Orvell also has a different ORCID, a different lab and an extra corresponding-author flag. One report line looks like this.

```text
CSV #2 -> JATS #1  Orvell, Teo  affiliations  ["Moss Observatory"] -> ["Tide Lab, Glassbay Institute"]
```

Both XML files are structurally valid JATS 1.2 examples. All names, institutions and identifiers in the examples are synthetic.

**Check your own submission**

1. Copy [authors.csv](examples/authors.csv) next to your manuscript. Replace the example rows with the author-approved details in byline order. Keep the header. Save as UTF-8 CSV.
2. Obtain a JATS article XML export from the submission system or editorial office. A portal that offers only a PDF or its own XML format falls outside this workflow.
3. Run `python3 byline.py authors.csv portal.xml` with your own paths. Review the differences together. Correct the source that is wrong, export again and rerun the same command.

The command reads local files and writes only to the terminal. It never contacts a portal, ORCID or a remote DTD. Reports can contain personal details. Keep them and your real inputs outside the published repository.

## 中文快速上手

共同作者先确认稿件旁的一份署名清单，再与投稿系统或编辑部提供的 JATS 文章 XML 核对。只需 Python 3.9 或更新版本，无需安装依赖。解压后在 `byline.py` 所在目录打开终端，逐条运行。

```sh
python3 byline.py --help
python3 byline.py examples/authors.csv examples/matching.xml
python3 byline.py examples/authors.csv examples/changed.xml
```

先查看帮助，再运行匹配样例。看到 `Match (3 authors)` 且返回 **0**，说明核对成功。最后的变更样例预期返回 **1**，列出五条差异。前两位作者互换位置，另有三条都涉及 Teo Orvell，分别是 ORCID 变更、单位错挂和多出的通讯作者标记。两份 XML 都通过了 JATS 1.2 结构校验。示例中的姓名、单位和编号均为虚构。

1. 把 [authors.csv](examples/authors.csv) 复制到稿件旁，保留英文表头。按确认的署名顺序逐行填写姓、名、ORCID、单位全文、是否为通讯作者。保存为 UTF-8 CSV。
2. ORCID 和单位可留空。多个单位用竖线 `|` 分开，字段内有英文逗号时用英文双引号包住整个字段。通讯标记填 `yes` 或 `no`。
3. 取得投稿系统或编辑部已导出的 JATS 文章 XML，运行 `python3 byline.py authors.csv portal.xml`。用实际文件路径替换参数。有差异时，先共同确认哪一侧需要更正，再重新导出并复核。

`CSV #2 -> JATS #1` 表示清单中第二位作者出现在导出文件的第一位，编号从 1 开始。程序离线只读，报告包含个人信息，请勿将真实清单、导出文件或报告提交到公开仓库。仅有 PDF、Word 或平台专用 XML 时，无法直接核对。

## Input rules

The checklist uses this project's five-column CSV format. JATS is the open interchange format on the export side. Both files must use UTF-8. A BOM is accepted. Each file is limited to 8 MiB.

```csv
surname,given_names,orcid,affiliations,corresponding
Avelune,Mira,9999-0000-0000-0019,"Tide Lab, Glassbay Institute|Moss Observatory",yes
Orvell,Teo,9999-0000-0000-006X,Moss Observatory,no
Yunori,Nao,,"Tide Lab, Glassbay Institute",no
```

| Field | What is compared |
| --- | --- |
| `surname`, `given_names` | Both required. Compare the two parts separately after Unicode NFC normalization and whitespace folding. Case, accents, punctuation and initials still matter. |
| `orcid` | Blank, a hyphenated iD or its `http://orcid.org/` or `https://orcid.org/` URL. The MOD 11-2 check digit can end in uppercase X. Ownership and registration remain unverified. |
| `affiliations` | Blank or full affiliation text. Use `|` between units. Quote comma-containing fields. Units are compared as an unordered set after resolving references and removing labels and institution IDs. Keep address text and punctuation. |
| `corresponding` | Required `yes` or `no`. A JATS marker is either `corresp="yes"` or a `corresp` cross-reference to a correspondence note. With neither marker the export counts as `no`. Email alone does not establish correspondence. |

**Pairing.** The tool first pairs exact names unique on both sides so that swapped IDs stay visible. It then pairs remaining people by a shared valid ORCID. Distinct valid IDs can identify namesakes. A name change with no shared ID appears as a missing and an extra author. Relative order is compared only among matched authors. Inserting a single author will not mark everybody after them as moved.

**JATS scope.** Use one `article/front/article-meta` with direct `contrib-group/contrib` entries. Each contributor needs an explicit `contrib-type`. Only authors are checked, in document order across groups. The supported fields are a structured `name` containing `surname` and `given-names`, `contrib-id` typed as `orcid`, and the following links.

- Include an `aff` inside the author or link with `xref ref-type="aff"` to `aff` under the group or article metadata. A space-separated `rid` can address several units. A single group affiliation applies to the group if no contributor there has an explicit affiliation mapping.
- Link a correspondence note with `xref ref-type="corresp"` to `author-notes/corresp`. A simultaneous `corresp="no"` is a conflict.
- Put the ORCID and each typed author `xref` directly under `contrib`. If an author has no affiliation and a shared unit remains unassigned, check the links before comparing again. A unit explicitly linked only to other authors does not apply to everyone.
- Group authors, free-form names, alternative name or affiliation forms, prefixes and suffixes require manual review. Bad references, duplicate IDs and unresolved namesakes stop the comparison. The XML reader accepts an external DOCTYPE without loading it. Internal DTD subsets, undeclared named entities and nesting beyond 128 levels are unsupported.

**核对边界**　工具优先匹配两侧唯一且完全一致的结构化姓名，再用双方相同且校验位有效的 ORCID 识别改名或同名作者。仅比较已匹配作者的相对顺序。单位按引用解析后的完整文本核对，忽略标签、机构编号及排列顺序。通讯标记依据 `corresp="yes"` 或指向通讯说明的交叉引用，缺少标记按 `no` 处理。ORCID 只检查格式和校验位。团体作者、非结构化姓名、无法消歧的同名作者或无法解析的引用均需人工处理。结果只反映受支持字段的一致性，不能证明署名正确或 XML 完全合规。

## Reports and tests

| Exit | JSON status | Meaning / 含义 |
| --- | --- | --- |
| 0 | `match` | Supported fields agree / 所核字段一致 |
| 1 | `differences` | Review differences or invalid ORCIDs / 有差异或 ORCID 无效 |
| 2 | `error` | File, input or ambiguity prevented comparison / 文件错误、格式不支持或无法消歧 |

If the command reports a CSV line range, check quotes across the whole record. For a JATS reference error, match each author's `rid` to the intended `id` in the export. If interrupted with Ctrl+C during comparison (exit 130), discard any partial report and rerun.

CSV 报错时按提示的行号范围检查引号和列数。JATS 报错时检查作者的 `xref` 是否直接放在 `contrib` 下，是否带有 `ref-type`，以及 `rid` 是否指向正确的单位或通讯说明。作者缺少单位且仍有单位未关联时，程序会提示人工复核。核对途中按 Ctrl+C 会退出并返回 130，请丢弃不完整的输出后重跑。

```sh
python3 byline.py examples/authors.csv examples/changed.xml --json
python3 -m unittest discover -s tests -v
```

For file comparisons `--json` writes one object to stdout. Each entry in `issues` has a `code`, `author`, 1-based `expected_position` and `actual_position`, and `expected` and `actual` values. A missing side uses `null`. For `order`, the values are ranks among matched authors, while the positions refer to the full lists. On input errors, read `error`. Check the exit code even if `issues` is empty.

本分支中本项目有权授权的原创材料使用 [MITNC-1.0](LICENSE)。已发布的旧版、第三方组件和单独标注许可的快照，均保留各自的原许可。


## Version and optional issue summary (1.1.0)

`--version` prints the tool version and exits 0. Default `--json` output keeps its exact `status` and `issues` keys. Add `--summary` together with `--json` to include `summary` (`{"total": N, "by_code": {...}}`). `--summary` without `--json` returns exit 2. Input files must be regular files (opened non-blocking so FIFOs cannot stall). Exit codes `0`/`1`/`2` and text output are unchanged.
