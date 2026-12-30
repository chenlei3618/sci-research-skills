# SCI Research Skills · V2.0.3

为工科论文组织从课题设计、本地试验到写作交付的四个 Skill。日常只需调用 **sci-research-pipeline**。已有稿件只改图、只写作或只验收任务时可以单独调用相应技能。

> 我想研究多测点信号融合能否改善旋转机械相邻故障等级的早期识别。调用 sci-research-pipeline，在本项目里查相关工作，提出可证伪的技术路线，安排基线、消融和跨工况验证。出任务单后在已授权的本地环境写代码并运行。根据开发结果决定保留、补试验、收窄或调整路线。独立确认前先冻结方案。路线确定后先排五章图表，再写初稿，读完初稿重新定框图数量。最后精绘、交付可编辑 PPT，并由写作技能合稿。给出运行证据、未核实内容和待审核反馈单。

## 从课题到稿件

| 阶段 | 关键问题 | 可复核的产物 |
|---|---|---|
| 1 课题与方案 | 哪些创新点能被试验推翻，什么才是独立重复 | `docs/01_research_plan.md` 和输入版本 |
| 2 派单与本地运行 | 怎样公平比较，各工况和种子是否跑齐 | `docs/tasks/`、`runs/`、环境、命令、划分与日志 |
| 3 路线决策 | 哪些结果支持主张，哪些只支持限定结论 | `docs/02_route_locked.md` 和已查看单元记录 |
| 4 图表蓝图 v1 | 每一张图表回答什么问题，在哪一节首次出现 | `docs/03_paper_blueprint.md`、`evidence.csv`、真实结果图表 |
| 5 完整初稿与蓝图 v2 | 能否删并重复图，哪些算子需要单独解释 | `manuscript/draft.v1.md`、`draft.v2.md`、编号对照、`docs/04_codex_flowchart_brief.md` |
| 6 精绘与合稿 | 插图、页次、正文、数字、公式和文献是否一致 | `manuscript/assembled.md` 或另存的 DOCX、按需求制作的 PPTX、`docs/audit/` |

项目使用 `research_state.json` 断点续接。实验输入、运行证据和稿件分阶段记录文件摘要。更换一张方法图可直接重新合稿，已审的数据或代码变化则返回前面环节。保留失败记录和阴性结果。用过的测试集不能重新作为独立确认依据。

### 四个技能的分工

- [总控](skills/sci-research-pipeline/SKILL.md)负责六阶段顺序、状态、方案、运行、路线决策与跨阶段交接。详见[可操作的命令与 JSON 示例](skills/sci-research-pipeline/references/workflow.md)。
- [任务与验收](skills/codex-architect-loop/SKILL.md)分别处理科研和软件任务。提供[实验任务模板](skills/codex-architect-loop/templates/research_task.json)、[实验记录规范](skills/codex-architect-loop/references/research.md)与[七节反馈单](skills/codex-architect-loop/templates/feedback.md)。
- [写作](skills/my-sci-paper/SKILL.md)负责五章稿件、初稿后复核、图文整合、引文和公式。详见[文献及公式记录](skills/my-sci-paper/references/audit.md)。
- [绘图](skills/sci-method-figures/SKILL.md)负责[按研究主题选图](skills/sci-method-figures/references/figure-selection.md)、[真实数据绘图](skills/sci-method-figures/references/result-figures.md)和[单页可编辑 PPT](skills/sci-method-figures/references/editable-ppt.md)。保留实测场景、数据对象、分支公式和真实效果，使用加粗 Times New Roman 与下置图题。

智能体读取文献、写项目代码、解释结果、编写正文和制作图件。命令行工具管理记录、运行指明的程序、复算、重排编号与回填，无法单独判断科学创新性或图件是否表达准确。

### V2.0.2 绘图更新

同一篇保持图例、系列与符号一致，换论文时再看数据结构与版面。结果图白底，数据元素可多色。总体框图可按功能分区。设备照可以标序号配清单，也可用短文本框、引线或细节放大。合图先解释面板之间的关系，重复的参数、指标和无关波形不拼入主图。

参考[构图与风格选择](skills/sci-method-figures/references/design-choices.md)。有多个同样合适的候选时，可用 `choose_style.py` 按论文和用途可复现地选一项。已有定稿直接复用。总控可用可选文本字段 `figure_style` 将本稿约定传给二次蓝图与任务单。

## 本地试用

Python 3.10+ 可运行总控、安装器与离线审计。可直接从本仓库试用，无需先安装。Word 合稿另需 python-docx，示例绘图依赖列在 [requirements.txt](requirements.txt)。本地科研代码使用其自己的项目环境。

~~~powershell
python -X utf8 skills/sci-research-pipeline/scripts/pipeline.py --help
python -X utf8 -m unittest discover -s tests -v
~~~

想单独验证实验审计时，选择一个新的演示目录。演示均为合成数据。

~~~powershell
python -X utf8 skills/codex-architect-loop/scripts/demo_experiment.py --repo ./demo-local
python -X utf8 skills/codex-architect-loop/scripts/audit_experiment.py --repo ./demo-local --plan tasks/DEMO.json --json
~~~

### 安装与恢复

在本仓库运行以下命令。先预览新增、替换和将移除的文件。正式安装只切换对应的技能目录，按批次备份。恢复时使用同一目标和安装输出的备份 ID。省略目标将同时涉及 Codex 与 Antigravity。

~~~powershell
python -X utf8 installer.py --target codex --dry-run
python -X utf8 installer.py --target codex
python -X utf8 installer.py --target codex --restore <备份ID> --dry-run
python -X utf8 installer.py --target codex --restore <备份ID>
~~~

可选 `--target antigravity`、`--target both` 或 `--target project --project-dir "D:/Research/MyPaper"`。项目目录应已存在。也可在 PowerShell 运行 `powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target codex -DryRun` 或在 Bash 运行 `bash install.sh --target codex --dry-run`。实际安装后开启新会话。

| 目标 | 路径 |
|---|---|
| Codex | `~/.codex/skills/` |
| Antigravity | `~/.gemini/config/skills/` |
| 单项目 | `<项目>/.agents/skills/` |

备份与 `skills` 同级，位于 `.sci-skill-backups/<备份ID>/`。同名目录内的本地定制需先对照差异。按需将[项目模板](skills/sci-research-pipeline/templates/SCI_AGENTS.md)中的项目参数并入原有约定。

## 旧项目接入与质量边界

1. 保留历史原稿、原图和代码。旧项目可独立使用写作、绘图和检查工具。需要接入总控时初始化状态，补录原始数据、版本和已查看单元。无法追溯的旧结果不能虚构运行记录。
2. 原先简写图位可在初稿检查中按蓝图识别，自动回填使用稳定 ID。正文使用 `[[REF:flow]]`，独立一段用 `[[FIG:flow]]` 或 `[[TAB:scores]]`。五类图共用图号，表另编号。
3. 已有独立稿件快速体检可用 `--mode quick`，初稿检查用 `--mode draft`，终稿交付前用 `--mode final --strict`。自动质检默认核查：中文摘要首句直接以“针对……”切入（300–400 字）、第 1–5 章正文篇幅（默认 7,500–13,500 汉字，对应英文约 4,500–8,000 词，支持 `--body-min`/`--body-max` 按目标期刊调整）、近 5 年参考文献占比 ≥ 50%、DOCX 多余空回车段落与独立公式误用表格排版；同时 DOCX、Markdown 和 TXT 统一检查全角空格、可疑数学字符与孤立组合符（Unicode NFC 比对等价拼写，原稿保持不变）。逐条文献核验和 Word 逐式核验需要真实记录。确认图表与题注需要同页时，单稿质检和总控 `close` 均可加 `--allow-keepnext`，只免除该次 Word 分页提示。Word 回填基于与 v2 同步的 DOCX 初稿，保留原稿。MathType 转换与编辑性需在具备条件的环境核实。PPT 静态程序核对页面结构和显式样式，仍需目检。
4. 交付反馈单第七节初始为 `review_decision: pending`。预检后审核人核对文件与实验结果。批准必须绑定当前交付摘要。使用 `--require-approval` 单独验证。审核流程与安装、提交、推送彼此分开。

[MIT License](LICENSE)
