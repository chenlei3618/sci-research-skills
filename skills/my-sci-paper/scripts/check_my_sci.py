#!/usr/bin/env python3
"""Offline structural and evidence-record checks for a five-chapter Chinese manuscript.

An exit code of zero says only that the selected checks passed. It does not
verify the publication, render Word, or open a MathType object.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import posixpath
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


CHAPTER_PATTERNS = [
    ("1 引言", re.compile(r"^(?:#{1,3}\s*)?(?:1[\.、\s]+|第[一1]章\s*)引言", re.M)),
    ("2 研究方法", re.compile(r"^(?:#{1,3}\s*)?(?:2[\.、\s]+|第[二2]章\s*)(?:[^\n]{0,24}(?:方法|框架|模型|原理|算法|理论))", re.M)),
    ("3 试验介绍", re.compile(r"^(?:#{1,3}\s*)?(?:3[\.、\s]+|第[三3]章\s*)(?:[^\n]{0,20}(?:试验|实验))", re.M)),
    ("4 结果与讨论", re.compile(r"^(?:#{1,3}\s*)?(?:4[\.、\s]+|第[四4]章\s*)(?:[^\n]{0,20}(?:结果|验证|分析))", re.M)),
    ("5 总结", re.compile(r"^(?:#{1,3}\s*)?(?:5[\.、\s]+|第[五5]章\s*)(?:[^\n]{0,12}(?:总结|结论))", re.M)),
    ("参考文献", re.compile(r"^(?:#{1,3}\s*)?参考文献\s*$", re.M)),
]

# General terms like "training set" and "Hz" describe algorithms too.
# Only flag a concrete configuration in the vicinity of a cue.
SETTING = re.compile(
    r"(?:学习率|learning rate|batch size|批大小|训练轮数|采样率|迭代次数)"
    r"[ \t]*(?:为|取|设置为|设为|采用|=|:|：|of)?[ \t]*\d+(?:\.\d+)?"
    r"|(?:RTX|GTX|NVIDIA|TensorFlow|PyTorch)\s*[A-Za-z ]{0,14}\d+"
    r"|\d+\s*(?:epochs?\b|轮训练)|(?:训练集|验证集|测试集)[^\n。]{0,8}\d+\s*[%％]", re.I
)

INTERNAL_TAG_RE = re.compile(r"(?:V\d+-EXP\d+|V\d+\s*机制|创新点[一二三四1-4])", re.I)

THESIS_OR_AI_PHRASES = [
    "国内外学者", "国内外研究", "国内外现状", "我国", "学位论文", "毕业论文",
    "综上所述", "具有重要意义", "提供有力支撑", "全面验证了优越性",
]

# Preserve mathematical alphabets and U+3000. Compatibility normalization (NFKC)
# would silently turn them into ordinary letters and spaces.
GARBLED_MATH_RE = re.compile(r"[\ufffd\u25a1\U0001D400-\U0001D7FF\u2208\u2211\u221a\u2225\u225c]")
COMBINING_MARKS = re.compile(r"[\u0300-\u036f]+")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def audit_characters(text: str) -> dict[str, Any]:
    """Scan original text, including leading and trailing spaces, without rewriting the file."""
    text = nfc(text)
    bad = Counter(GARBLED_MATH_RE.findall(text))
    for marks in COMBINING_MARKS.finditer(text):
        # A non-composable accent in a surname is valid. Still catch detached
        # marks and manual decorations on a variable next to a math operator.
        index = marks.start()
        if index == 0 or not text[index - 1].isalpha():
            bad.update(marks.group())
        elif ((index < 2 or not text[index - 2].isalpha())
              and re.match(r"[ \t]*[=<>≤≥±×÷∝≈]", text[marks.end():])):
            bad.update(marks.group())
    spaces = text.count("\u3000")
    warnings = []
    if bad:
        warnings.append(f"请复核疑似乱码、孤立组合符或未转换的生僻数学字符 {dict(bad)}")
    if spaces:
        warnings.append(f"检测到 {spaces} 处全角空格，请按版式换成半角空格")
    return {"bad_chars": dict(bad), "fullwidth_spaces": spaces, "warnings": warnings}


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
O = "{urn:schemas-microsoft-com:office:office}"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
OMML = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
CFB_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
SLOT = re.compile(
    r"\[\[[ \t]*(?:FIG|TAB|REF)\b[^\n\]]*(?:\]\]?|$)"
    r"|[\[【][ \t]*(?:待核|待补|待插|待绘|待查|待替换|待\s*Codex|TODO|TBD)[^\]】\n]*(?:[\]】]|$)",
    re.I | re.M,
)
LEGACY = re.compile(
    r"[\[【]\s*待插入最终框图\s*[｜|]\s*图\s*(\d+)\s*(?:[｜|]\s*([^\]】]*))?[\]】]"
)


def records(path: Path, key: str) -> list[dict]:
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(rows, list) or not all(isinstance(v, dict) for v in rows):
        raise ValueError(f"{path} 需包含对象数组 {key}")
    return rows


def filled(value: Any) -> bool:
    return (isinstance(value, str) and bool(value.strip()) and not SLOT.search(value)
            and not re.fullmatch(r"<[^<>]+>", value.strip()))


def compact(text: str) -> str:
    return re.sub(r"\W+", "", text).casefold()


def audit_slots(text: str, blueprint: Path | None, mode: str) -> dict:
    by_id, by_num = {}, {}
    idx = 0
    for row in records(blueprint, "assets") if blueprint else []:
        if row.get("kind") == "table":
            continue
        idx += 1
        name, num = row.get("id"), row.get("number", idx)
        if not filled(name) or name in by_id or type(num) is not int or num < 1 or num in by_num:
            raise ValueError("蓝图图号或 ID 缺失、重复或不合法")
        by_id[name] = row
        by_num[num] = name

    found, retained, errors = [], [], []
    for line in text.splitlines():
        for match in SLOT.finditer(line):
            token = match.group()
            found.append(token)
            if mode != "draft" or token != line.strip():
                errors.append(token)
                continue
            stable = re.fullmatch(r"\[\[FIG:([^\]\s]+)\]\]", token)
            old = LEGACY.fullmatch(token)
            name = stable[1] if stable else by_num.get(int(old[1])) if old else None
            row = by_id.get(name, {})
            valid = row.get("kind") in ("method", "apparatus", "protocol", "mixed")
            if old and old[2]:
                valid = valid and old[2].strip() in (row.get("title_zh"), row.get("title_en"))
            if not valid or name in retained:
                errors.append(token)
            else:
                retained.append(name)
    return {"found": found, "allowed": retained, "invalid": errors}


def _text(p: ET.Element) -> str:
    return "".join(t.text or "" for t in p.iter(W + "t"))


def read_docx_paragraphs(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    # Table cells, sidebars and content controls can contain unresolved slots.
    return [s for p in root.iter(W + "p") if (s := _text(p).strip())]


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        return "\n".join(read_docx_paragraphs(path))
    return path.read_text(encoding="utf-8-sig")


def audit_docx_formatting(path: Path, equations: Path | None = None, allow_keepnext: bool = False) -> dict[str, Any]:
    """Check object-to-relationship-to-binary links. No Office code is run."""
    issues, warnings, objects = [], [], []
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
        rel_name = "word/_rels/document.xml.rels"
        rels = {}
        if rel_name in zf.namelist():
            for node in ET.fromstring(zf.read(rel_name)):
                rid = node.get("Id")
                if rid in rels:
                    issues.append(f"重复的 DOCX 关系 {rid}")
                rels[rid] = node
        ole_files = [s for s in zf.namelist() if s.startswith("word/embeddings/")]
        for node in root.iter(O + "OLEObject"):
            if node.get("ProgID") != "Equation.DSMT4":
                continue
            rid = node.get("{" + R + "}id", "")
            rel = rels.get(rid)
            target = rel.get("Target", "") if rel is not None else ""
            member = posixpath.normpath(posixpath.join("word", target)).lstrip("/")
            valid = (
                bool(rid) and node.get("Type") == "Embed" and rel is not None
                and rel.get("Type") == R + "/oleObject"
                and rel.get("TargetMode", "Internal") == "Internal"
                and member in ole_files and zf.getinfo(member).file_size >= 512
            )
            if valid:
                with zf.open(member) as obj:
                    valid = obj.read(8) == CFB_MAGIC
            if not valid:
                issues.append(f"MathType 嵌入关系或二进制头异常 {rid!r} ({member})")
            objects.append({"rid": rid, "part": member, "linked": valid})

        # Unfinished marks can survive outside the main story.
        for part in zf.namelist():
            if re.fullmatch(r"word/(?:header\d+|footer\d+|footnotes|endnotes)\.xml", part):
                if any(SLOT.search(_text(p)) for p in ET.fromstring(zf.read(part)).iter(W + "p")):
                    issues.append(f"{part} 中仍有占位标记")

    if equations:
        rows = records(equations, "equations")
        ids = [row.get("rid") for row in rows]
        if (not all(filled(v) for v in ids) or len(set(ids)) != len(ids)
                or sorted(ids) != sorted(o["rid"] for o in objects)):
            issues.append("源公式清单与 Word 中的 MathType 关系 ID 未逐一对应")
        for row in rows:
            if not filled(row.get("tex")) or row.get("reviewed") is not True:
                issues.append(f"公式 {row.get('rid')} 缺源式或逐式复核记录")
    elif objects:
        warnings.append("尚未提供源公式清单 --equations，无法逐式核对")

    if root.find(".//" + OMML + "oMath") is not None:
        issues.append("仍有 Office 公式，待转换为目标 MathType 格式")
    characters = audit_characters("\n".join(_text(p) for p in root.iter(W + "p")))
    keep_next_figtab = leftover_tex = raw_md = 0
    for p in root.iter(W + "p"):
        txt = _text(p)
        if "tex translation failed" in txt.lower():
            issues.append("检测到 MathType 转换失败标记")
        if re.search(r"\$[^$\n]+\$|\\[\[\]()]", txt):
            leftover_tex += 1
        if re.search(r"\*\*[^*]+\*\*|[_^]\{[^}]+\}", txt):
            raw_md += 1
        keep = p.find(W + "pPr/" + W + "keepNext")
        if keep is not None and keep.get(W + "val", "1") not in {"0", "false", "off"}:
            if p.find(".//" + W + "drawing") is not None or re.match(r"\s*(?:图|表|Fig\.|Table)\s*\d", txt):
                keep_next_figtab += 1
    body_node = root.find(W + "body")
    empty_paragraphs = 0
    formula_tables = 0
    if body_node is not None:
        for child in body_node:
            if child.tag == W + "p":
                has_media = (
                    child.find(".//" + W + "drawing") is not None
                    or child.find(".//" + O + "OLEObject") is not None
                    or child.find(".//" + W + "pict") is not None
                    or child.find(".//" + W + "br") is not None
                )
                if not _text(child).strip() and not has_media:
                    empty_paragraphs += 1
            elif child.tag == W + "tbl":
                rows = child.findall(W + "tr")
                if len(rows) == 1 and child.find(".//" + O + "OLEObject") is not None:
                    tbl_txt = "".join(_text(p) for p in child.iter(W + "p"))
                    if re.search(r"[(（]\s*\d+\s*[)）]", tbl_txt):
                        formula_tables += 1
    if leftover_tex:
        issues.append(f"{leftover_tex} 段残留 LaTeX 定界符，需完成公式转换")
    if raw_md:
        warnings.append(f"{raw_md} 段疑似残留未解析 Markdown 或源式标记")
    warnings.extend(characters["warnings"])
    if empty_paragraphs:
        warnings.append(f"检测到 {empty_paragraphs} 处多余空回车段落，请删除并改用段前/段后间距")
    if formula_tables:
        warnings.append(f"检测到 {formula_tables} 个独立公式使用了表格排版，请改为纯段落双制表位（\\t公式\\t(n)）")
    if keep_next_figtab and not allow_keepnext:
        warnings.append(f"检测到 {keep_next_figtab} 处图表段落含 keepNext（Word 左侧小黑点风险，如需保留请加 --allow-keepnext）")
    return {
        "checked": True, "ole_count": len(ole_files), "dsmt4_count": len(objects),
        "objects": objects, "source_map_supplied": equations is not None,
        "bad_chars": characters["bad_chars"], "keep_next_figtab": keep_next_figtab,
        "empty_paragraphs": empty_paragraphs, "formula_tables": formula_tables,
        "fullwidth_spaces": characters["fullwidth_spaces"], "leftover_tex": leftover_tex,
        "raw_md": raw_md, "issues": issues, "warnings": warnings,
    }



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
            if 1 <= a <= b <= 9999:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            val = int(part)
            if 1 <= val <= 9999:
                nums.append(val)
    return nums


CITE = re.compile(r"\[(\d+(?:\s*[-–—~,，、]\s*\d+)*)\]")


def audit_citations(
    body_text: str, refs_text: str, min_refs: int,
    *, recent_years: int = 5, min_recent_ratio: float = 0.50, ref_year: int | None = None,
) -> dict[str, Any]:
    ref_entries = [
        (int(m[1]), m[2].strip()) for m in re.finditer(
            r"^[ \t]*\[(\d+)\](.*?)(?=^[ \t]*\[\d+\]|\Z)", refs_text, re.M | re.S
        )
    ]
    ref_nums = [n for n, _ in ref_entries]
    ref_set = set(ref_nums)
    issues, warnings, out_of_order, seen = [], [], [], set()
    if ref_nums != list(range(1, len(ref_nums) + 1)):
        issues.append("文末文献需从 [1] 连续编号，不得重复、跳号或颠倒")
    for m in CITE.finditer(body_text):
        for part in re.split("[,，、]", m[1]):
            nums = parse_citation_numbers(re.sub(r"\s+", "", part))
            if not nums:
                issues.append(f"引用范围无效 {m[0]}")
            for n in nums:
                if n not in seen:
                    if n != len(seen) + 1:
                        out_of_order.append({"cited": n, "expected_max_next": len(seen) + 1})
                    seen.add(n)
    missing = sorted(seen - ref_set)
    uncited = sorted(ref_set - seen)
    if len(ref_set) < min_refs:
        issues.append(f"文末参考文献共 {len(ref_set)} 篇，低于要求下限 {min_refs} 篇")
    if out_of_order:
        issues.append(f"正文首次引用存在跳号或乱序 {out_of_order[:3]}")
    if missing:
        issues.append(f"正文引用但文末缺失的编号 {missing[:10]}")
    if uncited:
        issues.append(f"文末列出但正文未引用的编号 {uncited[:10]}")
    anchor_year = ref_year if ref_year is not None else datetime.now().year
    cutoff_year = anchor_year - recent_years + 1
    parsed_years = []
    for _, entry_txt in ref_entries:
        m_pub = re.search(r"(?:,\s*|\()((?:19|20)\d{2})(?:[,\.\)\s:]|$)", entry_txt)
        if m_pub:
            parsed_years.append(int(m_pub.group(1)))
        else:
            m_any = re.search(r"\b((?:19|20)\d{2})\b", entry_txt)
            parsed_years.append(int(m_any.group(1)) if m_any else None)
    recent_count = sum(1 for y in parsed_years if y is not None and y >= cutoff_year)
    recent_ratio = round(recent_count / len(ref_entries), 4) if ref_entries else 0.0
    if min_recent_ratio > 0 and len(ref_entries) >= 5 and recent_ratio < min_recent_ratio:
        warnings.append(
            f"近 {recent_years} 年（{cutoff_year}–{anchor_year}）参考文献仅 {recent_count}/{len(ref_entries)} 篇"
            f"（{recent_ratio:.1%}），低于要求下限 {min_recent_ratio:.0%}"
        )
    return {
        "ref_count": len(ref_set), "min_refs": min_refs, "body_unique_cited": len(seen),
        "recent_cutoff_year": cutoff_year, "recent_count": recent_count, "recent_ratio": recent_ratio,
        "out_of_order_count": len(out_of_order), "out_of_order_sample": out_of_order[:8],
        "missing_in_refs": missing[:10], "uncited_in_body": uncited[:10],
        "issues": issues, "warnings": warnings,
    }


def audit_sources(body: str, refs: str, path: Path | None) -> list[str]:
    """Cross-check a local verification register, never infer it from numbering."""
    entries = {
        int(m[1]): m[2] for m in re.finditer(
            r"^[ \t]*\[(\d+)\](.*?)(?=^[ \t]*\[\d+\]|\Z)", refs, re.M | re.S
        )
    }
    if path is None:
        return ["需提供 --references 逐条文献核验记录"] if entries else []
    issues = []
    checked, identifiers = set(), set()
    for row in records(path, "references"):
        n = row.get("number")
        if type(n) is not int or n not in entries or n in checked:
            issues.append(f"文献核验记录编号无效或重复 {n!r}")
            continue
        checked.add(n)
        if not all(filled(row.get(k)) for k in ("authors", "title", "claim")) or row.get("verified") is not True:
            issues.append(f"[{n}] 缺作者、题名、论断原文或已核验状态")
            continue
        year = str(row.get("year", ""))
        if not re.fullmatch(r"[12]\d{3}", year) or year not in entries[n]:
            issues.append(f"[{n}] 年份缺失或与文末著录不符")
        doi, url = row.get("doi", ""), row.get("url", "")
        if filled(doi):
            identifier = re.sub(r"^https?://(?:dx\.)?doi.org/", "", doi.strip().lower())
            if not re.fullmatch(r"10\.\d{4,9}/\S+", identifier):
                issues.append(f"[{n}] DOI 格式错误")
            if re.search(r"10\.\d{4,9}/", entries[n]) and identifier not in entries[n].lower():
                issues.append(f"[{n}] DOI 与文末著录不符")
        elif filled(url) and urlparse(url).scheme in {"http", "https"} and urlparse(url).hostname:
            identifier = url.strip().rstrip("/")
        else:
            issues.append(f"[{n}] 缺 DOI 或完整来源链接")
            continue
        if identifier in identifiers:
            issues.append(f"[{n}] 核验表中来源标识重复")
        identifiers.add(identifier)
        title = compact(nfc(row["title"]))
        if not title or title not in compact(entries[n]):
            issues.append(f"[{n}] 题名与文末著录不符")
        claim = nfc(row["claim"]).strip()
        if not any(claim in line and any(
            n in parse_citation_numbers(re.sub(r"\s+", "", token)) for token in CITE.findall(line)
        ) for line in body.splitlines()):
            issues.append(f"[{n}] 核验论断与引文未在同段匹配")
    if checked != set(entries):
        issues.append(f"缺文献核验记录 {sorted(set(entries) - checked)[:10]}")
    return issues


def audit_manuscript(path: Path, min_refs: int = 30, abs_min: int = 300, abs_max: int = 400,
                     *, mode: str = "final", strict: bool = False, blueprint: Path | None = None,
                     references: Path | None = None, equations: Path | None = None,
                     allow_keepnext: bool = False, recent_years: int = 5,
                     min_recent_ratio: float = 0.50, ref_year: int | None = None,
                     body_min: int | None = None, body_max: int | None = None) -> dict[str, Any]:
    eff_body_min = 7500 if body_min is None else body_min
    eff_body_max = 13500 if body_max is None else body_max
    if (mode not in {"draft", "final", "quick"} or min_refs < 0
            or not 0 <= abs_min <= abs_max or eff_body_min < 0 or eff_body_max < 0
            or (eff_body_max > 0 and eff_body_min > eff_body_max)):
        raise ValueError("质检模式或字数、文献数范围无效")
    text = nfc(load_text(path))
    blockers: list[str] = []
    warnings: list[str] = []

    # 1. Abstract check
    abstract = extract_abstract(text)
    abs_clean = re.sub(r"\s+", "", abstract)
    abs_len = len(abs_clean)
    if not abstract:
        blockers.append("未检测到中文摘要段（需包含“摘要”标题）")
    else:
        if not (abs_min <= abs_len <= abs_max):
            blockers.append(f"中文摘要字数为 {abs_len} 字，超出设定区间 {abs_min}–{abs_max} 字")
        if not abs_clean.startswith("针对"):
            warnings.append("中文摘要建议第一句直接以“针对……问题，提出……”切入（不先写背景铺垫句）")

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

    # 3. Split body vs references & compute chapter Hanzi length
    ref_pos = chapter_positions.get("参考文献")
    body_text = text[:ref_pos] if ref_pos is not None else text
    refs_text = text[ref_pos:] if ref_pos is not None else ""

    chapter_hanzi: dict[str, int] = {}
    ordered_ch = [n for n in sorted_order if n != "参考文献"]
    for idx_ch, ch_name in enumerate(ordered_ch):
        start_pos = chapter_positions[ch_name]
        if idx_ch + 1 < len(ordered_ch):
            end_pos = chapter_positions[ordered_ch[idx_ch + 1]]
        else:
            end_pos = ref_pos if ref_pos is not None else len(text)
        chapter_hanzi[ch_name] = len(re.findall(r"[\u4e00-\u9fff]", text[start_pos:end_pos]))
    ch1_pos = chapter_positions.get(ordered_ch[0], 0) if ordered_ch else 0
    body_hanzi = len(re.findall(r"[\u4e00-\u9fff]", body_text[ch1_pos:]))
    est_en_words_range = [round(body_hanzi / 1.8), round(body_hanzi / 1.6)]
    if body_min is not None or body_max is not None or body_hanzi >= 500:
        if eff_body_min > 0 and body_hanzi < eff_body_min:
            warnings.append(
                f"正文纯汉字 {body_hanzi} 字（估算英文约 {est_en_words_range[0]}–{est_en_words_range[1]} 词），"
                f"低于建议下限 {eff_body_min} 字（可按目标期刊用 --body-min 调整）"
            )
        if eff_body_max > 0 and body_hanzi > eff_body_max:
            warnings.append(
                f"正文纯汉字 {body_hanzi} 字（估算英文约 {est_en_words_range[0]}–{est_en_words_range[1]} 词），"
                f"超出建议上限 {eff_body_max} 字（IEEE 双栏建议 ≤11,000 字，Elsevier 长文可加 --body-max 15000）"
            )

    cit = audit_citations(
        body_text, refs_text, min_refs=min_refs,
        recent_years=recent_years, min_recent_ratio=min_recent_ratio, ref_year=ref_year,
    )
    blockers.extend(cit["issues"])
    warnings.extend(cit["warnings"])

    evidence_issues = audit_sources(body_text, refs_text, references)
    (blockers if mode == "final" else warnings).extend(evidence_issues)
    p2 = chapter_positions.get("2 研究方法")
    p3 = chapter_positions.get("3 试验介绍")
    ch2_leaks = SETTING.findall(text[p2:p3]) if p2 is not None and p3 is not None else []
    if ch2_leaks:
        warnings.append("第 2 章疑似出现具体试验设置，请复核 " + "、".join(ch2_leaks[:10]))

    slots = audit_slots(text, blueprint, mode)
    if slots["invalid"]:
        blockers.append(f"有未完成、未授权或重复占位 {slots['invalid'][:5]}")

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

    is_word = path.suffix.lower() == ".docx"
    if equations and not is_word:
        raise ValueError("--equations 仅用于 DOCX 中的 MathType 对照")
    docx_fmt = audit_docx_formatting(path, equations, allow_keepnext=allow_keepnext) if is_word else {"checked": False}
    if is_word:
        (blockers if mode in {"final", "quick"} else warnings).extend(docx_fmt["issues"])
        warnings.extend(docx_fmt["warnings"])
        if mode == "final" and docx_fmt["dsmt4_count"] and not equations:
            blockers.append("终稿存在 MathType 公式但缺逐式核验清单")
        chars = docx_fmt
    else:
        chars = audit_characters(text)
        warnings.extend(chars["warnings"])
    if strict and warnings:
        blockers.append(f"严格模式需处理全部 {len(warnings)} 条警告")
    verdict = "自动检查通过" if not blockers else f"发现 {len(blockers)} 项阻断"
    if warnings and not blockers:
        verdict = "自动检查通过，仍有待复核警告"
    return {
        "file": str(path), "mode": mode, "strict": strict, "verdict": verdict,
        "allow_keepnext": is_word and allow_keepnext,
        "abstract_chars": abs_len, "abstract_range": [abs_min, abs_max],
        "body_hanzi": body_hanzi, "body_range": [eff_body_min, eff_body_max],
        "est_en_words_range": est_en_words_range, "chapter_hanzi": chapter_hanzi,
        "missing_chapters": missing_chapters, "chapters_in_order": found_order == sorted_order,
        "citations": cit, "reference_record_issues": evidence_issues,
        "reference_register_supplied": references is not None, "ch2_leak_warnings": ch2_leaks,
        "placeholders_count": len(slots["found"]), "slots": slots,
        "characters": {k: chars[k] for k in ("bad_chars", "fullwidth_spaces")},
        "docx_format": docx_fmt, "blockers": blockers, "warnings": warnings,
        "limits": "仅核对稿件与本地记录，文献真伪、论据、逐式内容、Word 可编辑性及渲染版面需另行核实。",
    }


def render_md(rep: dict[str, Any]) -> str:
    cit = rep["citations"]
    recent_note = (
        f"（近 {cit['recent_cutoff_year']}+ 年 {cit['recent_count']}/{cit['ref_count']} = {cit['recent_ratio']:.1%}）"
        if cit["ref_count"] else ""
    )
    en_lo, en_hi = rep["est_en_words_range"]
    ch_summary = " / ".join(f"{k}:{v}" for k, v in rep["chapter_hanzi"].items())
    lines = [
        "# 五章稿件质检报告",
        f"- {rep['file']}  ({rep['mode']}, strict={rep['strict']})",
        f"- **{rep['verdict']}**",
        f"- 摘要非空白字符 {rep['abstract_chars']}，正文纯汉字 {rep['body_hanzi']}（估算英文约 {en_lo}–{en_hi} 词），参考文献 {cit['ref_count']} 篇{recent_note}",
        f"- 分章汉字：{ch_summary}" if ch_summary else "- 分章汉字：无",
        f"- 稿件占位 {rep['placeholders_count']} 处，蓝图许可 {len(rep['slots']['allowed'])} 处",
    ]
    doc = rep["docx_format"]
    if doc["checked"]:
        lines.append(
            f"- 正文 MathType 对象 {doc['dsmt4_count']} 个，图表段落分页属性 keepNext {doc['keep_next_figtab']} 处，"
            f"空回车段落 {doc['empty_paragraphs']} 处，公式表格 {doc['formula_tables']} 个"
        )
    lines.extend(f"- [阻断] {s}" for s in rep["blockers"])
    lines.extend(f"- [警告] {s}" for s in rep["warnings"])
    return "\n".join(lines + ["", rep["limits"]])


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manuscript", type=Path, help="Chinese .md, .txt or .docx manuscript")
    parser.add_argument("--mode", choices=["draft", "final", "quick"], default="final")
    parser.add_argument("--strict", action="store_true", help="Treat all warnings as blocking")
    parser.add_argument("--allow-keepnext", action="store_true", help="Do not warn on Word keepNext on figure/table paragraphs")
    parser.add_argument("--blueprint", type=Path, help="Asset register JSON for allowed draft slots")
    parser.add_argument("--references", type=Path, help="Reference verification JSON")
    parser.add_argument("--equations", type=Path, help="Word MathType rId and TeX verification JSON")
    parser.add_argument("--min-refs", type=int, default=30)
    parser.add_argument("--recent-years", type=int, default=5)
    parser.add_argument("--min-recent-ratio", type=float, default=0.50)
    parser.add_argument("--ref-year", type=int, default=None)
    parser.add_argument("--abs-min", type=int, default=300)
    parser.add_argument("--abs-max", type=int, default=400)
    parser.add_argument("--body-min", type=int, default=None, help="Min Chinese body Hanzi (default 7500 when body>=500)")
    parser.add_argument("--body-max", type=int, default=None, help="Max Chinese body Hanzi (default 13500 when body>=500)")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()
    args_dict = vars(args).copy()
    path = args_dict.pop("manuscript").resolve()
    args_dict.pop("json")
    try:
        if path.suffix.lower() not in {".docx", ".txt", ".md"}:
            raise ValueError("仅支持 Markdown、TXT、DOCX")
        rep = audit_manuscript(path, **args_dict)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"输入错误 {exc}", file=sys.stderr)
        return 2
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else render_md(rep))
    return 0 if not rep["blockers"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
