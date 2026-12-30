# 五章稿件离线检查

使用 Python 3.10+ 标准库。命令从论文项目根目录执行，将 `<SKILL_DIR>` 替换为本技能目录。初稿与终稿的实际文件名随项目调整。

```powershell
python "<SKILL_DIR>/scripts/check_my_sci.py" manuscript/existing.docx --mode quick
python "<SKILL_DIR>/scripts/check_my_sci.py" manuscript/draft.md --mode draft --blueprint docs/blueprint.v1.json --references docs/references.json --json
python "<SKILL_DIR>/scripts/check_my_sci.py" manuscript/final.docx --mode final --strict --blueprint docs/blueprint.v2.json --references docs/references.json --equations docs/equations.json --json
```

- 默认 `--mode final`。退出码 0 表示所选自动检查通过，1 表示有阻断，2 表示命令或输入错误。
- `--mode quick` 用于已有稿件的快速体检。未提供文献和公式清单时会提示。终稿有文献或 MathType 公式却缺相应清单时直接阻断。`--strict` 在各模式下都把警告升级为阻断。
- DOCX、Markdown 和 TXT 统一检查全角空格、替换符、空方框、孤立组合符和可疑数学字符。结果见 JSON 的 `characters.fullwidth_spaces` 和 `characters.bad_chars`。Word 保留原 `docx_format` 字段。检查时用 NFC 识别等价的重音拼写，原稿不改写。对 Markdown 按源文本扫描，代码和示例中的字符也可能触发提示。
- Word 额外核对 MathType、残余 TeX 和图表段落分页属性。确认需要 `keepNext` 时，给单稿命令或总控 `close` 追加 `--allow-keepnext`。段落计数仍保留，其他警告和证据检查不受影响。
- 默认为中文五章结构。摘要按非空白字符统计，默认要求首句直接以“针对……”切入（不先写背景铺垫句），用 `--abs-min`、`--abs-max`、`--min-refs`、`--recent-years`（默认 5）、`--min-recent-ratio`（默认 0.50，文献 ≥ 5 篇时启用）、`--body-min`（默认 7500 汉字）、`--body-max`（默认 13500 汉字，估算英文约 4,500–8,000 词；正文字数 ≥ 500 字或显式传参时检查）适配明确的投稿要求。按方括号顺序编码制检查引用和文末编号，并统计近 5 年参考文献占比与第 1–5 章分章汉字数。章节 2 只提示疑似具体配置，例如“学习率为 0.001”，一般性的“训练集”不触发该提示。
- Word `.docx` 额外检查：顶层多余空回车段落（`empty_paragraphs`）、独立公式是否误用无边框表格排版（`formula_tables`，应改用纯段落双制表位 `\t公式\t(n)`），以及图表段 `keepNext` 黑点。
- 检查编译后的稿件。初稿只接受蓝图中 `kind` 为 `method`、`apparatus`、`protocol` 或 `mixed` 的独立图位 `[[FIG:id]]`，同一图位不可重复。兼容旧式 `[待插入最终框图｜图 1｜总体框架]`，按蓝图图号及可选标题核对。所有未解引用、未解表位、待补材料与终稿图位均阻断。图数、首引、图表文件和跨版本编号一致性另由总控核查。
- `--json` 返回机器可读结果。查看 `blockers`、`warnings`、`slots`、`reference_record_issues` 和 `docx_format.objects`，不要只读取一行摘要。即使检查通过，仍需人工核验研究结论和逐页排版。

## 文献证据

`docs/references.json` 的结构如下。尖括号内文字须替换，每篇文献一条，编号按当前稿件更新。完成核查后才可将 `verified` 置为 `true`。

```json
{
  "references": [
    {
      "number": 1,
      "authors": "<作者列表>",
      "title": "<与文末著录一致的真实题名>",
      "year": "<四位年份>",
      "doi": "<规范 DOI 或改用 url 字段填写来源页>",
      "claim": "<正文包含该引文的一段内原文短句>",
      "verified": false
    }
  ]
}
```

用原始出版物核对作者、题名、年份、DOI 或稳定 URL 与被引内容。在需要时附页码、所在小节、核查日期和其他论断。脚本检查记录与编号逐条对应，核对作者字段存在、题名与年份在文末条目中出现、DOI 或 URL 格式与唯一性、核验状态和至少一处同段引用。无联网检索行为，不能判定作者顺序、链接有效性、论文真伪或论据是否真的支持结论。引用与论断应同一段，Markdown 中应同一行。

## Word 公式

有公式的 MathType 终稿使用 `docs/equations.json`。在转换过程中保留源式与插入位置，另存后核对当前文档关系 ID。可读初稿 JSON 的 `docx_format.objects` 取得对象和关系 ID 清单，再逐式对照已有源式和实际编辑状态。不要依据对象个数自动标记已复核。

```json
{
  "equations": [
    {"rid": "rId3", "tex": "<实际 LaTeX 源式>", "reviewed": false}
  ]
}
```

确认每一式的内容和可编辑性后再将 `reviewed` 置为 `true`。脚本比对 Word 正文中 `Equation.DSMT4` 的关系 ID、嵌入目标、OLE 二进制头和逐式记录。终稿存在 MathType 对象时必须逐一匹配。Office 原生数学对象、未完成的 TeX 转换不符合此 MathType 终稿要求。脚本不解析 OLE 内部数学内容，无法识别未登记的纯图片公式，也不控制 Word 或运行宏。无公式稿省略 `--equations`，若源式清单非空则应始终传入，以便检测对象全部丢失。Markdown 仅检查文本，不能验证 Word 公式。
