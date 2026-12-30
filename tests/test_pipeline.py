"""Black-box workflow tests. All numbers, images and manuscript strings are fixtures."""

import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_manuscript import manuscript, reference_record
import test_figures

PIPE = (
    Path(__file__).resolve().parents[1]
    / "skills/sci-research-pipeline/scripts/pipeline.py"
)
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)
WORKER = r"""
import os
from pathlib import Path
out = Path(os.environ["SCI_RUN_DIR"])
seed = int(os.environ["SCI_SEED"])
confirm = os.environ["SCI_PHASE"] == "confirm"
if seed == 2 and Path("fail").exists():
    raise RuntimeError("planned interruption")
(out/"metrics.csv").write_text(f"condition,metric,value\nlow,mae,{seed}\nhigh,mae,{4-seed}\n")
s = "unit_id,split\na,train\nb,val\n" + ("c,test\n" if confirm else "")
(out/"splits.csv").write_text(s)
"""


class Workflow(unittest.TestCase):
    def save(self, name, record):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(record, bytes):
            p.write_bytes(record)
            return
        if not isinstance(record, str):
            record = json.dumps(record, ensure_ascii=False)
        p.write_text(record, encoding="utf-8")

    def read(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def data(self, name):
        return json.loads(self.read(name))

    def call(self, *args, fail=""):
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(PIPE),
                "--project",
                str(self.root),
                *args,
            ],
            encoding="utf-8",
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, int(bool(fail)), proc.stdout + proc.stderr)
        if fail:
            self.assertIn(fail, proc.stderr + proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
        else:
            return json.loads(proc.stdout)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "合成 样本"
        self.call("init", "--topic", "合成实验")
        self.save("worker.py", WORKER)
        plan = self.data("docs/plan.json")
        plan.update(
            protocol_id="A",
            data_version="v1",
            inputs=["worker.py"],
            independent_unit="session",
            primary_metric="mae",
            budget="CPU",
            holdout_units=["c"],
            journal={"min_refs": 1},
        )
        for key in plan["hypotheses"][0]:
            if key != "id":
                plan["hypotheses"][0][key] = "仅用于测试"
        self.save("docs/plan.json", plan)
        self.call("plan")
        self.worker = ["--", sys.executable, "worker.py"]
        for key, phase in [("D", "dev"), ("C", "confirm"), ("B", "dev")]:
            task = dict(
                task_id=key,
                phase=phase,
                protocol_id="A",
                data_version="v1",
                split_id="toy",
                objective="两工况",
                acceptance="包含负结果",
                conditions=["low", "high"],
                metrics=["mae"],
                runs=[dict(run_id=key + str(x), seed=x) for x in [1, 2]],
            )
            self.save("tasks/" + key + ".json", task)

    def launch(self, k="D", *args, fail=""):
        return self.call(
            "run", *args, "--task", "tasks/" + k + ".json", *self.worker, fail=fail
        )

    def freeze(self):
        self.call(
            "freeze", "--task", "tasks/C.json", "--reason", "固定测试", *self.worker
        )

    def choose(self, action="narrow", ids=("D1", "D2"), fail=""):
        ev = [
            dict(
                run_id=r,
                stance="contradicts" if r == "D2" else "supports",
                aggregation="均值",
            )
            for r in ids
        ]
        c = dict(
            id="K",
            hypothesis="H1",
            finding="仅限低负载",
            unit="session",
            limits="高负载反例",
            scope="confirmed" if action == "lock" else "exploratory",
            evidence=ev,
        )
        self.save("docs/decision.json", dict(outcome=action, reason="模拟", claims=[c]))
        return self.call("decide", fail=fail)

    def test_interruption_idempotence_and_stale(self):
        self.call("task", "--task", "tasks/D.json")
        self.assertIn("D2", self.read("docs/tasks/D.md"))
        self.save("fail", "stop")
        self.launch(fail="exit")
        before = self.read("runs/D1/manifest.json")
        self.assertEqual("failed", self.data("runs/D2/manifest.json")["status"])
        (self.root / "fail").unlink()
        self.launch(fail="--retry")
        self.launch("D", "--retry")
        self.assertEqual(len(list((self.root / "runs/.attempts").iterdir())), 1)
        self.launch()
        self.assertEqual(before, self.read("runs/D1/manifest.json"))
        self.assertIn("low,mae,1.5", self.read("runs/D/summary.csv"))
        self.save("runs/D2/metrics.csv", "changed")
        self.call("status", fail="metrics.csv")
        self.choose(fail="invalidated")
        self.assertEqual([], self.call("status")["active_runs"])

    def test_freeze_confirmation_and_reuse(self):
        self.launch("C", fail="not been frozen")
        self.launch()
        self.choose("lock", fail="without confirmation")
        self.freeze()
        self.call(
            "run",
            "--task",
            "tasks/C.json",
            *self.worker,
            "changed",
            fail="frozen command"
        )
        self.launch("B", fail="selection is frozen")
        self.launch("C")
        self.choose("lock", ("D1", "D2", "C1", "C2"))
        self.choose("redesign")
        self.call("plan", fail="unseen units")
        plan = self.data("docs/plan.json")
        plan.update(holdout_units=["new"])
        self.save("docs/plan.json", plan)
        self.assertEqual(self.call("plan")["stage"], 2)

    def test_failed_confirmation_is_exposed(self):
        self.launch()
        self.freeze()
        self.save("fail", "stop")
        self.launch("C", fail="exit")
        self.launch("C", "--retry", fail="already opened")
        self.choose(fail="incomplete")
        self.choose("redesign")
        self.call("plan", fail="unseen units")

    def test_counterevidence(self):
        self.launch()
        self.choose("narrow", ("D1",), fail="include all runs")
        self.choose()
        self.assertIn("contradicts", self.read("docs/02_route_locked.md"))
        self.assertIn("不能宣称独立确认", self.read("docs/02_route_locked.md"))

    def test_supplement_needs_fresh_evidence(self):
        self.launch()
        self.choose("supplement")
        self.launch()
        self.choose(fail="supplement")
        self.launch("B")
        self.choose(ids=("D1", "D2", "B1", "B2"))

    def test_reject_duplicate_task_before_freeze(self):
        self.launch()
        task = self.data("tasks/C.json")
        task.update(task_id="d")
        self.save("tasks/C.json", task)
        self.call(
            "freeze",
            "--task",
            "tasks/C.json",
            "--reason",
            "collision",
            *self.worker,
            fail="task_id"
        )
        self.assertNotIn("frozen", self.call("status")["checkpoints"])

    def test_external_failed_delivery_records_exposure(self):
        self.launch()
        for rid in ["B1", "B2"]:
            m = self.data("runs/D" + rid[1] + "/manifest.json")
            for k in ("inputs", "outputs", "metrics_file"):
                del m[k]
            m.update(run_id=rid, task_id="B", splits_file="members.csv")
            self.save("runs/" + rid + "/manifest.json", m)
            self.save("runs/" + rid + "/members.csv", "unit_id,split\na,train\nc,val\n")
            self.save(
                "runs/" + rid + "/metrics.csv",
                self.read("runs/D" + rid[1] + "/metrics.csv"),
            )
        self.save("runs/B/summary.csv", self.read("runs/D/summary.csv"))
        self.call("audit", "--task", "tasks/B.json", fail="reserved")
        self.assertFalse(self.data("docs/audit/B.json")["passed"])
        self.assertIn("c", self.data("research_state.json")["seen_units"])
        self.call(
            "freeze",
            "--task",
            "tasks/C.json",
            "--reason",
            "exposed",
            *self.worker,
            fail="unseen"
        )

    def write_draft(self, ids):
        parts = []
        for key in ids:
            token = "TAB" if key == "data" else "FIG"
            parts.append("见[[REF:" + key + "]]。\n\n[[" + token + ":" + key + "]]\n")
        self.save("manuscript/source.md", manuscript("\n".join(parts), citations=True))

    def prepare(self, word=False, style=None, override=None):
        self.launch()
        self.choose()
        a = []
        self.save("charts/score.png", PIXEL)
        self.save("charts/data.csv", "condition,value\nlow,1.5\nhigh,2.5\n")
        for key, kind in [
            ("old", "protocol"),
            ("flow", "method"),
            ("score", "result"),
            ("data", "table"),
        ]:
            if word and key in ("score", "data"):
                continue
            a.append(
                dict(
                    id=key,
                    kind=kind,
                    section="2.1",
                    title_zh="测试" + key,
                    title_en="Demo " + key,
                    question="演示？",
                    source="runs/D/summary.csv",
                    script="worker.py",
                    claims=["K"],
                    file="charts/" + key + (".csv" if kind == "table" else ".png"),
                    brief="输入和输出",
                )
            )
        spec = dict(
            chapters=[dict(title=str(i), purpose="示例") for i in range(5)], assets=a
        )
        if style is not None:
            spec["figure_style"] = style
        self.save("docs/assets.json", spec)
        self.call("blueprint")
        if style is not None:
            self.assertIn(style, self.read("docs/03_paper_blueprint.md"))
            spec.pop("figure_style")
        if override is not None:
            spec["figure_style"] = override
        self.write_draft([t["id"] for t in a])
        self.call("draft")
        self.assertIn("[[FIG:old]]", self.read("manuscript/draft.v1.md"))
        spec.update(
            review="合并协议和方法", assets=a[1:], terms={"MAE": "平均绝对误差"}
        )
        self.save("docs/assets.json", spec)
        self.write_draft(["flow"] if word else ["score", "data", "flow"])
        self.call("revise")
        self.assertIn("平均绝对误差", self.read("docs/04_codex_flowchart_brief.md"))
        self.save("docs/references.json", reference_record())

    def test_style_survives_renumbering(self):
        style = "贴图编号，侧列清单。模型甲为蓝色实线。"
        self.prepare(style=style)
        for version in (1, 2):
            self.assertEqual(self.data(f"docs/blueprint.v{version}.json")["figure_style"], style)
        for name in ("03_paper_blueprint", "04_codex_flowchart_brief"):
            self.assertIn(style, self.read(f"docs/{name}.md"))
        self.assertNotIn(style, self.read("manuscript/draft.v2.md"))

    def test_explicit_redesign_overrides_previous_style(self):
        original, revised = "编号配清单", "原位文本框"
        self.prepare(style=original, override=revised)
        self.assertEqual(self.data("docs/blueprint.v1.json")["figure_style"], original)
        self.assertEqual(self.data("docs/blueprint.v2.json")["figure_style"], revised)
        brief = self.read("docs/04_codex_flowchart_brief.md")
        self.assertIn(revised, brief)
        self.assertNotIn(original, brief)

    def test_renumbering_and_close(self):
        self.prepare()
        v = self.data("docs/blueprint.v2.json")
        self.assertEqual(
            [(a["id"], a["number"]) for a in v["assets"]],
            [("score", 1), ("data", 1), ("flow", 2)],
        )
        self.assertIn("表 1", self.read("manuscript/draft.v2.md"))
        self.assertIn("移除", self.read("docs/03_paper_blueprint.md"))
        self.assertIn("contradicts", self.read("evidence.csv"))
        self.call("assemble", fail="missing or empty asset")
        self.save("charts/flow.png", PIXEL)
        self.call("assemble")
        self.assertNotIn("[[", self.read("manuscript/assembled.md"))
        self.assertIn("见图 2", self.read("manuscript/assembled.md"))
        self.call("close", "--review", "synthetic check")
        self.save("charts/flow.png", PIXEL + b"revision")
        self.call("status", fail="assembled")
        self.call("assemble")
        self.assertNotIn("closed", self.call("status")["checkpoints"])

    def test_partial_slide_deck_after_renumbering(self):
        self.prepare()
        self.save("charts/flow.png", PIXEL)
        self.call("assemble")
        deck = test_figures.TestFigures("test_editable_and_styled")
        deck.file = self.root / "diagram.pptx"
        deck.check(test_figures.LABEL)
        args = ["close", "--review", "synthetic check", "--pptx", "diagram.pptx"]
        self.call(*args, fail="PPT check failed")
        self.call(*args, "--ppt-ids", "old", fail="PPT IDs")
        self.call(*args, "--ppt-ids", "flow")
        match = self.data("docs/audit/pptx.json")["expected_order"][0]
        self.assertEqual((match["id"], match["figure"], match["page"]), ("flow", 2, 1))

    @unittest.skipUnless(
        importlib.util.find_spec("docx"), "optional python-docx dependency"
    )
    def test_word_draft(self):
        from docx import Document

        self.prepare(word=True)
        self.save("charts/flow.png", PIXEL)
        f = self.root / "manuscript/draft.docx"

        def write_word(wrong):
            doc = Document()
            for s in self.read("manuscript/draft.v2.md").splitlines():
                if s.strip():
                    doc.add_paragraph(s.replace("见图 1", "见图 9") if wrong else s)
            doc.save(str(f))

        write_word(True)
        self.call(
            "assemble", "--word", "manuscript/draft.docx", fail="references differ"
        )
        write_word(False)
        source = f.read_bytes()
        self.call("assemble", "--word", "manuscript/draft.docx")
        self.assertEqual(source, f.read_bytes())
        out = Document(str(f.with_name("assembled.docx")))
        self.assertEqual(len(out.inline_shapes), 1)
        self.call("close", "--review", "synthetic check")

    @unittest.skipUnless(
        importlib.util.find_spec("docx"), "optional python-docx dependency"
    )
    def test_word_close_keepnext_opt_out_is_limited(self):
        from docx import Document

        self.prepare(word=True)
        self.save("charts/flow.png", PIXEL)
        draft = "manuscript/draft.docx"
        report = "docs/audit/assembled.docx.json"
        doc = Document()
        for line in self.read("manuscript/draft.v2.md").splitlines():
            if not line.strip():
                continue
            paragraph = doc.add_paragraph(line)
            if line == "[[FIG:flow]]":
                paragraph.paragraph_format.keep_with_next = True
        doc.save(str(self.root / draft))
        self.call("assemble", "--word", draft)
        close = ["close", "--review", "figure should stay with its caption"]
        self.call(*close, fail="assembled.docx")
        self.assertFalse(self.data(report)["allow_keepnext"])
        self.assertEqual(self.data(report)["docx_format"]["keep_next_figtab"], 1)
        self.assertNotIn("closed", self.call("status")["checkpoints"])

        self.call(*close, "--allow-keepnext")
        audit = self.data(report)
        self.assertTrue(audit["strict"])
        self.assertTrue(audit["allow_keepnext"])
        self.assertEqual(audit["docx_format"]["keep_next_figtab"], 1)
        self.assertTrue(
            self.data("research_state.json")["checkpoints"]["closed"]["allow_keepnext"]
        )

        doc.add_paragraph("额外\u3000空格")
        doc.save(str(self.root / draft))
        self.call("assemble", "--word", draft)
        self.call(*close, "--allow-keepnext", fail="assembled.docx")
        self.assertEqual(self.data(report)["docx_format"]["fullwidth_spaces"], 1)
        self.assertNotIn("closed", self.call("status")["checkpoints"])


if __name__ == "__main__":
    unittest.main()
