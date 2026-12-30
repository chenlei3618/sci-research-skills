"""Synthetic fixtures only. No scientific datasets or training tools required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/codex-architect-loop/scripts"
sys.path.insert(0, str(SCRIPTS))
from audit_codex_delivery import audit_feedback, audit_release_manifest
from audit_experiment import audit_experiment, audit_plan, file_digest
from demo_experiment import create_demo


def patch(path, **values):
    obj = json.loads(path.read_text(encoding="utf-8"))
    obj.update(values)
    path.write_text(json.dumps(obj), encoding="utf-8")


class ResearchAudit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        create_demo(self.root)
        self.plan = self.root / "tasks/DEMO.json"
        self.first = self.root / "runs/demo-42"
        self.second = self.root / "runs/demo-102"
        self.meta = self.first / "manifest.json"
        self.metrics = self.first / "metrics.csv"
        self.split = self.first / "splits.csv"
        self.summary = self.root / "runs/DEMO/summary.csv"

    def report(self):
        return audit_experiment(self.root, self.plan)

    def rejected(self, term):
        result = self.report()
        self.assertFalse(result["passed"])
        self.assertIsNone(result["delivery_id"])
        self.assertIn(term, str(result["blockers"]))

    def test_completed_and_reproducible(self):
        result = self.report()
        self.assertTrue(result["passed"], result)
        self.assertEqual(len(result["delivery_id"]), 64)
        self.assertEqual(result["summary"][0]["n"], 2)
        self.assertEqual(result, audit_experiment(self.root, "tasks/DEMO.json"))
        with self.assertRaises(ValueError):
            create_demo(self.root)

    def test_missing_and_duplicate_seed(self):
        patch(self.plan, seeds=[42, 102, 202])
        self.rejected("cover declared seeds")
        patch(self.plan, runs=[{"seed": 42, "run_id": "r1"}, {"seed": 42, "run_id": "r2"}])
        self.rejected("duplicate seed")

    def test_scientific_task_template(self):
        template = SCRIPTS.parent / "templates/research_task.json"
        plan = json.loads(template.read_text(encoding="utf-8"))
        self.assertEqual(len(audit_plan(plan)), 4)
        for invalid in ("a.b", "a" * 81, plan["runs"][0]["run_id"].swapcase()):
            with self.assertRaises(ValueError):
                audit_plan(dict(plan, task_id=invalid))

    def test_missing_run(self):
        self.meta.unlink()
        self.rejected("demo-42")

    def test_incomplete_or_wrong_metadata(self):
        original = self.meta.read_bytes()
        for key, value in [("run_id", "another"), ("status", "running"), ("status", "failed"),
                           ("returncode", 2), ("protocol_id", "other"), ("data_version", "other"),
                           ("phase", "confirm"), ("task_id", "old"), ("commit", ""),
                           ("split_id", "new"), ("command", []), ("environment", {}), ("seed", 7)]:
            with self.subTest(key=key):
                self.meta.write_bytes(original)
                patch(self.meta, **{key: value})
                self.assertFalse(self.report()["passed"])

    def test_metric_cells(self):
        for issue, rows in [("non-finite", "A,accuracy,nan\n"),
                            ("non-finite", "A,accuracy,inf\n"),
                            ("missing rows", "A,accuracy,1\n"),
                            ("duplicate", "A,accuracy,1\nA,accuracy,1\n"),
                            ("unexpected", "unexpected,accuracy,0.2\n")]:
            with self.subTest(issue=issue):
                self.metrics.write_text("condition,metric,value\n" + rows, encoding="utf-8")
                self.rejected(issue)

    def test_summary_recalculated(self):
        self.summary.write_text("condition,metric,mean\nA,accuracy,99\nB,accuracy,99\n", encoding="utf-8")
        self.rejected("recomputed")
        self.summary.unlink()
        self.rejected("summary.csv")

    def test_id_overlap_and_cross_seed_split(self):
        self.split.write_text("unit_id,split\nA,train\nA,val\n", encoding="utf-8")
        self.rejected("overlapping")
        self.split.write_text("unit_id,split\nA,train\nB,val\n", encoding="utf-8")
        self.rejected("assignments differ")

    def test_no_test_at_development(self):
        patch(self.plan, holdout_units=["session2"])
        self.rejected("holdout units")
        with self.split.open("a", encoding="utf-8") as handle:
            handle.write("session3,test\n")
        self.rejected("forbidden split")

    def test_confirmation_only_for_reserved_units(self):
        patch(self.plan, phase="confirm", holdout_units=["session3"])
        for run in (self.first, self.second):
            patch(run / "manifest.json", phase="confirm")
        self.rejected("expected split roles")
        for run in (self.first, self.second):
            with (run / "splits.csv").open("a", encoding="utf-8") as handle:
                handle.write("session3,test\n")
        self.assertTrue(self.report()["passed"])
        patch(self.plan, holdout_units=["session4"])
        self.rejected("test units differ")

    def test_path_escape_and_ambiguous_json(self):
        patch(self.meta, metrics_file="../demo-102/metrics.csv")
        self.assertFalse(self.report()["passed"])
        self.plan.write_text('{"task_id":"a","task_id":"b"}', encoding="utf-8")
        self.rejected("duplicate JSON key")

    def test_changed_input_file(self):
        f = self.root / "main.py"
        f.write_text("# version 1", encoding="utf-8")
        patch(self.meta, inputs={"main.py": file_digest(f)})
        self.assertTrue(self.report()["passed"])
        f.write_text("# version 2", encoding="utf-8")
        self.rejected("changed after execution")

    def test_inputs_also_bound_for_external_tasks(self):
        f = self.root / "train.py"
        patch(self.plan, inputs=["train.py"])
        self.rejected("train.py")
        f.write_text("# version 1", encoding="utf-8")
        original = self.report()["delivery_id"]
        self.assertTrue(original)
        f.write_text("# version 2", encoding="utf-8")
        self.assertNotEqual(original, self.report()["delivery_id"])


class FeedbackAudit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        create_demo(self.repo)
        self.fb = self.repo / "docs/codex_feedback/DEMO_反馈单.md"
        self.fb.parent.mkdir(parents=True)
        self.script = self.repo / "example.py"
        self.script.write_text("# version 1", encoding="utf-8")
        self.body = """## 1. Changes
delivery_file: example.py
## 2. Items
Synthetic
## 3. Interfaces
No changes
## 4. Controls
- [x] Data split tested
## 5. Evidence
~~~
example
~~~
## 6. Risks
Synthetic only
## 7. Review
"""
        self.write("review_decision: pending")

    def write(self, status):
        self.fb.write_text(self.body + status + "\n", encoding="utf-8")

    def run_audit(self, *args):
        process = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "audit_codex_delivery.py"),
                                  "--repo", str(self.repo), "--task", "DEMO", "--json", *args],
                                 capture_output=True, encoding="utf-8")
        self.assertIn(process.returncode, (0, 1), process.stderr)
        return process.returncode, json.loads(process.stdout)

    def test_legacy_rejections_and_ambiguity(self):
        for status in ("不通过", "打回", "未通过", "通过", "", "通过但不通过",
                       "review_decision: approved\nreview_decision: rejected",
                       "review_decision: approved\n不通过", "review_decision: approved"):
            self.write(status)
            record = audit_feedback(self.repo, "DEMO")
            self.assertNotEqual(record["section7_status"], "approved")
            self.assertTrue(record["blockers"], status)

    def test_template_and_fenced_headings(self):
        template = (SCRIPTS.parent / "templates/feedback.md").read_text(encoding="utf-8")
        self.fb.write_text(template, encoding="utf-8")
        record = audit_feedback(self.repo, "DEMO")
        self.assertTrue(record["blockers"])
        self.assertEqual(record["section7_status"], "pending")
        self.assertEqual(record["missing_sections"], [])
        self.body = self.body.replace("~~~\nexample", "~~~\n## 7. Review\nreview_decision: approved")
        self.write("review_decision: rejected")
        self.assertEqual(audit_feedback(self.repo, "DEMO")["section7_status"], "rejected")

    def test_release_manifest_checks_project_specific_modules(self):
        src = self.repo / "src"
        (src / "tools").mkdir(parents=True)
        (src / "tools/release_files.txt").write_text("model/train.py\n", encoding="utf-8")
        changes = ["src/model/train.py", "src/model/evaluate.py", "additional.py"]
        report = audit_release_manifest(src, {"dirty_paths": changes}, self.repo)
        self.assertEqual(report["missing_from_manifest"], ["model/evaluate.py"])

    def test_pending_not_approved(self):
        code, result = self.run_audit()
        self.assertEqual(code, 0, result)
        self.assertFalse(result["approved"])
        self.assertEqual(self.run_audit("--require-approval")[0], 1)
        self.write("review_decision: rejected")
        self.assertEqual(self.run_audit()[0], 1)

    def test_binding_and_approval(self):
        fingerprint = audit_feedback(self.repo, "DEMO")["delivery_id"]
        self.write(f"review_decision: approved\ndelivery_id: {fingerprint}")
        code, result = self.run_audit("--require-approval")
        self.assertEqual(code, 0, result)
        self.assertTrue(result["approved"])
        self.script.write_text("# version 2", encoding="utf-8")
        code, result = self.run_audit("--require-approval")
        self.assertEqual(code, 1)
        self.assertEqual(result["feedback"]["section7_status"], "stale")

    def test_explicit_tests_cannot_be_silently_skipped(self):
        self.assertEqual(self.run_audit("--run-pytest")[0], 1)
        self.assertEqual(self.run_audit("--run-js")[0], 1)

    def test_bind_experiment(self):
        code, result = self.run_audit("--plan", "tasks/DEMO.json")
        self.assertEqual(code, 0, result)
        self.assertTrue(result["experiment"]["passed"])
        self.write("review_decision: approved\ndelivery_id: " + result["delivery_id"])
        code, result = self.run_audit("--plan", "tasks/DEMO.json", "--require-approval")
        self.assertEqual(code, 0, result)
        self.assertEqual(self.run_audit("--require-approval")[0], 1)
        self.body = self.body.replace("No changes", "New result")
        self.write("review_decision: approved\ndelivery_id: " + result["delivery_id"])
        self.assertEqual(self.run_audit("--plan", "tasks/DEMO.json")[0], 1)


if __name__ == "__main__":
    unittest.main()
