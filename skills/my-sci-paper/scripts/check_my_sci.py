#!/usr/bin/env python3
"""Automated quality checker for the author's 5-chapter SCI manuscript.

Supports both Markdown/text (.md, .txt) and Word (.docx) using Python 3 stdlib only.
Checks:
1. Chinese abstract length (300-400 Chinese chars / non-whitespace chars).
2. Presence & order of the 5 chapters + References.
3. Total reference count >= 30 (configurable via --min-refs).
4. In-text citation numbering strictly sequential ([1], [2], [3]...) on first appearance,
   with no missing/out-of-range references.
5. Chapter 2 purity check (flags concrete experimental/hyperparameter leakage into Method).
6. Unresolved placeholder markers ([待核实...], [待补...], 【待补...】).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


CHAPTER_PATTERNS = [
    ("1 引言", re.compile(r"^(?:#{1,3}\s*)?(?:1[\.、\s]+|第[一1]章\s*)引言", re.M)),
    ("2 研究方法", re.compile(r"^(?:#{1,3}\s*)?(?:2[\.、\s]+|第[二2]章\s*)(?:[^\n]{0,24}(?:方法|框架|模型|原理|算法|理论))", re.M)),
    ("3 试验介绍", re.compile(r"^(?:#{1,3}\s*)?(?:3[\.、\s]+|第[三3]章\s*)(?:[^\n]{0,20}(?:试验|实验))", re.M)),
    ("4 结果与讨论", re.compile(r"^(?:#{1,3}\s*)?(?:4[\.、\s]+|第[四4]章\s*)(?:[^\n]{0,20}(?:结果|验证|分析))", re.M)),
    ("5 总结", re.compile(r"^(?:#{1,3}\s*)?(?:5[\.、\s]+|第[五5]章\s*)(?:[^\n]{0,12}(?:总结|结论))", re.M)),
    ("参考文献", re.compile(r"^(?:#{1,3}\s*)?参考文献\s*$", re.M)),
]

CH2_LEAK_KEYWORDS = [
    "learning rate", "学习率", "batch size", "批大小", "epoch", "迭代次数",
    "PyTorch", "TensorFlow", "RTX", "GPU", "NVIDIA", "采样率", "Hz",
    "训练集", "验证集", "测试集", "Adam", "AdamW",
]

INTERNAL_TAG_RE = re.compile(r"(?:V\d+-EXP\d+|V\d+\s*机制|创新点[一二三四1-4])", re.I)

THESIS_OR_AI_PHRASES = [
    "国内外学者", "国内外研究", "国内外现状", "我国", "学位论文", "毕业论文",
    "综上所述", "具有重要意义", "提供有力支撑", "全面验证了优越性",
]


def audit_docx_formatting(path: Path) -> dict[str, Any]:
    """Audit Word-specific quality: native MathType OLE, garbled Unicode, keepNext black dots."""
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()
        ole_files = [n for n in names if n.startswith("word/embeddings/")]
        xml_bytes = zf.read("word/document.xml")
    xml_str = xml_bytes.decode("utf-8", errors="replace")
    dsmt4_count = xml_str.count("DSMT4")
    has_tex_err = ("TeX translation failed" in xml_str) or ("Tex translation failed" in xml_str)

    root = ET.fromstring(xml_bytes)
    bad_chars: dict[str, int] = {}
    keep_next_figtab = 0
    fullwidth_spaces = 0
    leftover_tex = 0
    raw_md = 0

    for pr in root.findall(".//w:body/w:p", ns):
        txt = "".join(t.text for t in pr.findall(".//w:t", ns) if t.text)
        fullwidth_spaces += txt.count("\u3000")
        for ch in txt:
            cp = ord(ch)
            cat = unicodedata.category(ch)
            if cp > 0xFFFF or cat.startswith("M") or ch in "ℝ≜‖√∈Σ":
                bad_chars[f"{ch}(U+{cp:04X})"] = bad_chars.get(f"{ch}(U+{cp:04X})", 0) + 1
        if "$" in txt or r"\[" in txt or r"\]" in txt:
            leftover_tex += 1
        if any(tok in txt for tok in ("**", "_{", "^{", "!!")) or re.search(r"\*[A-Za-z]", txt):
            raw_md += 1
        pPr = pr.find("w:pPr", ns)
        if pPr is not None and pPr.find("w:keepNext", ns) is not None:
            if not txt.strip() or txt.lstrip().startswith(("图 ", "表 ", "Fig.", "Table")):
                keep_next_figtab += 1

    issues: list[str] = []
    if dsmt4_count == 0:
        issues.append("Word 稿件未检测到原生 MathType (Equation.DSMT4) 公式对象")
    if has_tex_err:
        issues.append("检测到 MathType 转换失败残余（TeX translation failed）")
    if leftover_tex > 0:
        issues.append(f"正文残留未转换的 LaTeX 定界符（$/\\[）共 {leftover_tex} 段")
    if raw_md > 0:
        issues.append(f"正文残留未解析的 Markdown 标记（**/_{{/^{{/!!）共 {raw_md} 段")
    if bad_chars:
        sample = ", ".join(f"{k}×{v}" for k, v in list(bad_chars.items())[:8])
        issues.append(f"正文存在易乱码/宋体缺字的生僻数学 Unicode 字符（应入 MathType）：{sample}")
    if keep_next_figtab > 0:
        issues.append(f"图片/表题段落存在 {keep_next_figtab} 处 keepNext（Word 左侧会显示小黑点 ■）")
    if fullwidth_spaces > 0:
        issues.append(f"正文/标题存在 {fullwidth_spaces} 处全角空格 U+3000（Word 视图会显示空心方框 □，应改用半角双空格）")

    return {
        "checked": True,
        "ole_count": len(ole_files),
        "dsmt4_count": dsmt4_count,
        "bad_chars": bad_chars,
        "keep_next_figtab": keep_next_figtab,
        "fullwidth_spaces": fullwidth_spaces,
        "leftover_tex": leftover_tex,
        "raw_md": raw_md,
        "issues": issues,
    }


def read_docx_paragraphs(path: Path) -> list[str]:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paras: list[str] = []
    for p in root.findall(".//w:body/w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            paras.append(line)
    return paras


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        return "\n".join(read_docx_paragraphs(path))
    return path.read_text(encoding="utf-8", errors="replace")


def extract_abstract(text: str) -> str:
    m = re.search(r"^(?:#{1,3}\s*)?(?:摘\s*要)\s*[:：]?\s*(.*)$", text, re.M)
    if not m:
        return ""
    start_inline = m.group(1).strip()
    rest = text[m.end() :]
    end_m = re.search(
        r"^(?:#{1,3}\s*)?(?:关键词|关键字|Key\s*words|Abstract|1[\.、\s]+引言|第[一1]章)",
        rest,
        re.M | re.I,
    )
    body = rest[: end_m.start()].strip() if end_m else rest[:1200].strip()
    combined = (start_inline + "\n" + body).strip() if start_inline else body
    return combined


def parse_citation_numbers(bracket_content: str) -> list[int]:
    nums: list[int] = []
    parts = re.split(r"[,，、\s]+", bracket_content.strip())
    for part in parts:
        if not part:
            continue
        m_range = re.match(r"^(\d+)\s*[-–—~]\s*(\d+)$", part)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            if 1 <= a <= b <= 500 and (b - a) <= 30:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            val = int(part)
            if 1 <= val <= 500:
                nums.append(val)
    return nums


def audit_citations(body_text: str, refs_text: str, min_refs: int) -> dict[str, Any]:
    # Count references in reference section
    ref_nums: list[int] = []
    for ln in refs_text.splitlines():
        m = re.match(r"^\s*\[(\d+)\]", ln.strip())
        if m:
            ref_nums.append(int(m.group(1)))

    ref_count = len(ref_nums)
    ref_set = set(ref_nums)

    # Scan in-text citations in order of appearance
    seen_order: list[int] = []
    seen_set: set[int] = set()
    out_of_order: list[dict[str, int]] = []
    max_seen = 0

    for m in re.finditer(r"\[(\d+(?:\s*[-–—~,，、]\s*\d+)*)\]", body_text):
        for n in parse_citation_numbers(m.group(1)):
            if n not in seen_set:
                if n > max_seen + 1:
                    out_of_order.append({"cited": n, "expected_max_next": max_seen + 1})
                seen_order.append(n)
                seen_set.add(n)
                if n > max_seen:
                    max_seen = n

    missing_in_refs = sorted(seen_set - ref_set) if ref_set else []
    uncited_in_body = sorted(ref_set - seen_set) if ref_set else []

    issues: list[str] = []
    if ref_count < min_refs:
        issues.append(f"文末参考文献共 {ref_count} 篇，低于要求下限 {min_refs} 篇")
    if out_of_order:
        sample = ", ".join(f"[{x['cited']}](预期≤[{x['expected_max_next']}])" for x in out_of_order[:6])
        issues.append(f"正文首次引用存在跳号或乱序：{sample}")
    if missing_in_refs:
        issues.append(f"正文引用但文末缺失的编号：{missing_in_refs[:10]}")
    if uncited_in_body:
        issues.append(f"文末列出但正文未引用的编号：{uncited_in_body[:10]}")

    return {
        "ref_count": ref_count,
        "min_refs": min_refs,
        "body_unique_cited": len(seen_set),
        "out_of_order_count": len(out_of_order),
        "out_of_order_sample": out_of_order[:8],
        "missing_in_refs": missing_in_refs[:10],
        "uncited_in_body": uncited_in_body[:10],
        "issues": issues,
    }


def audit_manuscript(path: Path, min_refs: int = 30, abs_min: int = 300, abs_max: int = 400) -> dict[str, Any]:
    text = load_text(path)
    blockers: list[str] = []
    warnings: list[str] = []

    # 1. Abstract check
    abstract = extract_abstract(text)
    abs_clean = re.sub(r"\s+", "", abstract)
    abs_len = len(abs_clean)
    if not abstract:
        blockers.append("未检测到中文摘要段（需包含“摘要”标题）")
    elif not (abs_min <= abs_len <= abs_max):
        blockers.append(f"中文摘要字数为 {abs_len} 字，超出设定区间 {abs_min}–{abs_max} 字")

    # 2. Five chapters + References check
    chapter_positions: dict[str, int] = {}
    missing_chapters: list[str] = []
    for name, pat in CHAPTER_PATTERNS:
        m = pat.search(text)
        if m:
            chapter_positions[name] = m.start()
        else:
            missing_chapters.append(name)

    if missing_chapters:
        blockers.append("缺少章节标题：" + "、".join(missing_chapters))

    # Check chapter order
    found_order = [name for name, _ in CHAPTER_PATTERNS if name in chapter_positions]
    sorted_order = sorted(found_order, key=lambda n: chapter_positions[n])
    if found_order != sorted_order:
        blockers.append(f"章节顺序错位：实际顺序为 {' → '.join(sorted_order)}")

    # 3. Split body vs references
    ref_pos = chapter_positions.get("参考文献")
    body_text = text[:ref_pos] if ref_pos is not None else text
    refs_text = text[ref_pos:] if ref_pos is not None else ""

    cit = audit_citations(body_text, refs_text, min_refs=min_refs)
    blockers.extend(cit["issues"])

    # 4. Chapter 2 purity check (no concrete dataset/hyperparameter leakage)
    ch2_leaks: list[str] = []
    if "2 研究方法" in chapter_positions and "3 试验介绍" in chapter_positions:
        p2, p3 = chapter_positions["2 研究方法"], chapter_positions["3 试验介绍"]
        if p2 < p3:
            ch2_text = text[p2:p3]
            for kw in CH2_LEAK_KEYWORDS:
                if re.search(re.escape(kw), ch2_text, re.I):
                    ch2_leaks.append(kw)
    if ch2_leaks:
        warnings.append(
            "第 2 章（研究方法）疑似混入具体试验/代码参数词，请复核是否应移至第 3 章："
            + "、".join(ch2_leaks)
        )

    # 5. Unresolved placeholders & internal heading tags
    placeholders = re.findall(r"[\[【](?:待核实|待补|待插图|TODO)[^\]】]{0,40}[\]】]", text, re.I)
    if placeholders:
        warnings.append(f"正文存在 {len(placeholders)} 处待补/待核实标记：{placeholders[:5]}")

    heading_lines = [
        ln.strip() for ln in text.splitlines()
        if len(ln.strip()) < 65 and re.match(r"^(?:#{1,3}\s*)?\d+(?:\.\d+)*[\.、\s]+", ln.strip())
    ]
    internal_hits = [h for h in heading_lines if INTERNAL_TAG_RE.search(h)]
    if internal_hits:
        warnings.append(f"章节标题疑似残留内部实验/写稿代号：{internal_hits[:4]}")

    phrase_hits = [ph for ph in THESIS_OR_AI_PHRASES if ph in body_text]
    if phrase_hits:
        warnings.append(f"正文出现学位论文腔或 AI 套话（不符合国际 SCI 语境）：{'、'.join(phrase_hits)}")

    # 6. Word-specific formatting audit (.docx only)
    docx_fmt = audit_docx_formatting(path) if path.suffix.lower() == ".docx" else {"checked": False}
    if docx_fmt.get("checked"):
        blockers.extend(docx_fmt["issues"])

    verdict = "质检通过" if not blockers else f"发现 {len(blockers)} 项需修正问题"
    return {
        "file": str(path),
        "verdict": verdict,
        "abstract_chars": abs_len,
        "abstract_range": [abs_min, abs_max],
        "missing_chapters": missing_chapters,
        "citations": cit,
        "ch2_leak_warnings": ch2_leaks,
        "placeholders_count": len(placeholders),
        "docx_format": docx_fmt,
        "blockers": blockers,
        "warnings": warnings,
    }


def render_md(rep: dict[str, Any]) -> str:
    out_cnt = rep["citations"]["out_of_order_count"]
    cit_order_str = "严格递增无跳号" if out_cnt == 0 else f"存在 {out_cnt} 处跳号/乱序"
    lines = [
        "# SCI 论文个人规范自动质检报告",
        "",
        f"- **检测文件**：`{rep['file']}`",
        f"- **综合结论**：**{rep['verdict']}**",
        "",
        "## 1. 核心硬指标",
        f"- 中文摘要字数：**{rep['abstract_chars']} 字**（要求 {rep['abstract_range'][0]}–{rep['abstract_range'][1]} 字）",
        f"- 五章与参考文献结构：{'齐全且顺序正确' if not rep['missing_chapters'] else '缺失：' + '、'.join(rep['missing_chapters'])}",
        f"- 参考文献总数：**{rep['citations']['ref_count']} 篇**（要求 ≥ {rep['citations']['min_refs']} 篇；正文去重实引 {rep['citations']['body_unique_cited']} 篇）",
        f"- 正文首次引用顺序：{cit_order_str}",
        f"- 未清理待补占位：{rep['placeholders_count']} 处",
    ]
    dfmt = rep.get("docx_format") or {}
    if dfmt.get("checked"):
        lines.extend([
            f"- 原生 MathType (DSMT4) 公式：**{dfmt['dsmt4_count']} 个**（OLE 嵌入 {dfmt['ole_count']} 个）",
            f"- 生僻乱码数学字符：**{len(dfmt['bad_chars'])} 种** | 图表前黑点(`keepNext`)：**{dfmt['keep_next_figtab']} 处** | 全角空格方框(`U+3000`)：**{dfmt.get('fullwidth_spaces', 0)} 处**",
        ])
    lines.append("")
    if rep["blockers"]:
        lines.append("## 2. 必须修正项（阻断）")
        for b in rep["blockers"]:
            lines.append(f"- [阻断] {b}")
        lines.append("")
    if rep["warnings"]:
        lines.append("## 3. 人工复核提示（警告）")
        for w in rep["warnings"]:
            lines.append(f"- [提示] {w}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Audit 5-chapter SCI manuscript.")
    parser.add_argument("manuscript", help="Path to .md, .txt, or .docx file")
    parser.add_argument("--min-refs", type=int, default=30, help="Minimum total references (default 30)")
    parser.add_argument("--abs-min", type=int, default=300, help="Minimum Chinese abstract chars")
    parser.add_argument("--abs-max", type=int, default=400, help="Maximum Chinese abstract chars")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    path = Path(args.manuscript).resolve()
    if not path.is_file():
        print(f"File not found: {path}", file=sys.stderr)
        return 2

    rep = audit_manuscript(path, min_refs=args.min_refs, abs_min=args.abs_min, abs_max=args.abs_max)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(render_md(rep))
    return 0 if not rep["blockers"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
