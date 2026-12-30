"""Local multi-seed task execution with immutable inputs and audited summaries."""

import csv
import io
import os
import platform
import shutil
import statistics
import subprocess
import sys
import uuid

from project import (
    SKILLS,
    changed,
    emit,
    field,
    fingerprint,
    identifier,
    inside,
    load,
    now,
    require,
    rows,
    write,
)

sys.path.insert(0, str(SKILLS / "codex-architect-loop/scripts"))
import audit_experiment as audit


def task_spec(root, filename, plan):
    task = audit.Evidence(root).read_object(inside(root, filename))
    audit.audit_plan(task)
    field(task, "objective")
    field(task, "acceptance")
    tid = identifier(task["task_id"])
    require(
        task["data_version"] == plan["data_version"],
        "task data_version does not match plan",
    )
    require(task["protocol_id"] == plan["protocol_id"], "protocol mismatch")
    require(
        task.get("summary_file", f"runs/{tid}/summary.csv")
        == f"runs/{tid}/summary.csv",
        "local execution uses runs/<task_id>/summary.csv",
    )
    for run in task["runs"]:
        require(
            identifier(run["run_id"]).casefold() != tid.casefold(),
            "task and run names must differ",
        )
    return task


def observed(split):
    try:
        return {r["unit_id"].strip() for r in rows(split) if r.get("unit_id")}
    except (OSError, ValueError, csv.Error):
        return set()


def observed_delivery(root, task):
    seen = set()
    for spec in task["runs"]:
        directory = inside(root, "runs/" + spec["run_id"])
        names = {"splits.csv"}
        try:
            m = load(inside(directory, "manifest.json"))
            if isinstance(m.get("splits_file"), str):
                names.add(m["splits_file"])
        except (OSError, ValueError):
            pass
        for name in names:
            try:
                seen.update(observed(inside(directory, name)))
            except ValueError:
                pass
    return seen


def source_version(root):
    if shutil.which("git"):
        check = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True
        )
        if not check.returncode:
            return check.stdout.strip()
    return "unversioned"


def run_seed(root, task, spec, command, inputs, retry):
    """Use only the argv explicitly provided on the command line. Never execute commands in task JSON."""
    rid, seed = spec["run_id"], spec["seed"]
    path = inside(root, "runs/" + rid)
    manifest = path / "manifest.json"
    if path.exists():
        old = load(manifest)
        require(
            old["command"] == command
            and old["inputs"] == inputs
            and old["run_id"] == rid,
            f"{rid} belongs to different inputs or command; use a fresh run_id",
        )
        if old["status"] == "completed":
            require(
                not changed(root, old["outputs"]), f"{rid} modified after completion"
            )
            return old
        require(
            retry,
            f"{rid} incomplete; stop any old job and retry explicitly with --retry",
        )
        archive = inside(root, "runs/.attempts/" + rid + "-" + uuid.uuid4().hex)
        archive.parent.mkdir(parents=True, exist_ok=True)
        path.rename(archive)
    path.mkdir(parents=True, exist_ok=False)
    m = {
        k: task[k]
        for k in ("task_id", "protocol_id", "split_id", "phase", "data_version")
    }
    m.update(
        run_id=rid,
        seed=seed,
        status="running",
        started_at=now(),
        command=command,
        environment={"python": sys.version.split()[0], "platform": platform.platform()},
        inputs=inputs,
        commit=source_version(root),
        metrics_file="metrics.csv",
        splits_file="splits.csv",
    )
    write(manifest, m)
    try:
        env = dict(
            os.environ,
            SCI_RUN_DIR=str(path),
            SCI_RUN_ID=rid,
            SCI_SEED=str(seed),
            SCI_PHASE=task["phase"],
            SCI_TASK_ID=task["task_id"],
        )
        with (path / "run.log").open("xb") as log:
            result = subprocess.run(
                command, cwd=root, stdout=log, stderr=subprocess.STDOUT, env=env
            )
        m["returncode"] = result.returncode
        require(
            result.returncode == 0,
            f"{rid} exit {result.returncode}; see {path / 'run.log'}",
        )
        audit.read_matrix(
            audit.Evidence(root),
            path,
            "metrics.csv",
            audit.audit_plan(task),
            "value",
            seed,
        )
        audit.check_splits(audit.Evidence(root), path, "splits.csv", task)
        m["outputs"] = fingerprint(
            root, [f"runs/{rid}/{s}" for s in ("metrics.csv", "splits.csv")]
        )
        m["status"] = "completed"
    except BaseException as exc:
        m.update(status="failed", error=str(exc))
        raise
    finally:
        m["finished_at"] = now()
        write(manifest, m)
    return m


def summarize(root, task):
    keys = audit.audit_plan(task)
    source = audit.Evidence(root)
    matrices = [
        audit.read_matrix(
            source,
            inside(root, "runs/" + r["run_id"]),
            "metrics.csv",
            keys,
            "value",
            r["seed"],
        )
        for r in task["runs"]
    ]
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["condition", "metric", "mean"])
    for key in keys:
        writer.writerow([*key, statistics.mean(m[key] for m in matrices)])
    emit(root, "runs/" + task["task_id"] + "/summary.csv", buf.getvalue())


def verify(root, filename, task, plan):
    report = audit.audit_experiment(root, inside(root, filename))
    try:
        require(report["passed"], str(report["blockers"]))
        return verify_design(root, filename, task, plan, report)
    except (OSError, KeyError, ValueError, csv.Error) as exc:
        if report["passed"]:
            report.update(passed=False, delivery_id=None, blockers=[str(exc)])
        raise
    finally:
        emit(root, "docs/audit/" + task["task_id"] + ".json", report)


def verify_design(root, filename, task, plan, report):
    holdout = set(plan["holdout_units"])
    checks = [filename, "runs/" + task["task_id"] + "/summary.csv"]
    used, files = set(), {}
    for spec in task["runs"]:
        rid = spec["run_id"]
        mname = f"runs/{rid}/manifest.json"
        m = load(inside(root, mname))
        split = f"runs/{rid}/" + m.get("splits_file", "splits.csv")
        metric = f"runs/{rid}/" + m.get("metrics_file", "metrics.csv")
        checks += [mname, split, metric]
        files[rid] = metric
        data = rows(inside(root, split))
        test = {v["unit_id"] for v in data if v["split"] == "test"}
        other = {v["unit_id"] for v in data if v["split"] != "test"}
        require(
            not other & holdout,
            f"{rid} includes reserved confirmation units in training/validation",
        )
        require(
            test == (holdout if task["phase"] == "confirm" else set()),
            f"{rid} test units != plan",
        )
        used |= test | other
    return dict(
        delivery_id=report["delivery_id"],
        checks=fingerprint(root, checks),
        phase=task["phase"],
        files=files,
        units=sorted(used),
    )
