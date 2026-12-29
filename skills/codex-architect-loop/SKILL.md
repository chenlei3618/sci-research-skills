---
name: codex-architect-loop
description: >-
  Use this skill whenever the user asks Antigravity to act as Architect/Reviewer
  working with Codex: generating standardized Codex task sheets, running automated
  audits on Codex deliveries and 7-section feedback sheets (e.g. D1/D2/V1..V8/M1),
  filling Section 7 architect review conclusions, or drafting copy-pasteable prompts
  for the next Codex round.
---

# Codex Architect Loop（标准化派单与一键自动验收闭环）

本技能将「Antigravity 规划/审核 ↔ Codex 写代码/交反馈单」的重复人工操作自动化，分为 **模式 A（标准化派单）** 与 **模式 B（一键自动验收）**。

## 何时触发
- 用户提到：生成 Codex 任务单、派发下一单、检查/验收 Codex 反馈单、审核 `D1`/`D2`/`V*`/`M*` 结果、或启用 `codex-architect-loop`。

---

## 模式 A：标准化派发任务单（自动防漏）

当用户要求生成或派发新的 Codex 任务单时：
1. 先检查目标仓库当前 `git status`、最新提交哈希（基线）、现有任务单与 `AGENTS.md`（若存在）。
2. 在 `docs/` 下生成或更新标准化任务单 `.md`，必须包含：
   - **调研基线**（当前 HEAD hash 与分支）
   - **交付边界与禁止越界项**
   - **逐条可验收条目**（带明确编号，如 `D3.1`、`D3.2`）
   - **强制验证要求**（Python 单测、JS 语法/浏览器测试、截图路径、发布清单更新）
   - **强制 7 节反馈单路径**：`docs/codex_feedback/<TASK_ID>_反馈单.md`（明确规定第 1~6 节由 Codex 填写，第 7 节留空）
3. 输出完成后，**必须在回复末尾提供一段带代码块的「可直接复制给 Codex 的派发指令」**，让用户一键粘贴即可开跑，无需自己组织提示词。

---

## 模式 B：一键自动扫描与验收 Codex 交付（核心自动化）

当用户说「验收 `<TASK_ID>`」或「检查 Codex 交付」时，**不要先凭肉眼翻一堆文件**，严格按以下 4 步自动执行：

### 第 1 步：运行自动化预检脚本
立即调用本技能自带脚本 [audit_codex_delivery.py](./scripts/audit_codex_delivery.py) 对目标仓库和任务编号做全自动体检：

```powershell
python "<SKILL_DIR>/scripts/audit_codex_delivery.py" --repo "<REPO_PATH>" --task "<TASK_ID>" --run-js --run-pytest
```

- 若任务涉及独立虚拟环境或指定 Python，可加 `--python "<PYTHON_EXE>"`；若只做静态与文档快速初筛，可省略 `--run-pytest`。
- 脚本会自动输出：
  1. Git 分支、基线、脏文件统计与 `git diff --check` 空白/冲突符检查；
  2. `docs/codex_feedback/<TASK_ID>_反馈单.md` 是否存在、7 个必填章节是否齐全、红线复选框是否全勾、命令证据块是否存在、文内链接的截图/文档是否真实落盘；
  3. 是否存在“有代码/测试/截图但漏交反馈单”的孤儿交付告警；
  4. `static/*.js` 与任务相关 `tests/test_<task>*.cjs` 的 `node --check` 语法校验结果；
  5. 新增源码/静态资源是否已登记进 `tools/release_files.txt`（若项目含该清单）；
  6. 任务对应 `tests/test_<task>*.py` 的实跑 `pytest` 结果与退出码。

### 第 2 步：针对性深度复核（只查高风险点）
根据预检报告，补充 3 项人工/多模态级复核：
1. **读反馈单正文**：重点审阅第 2 节（逐条自检表）、第 4 节（算法/安全红线）、第 6 节（已知限制与未验证项）。
2. **看实测截图**：若存在 `docs/codex_feedback/<TASK_ID>_*.png`，必须用 `read_file` 查看图片，核对界面有无重叠、截断、乱码或状态异常。
3. **抽查核心变更代码**：对照 `git status` / 反馈单改动清单，抽查关键逻辑边界与安全红线。

### 第 3 步：判定结论并自动回填第 7 节
- **若存在阻断项**（如漏交反馈单、缺关键章节、`node --check` 或 `pytest` 失败、新静态文件漏登 `release_files.txt`、红线违背）：
  - 判定为 **「打回整改」**，明确列出 P0/P1 问题清单与文件定位。
  - 若反馈单已存在且用户允许写回，可将打回意见写入第 7 节。
- **若全部通过**：
  - 判定为 **「通过并放行下一任务」**。
  - 自动将结构化审核意见（代码抽查结论 + 独立复测数据 + 放行建议 + `git commit` 提醒）回填到 `docs/codex_feedback/<TASK_ID>_反馈单.md` 的第 7 节。

### 第 4 步：附带「给 Codex 的下一轮一键复制指令」
回复末尾**必须**附上代码块形式的精准指令：
- 若**打回**：给出让 Codex 逐条修复并更新反馈单的完整提示词；
- 若**通过**：给出让 Codex 执行 `git commit`（可选）并直接开启下一任务单（如 `D3`）的完整提示词。
