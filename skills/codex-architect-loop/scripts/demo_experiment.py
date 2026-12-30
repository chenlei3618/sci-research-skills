#!/usr/bin/env python3
"""Create synthetic review fixtures in an empty project directory."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import random
import statistics

from audit_experiment import file_digest


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def create_demo(repo):
    repo = Path(repo)
    repo.mkdir(parents=True, exist_ok=True)
    if any(repo.iterdir()):
        raise ValueError(f"{repo}: demo needs an empty directory")
    common = dict(task_id="DEMO", phase="dev", protocol_id="synthetic", data_version="demo1",
                  split_id="sessions-v1", commit=file_digest(Path(__file__)))
    runs = [dict(seed=seed, run_id=f"demo-{seed}") for seed in (42, 102)]
    plan = dict(common, conditions=["A", "B"], metrics=["accuracy"], seeds=[42, 102],
                runs=runs, description="Synthetic review fixtures only. Do not report as paper data.")
    (repo / "tasks").mkdir()
    write_json(repo / "tasks/DEMO.json", plan)
    values = {c: [] for c in plan["conditions"]}
    for entry in runs:
        dest = repo / "runs" / entry["run_id"]
        dest.mkdir(parents=True)
        generator = random.Random(entry["seed"])
        rows = ["condition,metric,value"]
        for condition, rate in [("A", 0.8), ("B", 0.6)]:
            v = sum(generator.random() < rate for _ in range(100)) / 100
            values[condition].append(v)
            rows.append(f"{condition},accuracy,{v}")
        (dest / "metrics.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        (dest / "splits.csv").write_text("unit_id,split\nsession1,train\nsession2,val\n", encoding="utf-8")
        write_json(dest / "manifest.json", dict(
            common, **entry, environment={"python": platform.python_version()}, status="completed",
            command=["python", str(Path(__file__).resolve()), "--repo", str(repo.resolve())],
            metrics_file="metrics.csv", splits_file="splits.csv"))
    summary = repo / "runs/DEMO/summary.csv"
    summary.parent.mkdir()
    summary.write_text("condition,metric,mean\n" + "".join(
        f"{c},accuracy,{statistics.mean(v)}\n" for c, v in values.items()), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    args = parser.parse_args()
    create_demo(args.repo)
    print("Synthetic review fixtures created in", args.repo)
