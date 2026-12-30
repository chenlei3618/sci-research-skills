"""Style choices are local, stable, and constrained to supplied alternatives."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT = (Path(__file__).resolve().parents[1] / "skills" / "sci-method-figures"
          / "scripts" / "choose_style.py")
spec = importlib.util.spec_from_file_location("choice", SCRIPT)
choice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(choice)


class StyleChoice(unittest.TestCase):
    options = ["numbered", "inline", "leaders"]

    def test_order_and_duplicates_have_no_effect(self):
        selected = choice.choose("pump", "rig", self.options)
        self.assertIn(selected, self.options)
        self.assertEqual(choice.choose("pump", "rig", self.options[::-1] + [selected]), selected)
        self.assertEqual(choice.choose("pump", "rig", [selected]), selected)

    def test_avoid_previous_without_exhausting_choices(self):
        pick = choice.choose("pump", "rig", self.options)
        other = choice.choose("pump", "rig", self.options, [pick])
        self.assertIn(other, set(self.options) - {pick})
        self.assertEqual(choice.choose("pump", "rig", self.options, self.options), pick)
        self.assertEqual(choice.choose("pump", "rig", ["inline"], ["inline"]), "inline")

    def test_paper_and_role_can_both_vary(self):
        ids = [str(i) for i in range(32)]
        self.assertGreater(len({choice.choose(p, "rig", self.options) for p in ids}), 1)
        self.assertGreater(len({choice.choose("paper", r, self.options) for r in ids}), 1)

    def test_invalid_input_never_invents_a_design(self):
        for args in [("", "fig", self.options), ("paper", " ", self.options),
                     ("paper", "fig", []), ("paper", "fig", ["image", " "])]:
            with self.assertRaises(ValueError):
                choice.choose(*args)

    def test_cli_with_non_ascii_labels(self):
        command = [sys.executable, "-B", "-X", "utf8", str(SCRIPT), "--paper", "风洞",
                   "--role", "标注", "--avoid", "编号", "--avoid", "引线", "编号", "原位文本", "引线"]
        self.assertEqual(subprocess.check_output(command, encoding="utf-8").strip(), "原位文本")


if __name__ == "__main__":
    unittest.main()
