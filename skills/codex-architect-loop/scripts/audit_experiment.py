#!/usr/bin/env python3
"""Read-only validation of one scientific task and its completed seed runs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import re
import statistics
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value))


def nonempty(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def labels(values, name):
    require(isinstance(values, list) and values and all(map(nonempty, values)),
            f"{name} must be a non-empty list of strings")
    require(len(set(values)) == len(values), f"duplicate {name}")
    return values


def reject_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate JSON key {key}")
        obj[key] = value
    return obj


def reject_constant(token):
    raise ValueError(f"non-finite JSON value {token}")


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Evidence:
    """Only read files in the requested project. Hash exactly the bytes used."""

    def __init__(self, repo):
        self.repo = Path(repo).resolve()
        self.files = {}

    def text(self, path, directory=None):
        path = path.resolve()
        path.relative_to(self.repo)
        if directory is not None:
            path.relative_to(directory)
        data = path.read_bytes()
        key = path.relative_to(self.repo).as_posix()
        self.files[key] = hashlib.sha256(data).hexdigest()
        return data.decode("utf-8-sig")

    def read_object(self, path, directory=None):
        payload = json.loads(self.text(path, directory), object_pairs_hook=reject_duplicate_keys,
                             parse_constant=reject_constant)
        require(isinstance(payload, dict), f"{path.name} must be a JSON object")
        return payload

    def artifact(self, name):
        require(nonempty(name) and not Path(name).anchor, "expected project-relative artifact name")
        path = (self.repo / name).resolve()
        key = path.relative_to(self.repo).as_posix()
        if key not in self.files:
            self.files[key] = file_digest(path)
        return self.files[key]

    def verify_files(self, files):
        require(isinstance(files, dict) and files, "empty or invalid file digest map")
        for name, expected in files.items():
            require(expected == self.artifact(name), f"{name} changed after execution")

    def rows(self, directory, name, columns):
        require(nonempty(name) and not Path(name).anchor, f"expected relative filename, got {name!r}")
        text = self.text(directory / name, directory)
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        header = reader.fieldnames or []
        require(len(set(header)) == len(header) and set(columns) <= set(header),
                f"{name} needs unique columns {', '.join(columns)}")
        for record in reader:
            require(None not in record and None not in record.values(),
                    f"{name}:{reader.line_num} ragged CSV row")
            require(all(nonempty(record[k]) for k in columns),
                    f"{name}:{reader.line_num} blank or padded field")
            yield record


def audit_plan(plan):
    require(valid_id(plan.get("task_id")), "invalid task_id")
    for field in ("protocol_id", "split_id", "data_version"):
        require(nonempty(plan.get(field)), f"missing {field}")
    require(plan.get("phase") in ("explore", "dev", "confirm"), "invalid phase")
    for field in ("inputs", "holdout_units"):
        if field in plan and plan[field] != []:
            labels(plan[field], field)
    keys = list(itertools.product(labels(plan.get("conditions"), "conditions"),
                                  labels(plan.get("metrics"), "metrics")))
    runs = plan.get("runs")
    require(isinstance(runs, list) and runs, "runs list required")
    seeds, ids = set(), {plan["task_id"].casefold()}
    for entry in runs:
        require(isinstance(entry, dict) and valid_id(entry.get("run_id")), "invalid run_id")
        seed = entry.get("seed")
        require(type(seed) is int and seed >= 0, "seed must be a non-negative integer")
        require(seed not in seeds, f"duplicate seed {seed}")
        seeds.add(seed)
        rid = entry["run_id"].casefold()
        require(rid not in ids, f"duplicate run_id {rid}")
        ids.add(rid)
    if "seeds" in plan:
        expected = plan["seeds"]
        require(isinstance(expected, list) and all(type(v) is int for v in expected) and
                len(expected) == len(seeds) and set(expected) == seeds, "runs do not cover declared seeds")
    return keys


def read_matrix(source, directory, filename, keys, value_field, seed=None):
    records = {}
    valid = set(keys)
    for row in source.rows(directory, filename, ["condition", "metric", value_field]):
        key = row["condition"], row["metric"]
        require(key in valid, f"unexpected {key} in {filename}")
        require(key not in records, f"duplicate {key} in {filename}")
        if seed is not None and "seed" in row:
            require(str(seed) == row["seed"], f"seed mismatch in {filename}")
        value = float(row[value_field])
        require(math.isfinite(value), f"non-finite {key} in {filename}")
        records[key] = value
    missing = [k for k in keys if k not in records]
    require(not missing, f"missing rows in {filename}: {missing[:8]}")
    return records


def check_splits(source, root, filename, plan):
    expected = {"train", "val"}
    if plan["phase"] == "confirm":
        expected.add("test")
    membership = {}
    for row in source.rows(root, filename, ["unit_id", "split"]):
        unit, group = row["unit_id"], row["split"]
        require(group in expected, f"forbidden split {group!r} in {plan['phase']}")
        require(unit not in membership, f"duplicate or overlapping split unit {unit}")
        membership[unit] = group
    require(set(membership.values()) == expected, f"expected split roles {sorted(expected)}")
    if plan.get("holdout_units"):
        reserved = set(labels(plan["holdout_units"], "holdout_units"))
        accessed = {key for key, role in membership.items() if role != "test"}
        require(reserved.isdisjoint(accessed), "holdout units used for training or validation")
        if "test" in expected:
            require({key for key, role in membership.items() if role == "test"} == reserved,
                    "test units differ from holdout_units")
    return membership


def collect_run(source, plan, entry, keys):
    directory = source.repo / "runs" / entry["run_id"]
    require(directory.resolve() == directory, f"unexpected run directory {directory}")
    meta = source.read_object(directory / "manifest.json", directory)
    for field in ("task_id", "protocol_id", "split_id", "phase", "data_version"):
        require(plan[field] == meta.get(field), f"mismatched {field}")
    require(meta.get("run_id") == entry["run_id"], "mismatched run_id")
    require(type(meta.get("seed")) is int and entry["seed"] == meta["seed"], "mismatched seed")
    require(meta.get("status") == "completed", "run not completed")
    require(type(meta.get("returncode", 0)) is int and meta.get("returncode", 0) == 0,
            "invalid returncode on completed run")
    require(nonempty(meta.get("commit")), "missing commit or code revision")
    if "commit" in plan:
        require(meta["commit"] == plan["commit"], "expected another code revision")
    require(isinstance(meta.get("environment"), dict) and meta["environment"], "missing environment")
    command = meta.get("command")
    require(isinstance(command, list) and command and all(isinstance(s, str) for s in command)
            and nonempty(command[0]), "invalid command")
    split = check_splits(source, directory, meta.get("splits_file", "splits.csv"), plan)
    values = read_matrix(source, directory, meta.get("metrics_file", "metrics.csv"),
                         keys, "value", entry["seed"])
    for field in ("inputs", "outputs"):
        if field in meta:
            source.verify_files(meta[field])
    return split, values, meta["commit"]


def audit_experiment(repo: Path, plan_path: Path) -> dict:
    repo = Path(repo).resolve()
    evidence = Evidence(repo)
    blockers = []
    result = {"passed": False, "blockers": blockers, "delivery_id": None, "run_ids": [],
              "summary": [], "task_id": None, "files": evidence.files}
    errors = (OSError, ValueError, TypeError, csv.Error, OverflowError, RuntimeError)
    try:
        plan = evidence.read_object(repo / Path(plan_path))
        keys = audit_plan(plan)
        result["task_id"] = plan["task_id"]
        result["phase"] = plan["phase"]
        for name in plan.get("inputs", []):
            evidence.artifact(name)
        records = []
        for entry in plan["runs"]:
            try:
                split, values, commit = collect_run(evidence, plan, entry, keys)
                if records:
                    require(split == reference_split, "split assignments differ for same split_id")
                    require(commit == reference_commit, "code revisions differ within one task")
                else:
                    reference_split, reference_commit = split, commit
                records.append(values)
                result["run_ids"].append(entry["run_id"])
            except errors as exc:
                blockers.append(f"{entry['run_id']}: {exc}")
        if not blockers:
            filename = plan.get("summary_file", f"runs/{plan['task_id']}/summary.csv")
            reported = read_matrix(evidence, repo, filename, keys, "mean")
            for key in keys:
                mean = statistics.mean(row[key] for row in records)
                if not math.isclose(mean, reported[key], rel_tol=1e-9, abs_tol=1e-9):
                    blockers.append(f"{key}: reported mean {reported[key]} != recomputed {mean}")
                result["summary"].append({"condition": key[0], "metric": key[1],
                                          "mean": mean, "n": len(records)})
            if not blockers:
                payload = json.dumps(evidence.files, sort_keys=True).encode("utf-8")
                result["delivery_id"] = hashlib.sha256(payload).hexdigest()
                result["passed"] = True
    except errors as exc:
        blockers.append(str(exc))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = audit_experiment(args.repo, args.plan)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif report["passed"]:
        print(f"Experiment records verified: {report['delivery_id']}")
    else:
        print("\n".join(report["blockers"]))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
