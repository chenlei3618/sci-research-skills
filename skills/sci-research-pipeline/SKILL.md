---
name: sci-research-pipeline
description: >-
  End-to-end 6-stage SCI research & paper orchestrator tailored to the author's
  Antigravity + Codex workflow: (1) topic & experiment/innovation planning,
  (2) task sheet generation & local/Codex experiment execution, (3) result-driven
  innovation decision gate, (4) full paper & figure/table blueprint before writing,
  (5) 5-chapter manuscript drafting via my-sci-paper with flowchart placeholders
  and Codex diagram briefs, and (6) final flowchart integration, native MathType
  Word assembly, and automated audit.
---

# 个人 SCI 科研全流程总控编排器（sci-research-pipeline）

本技能把「课题立项 → 试验运行与创新点迭代 → 图表总蓝图 → 五章初稿 → 框图精绘交接 → 终稿整合验收」串成一条有状态、可断点续接的 6 阶段流水线，自动协同 `my-sci-paper`、`codex-architect-loop` 与 `sci-method-figures`。

> **核心原则**：不画大饼、不跳步；每个阶段都有明确落盘产物和放行门禁，随时可从任意阶段切入。

---

## 阶段 1｜课题立项、创新点与试验方案设计
- **输入**：研究课题、目标期刊档次（如中科院一区/二区）、已有数据/试验台/基础代码。
- **动作**：
  1. 聚焦 **1–2 个硬核创新点**（拒绝多模块缝合），明确技术路线与物理/算法机理。
  2. 设计四类试验矩阵（主对比基线、消融实验、鲁棒性/跨工况泛化、机制/统计检验），规定防数据泄漏划分与统一结构化输出（`results_summary.json`/`.csv`）。
- **产物**：在项目目录写入 `docs/01_research_plan.md`（并按需复制 [SCI_AGENTS.md](./templates/SCI_AGENTS.md) 到项目根目录改名 `AGENTS.md`）。
- **放行条件**：用户确认创新点与试验矩阵。

## 阶段 2｜出实验任务单 → 本地写代码运行 → 回收结果
- **动作**：
  1. 调用 `codex-architect-loop` 模式 A，把试验方案拆成标准化任务单（含数据路径、防泄漏规则、600 DPI 实跑结果图脚本、结构化指标导出及 7 节反馈单要求）。
  2. 给出可直接复制给 Codex 的派发指令（或按用户要求由 Antigravity 直接在本地写代码并实跑）。
- **产物**：`docs/codex_exp_task.md` + 本地实跑脚本、真实结果 CSV/JSON、600 DPI 实跑结果图与反馈单。

## 阶段 3｜基于真实结果的「创新点与路线决策门」（可循环）
- **动作**：
  1. 读取真实运行结果（不听口头汇报，必查实跑指标与配对检验）。
  2. 客观评估：主对比是否拉开差距？消融是否证明每个模块有效？是否存在数据泄漏或捷径？
- **分支决策**：
  - **未达预期 / 有硬伤** → 给出调整创新点或补小实验方案，出增量任务单回到 **阶段 2**；
  - **结果过硬、路线彻底定案** → 锁定故事线，写入 `docs/02_route_locked.md`，放行进入 **阶段 4**。

## 阶段 4｜全篇五章结构与图表总蓝图（动笔前先锁死！）
- **动作**：在写正文之前，结合已锁定的路线与实跑数据，一次性规划全篇内容并落盘 `docs/03_paper_blueprint.md`，必须明确列出：
  1. **五章细纲**（按个人五章习惯：题目/300–400 字摘要/关键词 → 1 引言故事线与文献脉络 → 2 研究方法纯通用框架 → 3 试验介绍全部具体条件与参数 → 4 结果与讨论 → 5 总结 → ≥30 篇真实文献）。
  2. **全篇图表总清单（三类分开编号排位）**：
     - **流程框图清单**（确定需要几张、放置第几章第几节、中英文图题、核心回答的问题 — 标注 `[待 Codex 精绘]`）；
     - **实跑结果图清单**（确定需要几张、对应本地哪份脚本与真实数据文件、放置章节与中英文图题）；
     - **核心数据表清单**（确定需要几张三线表、对应哪份 CSV、放置章节与中英文表题）。
- **放行条件**：用户确认图表数量、章节排位与标题。

## 阶段 5｜调用 `my-sci-paper` 生成完整初稿 + 输出给 Codex 的框图指令
- **动作**：
  1. 严格按 `docs/03_paper_blueprint.md` 调用 **`my-sci-paper`** 撰写完整五章初稿（含 300–400 字五步摘要、国际 SCI 期刊语境零学位论文腔、≥30 篇核实真实文献按 `[1]..[N]` 严格递增、2/3 章严格解耦、全部实跑 600 DPI 结果图与三线表直接嵌入）。
  2. 对清单中的流程框图，在 Word/Markdown 对应位置保留规范图位与中英文图题（标 `[待插入最终框图｜图 X]`），先通过原生 MathType 转换与 `check_my_sci.py` 质检。
  3. **正文内容定案后**，参考 `sci-method-figures` 规范，为最终确认需要的每一张流程框图，生成一份**可直接发给 Codex 的自包含框图任务单**（列出每张图的数据对象、公式、真实素材路径与目标文件名），交由 Codex + `sci-method-figures` 精绘。
- **产物**：`<论文名>_五章初稿_MathType版.docx` + `docs/04_codex_flowchart_brief.md`。

## 阶段 6｜回收定稿框图 → 一键整合终稿 + 全项质检通关
- **触发**：用户告知框图已画好（并给出图片路径或放进约定目录）。
- **动作**：
  1. 检查新画框图的分辨率、文字清晰度及与正文符号/图号的一致性（如有 PPTX 同步运行 `sci-method-figures/scripts/check_pptx.py` 验收）。
  2. 调用 **`my-sci-paper`** 将全部定稿框图一键替换进对应图位，移除 `[待插入最终框图]` 占位，重新运行本机 Word COM + `MTCommand_TeXToggle` 确保全部公式为原生可编辑 `Equation.DSMT4` MathType 对象。
  3. 运行 `my-sci-paper/scripts/check_my_sci.py` 必须达到 **0 阻断、0 警告**（摘要 300–400 字、五章齐全、≥30 篇真实顺序文献、第 2 章零参数泄漏、原生 MathType、零乱码、零黑点、零全角空格方框、零学位论文腔）。
- **产物**：另存最终洁净投稿版 `<论文名>_终稿_MathType版.docx`（绝不覆盖初稿与原稿）。
