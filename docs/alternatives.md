# What can coauthors check before submission?

The team has agreed on a byline. A portal or editorial office has supplied a JATS XML file. If an ORCID disappears or the right affiliations are attached to the wrong people, can the team find those differences with two local files?

## Workflow comparison

Review date 2026-12-12. This comparison covers the public workflows linked below. It does not establish that other tools or configurations cannot do the same job.

| Tool and documentation | Starting point and result | Remaining step for this team |
| --- | --- | --- |
| [UW-GCRL Coauthor Tool](https://github.com/UW-GCRL/coauthor_tool#usage) | Collects collaborators from publication sources for a proposal and exports a deduplicated list. Some data sources use remote lookups. | Preserve the agreed sequence for one manuscript and check each row against its exported record. |
| [JATS4R Validator](https://jats4r.niso.org/jats4r-validator/) · [local Docker service](https://github.com/JATS4R/jats-validator-docker) | Validates a document against its DTD and Schematron recommendations. It can catch internal linkage problems. | An existing, valid affiliation ID can still point to the wrong lab for a particular person. Compare the resolved affiliation with the team's list. |
| [Crossref XML testing](https://www.crossref.org/documentation/member-setup/direct-deposit-xml/testing-your-xml) · [PeerJ crossref-validate](https://github.com/PeerJ/crossref-validate) | Crossref documents single-file schema checks. PeerJ converts JATS to Crossref deposit XML and checks the resulting schema. | Verify that each author, ID and correspondence marker survived the handoff before deposit. |
| [eXtyles ORCID Integration Suite](https://inerainc.atlassian.net/wiki/spaces/EUDR/pages/2326691955/eXtyles%2BORCID%2BIntegration%2BSuite) | Compares a Word author paragraph with transmittal XML, handles order differences and can merge ORCIDs. Its ORCID checks section says an identifier present on only one side goes unreported. | For a team working from a CSV, expose one-sided identifiers, affiliation changes and correspondence changes without editing Word or merging records. |
| [chi-preflight](https://github.com/joemarshall/chi-preflight#checks) | Runs submission checks such as author anonymity or ORCID presence on LaTeX, DOCX and PDF. | Compare the agreed person-by-person data against an exported JATS byline. |

**Decision.** Keep a single, read-only comparison. A minimal counterexample is in [changed.xml](../examples/changed.xml). The reference to affiliation `a` exists and the XML is structurally valid. The [agreed list](../examples/authors.csv) places Teo Orvell at Moss Observatory, which resolves to `b`. Only the two inputs together reveal that discrepancy. Review it with the authors, correct the portal if needed, then re-export.

## Why this JATS profile?

- [NLM JATS Journal Publishing 1.2](https://jats.nlm.nih.gov/publishing/1.2/) provides public schemas. [PKP’s OJS JATS Template plugin](https://github.com/pkp/jatsTemplate) illustrates how an editorial system can generate JATS from its metadata. Availability, permissions and fields vary. No portal account, live integration or vendor-specific compatibility is assumed.
- [JATS4R authors and affiliations](https://jats4r.niso.org/knowledge-base/authors-and-affiliations-v2-0/) documents inline, group and article-level affiliations. Its [public examples](https://github.com/JATS4R/JATS4R-Participant-Hub/blob/master/examples/authors_affiliations.md) show real variations. The [JATS parser’s synthetic John Doe fixture](https://github.com/continuous-foundation/jats/blob/7cfe4d7cedea44af34a1118e7188ee60b5aa26b6/packages/jats-xml/tests/frontmatter.yml#L218-L239) illustrates a name and affiliation reference in isolation. That fragment lacks the complete envelope required here.
- [ORCID’s identifier specification](https://support.orcid.org/hc/en-us/articles/360006897674-Structure-of-the-ORCID-Identifier) describes the check digit. A valid checksum alone cannot establish ownership or registration.

The shipped examples are newly written synthetic files. They use invented identifiers, names and affiliations. They contain no data copied from a manuscript or portal.

## 检索结论

现有工具能汇总合作名单、检查 XML 结构、转换存储格式，或在 Word 编辑流程中核对姓名和 ORCID。上表所列公开流程仍留下一项人工工作，即用共同作者确认过的清单，核对投稿系统导出文件里每个人的顺序、标识符、单位和通讯标记。示例中两个单位编号都有效，但其中一个分给了错误的人。工具只列出差异，最终更正由作者确认。
