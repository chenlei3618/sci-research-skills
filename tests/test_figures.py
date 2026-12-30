"""Static PPTX audit tests use small, synthetic OOXML fixtures."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

SCRIPT = (Path(__file__).resolve().parents[1] / "skills" / "sci-method-figures"
          / "scripts" / "check_pptx.py")
spec = importlib.util.spec_from_file_location("ppt_audit", SCRIPT)
ppt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ppt)

SLIDE = '<sld xmlns:r="rels"><cSld>{bg}<spTree>{shapes}</spTree></cSld></sld>'
LABEL = ('<sp><txBody><p><r><rPr b="1"><latin typeface="Times New Roman"/>'
         '</rPr><t>Signal S1</t></r></p></txBody></sp><cxnSp/>')
PIC = ('<pic><blipFill><blip r:embed="idP"/></blipFill><spPr>'
       '<xfrm><ext cx="500" cy="450"/></xfrm></spPr></pic>')


class TestFigures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "figure.pptx"

    def check(self, shapes, bg="", extra=None, **kw):
        with ZipFile(self.file, "w") as z:
            z.writestr("ppt/presentation.xml",
                       '<p xmlns:r="rels"><sldIdLst><sldId r:id="r1"/></sldIdLst>'
                       '<sldSz cx="1000" cy="900"/></p>')
            z.writestr("ppt/_rels/presentation.xml.rels",
                       '<rels><rel Id="r1" Target="slides/slide1.xml"/></rels>')
            z.writestr("ppt/slides/slide1.xml", SLIDE.format(bg=bg, shapes=shapes))
            for name, data in (extra or {}).items():
                z.writestr(name, data)
        return ppt.inspect(self.file, **kw)

    def test_editable_and_styled(self):
        result = self.check(LABEL, strict_style=True)
        self.assertEqual(result["review"], [])
        self.assertEqual(result["slides"][0]["run_style"]["checked"], 1)

    def test_expected_slide_count_and_font(self):
        for label in (LABEL.replace('b="1"', 'b="0"'), LABEL.replace("Times New Roman", "Arial")):
            result = self.check(label, strict_style=True, pages=2)
            self.assertEqual(len(result["review"]), 2)
            self.assertEqual(self.check(label)["review"], [])
        result = self.check(LABEL.replace("Times New Roman", "+mj-lt"), strict_style=True)
        self.assertEqual(result["slides"][0]["run_style"]["unresolved"], 1)
        self.assertEqual(result["slides"][0]["run_style"]["mismatch"], 0)

    def test_scaled_full_page_and_linked_picture(self):
        shapes = ('<grpSp><grpSpPr><xfrm><ext cx="1000" cy="900"/><chExt cx="500" cy="450"/>'
                  '</xfrm></grpSpPr>' + PIC + '</grpSp>')
        review = " ".join(self.check(shapes)["review"])
        self.assertIn("near-full-slide", review)
        self.assertIn("linked or missing", review)
        self.assertIn("no detected editable", review)

    def test_background_is_reviewed(self):
        review = self.check(LABEL, bg='<bg><bgPr><blip/></bgPr></bg>')["review"]
        self.assertIn("picture background", review[0])

    def test_chart_requires_embedded_data(self):
        extra = {
            "ppt/slides/_rels/slide1.xml.rels": '<rels><rel Id="ch" Target="../charts/c.xml"/></rels>',
            "ppt/charts/c.xml": '<chartSpace xmlns:r="rels"><externalData r:id="d"/></chartSpace>',
            "ppt/charts/_rels/c.xml.rels": '<rels><rel Id="d" Target="../embeddings/c.xlsx"/></rels>',
        }
        chart = '<graphicFrame><chart r:id="ch"/></graphicFrame>'
        self.assertIn("no detectable embedded", self.check(chart, extra=extra)["review"][0])
        extra["ppt/embeddings/c.xlsx"] = b"synthetic path check only"
        self.assertEqual(self.check(chart, extra=extra)["review"], [])

    def test_corrupt_file_returns_exit_2(self):
        self.file.write_bytes(b"bad")
        proc = subprocess.run([sys.executable, str(SCRIPT), str(self.file)], capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b'"error"', proc.stdout)


if __name__ == "__main__":
    unittest.main()
