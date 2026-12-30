"""Synthetic audit samples. These records are for testing, not manuscript sources."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / "skills/my-sci-paper/scripts/check_my_sci.py"


def manuscript(slot="", citations=False):
    """Minimal five-chapter fixture. Use --min-refs 0 with citations=False."""
    cite = "此处为引文验证测试[1]。" if citations else "测试引言"
    ref = "[1] TEST AUTHOR. Synthetic audit fixture. 2025." if citations else ""
    return (
        "摘要：针对合成测试问题，提出测试方法。" + "测试" * 152 + "\n关键词：测试\n"
        f"1 引言\n{cite}\n2 研究方法\n{slot}\n3 试验介绍\n模拟\n"
        f"4 结果与讨论\n无实测数据\n5 总结\n测试\n参考文献\n{ref}\n"
    )


def reference_record():
    return {"references": [{
        "number": 1, "authors": "TEST AUTHOR", "year": 2025,
        "title": "Synthetic audit fixture", "url": "https://example.org/audit",
        "claim": "此处为引文验证测试", "verified": True,
    }]}



def word_fixture(path, *, table_text="", embed=False, target="embeddings/eq.bin", body=""):
    """Build package fragments for parser tests, not a document to open in Office."""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    o = "urn:schemas-microsoft-com:office:office"
    ps = "".join(f"<w:p><w:r><w:t>{escape(s)}</w:t></w:r></w:p>" for s in manuscript(body).splitlines() if s.strip())
    ps += (
        '<w:p><w:pPr><w:keepNext/></w:pPr><w:r><w:t>图 1 示例</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:keepNext w:val="0"/></w:pPr><w:r><w:t>图 2 示例</w:t></w:r></w:p>'
    )
    if table_text:
        ps += f"<w:tbl><w:tr><w:tc><w:p><w:r><w:t>{escape(table_text)}</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    if embed:
        ps += '<w:p><w:r><w:object><o:OLEObject Type="Embed" ProgID="Equation.DSMT4" r:id="rId3"/></w:object></w:r></w:p>'
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{w}" xmlns:r="{r}" xmlns:o="{o}"><w:body>{ps}</w:body></w:document>')
        if embed:
            archive.writestr("word/_rels/document.xml.rels", f'<Relationships><Relationship Id="rId3" Type="{r}/oleObject" Target="{target}"/></Relationships>')
            archive.writestr("word/embeddings/eq.bin", bytes.fromhex("D0CF11E0A1B11AE1") + bytes(504))


class TestManuscript(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.paper = self.root / "合稿.md"
        self.paper.write_text(manuscript(), encoding="utf-8")
        self.blueprint = self.save("blueprint", {"assets": [
            {"id": "framework", "kind": "method", "number": 1, "title_zh": "总体框架"},
            {"id": "accuracy", "kind": "result", "number": 2},
            {"id": "summary", "kind": "table", "number": 1},
        ]})

    def save(self, stem, content):
        path = self.root / (stem + ".json")
        path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8-sig")
        return path

    def audit(self, *args, status=0):
        proc = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), str(self.paper), "--min-refs", "0", "--json", *map(str, args)],
                              capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, status, proc.stderr + proc.stdout[:900])
        return json.loads(proc.stdout)

    def test_strict_real_parameter_not_generic_words(self):
        self.paper.write_text(manuscript("本文使用训练集拟合模型。验证集用于选模。"), encoding="utf-8")
        self.assertFalse(self.audit("--strict")["warnings"])
        self.paper.write_text(manuscript("学习率设为 0.001"), encoding="utf-8")
        self.assertTrue(self.audit()["warnings"])
        self.assertTrue(self.audit("--strict", status=1)["blockers"])

    def test_known_placeholders_only_in_draft(self):
        for slot in ("[[FIG:framework]]", "[待插入最终框图｜图 1｜总体框架]", "[待插入最终框图｜图 1]"):
            with self.subTest(slot=slot):
                self.paper.write_text(manuscript(slot), encoding="utf-8")
                self.assertEqual(self.audit("--mode", "draft", "--blueprint", self.blueprint)["slots"]["allowed"], ["framework"])
                self.assertEqual(self.audit("--blueprint", self.blueprint, status=1)["placeholders_count"], 1)
                self.audit("--mode", "draft", status=1)

    def test_reject_unknown_duplicate_wrong_kind_and_long_todo(self):
        for slot in ("[[FIG:framework]]\n[[FIG:framework]]", "[[FIG:accuracy]]", "[[TAB:summary]]",
                     "[[FIG framework]]", "[[FIG：framework]]", "[[FIG:framework]", "[[REF:framework]]",
                     "[[FIG:summary]]", "[[FIG:absent]]", "段内 [[FIG:framework]]", "[待补材料｜试验台]",
                     "[待插入最终框图｜图 1｜名称不符]", "[待插入最终框图｜图 3｜" + "标题" * 50 + "]"):
            with self.subTest(slot=slot):
                self.paper.write_text(manuscript(slot), encoding="utf-8")
                self.assertTrue(self.audit("--mode", "draft", "--blueprint", self.blueprint, status=1)["slots"]["invalid"])

    def test_reference_evidence(self):
        self.paper.write_text(manuscript(citations=True), encoding="utf-8")
        self.assertTrue(self.audit(status=1)["reference_record_issues"])
        self.audit("--mode", "draft")
        self.audit("--mode", "draft", "--strict", status=1)
        self.audit("--references", self.save("sources", reference_record()), "--strict")
        for field, value in (("claim", "不匹配"), ("verified", "true"), ("authors", ""), ("authors", "<作者列表>"), ("number", 3),
                             ("year", 2000), ("url", "example.org"), ("title", "其他题名")):
            record = reference_record()
            record["references"][0][field] = value
            self.audit("--references", self.save("sources", record), status=1)

    def test_reference_numbering_duplicates(self):
        self.paper.write_text(manuscript(citations=True) + "[1] duplicate", encoding="utf-8")
        self.assertTrue(self.audit("--mode", "draft", status=1)["citations"]["issues"])

    def test_keepnext_warning_opt_out_and_word_table_text_scanned(self):
        self.paper = self.root / "test.docx"
        word_fixture(self.paper, body="DSMT4 不是对象")
        r_default = self.audit()
        self.assertEqual(r_default["docx_format"]["keep_next_figtab"], 1)
        self.assertTrue(any("keepNext" in w for w in r_default["warnings"]))
        self.audit("--strict", status=1)
        r = self.audit("--strict", "--allow-keepnext")
        self.assertEqual(r["docx_format"]["keep_next_figtab"], 1)
        self.assertEqual(r["docx_format"]["dsmt4_count"], 0)
        word_fixture(self.paper, table_text="【待核实来源】")
        self.assertEqual(self.audit(status=1)["placeholders_count"], 1)

    def test_native_formula_link_and_source_mapping(self):
        self.paper = self.root / "test.docx"
        manifest = self.save("eq", {"equations": [{"rid": "rId3", "tex": "x", "reviewed": True}]})
        word_fixture(self.paper, embed=True)
        self.audit(status=1)
        self.assertEqual(self.audit("--equations", manifest, "--strict", "--allow-keepnext")["docx_format"]["dsmt4_count"], 1)
        self.audit("--equations", self.save("bad", {"equations": []}), status=1)
        word_fixture(self.paper, embed=True, target="embeddings/missing.bin")
        self.assertTrue(self.audit("--equations", manifest, status=1)["docx_format"]["issues"])

    def test_quick_mode_and_garbled_math_chars(self):
        self.paper = self.root / "quick.docx"
        word_fixture(self.paper, embed=True, body="此处含未入公式字符 𝓜 和 ≜。")
        r = self.audit("--mode", "quick")
        self.assertFalse(r["blockers"])
        self.assertEqual(r["docx_format"]["dsmt4_count"], 1)
        self.assertIn("𝓜", r["docx_format"]["bad_chars"])
        self.assertIn("≜", r["docx_format"]["bad_chars"])
        self.assertTrue(any("生僻数学字符" in w for w in r["warnings"]))

    def test_character_audit_consistent_across_formats(self):
        body = "\u3000信号 𝓜 ≜ √。重复 𝓜。\u3000"
        expected = {"bad_chars": {"𝓜": 2, "≜": 1, "√": 1}, "fullwidth_spaces": 2}
        for suffix in (".md", ".txt", ".docx"):
            with self.subTest(suffix=suffix):
                self.paper = self.root / ("sample" + suffix)
                if suffix == ".docx":
                    word_fixture(self.paper, body=body)
                else:
                    self.paper.write_text(manuscript(body), encoding="utf-8-sig")
                original = self.paper.read_bytes()
                for mode in ("draft", "quick", "final"):
                    report = self.audit("--mode", mode, "--allow-keepnext")
                    self.assertEqual(report["characters"], expected)
                    self.assertEqual(len(report["warnings"]), 2)
                    self.assertEqual(report["docx_format"]["checked"], suffix == ".docx")
                self.audit("--mode", "final", "--strict", "--allow-keepnext", status=1)
                self.assertEqual(original, self.paper.read_bytes())

    def test_foreign_names_with_precomposed_and_combining_accents(self):
        names = "José / Jose\u0301, Müller / Mu\u0308ller, Dvořák / Dvor\u030ca\u0301k, Q\u0301adir"
        for suffix in (".md", ".docx"):
            self.paper = self.root / ("names" + suffix)
            if suffix == ".docx":
                word_fixture(self.paper, body=names)
            else:
                self.paper.write_text(manuscript(names), encoding="utf-8")
            report = self.audit("--strict", "--allow-keepnext")
            self.assertFalse(report["characters"]["bad_chars"])
            self.assertFalse(report["warnings"])

    def test_reference_comparison_uses_canonical_spelling(self):
        paper = manuscript(citations=True).replace("Synthetic audit fixture", "Jose\u0301 study")
        paper = paper.replace("此处为引文验证测试", "José 的研究")
        self.paper.write_text(paper, encoding="utf-8")
        record = reference_record()
        row = record["references"][0]
        row.update(title="José study", claim="Jose\u0301 的研究")
        self.audit("--references", self.save("names", record), "--strict")
        row["title"] = "Jose study"
        self.audit("--references", self.save("names", record), "--strict", status=1)

    def test_detached_accents_and_replacement_characters_still_flagged(self):
        self.paper.write_text(manuscript("Jose\u0301 \u0301 □ � ∑ x\u0302 = 1"), encoding="utf-8")
        report = self.audit("--strict", status=1)
        self.assertEqual(report["characters"]["bad_chars"], {"\u0301": 1, "□": 1, "�": 1, "∑": 1, "\u0302": 1})

    def test_v202_abstract_empty_lines_formula_table_and_recent_refs(self):
        # 1. Abstract not starting with "针对" warns
        bad_abs = manuscript().replace("摘要：针对合成测试问题，提出测试方法。", "摘要：背景铺垫句子。针对合成测试问题。", 1)
        self.paper.write_text(bad_abs, encoding="utf-8")
        r_abs = self.audit()
        self.assertTrue(any("针对" in w for w in r_abs["warnings"]))

        # 2. Recent 5-year reference ratio < 50% warns (5 refs, only 2 recent = 40%)
        cites = "引用[1-5]。"
        refs = "\n".join([
            "[1] A. Old one. J. Test, 2018, 1: 1.",
            "[2] B. Old two. J. Test, 2019, 1: 2.",
            "[3] C. Old three. J. Test, 2020, 1: 3.",
            "[4] D. New one. J. Test, 2024, 1: 4.",
            "[5] E. New two. J. Test, 2025, 1: 5.",
        ])
        self.paper.write_text(
            "摘要：针对合成测试问题，提出测试方法。" + "测试" * 152 + "\n关键词：测试\n"
            f"1 引言\n{cites}\n2 研究方法\n方法\n3 试验介绍\n模拟\n4 结果与讨论\n讨论\n5 总结\n测试\n参考文献\n{refs}\n",
            encoding="utf-8",
        )
        r_rec = self.audit("--mode", "quick", "--ref-year", "2026")
        self.assertEqual(r_rec["citations"]["recent_count"], 2)
        self.assertTrue(any("近 5 年" in w for w in r_rec["warnings"]))

        # 3. DOCX empty paragraph + formula layout table both warn
        self.paper = self.root / "layout.docx"
        w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        o_ns = "urn:schemas-microsoft-com:office:office"
        ps = "".join(f"<w:p><w:r><w:t>{escape(s)}</w:t></w:r></w:p>" for s in manuscript().splitlines() if s.strip())
        ps += "<w:p/>"  # stray empty paragraph
        ps += (
            '<w:tbl><w:tr>'
            '<w:tc><w:p><w:r><w:object><o:OLEObject Type="Embed" ProgID="Equation.DSMT4" r:id="rId3"/></w:object></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>(1)</w:t></w:r></w:p></w:tc>'
            '</w:tr></w:tbl>'
        )
        with ZipFile(self.paper, "w") as archive:
            archive.writestr("word/document.xml", f'<w:document xmlns:w="{w}" xmlns:r="{r_ns}" xmlns:o="{o_ns}"><w:body>{ps}</w:body></w:document>')
            archive.writestr("word/_rels/document.xml.rels", f'<Relationships><Relationship Id="rId3" Type="{r_ns}/oleObject" Target="embeddings/eq.bin"/></Relationships>')
            archive.writestr("word/embeddings/eq.bin", bytes.fromhex("D0CF11E0A1B11AE1") + bytes(504))
        r_doc = self.audit("--mode", "quick")
        self.assertEqual(r_doc["docx_format"]["empty_paragraphs"], 1)
        self.assertEqual(r_doc["docx_format"]["formula_tables"], 1)
        self.assertTrue(any("空回车段落" in w for w in r_doc["warnings"]))
        self.assertTrue(any("表格排版" in w for w in r_doc["warnings"]))

    def test_v203_body_length_limit_and_chapter_counts(self):
        # 1. Explicit --body-min triggers warning on short text
        r_short = self.audit("--body-min", "7500")
        self.assertTrue(any("低于建议下限" in w for w in r_short["warnings"]))

        # 2. Realistic 9,000 Hanzi manuscript passes default 7500-13500 cleanly
        mid_body = (
            "摘要：针对合成测试问题，提出测试方法。" + "测试" * 152 + "\n关键词：测试\n"
            "1 引言\n" + "引言" * 800 + "\n"
            "2 研究方法\n" + "方法" * 1200 + "\n"
            "3 试验介绍\n" + "试验" * 800 + "\n"
            "4 结果与讨论\n" + "结果" * 1400 + "\n"
            "5 总结\n" + "总结" * 300 + "\n参考文献\n"
        )
        self.paper.write_text(mid_body, encoding="utf-8")
        r_ok = self.audit("--strict")
        self.assertEqual(r_ok["body_hanzi"], 9017)
        self.assertEqual(r_ok["chapter_hanzi"]["1 引言"], 1602)
        self.assertTrue(5000 <= r_ok["est_en_words_range"][0] <= 5700)

        # 3. Over-long 15,000 Hanzi manuscript warns by default and passes with --body-max 16000
        long_body = mid_body.replace("结果" * 1400, "结果" * 4500, 1)
        self.paper.write_text(long_body, encoding="utf-8")
        r_long = self.audit()
        self.assertTrue(any("超出建议上限" in w for w in r_long["warnings"]))
        self.audit("--strict", status=1)
        self.audit("--strict", "--body-max", "16000")

    def test_malformed_input(self):
        self.audit("--blueprint", self.save("bad", {}), status=2)
        self.audit("--references", self.root / "missing.json", status=2)
        self.paper = self.root / "broken.docx"
        self.paper.write_bytes(b"not-a-zip")
        self.audit(status=2)


if __name__ == "__main__":
    unittest.main()
