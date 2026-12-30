#!/usr/bin/env python3
"""Automated pre-audit script for Codex task deliveries and 7-section feedback sheets.

Zero external dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

if __package__:
    from .audit_experiment import audit_experiment, file_digest, valid_id
else:
    from audit_experiment import audit_experiment, file_digest, valid_id


REQUIRED_SECTION_PATTERNS = [
    (1, "基本信息与变更概览", re.compile(r"^##\s*1[\.、\s]", re.M)),
    (2, "任务单逐条要求自检表", re.compile(r"^##\s*2[\.、\s]", re.M)),
    (3, "接口、Schema与数据结构变更契约", re.compile(r"^##\s*3[\.、\s]", re.M)),
    (4, "算法口径与安全红线核验", re.compile(r"^##\s*4[\.、\s]", re.M)),
    (5, "实测验证证据", re.compile(r"^##\s*5[\.、\s]", re.M)),
    (6, "已知限制、设计取舍与待审核风险点", re.compile(r"^##\s*6[\.、\s]", re.M)),
    (7, "架构师审核结论", re.compile(r"^##\s*7[\.、\s]", re.M)),
]


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 180) -> dict[str, Any]:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "cmd": " ".join(cmd),
            "returncode": proc.returncode,
            "stdout": proc.stdout.rstrip(),
            "stderr": proc.stderr.strip(),
            "duration_s": round(time.monotonic() - start, 2),
        }
    except subprocess.TimeoutExpired:
        return {
            "cmd": " ".join(cmd),
            "returncode": -1,
            "stdout": "",
            "stderr": f"Command timed out after {timeout}s",
            "duration_s": round(time.monotonic() - start, 2),
        }
    except FileNotFoundError as exc:
        return {
            "cmd": " ".join(cmd),
            "returncode": -2,
            "stdout": "",
            "stderr": str(exc),
            "duration_s": round(time.monotonic() - start, 2),
        }


def detect_source_dir(repo: Path) -> Path:
    candidates = [
        repo / "source",
        repo / "src",
        repo,
    ]
    for c in candidates:
        if c.is_dir() and ((c / "tests").is_dir() or (c / "static").is_dir()):
            return c
    return repo


def audit_git(repo: Path) -> dict[str, Any]:
    if not (repo / ".git").exists():
        return {"is_git_repo": False}

    branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo)
    head = run_cmd(["git", "log", "-1", "--oneline"], repo)
    status = run_cmd(["git", "-c", "core.quotepath=false", "status", "--porcelain", "-uall"], repo)
    diff_check = run_cmd(["git", "-c", "core.safecrlf=false", "diff", "--check", "--", "."], repo)
    staged = run_cmd(["git", "-c", "core.safecrlf=false", "diff", "--cached", "--check", "--", "."], repo)

    lines = [ln for ln in status["stdout"].splitlines() if ln.strip()]
    modified, untracked, deleted, other = [], [], [], []
    for ln in lines:
        code = ln[:2]
        path_str = ln[3:].strip().strip('"')
        if code == "??":
            untracked.append(path_str)
        elif "D" in code:
            deleted.append(path_str)
        elif "M" in code or "A" in code or "R" in code:
            modified.append(path_str)
        else:
            other.append(path_str)

    return {
        "is_git_repo": True,
        "branch": branch["stdout"],
        "head": head["stdout"],
        "dirty_total": len(lines),
        "modified_count": len(modified),
        "untracked_count": len(untracked),
        "deleted_count": len(deleted),
        "modified_sample": modified[:20],
        "untracked_sample": untracked[:20],
        "dirty_paths": modified + untracked,
        "diff_check_ok": all(c["returncode"] == 0 for c in (diff_check, staged, status)),
        "diff_check_output": "\n".join(c["stdout"] or c["stderr"] for c in (diff_check, staged, status)
                                         if c["returncode"] != 0)[:600],
    }


def extract_section(text: str, sec_num: int) -> str:
    start_pat = re.compile(rf"^##\s*{sec_num}[\.、\s].*$", re.M)
    m = start_pat.search(text)
    if not m:
        return ""
    next_pat = re.compile(rf"^##\s*{sec_num + 1}[\.、\s].*$", re.M)
    m_next = next_pat.search(text, m.end())
    end = m_next.start() if m_next else len(text)
    return text[m.end() : end].strip()


def parse_review(section: str) -> tuple[str, str]:
    """Treat legacy rejections conservatively. Never infer approval from prose."""
    if re.search(r"不通过|未通过|打回|驳回|拒绝|退回|否决", section):
        return "rejected", ""
    fields = {}
    for line in section.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"(review_decision|delivery_id):[ \t]*(\S+)", line.strip())
        if not match or match[1] in fields:
            return "invalid", ""
        fields[match[1]] = match[2]
    decision = fields.get("review_decision")
    if decision not in ("approved", "pending", "rejected"):
        return "invalid", ""
    return decision, fields.get("delivery_id", "")


def audit_feedback(repo: Path, task_id: str, experiment_id: str | None = None) -> dict[str, Any]:
    fb_dir = repo / "docs" / "codex_feedback"
    task_upper = task_id.upper()
    task_lower = task_id.lower()

    result: dict[str, Any] = {
        "feedback_dir_exists": fb_dir.is_dir(),
        "expected_file": str(fb_dir / f"{task_id}_反馈单.md"),
        "exists": False,
        "related_files": [],
        "related_screenshots": [],
        "missing_sections": [],
        "section4_checked": 0,
        "section4_unchecked": 0,
        "section5_code_blocks": 0,
        "section7_status": "missing",
        "delivery_id": None,
        "files": {},
        "broken_links": [],
        "valid_links": [],
        "blockers": [],
    }

    if fb_dir.is_dir():
        for p in sorted(fb_dir.iterdir()):
            name_low = p.name.lower()
            if name_low.startswith(f"{task_lower}_") or name_low.startswith(f"{task_lower}-") or name_low == f"{task_lower}.md":
                result["related_files"].append(p.name)
                if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                    result["related_screenshots"].append(str(p))

    candidates = [
        fb_dir / f"{task_id}_反馈单.md",
        fb_dir / f"{task_upper}_反馈单.md",
    ]
    fb_file = next((c for c in candidates if c.is_file()), None)
    if fb_file is None:
        result["blockers"].append(f"缺少反馈单文件：{task_id}_反馈单.md（但检测到关联文件：{result['related_files']}）")
        return result

    result["exists"] = True
    result["expected_file"] = str(fb_file)
    try:
        fb_file.resolve().relative_to(repo.resolve())
        text = fb_file.read_text(encoding="utf-8-sig")
        result["size_bytes"] = fb_file.stat().st_size
    except (OSError, RuntimeError, ValueError) as exc:
        result["blockers"].append(f"反馈单读取失败 ({exc})")
        return result

    # Fenced command examples cannot supply the actual review fields or headings.
    masked = re.sub(r"(?ms)^(\x60{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", lambda m: " " * len(m[0]), text)
    for num, label, pat in REQUIRED_SECTION_PATTERNS:
        if not pat.search(masked):
            result["missing_sections"].append(f"第{num}节({label})")

    if result["missing_sections"]:
        result["blockers"].append("反馈单缺少必填章节：" + "、".join(result["missing_sections"]))

    headings = list(re.finditer(r"^##[ \t]*(\d+)[.、 \t].*$", masked, re.M))
    if [m[1] for m in headings] != list("1234567"):
        result["blockers"].append("第 1 至 7 节须按顺序且各出现一次")
        return result
    for section in (1, 2, 3, 6):
        if not text[headings[section - 1].end():headings[section].start()].strip():
            result["blockers"].append(f"第 {section} 节为空")
    sec4 = extract_section(masked, 4)
    result["section4_checked"] = len(re.findall(r"-\s*\[[xX]\]", sec4))
    result["section4_unchecked"] = len(re.findall(r"-\s*\[\s\]", sec4))
    if not result["section4_checked"]:
        result["blockers"].append("第4节没有已核验事项")
    if result["section4_unchecked"] > 0:
        result["blockers"].append(f"第4节存在 {result['section4_unchecked']} 项未勾选的红线核验项")

    sec5 = text[headings[4].end():headings[5].start()]
    blocks = re.findall(r"(?ms)^(\x60{3,}|~{3,})[^\n]*\n(.*?)^\1[ \t]*$", sec5)
    result["section5_code_blocks"] = sum(bool(body.strip()) for _, body in blocks)
    if result["section5_code_blocks"] == 0:
        result["blockers"].append("第5节缺少实测验证命令代码块")

    revision = text[:headings[6].start()]
    if re.search(r"<(?:TASK_ID|编号|要求|完成、失败或未验证|日志或运行 ID|运行的真实命令|退出码、关键输出和对应证据路径)>", revision):
        result["blockers"].append("反馈单含未替换的模板字段")
    decision, reviewed_id = parse_review(text[headings[6].end():])
    if re.search(r"不通过|未通过|打回|驳回|拒绝|退回|否决", headings[6][0]):
        decision = "rejected"
    files = result["files"]
    for raw in re.findall(r"^delivery_file:[ \t]*(.+)$", masked[:headings[6].start()], re.M):
        try:
            material = (repo / raw.strip()).resolve()
            name = material.relative_to(repo.resolve()).as_posix()
            if Path(raw.strip()).anchor or material == fb_file.resolve():
                raise ValueError("use a project-relative path to the delivered file")
            files[name] = file_digest(material)
        except (ValueError, OSError, RuntimeError) as exc:
            result["blockers"].append(f"无效交付文件 {raw} ({exc})")
    payload = json.dumps([task_id, revision, files, experiment_id], sort_keys=True).encode("utf-8")
    fingerprint = hashlib.sha256(payload).hexdigest()
    result["delivery_id"] = fingerprint
    if decision == "approved":
        if not (files or experiment_id):
            decision = "invalid"
            result["blockers"].append("未声明交付文件或有效实验任务，无法绑定审核版本")
        elif reviewed_id != fingerprint:
            decision = "stale"
            result["blockers"].append("审核版本与当前交付内容不匹配，需重新审核")
    if decision in ("rejected", "invalid"):
        result["blockers"].append("第7节审核未通过或结论无效。请使用独立 review_decision 字段")
    result["section7_status"] = decision

    # Check relative markdown links (strip fenced & inline code first)
    cleaned = re.sub(r"`[^`]+`", "", masked)
    link_re = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
    for raw_target in link_re.findall(cleaned):
        target = raw_target.strip().split("#")[0]
        if not target or target.startswith(("http://", "https://", "mailto:", "file://")):
            continue
        if "/" not in target and not re.search(r"\.(md|png|jpg|jpeg|webp|py|js|cjs|json|txt|csv|pdf|docx)$", target, re.I):
            continue
        resolved = (fb_file.parent / target).resolve()
        if resolved.exists():
            result["valid_links"].append(target)
        else:
            result["broken_links"].append(target)

    if result["broken_links"]:
        result["blockers"].append("反馈单存在失效引用链接：" + ", ".join(result["broken_links"]))

    return result


def audit_release_manifest(source_dir: Path, git_info: dict[str, Any], repo: Path) -> dict[str, Any]:
    manifest_file = source_dir / "tools" / "release_files.txt"
    if not manifest_file.is_file():
        return {"checked": False, "reason": "tools/release_files.txt not found"}

    entries = {
        ln.strip().replace("\\", "/")
        for ln in manifest_file.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    }

    try:
        rel_source = source_dir.relative_to(repo).as_posix()
    except ValueError:
        rel_source = ""

    missing_from_manifest: list[str] = []
    for raw_path in git_info.get("dirty_paths", []):
        norm = raw_path.replace("\\", "/")
        if rel_source not in ("", "."):
            if not norm.startswith(rel_source + "/"):
                continue
            sub = norm[len(rel_source) + 1 :]
        else:
            sub = norm
        if Path(sub).suffix.lower() in {".py", ".js", ".css", ".cjs", ".html"}:
            if sub not in entries:
                missing_from_manifest.append(sub)

    return {
        "checked": True,
        "manifest_entries": len(entries),
        "missing_from_manifest": sorted(set(missing_from_manifest)),
    }


def audit_js_syntax(source_dir: Path, task_id: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    if not node_bin:
        return {"ran": False, "reason": "node not found in PATH"}

    files: list[Path] = []
    static_dir = source_dir / "static"
    if static_dir.is_dir():
        files.extend(sorted(static_dir.glob("*.js")))
    tests_dir = source_dir / "tests"
    if tests_dir.is_dir():
        files.extend(sorted(tests_dir.glob(f"test_{task_id.lower()}*.cjs")))

    failures = []
    for f in files:
        res = run_cmd([node_bin, "--check", str(f)], source_dir, timeout=20)
        if res["returncode"] != 0:
            failures.append({"file": str(f.relative_to(source_dir)), "error": res["stderr"][:400]})

    return {
        "ran": True,
        "checked_count": len(files),
        "failed_count": len(failures),
        "failures": failures,
    }


def resolve_python_for_pytest(repo: Path, source_dir: Path, explicit: str | None) -> str:
    if explicit:
        return explicit
    candidates: list[Path] = [
        source_dir / ".venv" / "Scripts" / "python.exe",
        repo / ".venv" / "Scripts" / "python.exe",
        source_dir / ".venv" / "bin" / "python",
        repo / ".venv" / "bin" / "python",
    ]
    candidates.append(Path(sys.executable))

    seen: set[str] = set()
    for c in candidates:
        key = str(c).lower()
        if key in seen or not c.is_file():
            continue
        seen.add(key)
        probe = run_cmd([str(c), "-c", "import pytest"], source_dir, timeout=15)
        if probe["returncode"] == 0:
            return str(c)
    return sys.executable


def audit_pytest(repo: Path, source_dir: Path, task_id: str, python_exe: str | None) -> dict[str, Any]:
    tests_dir = source_dir / "tests"
    if not tests_dir.is_dir():
        return {"ran": False, "reason": "tests/ directory not found"}

    test_files = sorted(tests_dir.glob(f"test_{task_id.lower()}*.py"))
    if not test_files:
        return {"ran": False, "reason": f"No tests matching tests/test_{task_id.lower()}*.py"}

    py = resolve_python_for_pytest(repo, source_dir, python_exe)
    rel_tests = [str(p.relative_to(source_dir)) for p in test_files]
    basetemp = Path(tempfile.mkdtemp(prefix="codex-audit-pytest-"))
    env_backup = dict(os.environ)
    try:
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.environ["PYTHONUTF8"] = "1"
        os.environ["OMP_NUM_THREADS"] = "1"
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        res = run_cmd(
            [py, "-m", "pytest", "-q", f"--basetemp={basetemp / 'run'}", *rel_tests],
            source_dir,
            timeout=240,
        )
    finally:
        os.environ.clear()
        os.environ.update(env_backup)
        shutil.rmtree(basetemp, ignore_errors=True)

    tail = "\n".join(res["stdout"].splitlines()[-8:])
    return {
        "ran": True,
        "python": py,
        "test_files": rel_tests,
        "returncode": res["returncode"],
        "passed": res["returncode"] == 0,
        "duration_s": res["duration_s"],
        "summary_tail": tail,
        "stderr_tail": res["stderr"][-400:] if res["stderr"] else "",
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Codex 交付自动化预检报告（任务 `{report['task']}`）",
        "",
        f"- **仓库路径**：`{report['repo']}`",
        f"- **源码目录**：`{report['source_dir']}`",
        f"- **综合预检结论**：**{report['verdict']}**",
        f"- **交付版本**：{report['delivery_id']}",
        f"- **允许放行**：{report['approved']}",
        "",
    ]

    if report["blockers"]:
        lines.append("## 阻断项（需先处理）")
        for b in report["blockers"]:
            lines.append(f"- [阻断] {b}")
        lines.append("")

    experiment = report.get("experiment")
    if experiment:
        lines.extend(["## 实验记录复核", f"- 已完成运行 {experiment['run_ids']}",
                      f"- 汇总复算通过 {experiment['passed']}", ""])

    g = report["git"]
    if g.get("is_git_repo"):
        lines.extend([
            "## 1. Git 状态体检",
            f"- 分支：`{g['branch']}` | 基线：`{g['head']}`",
            f"- 工作区变动：共 {g['dirty_total']} 项（修改 {g['modified_count']} / 新增未跟踪 {g['untracked_count']} / 删除 {g['deleted_count']}）",
            f"- `git diff --check`：{'通过 (0)' if g['diff_check_ok'] else '失败（存在尾随空白或冲突标记）'}",
            "",
        ])

    fb = report["feedback"]
    missing_sec_txt = (
        "（文件不存在，未检查）"
        if not fb["exists"]
        else (", ".join(fb["missing_sections"]) if fb["missing_sections"] else "无（1~7 节齐全）")
    )
    lines.extend([
        "## 2. 七节反馈单核验",
        f"- 反馈单文件：`{fb['expected_file']}`（{'已存在' if fb['exists'] else '缺失！'}）",
        f"- 关联文件：{', '.join(fb['related_files']) if fb['related_files'] else '无'}",
        f"- 缺失章节：{missing_sec_txt}",
        f"- 第 4 节红线勾选：已勾 {fb['section4_checked']} 项 / 未勾 {fb['section4_unchecked']} 项",
        f"- 第 5 节实测代码块：{fb['section5_code_blocks']} 个",
        f"- 第 7 节架构师审核状态：`{fb['section7_status']}`",
        f"- 失效引用链接：{', '.join(fb['broken_links']) if fb['broken_links'] else '无'}",
        "",
    ])

    rm = report["release_manifest"]
    if rm.get("checked"):
        missing = rm["missing_from_manifest"]
        lines.extend([
            "## 3. 发布清单（release_files.txt）检查",
            f"- 清单总条目：{rm['manifest_entries']}",
            f"- 未登记的新增/变更源码或静态文件：{', '.join(missing) if missing else '无（全部已登记）'}",
            "",
        ])

    js = report.get("js_syntax")
    if js and js.get("ran"):
        lines.extend([
            "## 4. JS / CJS 语法校验",
            f"- 校验文件数：{js['checked_count']} | 失败数：{js['failed_count']}",
        ])
        for f in js["failures"]:
            lines.append(f"  - 失败 `{f['file']}`：{f['error']}")
        lines.append("")

    pt = report.get("pytest")
    if pt:
        lines.append("## 5. Pytest 任务专项复测")
        if pt.get("ran"):
            lines.append(f"- 测试文件：{', '.join(pt['test_files'])}")
            lines.append(f"- 结果：{'通过' if pt['passed'] else '失败'}（退出码 {pt['returncode']}，耗时 {pt['duration_s']}s）")
            lines.append("```text")
            lines.append(pt["summary_tail"] or pt["stderr_tail"])
            lines.append("```")
        else:
            lines.append(f"- 未执行：{pt.get('reason')}")
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Automated pre-audit for Codex delivery.")
    parser.add_argument("--repo", required=True, help="Repository root path")
    parser.add_argument("--task", required=True, help="Task ID, e.g., D1, D2, M1, V8")
    parser.add_argument("--plan", type=Path, help="Also audit the scientific task JSON in this project")
    parser.add_argument("--require-approval", action="store_true", help="Require a version-matched approved review")
    parser.add_argument("--python", default=None, help="Optional Python executable for pytest")
    parser.add_argument("--run-js", action="store_true", help="Run node --check on static/*.js and task *.cjs")
    parser.add_argument("--run-pytest", action="store_true", help="Run pytest on tests/test_<task>*.py")
    parser.add_argument("--json", action="store_true", help="Output raw JSON instead of Markdown")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    if not valid_id(args.task) or not repo.is_dir():
        parser.error("Provide an existing repository and a 1-80 character task ID using letters, digits, _ or -")
    source_dir = detect_source_dir(repo)

    git_info = audit_git(repo)
    experiment = audit_experiment(repo, args.plan) if args.plan else None
    fb_info = audit_feedback(repo, args.task, experiment["delivery_id"] if experiment else None)
    rm_info = {"checked": False} if experiment else audit_release_manifest(source_dir, git_info, repo)
    js_info = audit_js_syntax(source_dir, args.task) if args.run_js else {"ran": False}
    pt_info = audit_pytest(repo, source_dir, args.task, args.python) if args.run_pytest else None

    blockers = list(fb_info.get("blockers", []))
    if experiment:
        blockers.extend(experiment["blockers"])
        if experiment["task_id"] != args.task:
            blockers.append("实验计划 task_id 与反馈单任务号不匹配")
    if args.require_approval and fb_info["section7_status"] != "approved":
        blockers.append("缺少当前交付版本的正式批准")
    if git_info.get("is_git_repo") and not git_info.get("diff_check_ok", True):
        blockers.append("git diff --check 未通过（存在尾随空白或冲突标记）")
    if rm_info.get("checked") and rm_info.get("missing_from_manifest"):
        blockers.append(
            f"release_files.txt 漏登 {len(rm_info['missing_from_manifest'])} 个源码/静态/测试文件："
            + ", ".join(rm_info["missing_from_manifest"][:8])
        )
    if args.run_js and not js_info.get("checked_count"):
        blockers.append("请求的 JS 语法检查未执行或无匹配文件")
    if js_info.get("ran") and js_info.get("failed_count", 0) > 0:
        blockers.append(f"JS 语法校验失败 {js_info['failed_count']} 个文件")
    if args.run_pytest and not pt_info.get("ran"):
        blockers.append(f"请求的 pytest 专项测试未执行（{pt_info['reason']}）")
    if pt_info and pt_info.get("ran") and not pt_info.get("passed"):
        blockers.append(f"Pytest 专项测试失败（退出码 {pt_info['returncode']}）")

    approved = not blockers and fb_info["section7_status"] == "approved"
    verdict = "预检通过，审核待定"
    if approved:
        verdict = "预检通过，当前交付版本已获批准"
    elif blockers:
        verdict = f"发现 {len(blockers)} 项阻断/待补齐问题"

    report = {
        "repo": str(repo),
        "source_dir": str(source_dir),
        "task": args.task,
        "delivery_id": fb_info["delivery_id"],
        "approved": approved,
        "experiment": experiment,
        "verdict": verdict,
        "blockers": blockers,
        "git": git_info,
        "feedback": fb_info,
        "release_manifest": rm_info,
        "js_syntax": js_info,
        "pytest": pt_info,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report))

    return 0 if not blockers else 1


if __name__ == "__main__":
    raise SystemExit(main())
