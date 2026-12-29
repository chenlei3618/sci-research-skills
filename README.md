# SCI Research Skills (`sci-research-skills`)

> 一套面向工程/工科科研场景的 **端到端 SCI 研究与论文写作 Agent Skill 套件**（支持 **Antigravity + Codex** 双智能体协同，也兼容各类支持 `SKILL.md` 的 AI 编程助手）。
>
> *An end-to-end 6-stage SCI engineering research & manuscript writing Agent Skill suite for Antigravity, Codex, and SKILL.md-compatible coding agents.*

---

## 一、这套 Skill 能做什么？

把一篇 SCI 论文从「定课题」到「出 Word/MathType 终稿」的完整过程拆为 **6 个可落盘、可回退、可自动质检的阶段**：

```text
[阶段 1] 课题 → 确定创新点、技术路线与试验方案 (docs/01_research_plan.md)
   ↓
[阶段 2] 拆出标准化任务单 → 写本地代码并实跑，结果落盘 JSON/CSV
   ↓
[阶段 3] 结果驱动决策闸门 → 达标则锁定路线；不达标则调整创新点回退阶段 2
   ↓
[阶段 4] 先定全篇图表蓝图 → 锁定章节、流程框图数、结果图数、表格数与标题 (docs/03_paper_blueprint.md)
   ↓
[阶段 5] 调用写作 Skill 生成五章完整初稿 → 实画 600 DPI 结果图 + 框图留规范占位 + 输出框图任务简报
   ↓
[阶段 6] 流程框图画好后回传 → 一键替换占位图 + 全量原生 MathType 转换 + 自动质检通过后交付终稿 .docx
```

### 推荐双智能体分工（扬长避短）
- **Antigravity（架构师 / 审稿人 / 写作总控）**：科研方案规划、任务单派发与自动验收、论文图表蓝图、五章正文撰写、600 DPI 实跑结果图脚本、原生 MathType Word 合稿与自动质检。
- **Codex（算法实现 / 高密度框图专家）**：重型本地实验脚本编写与运行、基于 `sci-method-figures` 的高信息密度方法流程框图与单页可编辑 PPTX 绘制。

---

## 二、包含的 4 个 Skill

| 目录 | 名称 | 核心功能 | 附带脚本 / 模板 |
| :--- | :--- | :--- | :--- |
| `skills/sci-research-pipeline` | **总控流水线** | 串联 6 阶段闸门，管好试验方案、路线锁定、图表蓝图与初稿/合稿交接 | `templates/SCI_AGENTS.md`（可复制到论文仓库作为 `AGENTS.md`） |
| `skills/my-sci-paper` | **五章写作与质检** | 300–400 字五步摘要、≥30 篇顺排真实参考文献、第 2/3 章严格隔离、600 DPI 实跑图、去学位论文腔/去乱码/去黑点/去方框、Word/MathType 交付 | `scripts/check_my_sci.py`、`references/figure_style_guide.md` |
| `skills/sci-method-figures` | **方法流程框图** | 规划框图类型与数量、拆解数据对象/运算/连线、生成或审校单页可编辑 PPTX 框图 | `scripts/check_pptx.py`、`references/editable-ppt.md`、`references/figure-selection.md` |
| `skills/codex-architect-loop` | **任务单与验收闭环** | 标准化派发 Codex 任务单，一键扫描 Git/7 节反馈单/JS/pytest 并回填审核意见 | `scripts/audit_codex_delivery.py` |

---

## 三、别人下载后能直接用吗？（环境要求说明）

**可以，核心功能开箱即用；部分高级本地能力按需装依赖。** 拆开来看非常清楚：

| 功能模块 | 跨平台支持 | 额外依赖 | 说明 |
| :--- | :--- | :--- | :--- |
| **所有 Skill 规则与工作流提示**（4 个 `SKILL.md`） | Windows / macOS / Linux | **无（零依赖）** | 下载放到对应工具的 `skills/` 目录立即生效 |
| **Markdown 稿件自动质检**（`check_my_sci.py`） | Windows / macOS / Linux | Python 3.9+（仅标准库） | 检查摘要字数、五章结构、参考文献顺排、第 2 章参数泄漏、论文腔/乱码 |
| **PPTX 框图可编辑性检查**（`check_pptx.py`） | Windows / macOS / Linux | Python 3.9+（仅标准库） | 检查是否为整张粘贴图、文本/矢量元素是否可编辑 |
| **Codex 交付自动预检**（`audit_codex_delivery.py`） | Windows / macOS / Linux | Python 3.9+ + Git（可选 pytest/node） | 自动扫描仓库状态、反馈单结构与测试 |
| **Word `.docx` 自动质检**（`check_my_sci.py`） | Windows / macOS / Linux | `pip install python-docx` | 额外检查原生 MathType 数量、图表前 `keepNext` 黑点、全角空格方框 |
| **600 DPI 实跑结果图脚本** | Windows / macOS / Linux | `matplotlib`、`numpy`、`pandas` | 读取本地真实数据自动生成顶刊风格结果图 |
| **自动转原生 MathType 公式**（`MTCommand_TeXToggle`） | **仅 Windows** | Microsoft Word + MathType + `pywin32` | 无 MathType 时仍可输出标准 LaTeX / Markdown / Word 稿件，仅跳过 OLE 自动转换 |

---

## 四、快速安装（10 秒搞定）

### 方式 1：克隆仓库后运行一键安装脚本（推荐）

#### Windows (PowerShell)
```powershell
git clone https://github.com/chenlei3618/sci-research-skills.git
cd sci-research-skills

# 默认同时安装到 Antigravity (~/.gemini/config/skills) 和 Codex (~/.codex/skills)
.\install.ps1

# 也可以只装到其中某一个工具，或安装到单个论文项目下：
# .\install.ps1 -Target antigravity
# .\install.ps1 -Target codex
# .\install.ps1 -Target project -ProjectDir "D:\path\to\your-paper-repo"
```

#### macOS / Linux (Bash)
```bash
git clone https://github.com/chenlei3618/sci-research-skills.git
cd sci-research-skills
chmod +x install.sh

# 默认同时安装到 Antigravity 和 Codex
./install.sh

# 可选参数：--target antigravity | codex | both | project
# ./install.sh --target project --project-dir /path/to/your-paper-repo
```

### 方式 2：手动复制（不想跑脚本时）
直接把本仓库 `skills/` 下的 4 个文件夹复制到对应目录即可：
- **Antigravity 全局**：`~/.gemini/config/skills/`（Windows 为 `C:\Users\<用户名>\.gemini\config\skills\`）
- **Codex 全局**：`~/.codex/skills/`（Windows 为 `C:\Users\<用户名>\.codex\skills\`）
- **单项目级**：`<你的论文项目根目录>/.agents/skills/`

### 方式 3：安装可选 Python 依赖（如需检查 `.docx` 和画 600 DPI 图）
```bash
pip install -r requirements.txt
```
> 若在 Windows 上需要自动将 LaTeX 转为 Word 原生可编辑 MathType (`Equation.DSMT4`)，请额外安装 `pip install pywin32` 并确保本机已安装 Microsoft Word 与 MathType 插件。

### 可选：在具体论文仓库启用 `AGENTS.md`
将 `skills/sci-research-pipeline/templates/SCI_AGENTS.md` 复制到你的论文项目根目录并重命名为 `AGENTS.md`，即可让 Antigravity 与 Codex 自动共享同一套五章写作与排版红线。

---

## 五、6 阶段实战提示词模板（直接复制使用）

### 阶段 1：定创新点与试验方案
```text
调用 sci-research-pipeline 进入阶段 1：我的课题是【填写课题】，现有数据/试验台情况是【填写情况】。
请先帮我收敛 1-2 个不缝合的核心创新点、技术路线和主对比/消融/鲁棒性试验矩阵，产出 docs/01_research_plan.md。
```

### 阶段 2：生成 Codex 实验任务单
```text
按 docs/01_research_plan.md 调用 codex-architect-loop 出第一轮 Codex 实验任务单，
要求本地运行并将所有核心指标落盘为 results_summary.json。
```

### 阶段 3：结果决策闸门（调路线或锁定路线）
```text
这是本轮实跑结果【贴路径或指标】，按 sci-research-pipeline 阶段 3 帮我判断是否需要调整创新点；
若已达标，请锁定最终技术路线并更新 docs/02_route_decision.md。
```

### 阶段 4：先定全篇论文与图表蓝图
```text
技术路线已锁定，进入阶段 4：请产出 docs/03_paper_blueprint.md，
明确五章细纲、流程框图数量、结果图数量、表格数量、所在章节与中英文标题，我确认后再写正文。
```

### 阶段 5：按蓝图写完整初稿（结果图实画 + 框图留占位）
```text
蓝图确认通过，进入阶段 5：调用 my-sci-paper 严格按 docs/03_paper_blueprint.md 写出五章完整初稿，
实跑结果图用 Python 600 DPI 脚本生成并嵌入，方法流程框图先留 [待插入最终框图｜图 X] 占位符，
同时输出给 Codex (sci-method-figures) 的各张流程框图任务简报。
```

### 阶段 6：框图画完后一键合稿 + 终审交付
```text
Codex 已经完成所有流程框图，路径分别是【列出图片路径】。
进入阶段 6：调用 my-sci-paper 将所有占位符替换为终版框图，核对正文与框图符号一致，
重新转全量原生 MathType 并跑通 check_my_sci.py（0 阻断 0 告警），另存为终稿 .docx。
```

---

## 六、常用自动质检命令

```bash
# 1. 自动质检 SCI 论文稿件（支持 .md / .txt / .docx）
python skills/my-sci-paper/scripts/check_my_sci.py "path/to/manuscript.docx"

# 2. 检查流程框图 PPTX 是否真可编辑（防止整图粘贴假可编辑）
python skills/sci-method-figures/scripts/check_pptx.py "path/to/fig1.pptx" --pages 1

# 3. 自动预检 Codex 仓库交付与 7 节反馈单
python skills/codex-architect-loop/scripts/audit_codex_delivery.py --repo "path/to/repo" --task "T1" --run-pytest
```

---

## 七、自定义与二次修改

这套规范默认贴合工科 5 章结构（引言 / 方法 / 试验介绍 / 结果与讨论 / 总结）与中文 300–400 字摘要习惯。如果你所在学科习惯不同，只需修改以下 3 处文本即可完全定制为你自己的版本：
1. 章节结构与摘要要求：`skills/my-sci-paper/SKILL.md`
2. 质检阈值（摘要字数、最少参考文献数、禁词表）：`skills/my-sci-paper/scripts/check_my_sci.py`
3. 仓库全局红线模板：`skills/sci-research-pipeline/templates/SCI_AGENTS.md`

---

## License

MIT License — 详见 [LICENSE](./LICENSE)。
