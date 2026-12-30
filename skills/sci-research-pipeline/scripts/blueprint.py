"""Stable figure/table positions, evidence ledger and two-pass manuscript assembly."""

import csv
import io
import re
from collections import Counter

from project import emit, field, identifier, inside, read, require

FIGURES = ("method", "protocol", "apparatus", "mixed", "result")
TOKEN = re.compile(r"\[\[(FIG|TAB|REF):([a-zA-Z0-9_-]+)\]\]")


def label(asset, en=False):
    if asset["kind"] == "table":
        prefix = "Table" if en else "表"
    else:
        prefix = "Fig." if en else "图"
    return f"{prefix} {asset['number']}"


def validate_assets(root, plan, claims, final=False):
    if "figure_style" in plan:
        field(plan, "figure_style")
    assets = {}
    files = set()
    for a in plan["assets"]:
        key = identifier(a["id"])
        require(
            key.casefold() not in {v.casefold() for v in assets}, f"duplicate id {key}"
        )
        require(a["kind"] in (*FIGURES, "table"), f"unknown kind for {key}")
        for k in ("section", "title_zh", "title_en", "question", "source", "file"):
            field(a, k)
        path = inside(root, a["file"])
        require(path not in files, f"duplicate output {path}")
        require(not re.search(r"[\n<>]", a["file"]), "invalid manuscript file name")
        files.add(path)
        if final or a["kind"] in ("result", "table"):
            require(
                path.is_file() and path.stat().st_size,
                f"missing or empty asset {key} {path}",
            )
        require(
            isinstance(a.get("claims"), list)
            and a["claims"]
            and set(a["claims"]) <= set(claims),
            f"missing/unknown claim on {key}",
        )
        if a["kind"] in ("result", "table", "mixed"):
            for name in [a["source"], field(a, "script")]:
                material = inside(root, name)
                require(
                    material.is_file() and material.stat().st_size,
                    f"missing or empty source or script {name}",
                )
        assets[key] = a
    return assets


def order_assets(assets, draft):
    if draft is None:
        return list(assets)
    require(
        not re.search(r"\[\[(?:FIG|TAB|REF)\b", TOKEN.sub("", draft)),
        "malformed reference or slot",
    )
    refs, slots = [], Counter()
    for m in TOKEN.finditer(draft):
        token, key = m.groups()
        require(key in assets, f"unplanned reference {key}")
        if token == "REF":
            if key not in refs:
                refs.append(key)
            continue
        require(
            (token == "TAB") == (assets[key]["kind"] == "table"),
            f"wrong slot kind {key}",
        )
        line = draft[draft.rfind("\n", 0, m.start()) + 1 :].splitlines()[0]
        require(line.strip() == m[0], f"slot must stand alone: {key}")
        slots[key] += 1
    for key in assets:
        require(
            slots[key] == 1 and key in refs,
            f"{key} needs one slot and at least one reference",
        )
    return refs


def number(plan, assets, order, version):
    counts = Counter()
    for k in order:
        a = assets[k]
        series = "tables" if a["kind"] == "table" else "figures"
        counts[series] += 1
        counts[a["kind"]] += 1
        a["number"] = counts[series]
    return {
        **plan,
        "assets": [assets[k] for k in order],
        "version": version,
        "counts": dict(counts),
    }


def evidence(root, plan, claims, runs):
    dst = io.StringIO(newline="")
    writer = csv.writer(dst)
    writer.writerow(
        (
            "claim_id",
            "finding",
            "stance",
            "unit",
            "run_id",
            "metrics_file",
            "aggregation",
            "asset_id",
            "kind",
            "section",
            "number",
            "source",
            "file",
            "title_zh",
            "title_en",
            "scope",
            "limits",
            "blueprint",
        )
    )
    for claim_id, c in claims.items():
        matches = [a for a in plan["assets"] if claim_id in a["claims"]] or [{}]
        for link in c["evidence"]:
            rid = link["run_id"]
            for a in matches:
                writer.writerow(
                    [
                        claim_id,
                        c["finding"],
                        link["stance"],
                        c["unit"],
                        rid,
                        runs[rid],
                        link["aggregation"],
                        a.get("id"),
                        a.get("kind"),
                        a.get("section"),
                        a.get("number"),
                        a.get("source"),
                        a.get("file"),
                        a.get("title_zh"),
                        a.get("title_en"),
                        c["scope"],
                        c["limits"],
                        plan["version"],
                    ]
                )
    emit(root, "evidence.csv", dst.getvalue())


def publish(root, plan, claims, runs, previous=None):
    v = plan["version"]
    lines = [
        f"# 图表蓝图 v{v}",
        "",
        " · ".join(f"{k} {n}" for k, n in plan["counts"].items()),
        "",
    ]
    terms = plan.get("terms", {})
    require(
        isinstance(terms, dict),
        "terms should map each symbol or abbreviation to a definition",
    )
    glossary = (
        ["## 术语与符号", ""]
        + [f"- {key}    {field(terms,key)}" for key in terms]
        + [""]
        if terms
        else []
    )
    lines += [
        f"{i}. {field(s,'title')}    {field(s,'purpose')}"
        for i, s in enumerate(plan["chapters"], 1)
    ]
    if "figure_style" in plan:
        glossary += ["## 本稿绘图约定", "", field(plan, "figure_style"), ""]
    lines += [""] + glossary
    lines += [
        "",
        "|编号|稳定 ID|首引小节|中英文标题|读者问题|论断|来源|",
        "|---|---|---|---|---|---|---|",
    ]
    briefs = ["# 定稿框图任务单", ""] + glossary
    for a in plan["assets"]:
        lines.append(
            "|"
            + "|".join(
                str(s).replace("|", r"\|").replace("\n", " ")
                for s in [
                    label(a),
                    a["id"],
                    a["section"],
                    a["title_zh"] + " / " + a["title_en"],
                    a["question"],
                    ", ".join(a["claims"]),
                    a["source"],
                ]
            )
            + "|"
        )
        if previous is not None and a["kind"] not in ("result", "table"):
            briefs += [
                f"## {label(a)}  {a['title_zh']} / {a['title_en']}",
                "",
                f"- 章节 {a['section']}，图位 [[FIG:{a['id']}]]，回答“{a['question']}”",
                f"- 绘图要求与面板关系    {field(a,'brief')}",
                f"- 素材及来源    {a['source']}",
                f"- 插图文件    {a['file']}，以独立图注嵌入，保留子图标题。",
                "- 依据 sci-method-figures 绘制，核对组图理由、标注与证据。保持本稿映射，按需一图一页转为可编辑 PPT。",
                "",
            ]
    if previous is not None:
        before = {a["id"]: a for a in previous["assets"]}
        after = {a["id"]: a for a in plan["assets"]}
        lines += ["", "## 初稿后复核", "", field(plan, "review"), ""]
        for key in sorted(before.keys() | after.keys()):
            old, new = before.get(key), after.get(key)
            action = (
                "新增"
                if not old
                else "移除" if not new else "保留" if old == new else "变更"
            )
            lines.append(
                f"- {key}    {label(old) if old else '—'} → {label(new) if new else '—'}    {action}"
            )
        emit(root, "docs/04_codex_flowchart_brief.md", "\n".join(briefs))
    emit(root, f"docs/blueprint.v{v}.json", plan)
    emit(root, "docs/03_paper_blueprint.md", "\n".join(lines) + "\n")
    evidence(root, plan, claims, runs)


def table_csv(path):
    data = list(csv.reader(io.StringIO(read(path))))
    require(
        len(data) > 1 and len(data[0]) and all(len(r) == len(data[0]) for r in data),
        f"nonrectangular or empty table {path}",
    )

    def row(r):
        return (
            "| "
            + " | ".join(x.replace("|", r"\|").replace("\n", " ") for x in r)
            + " |"
        )

    return "\n".join([row(data[0]), row(["---"] * len(data[0])), *map(row, data[1:])])


def render(root, draft, plan, final=False):
    """Compile project-root Markdown into manuscript/. Keep annotated source unchanged."""
    assets = {a["id"]: a for a in plan["assets"]}
    require(
        order_assets(assets, draft) == list(assets),
        "first mentions changed; review the blueprint",
    )

    def replace(m):
        token, key = m.groups()
        a = assets[key]
        if token == "REF":
            return label(a)
        caption = f"{label(a)}  {a['title_zh']}\n\n{label(a, True)}  {a['title_en']}"
        if token == "TAB":
            return caption + "\n\n" + table_csv(inside(root, a["file"]))
        body = m[0]
        if final or a["kind"] == "result":
            path = inside(root, a["file"])
            require(path.is_file() and path.stat().st_size, f"missing figure {key}")
            body = f"![{key}](<../{path.relative_to(root).as_posix()}>)"
        return body + "\n\n" + caption

    return TOKEN.sub(replace, draft)
