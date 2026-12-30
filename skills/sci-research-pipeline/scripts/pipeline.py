#!/usr/bin/env python3
"""Local SCI workflow. No remote calls or implicit execution of task text."""
import argparse
import csv
import json
import os
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from pathlib import Path

import blueprint
import runner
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
    read,
    require,
    write,
)

STATE = "research_state.json"
PLAN = "docs/plan.json"
ASSETS = "docs/assets.json"
DECISION = "docs/decision.json"
LEVELS = [
    "design",
    "tasks",
    "frozen",
    "route",
    "v1",
    "draft",
    "v2",
    "assembled",
    "closed",
]
NEXT = {
    "design": "task, run or audit",
    "tasks": "decide, supplement development, or freeze confirmation",
    "frozen": "run the frozen confirmation",
    "route": "blueprint",
    "v1": "draft",
    "draft": "revise",
    "v2": "draw and assemble",
    "assembled": "check final manuscript and close",
    "closed": "review complete",
}


def save(root, state, event, detail=None):
    state["history"].append(dict(at=now(), action=event, detail=detail))
    write(inside(root, STATE), state)


def init(root, topic):
    require(topic.strip(), "empty topic")
    require(not inside(root, STATE).exists(), "project already initialized")
    sample = dict(
        topic=topic,
        protocol_id="",
        data_version="",
        inputs=[],
        independent_unit="",
        primary_metric="",
        budget="",
        holdout_units=[],
        previously_seen_units=[],
        hypotheses=[
            dict(
                id="H1",
                prior_work="",
                difference="",
                test="",
                baseline="",
                falsifier="",
                ablation="",
                robustness="",
            )
        ],
    )
    for name, value in [
        (PLAN, sample),
        (DECISION, {"outcome": "", "reason": "", "claims": []}),
        (ASSETS, {"chapters": [], "assets": []}),
    ]:
        if not inside(root, name).exists():
            write(inside(root, name), value)
    state = dict(
        schema=2,
        topic=topic,
        stage=1,
        next="plan",
        history=[],
        invalidated=[],
        checkpoints={},
        tasks={},
        seen_units=[],
        opened_tests=[],
        attempts={},
    )
    save(root, state, "init")
    return state


def checkpoint(state, level, stage, checks, **extra):
    state["checkpoints"][level] = dict(checks=checks, **extra)
    state.update(
        stage=stage,
        next=NEXT[level],
        invalidated=[v for v in state["invalidated"] if v != level],
    )


def rewind(state, level, reason):
    levels = LEVELS[LEVELS.index(level) :]
    old = {k: state["checkpoints"].pop(k) for k in levels if k in state["checkpoints"]}
    if "tasks" in levels:
        state["tasks"] = {}
        state.pop("supplement", None)
        if state["attempts"]:
            state["history"].append(
                dict(at=now(), action="previous_attempts", details=state["attempts"])
            )
            state["attempts"] = {}
    if old:
        state["history"].append(
            dict(at=now(), action="superseded", reason=reason, records=old)
        )
    state["invalidated"] = list(old)
    if state["checkpoints"]:
        last = next(k for k in reversed(LEVELS) if k in state["checkpoints"])
        state.update(
            stage={
                "design": 2,
                "tasks": 3,
                "frozen": 3,
                "route": 4,
                "v1": 5,
                "draft": 5,
                "v2": 6,
                "assembled": 6,
            }[last],
            next=NEXT[last],
        )
    else:
        state.update(stage=1, next="plan")


def dirty(root, state):
    for level in LEVELS:
        if level in state["checkpoints"]:
            record = state["checkpoints"][level]
            checks = record["checks"]
            if level == "v1" and "draft" not in state["checkpoints"]:
                checks = {**checks, **record.get("initial_files", {})}
            stale = changed(root, checks)
            if stale:
                return level, stale
    return None, []


def summary(root, state):
    level, stale = dirty(root, state)
    return dict(
        stage=state["stage"],
        next=state["next"],
        checkpoints=[k for k in LEVELS if k in state["checkpoints"]],
        invalidated=state["invalidated"],
        active_runs=list(run_files(state)),
        opened_tests=state["opened_tests"],
        attempts=state["attempts"],
        stale_from=level,
        changed_files=stale,
    )


def design(root, state):
    plan = load(inside(root, PLAN))
    keys = (
        "topic",
        "protocol_id",
        "data_version",
        "independent_unit",
        "primary_metric",
        "budget",
    )
    lines = ["# " + field(plan, "topic"), ""] + [
        f"- {k}    {field(plan,k)}" for k in keys[1:]
    ]
    require(
        isinstance(plan["inputs"], list) and plan["inputs"],
        "declare data, split and code inputs",
    )
    require(plan["hypotheses"], "add at least one testable hypothesis")
    ids = set()
    for hypothesis in plan["hypotheses"]:
        key = identifier(hypothesis["id"])
        require(key not in ids, "duplicate hypothesis")
        ids.add(key)
        lines.append("\n## " + key)
        for k in (
            "prior_work",
            "difference",
            "test",
            "baseline",
            "falsifier",
            "ablation",
            "robustness",
        ):
            lines.append(f"- {k}    {field(hypothesis,k)}")
    for k in ("holdout_units", "previously_seen_units"):
        v = plan.get(k, [])
        require(
            isinstance(v, list)
            and all(isinstance(s, str) and s.strip() == s and s for s in v)
            and len(set(v)) == len(v),
            f"invalid {k}",
        )
    seen = set(state["seen_units"]) | set(plan.get("previously_seen_units", []))
    require(
        not seen.intersection(plan["holdout_units"]),
        "reserve new, unseen units or use exploratory scope",
    )
    lines.append(
        "\n独立确认单元    "
        + (", ".join(plan["holdout_units"]) or "无，仅限探索性结论")
    )
    lines.append("已查看单元    " + (", ".join(sorted(seen)) or "尚未登记"))
    lines.append("锁定的输入    " + ", ".join(plan["inputs"]))
    checks = fingerprint(root, [PLAN] + plan["inputs"])
    require(
        "design" not in state["checkpoints"]
        or checks != state["checkpoints"]["design"]["checks"],
        "same plan already active; use status",
    )
    rewind(state, "design", "plan or inputs changed")
    state.update(
        topic=plan["topic"],
        seen_units=sorted(seen),
        data_version=plan["data_version"],
        protocol_id=plan["protocol_id"],
    )
    emit(root, "docs/01_research_plan.md", "\n".join(lines) + "\n")
    checkpoint(state, "design", 2, checks)


def run_files(state):
    return {
        rid: path
        for task in state["tasks"].values()
        for rid, path in task["files"].items()
    }


def argv(args):
    cmd = args.command
    if cmd[:1] == ["--"]:
        cmd = cmd[1:]
    require(cmd and cmd[0].strip(), "provide an explicit local argv after --")
    return cmd


def experiment(root, state, args, plan):
    file = args.task
    task = runner.task_spec(root, file, plan)
    tid, phase = task["task_id"], task["phase"]
    cp = state["checkpoints"]
    if args.action == "audit":
        seen = runner.observed_delivery(root, task)
        if seen:
            state["seen_units"] = sorted(set(state["seen_units"]) | seen)
            save(root, state, "observed_external", tid)
    checks = fingerprint(root, [file] + task.get("inputs", []))
    require(
        "route" not in cp,
        "route locked; use status or audit_experiment.py for read-only review",
    )
    occupied = {v.casefold() for v in state["tasks"]} | {
        v.casefold() for v in run_files(state)
    }
    if args.action == "freeze" or tid not in state["tasks"]:
        require(tid.casefold() not in occupied, "task_id already in use")
        for r in task["runs"]:
            require(r["run_id"].casefold() not in occupied, "run_id already in use")
    require(
        set(task.get("holdout_units", plan["holdout_units"]))
        == set(plan["holdout_units"]),
        "reserved units differ from design",
    )
    task["holdout_units"] = plan["holdout_units"]
    if args.action in ("freeze", "run"):
        known = {inside(root, n) for n in task.get("inputs", []) + plan["inputs"]}
        for arg in argv(args):
            if arg.lower().endswith((".py", ".sh", ".ps1", ".r", ".m", ".jl")):
                require(
                    (root / arg).resolve() in known,
                    "declare the worker in inputs: " + arg,
                )
    if args.action == "freeze":
        require("supplement" not in state, "complete the requested supplement first")
        require(
            not inside(root, "runs/" + tid).exists(),
            "confirmation task_id already on disk",
        )
        require(
            phase == "confirm" and "frozen" not in cp and "tasks" in cp,
            "freeze one confirmation after development",
        )
        require(
            any(t["phase"] == "dev" for t in state["tasks"].values()),
            "need audited development first",
        )
        require(
            plan["primary_metric"] in task["metrics"],
            "confirmation omits primary metric",
        )
        require(
            plan["holdout_units"]
            and not set(plan["holdout_units"]) & set(state["seen_units"]),
            "need an unseen independent holdout",
        )
        require(
            all(v == "audited" for v in state["attempts"].values()),
            "resolve incomplete tasks before freeze",
        )
        require(args.reason.strip(), "freeze rationale required")
        require(
            not any(inside(root, "runs/" + e["run_id"]).exists() for e in task["runs"]),
            "cannot freeze a previously run confirmation",
        )
        checkpoint(
            state,
            "frozen",
            3,
            checks,
            command=argv(args),
            task=file,
            reason=args.reason,
        )
        return
    if phase == "confirm":
        require(
            "frozen" in cp and cp["frozen"]["task"] == file,
            "confirmation has not been frozen",
        )
        require(
            args.action == "run" and argv(args) == cp["frozen"]["command"],
            "use the frozen command",
        )
    else:
        require(
            "frozen" not in cp,
            "selection is frozen; return to design for new development",
        )
    if tid in state["tasks"]:
        previous = state["tasks"][tid]
        require(
            checks.items() <= previous["checks"].items(),
            "reuse is limited to identical task inputs",
        )
        if args.action == "run":
            require(
                previous.get("command") == argv(args),
                "different command requires a new task",
            )
        return
    require(
        not set(run_files(state)) & {r["run_id"] for r in task["runs"]}, "reused run id"
    )
    inputs = {**cp["design"]["checks"], **checks}
    if args.action == "run":
        command = argv(args)
        require(
            not inside(root, "runs/" + tid).exists() or tid in state["attempts"],
            "task directory already exists; use audit for external runs or a new ID",
        )
        if phase == "confirm":
            require(
                not set(plan["holdout_units"]) & set(state["seen_units"]),
                "confirmation already opened",
            )
            state["opened_tests"].append(
                dict(task=tid, at=now(), units=plan["holdout_units"])
            )
            state["seen_units"] = sorted(
                set(state["seen_units"]) | set(plan["holdout_units"])
            )
        state["attempts"][tid] = "running"
        state["next"] = "audit " + tid + " or inspect failures"
        save(root, state, "start", tid)
        for spec in task["runs"]:
            require(not changed(root, inputs), "task mutated frozen inputs")
            try:
                runner.run_seed(root, task, spec, command, inputs, args.retry)
            finally:
                split = inside(root, "runs/" + spec["run_id"] + "/splits.csv")
                if split.is_file():
                    # Preserve known exposure even if a command failed or used a reserved unit.
                    state["seen_units"] = sorted(
                        set(state["seen_units"]) | runner.observed(split)
                    )
                    save(root, state, "observed", spec["run_id"])
        require(not changed(root, inputs), "task mutated frozen inputs")
        runner.summarize(root, task)
    if args.action == "audit":
        state["attempts"][tid] = "running"
        save(root, state, "external_audit", tid)
    result = runner.verify(root, file, task, plan)
    if args.action == "run":
        result["command"] = command
    result["checks"].update(checks)
    state["tasks"][tid] = result
    state["attempts"][tid] = "audited"
    if phase == "dev":
        state.pop("supplement", None)
    state["seen_units"] = sorted(set(state["seen_units"]) | set(result["units"]))
    checkpoint(
        state,
        "tasks",
        3,
        {p: v for t in state["tasks"].values() for p, v in t["checks"].items()},
        deliveries={k: t["delivery_id"] for k, t in state["tasks"].items()},
    )
    if "frozen" in cp:
        state["next"] = "decide"
    else:
        state["next"] = "decide, supplement development, or freeze confirmation"


def decide(root, state, plan):
    doc = load(inside(root, DECISION))
    reason = field(doc, "reason")
    action = doc["outcome"]
    if action == "redesign":
        rewind(state, "design", reason)
        return
    if action == "supplement":
        require(
            "frozen" not in state["checkpoints"],
            "frozen or viewed holdout; redesign first",
        )
        rewind(state, "route", reason)
        state["supplement"] = dict(reason=reason, prior_tasks=list(state["tasks"]))
        state.update(stage=2, next="additional development task")
        return
    require(
        action in ("lock", "narrow"), "expected lock, narrow, supplement or redesign"
    )
    require(
        "supplement" not in state, "complete the requested supplement first or redesign"
    )
    require(
        all(v == "audited" for v in state["attempts"].values()),
        "resolve incomplete tasks or redesign",
    )
    confirm = {
        rid
        for task in state["tasks"].values()
        if task["phase"] == "confirm"
        for rid in task["files"]
    }
    require(
        "frozen" not in state["checkpoints"] or confirm,
        "incomplete confirmation; complete or redesign",
    )
    require(
        confirm or action == "narrow",
        "without confirmation only narrow/exploratory claims are possible",
    )
    used = set()
    claims = {}
    lines = ["# 研究路线与结论边界", "", action + "    " + reason, ""]
    if not confirm:
        lines.append("仅有开发或探索证据，不能宣称独立确认。")
    for c in doc["claims"]:
        key = identifier(c["id"])
        require(
            key not in claims and c["evidence"], f"duplicate or unsupported claim {key}"
        )
        require(
            c["hypothesis"] in {h["id"] for h in plan["hypotheses"]},
            "unknown hypothesis",
        )
        lines.extend(
            [
                "",
                "## " + key + "  " + field(c, "finding"),
                "独立单位    " + field(c, "unit"),
                "适用边界    " + field(c, "limits"),
            ]
        )
        positive = False
        for link in c["evidence"]:
            rid = link["run_id"]
            require(rid in run_files(state), "unaudited or outdated run: " + rid)
            s = link["stance"]
            require(s in ("supports", "contradicts", "inconclusive"), "unknown stance")
            positive |= rid in confirm and s == "supports"
            used.add(rid)
            lines.append(f"- {s}    {rid}    {field(link,'aggregation')}")
        require(c["scope"] in ("exploratory", "confirmed"), "scope required")
        require(
            c["scope"] != "confirmed" or positive,
            "confirmed claim lacks supporting confirmation",
        )
        lines.append("证据范围    " + c["scope"])
        claims[key] = c
    require(
        claims and used == set(run_files(state)),
        "include all runs, including counterevidence",
    )
    if action == "lock":
        require(
            any(c["scope"] == "confirmed" for c in claims.values()),
            "no confirmed claim; narrow instead",
        )
    rewind(state, "route", reason)
    emit(root, "docs/02_route_locked.md", "\n".join(lines) + "\n")
    checkpoint(
        state, "route", 4, fingerprint(root, [DECISION]), claims=claims, outcome=action
    )


def sheet(root, state, args, plan):
    task = runner.task_spec(root, args.task, plan)
    tid = task["task_id"]
    lines = [
        f"# 科研任务 {tid}",
        "",
        field(task, "objective"),
        "",
        f"- 方案    {task['protocol_id']}，{task['phase']}，划分 {task['split_id']}",
        f"- 数据    {task['data_version']}，独立单位 {plan['independent_unit']}",
        "- 任务文件    " + args.task,
        "- 工况    " + "、".join(task["conditions"]),
        "- 指标    " + "、".join(task["metrics"]),
        "- 核验    " + field(task, "acceptance"),
        "- 预算    " + plan["budget"],
        "- 代码及输入    " + ", ".join(plan["inputs"] + task.get("inputs", [])),
        "- 反馈单    docs/codex_feedback/" + tid + "_反馈单.md，审核栏留给审核人。",
        "",
        "## 分次交付",
        "",
    ]
    for r in task["runs"]:
        lines.append(
            f"- 种子 {r['seed']}    runs/{r['run_id']}/    manifest.json、metrics.csv、splits.csv、run.log"
        )
    lines += [
        "",
        f"交付 runs/{tid}/summary.csv，按种子复算每个工况和指标。核对独立单元分离，保留失败记录和不利结果。",
        "开发阶段不得读入保留测试集。独立确认在命令和方案冻结后运行。",
    ]
    emit(root, "docs/tasks/" + tid + ".md", "\n".join(lines) + "\n")


def manuscript_check(root, path, plan, final=False, *, allow_keepnext=False):
    mode = "final" if final else "draft"
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        str(SKILLS / "my-sci-paper/scripts/check_my_sci.py"),
        str(path),
        "--mode",
        mode,
        "--json",
        "--blueprint",
        str(
            inside(
                root,
                (
                    "docs/blueprint.v2.json"
                    if final or path.name == "draft.v2.md"
                    else "docs/blueprint.v1.json"
                ),
            )
        ),
    ]
    if final:
        cmd.append("--strict")
        if allow_keepnext:
            cmd.append("--allow-keepnext")
    for option in ("min_refs", "abs_min", "abs_max", "body_min", "body_max", "recent_years", "min_recent_ratio"):
        if option in plan.get("journal", {}):
            cmd.extend(["--" + option.replace("_", "-"), str(plan["journal"][option])])
    files = []
    for option in ("references", "equations"):
        name = f"docs/{option}.json"
        if inside(root, name).exists() and (
            option != "equations" or path.suffix == ".docx"
        ):
            cmd.extend(["--" + option, str(inside(root, name))])
            files.append(name)
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8")
    require(result.stdout, result.stderr or "no audit report")
    report = json.loads(result.stdout)
    emit(root, "docs/audit/" + path.name + ".json", report)
    require(result.returncode == 0, f"{path.name}: {report.get('blockers',report)}")
    return files


def papers(root, state, args, plan):
    cp = state["checkpoints"]
    claims = cp["route"]["claims"]
    action = args.action
    if action in ("blueprint", "revise"):
        initial = action == "blueprint"
        v = 1 if initial else 2
        spec = load(inside(root, ASSETS))
        require(
            isinstance(spec["chapters"], list) and len(spec["chapters"]) == 5,
            "supply five chapter plans",
        )
        previous = None if initial else load(inside(root, "docs/blueprint.v1.json"))
        if previous is not None and "figure_style" in previous:
            spec.setdefault("figure_style", previous["figure_style"])
        assets = blueprint.validate_assets(root, spec, claims)
        draft = None if initial else read(inside(root, args.source))
        order = blueprint.order_assets(assets, draft)
        current = blueprint.number(spec, assets, order, v)
        paths = [f"docs/blueprint.v{v}.json"]
        for a in assets.values():
            if a["kind"] in ("result", "table", "mixed"):
                paths += [a["source"], a["script"]]
            if a["kind"] in ("result", "table"):
                paths.append(a["file"])
        blueprint.publish(root, current, claims, run_files(state), previous)
        if initial:
            rewind(state, "v1", "new blueprint")
            checkpoint(
                state,
                "v1",
                5,
                fingerprint(root, paths[:1]),
                initial_files=fingerprint(root, paths[1:] + [ASSETS]),
            )
            return
        paths.extend(
            [
                ASSETS,
                args.source,
                "evidence.csv",
                "docs/04_codex_flowchart_brief.md",
                "docs/03_paper_blueprint.md",
            ]
        )
        text = blueprint.render(root, draft, current)
        emit(root, "manuscript/draft.v2.md", text)
        manuscript_check(root, inside(root, "manuscript/draft.v2.md"), plan)
        rewind(state, "v2", "updated post-draft review")
        checkpoint(
            state,
            "v2",
            6,
            fingerprint(root, paths + ["manuscript/draft.v2.md"]),
            source=args.source,
        )
        return
    if action == "draft":
        current = load(inside(root, "docs/blueprint.v1.json"))
        blueprint.validate_assets(root, current, claims)
        text = blueprint.render(root, read(inside(root, args.source)), current)
        emit(root, "manuscript/draft.v1.md", text)
        manuscript_check(root, inside(root, "manuscript/draft.v1.md"), plan)
        rewind(state, "draft", "updated first draft")
        checkpoint(state, "draft", 5, fingerprint(root, ["manuscript/draft.v1.md"]))
        return
    current = load(inside(root, "docs/blueprint.v2.json"))
    assets = blueprint.validate_assets(root, current, claims, final=True)
    if action == "assemble":
        paths = [a["file"] for a in assets.values()]
        source = read(inside(root, cp["v2"]["source"]))
        output = "manuscript/assembled.md"
        emit(root, output, blueprint.render(root, source, current, True))
        paths.append(output)
        if args.word:
            from word_assets import fill

            output = "manuscript/assembled.docx"
            require(
                inside(root, args.word) != inside(root, output),
                "choose a separate Word draft",
            )
            blob = fill(root, inside(root, args.word), current, args.width_mm, source)
            emit(root, output, blob)
            paths.extend([args.word, output])
        rewind(state, "assembled", "rendered revised figures")
        checkpoint(state, "assembled", 6, fingerprint(root, paths), output=output)
        return
    path = inside(root, cp["assembled"]["output"])
    allow_keepnext = args.allow_keepnext and path.suffix == ".docx"
    files = manuscript_check(
        root, path, plan, final=True, allow_keepnext=allow_keepnext
    )
    require(args.review.strip(), "record visual checks and any remaining limitations")
    require(not args.ppt_ids or args.pptx, "provide --pptx with --ppt-ids")
    ppt_map = []
    if args.pptx:
        keys = [key for key, a in assets.items() if a["kind"] != "table"]
        selected = args.ppt_ids or keys
        require(
            selected
            and len(set(selected)) == len(selected)
            and set(selected) <= set(keys),
            "PPT IDs must be unique figure IDs in v2",
        )
        for i, k in enumerate(selected, 1):
            ppt_map.append(
                dict(
                    page=i,
                    id=k,
                    figure=assets[k]["number"],
                    title=assets[k]["title_zh"],
                )
            )
        cmd = [
            sys.executable,
            str(SKILLS / "sci-method-figures/scripts/check_pptx.py"),
            str(inside(root, args.pptx)),
            "--pages",
            str(len(selected)),
            "--strict-style",
        ]
        result = subprocess.run(cmd, capture_output=True, encoding="utf-8")
        emit(
            root,
            "docs/audit/pptx.json",
            dict(json.loads(result.stdout), expected_order=ppt_map),
        )
        require(not result.returncode, "PPT check failed: see docs/audit/pptx.json")
        files.extend([args.pptx, "docs/audit/pptx.json"])
    files.append("docs/audit/" + path.name + ".json")
    checkpoint(
        state,
        "closed",
        6,
        fingerprint(root, files),
        review=args.review,
        format=path.suffix,
        allow_keepnext=allow_keepnext,
        ppt_map=ppt_map,
    )


def execute(root, args):
    action = args.action
    if action == "init":
        return summary(root, init(root, args.topic))
    state = load(inside(root, STATE))
    require(state.get("schema") == 2, "unrecognized state schema")
    cp = state["checkpoints"]
    if action == "status":
        report = summary(root, state)
        if report["stale_from"]:
            report["next"] = "rebuild from " + report["stale_from"]
        return report
    if action == "plan":
        design(root, state)
    else:
        levels = {
            "task": "design",
            "run": "design",
            "freeze": "tasks",
            "audit": "design",
            "decide": "tasks",
            "blueprint": "route",
            "draft": "v1",
            "revise": "draft",
            "assemble": "v2",
            "close": "assembled",
        }
        if (
            action == "decide"
            and load(inside(root, DECISION)).get("outcome") == "redesign"
        ):
            levels["decide"] = "design"
        level = levels[action]
        require(level in cp, f"needs {level}, next: {state['next']}")
        bad, paths = dirty(root, state)
        if bad:
            # A change in the experimental record always takes precedence over a later writing step.
            if bad in ("design", "tasks", "frozen"):
                rewind(state, "design", f"inputs or evidence changed: {paths}")
                save(root, state, "invalidated", paths)
                raise ValueError(
                    f"{bad} invalidated: {paths}; review plan and use fresh run IDs"
                )
            require(
                LEVELS.index(bad) > LEVELS.index(level),
                f"stale {bad}: {paths}; rebuild that checkpoint",
            )
        plan = load(inside(root, PLAN))
        if action in ("run", "freeze", "audit"):
            try:
                experiment(root, state, args, plan)
            except BaseException as exc:
                for k, v in state["attempts"].items():
                    if v == "running":
                        state["attempts"][k] = "failed"
                        state["next"] = (
                            "review exposed units and redesign"
                            if "frozen" in cp
                            else "inspect logs and retry or redesign"
                        )
                save(root, state, "stopped", str(exc))
                raise
        elif action == "task":
            sheet(root, state, args, plan)
        elif action == "decide":
            decide(root, state, plan)
        else:
            papers(root, state, args, plan)
    save(root, state, action)
    return summary(root, state)


@contextmanager
def lock(root):
    # OS advisory lock releases on exit, including interpreter termination.
    with inside(root, ".sci-pipeline.lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init").add_argument("--topic", required=True)
    for name in ("plan", "decide", "blueprint", "status"):
        actions.add_parser(name)
    for name in ("task", "run", "freeze", "audit"):
        p = actions.add_parser(name)
        p.add_argument("--task", required=True)
        if name == "freeze":
            p.add_argument("--reason", required=True)
        if name == "run":
            p.add_argument("--retry", action="store_true")
        if name in ("run", "freeze"):
            p.add_argument("command", nargs=argparse.REMAINDER)
    for name in ("draft", "revise"):
        actions.add_parser(name).add_argument(
            "--source", default="manuscript/source.md"
        )
    p = actions.add_parser("assemble")
    p.add_argument("--word")
    p.add_argument("--width-mm", type=float, default=158)
    p = actions.add_parser("close")
    p.add_argument("--review", required=True)
    p.add_argument(
        "--allow-keepnext",
        action="store_true",
        help="allow reviewed Word figure/table keepNext settings in this strict audit",
    )
    p.add_argument("--pptx")
    p.add_argument(
        "--ppt-ids", nargs="+", help="ordered v2 figure IDs included in this deck"
    )
    args = parser.parse_args()
    root = args.project.resolve()
    try:
        if args.action == "init":
            root.mkdir(parents=True, exist_ok=True)
        if args.action == "status":
            result = execute(root, args)
        else:
            with lock(root):
                result = execute(root, args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result.get("stale_from") else 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ImportError,
        csv.Error,
        zipfile.BadZipFile,
    ) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
