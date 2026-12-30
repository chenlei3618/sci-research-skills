# 六阶段操作指南

在安装目录以外选择论文项目根目录。四个技能应保持同级。下文是 PowerShell 示例，从技能仓库根目录执行。`$P` 指向已有或新建的论文项目。JSON 和 CSV 用 UTF-8，所有清单内的文件使用相对于项目根的路径。ID 限 1–80 个英文字母、数字、横线或下划线，以字母或数字开头。不同任务、运行和素材用不同 ID，不靠大小写区分。

## 一　建项与恢复

~~~powershell
$Pipe = (Resolve-Path "./skills/sci-research-pipeline/scripts/pipeline.py").Path
$P = "D:/Research/MyPaper"
python -X utf8 $Pipe --project $P init --topic "多测点振动能否改善相邻故障等级识别"
python -X utf8 $Pipe --project $P status
~~~

`init` 只建立状态和缺少的输入模板。已有 `research_state.json` 时使用 `status`。状态不等于文件仍有效。`stale_from` 非空时查看 `changed_files`，从最早受影响环节重做，旧生成文档保存在同目录 `.history`。运行期间仅允许一个写入者。`status` 只读。状态和审计 JSON 中的证据摘要用于识别变更，仍需保留源文件及独立备份。

编辑 `docs/plan.json`。不要把下表的解释当作已核实的事实。

| 字段 | 填法 |
|---|---|
| topic、protocol_id、data_version | 课题、方案号、数据版本。变更划分或定义时给出新版本 |
| inputs | 非空文件列表。登记原始数据或带逐文件校验值的清单、独立单位分配方案等。项目专用代码可随任务另行登记 |
| independent_unit、primary_metric、budget | 独立单位、主指标名称、已授权的资源与停止条件。记录指标方向及实际意义阈值 |
| holdout_units、previously_seen_units | 最终确认单元 ID 列表与以往已经接触的 ID 列表。无保留集填 `[]`，只做探索性研究 |
| hypotheses | 每项包含 id、prior_work、difference、test、baseline、falsifier、ablation、robustness。先明确支持和反驳的标准 |
| journal | 可选。`{"abs_min":300,"abs_max":400,"min_refs":30}` 表示个人五章习惯。按实际期刊调整 |

原始数据的独立性、近重复、划分前后顺序、归一化范围及代码是否实际使用规定数据需要另查。大文件清单需要实验代码核对其内容和当前文件。脚本只能感知已登记的输入。

## 二　开发与审计

~~~powershell
python -X utf8 $Pipe --project $P plan
python -X utf8 $Pipe --project $P task --task tasks/T1.json
python -X utf8 $Pipe --project $P run --task tasks/T1.json -- python src/evaluate.py --config configs/candidate.json
~~~

`plan` 后，先按[任务 JSON 模板](../../codex-architect-loop/templates/research_task.json)编制 `tasks/T1.json`，生成任务单，再实现并审阅任务代码。入口、依赖实现、配置文件等都要在方案或任务的 `inputs` 中登记。执行工作目录是 `$P`。只会运行调用者在 `--` 后明确传入的本地命令。命令与日志会保留，避免写入口令。

运行程序读取 `SCI_SEED`、`SCI_PHASE`、`SCI_TASK_ID`、`SCI_RUN_ID`，按[实验记录规范](../../codex-architect-loop/references/research.md)向 `SCI_RUN_DIR` 写 `metrics.csv` 和 `splits.csv`。保留预测、特征、日志和复算脚本。每个种子都要覆盖任务定义的全部工况与指标。程序自动生成 `runs/<运行号>/manifest.json` 和 `runs/<任务号>/summary.csv`。同单各次运行使用相同划分。将独立验证折分成不同任务。

| 情形 | 处置 |
|---|---|
| 开发命令异常中断 | 先查 `run.log` 和 manifest，确认无旧进程。输入和命令未变时，在 `run` 后加 `--retry`。复用已完成运行，失败目录另存 `runs/.attempts` |
| 合作者交回完整开发任务 | `audit --task tasks/T1.json` 复算并登记，保留其独立任务号。交付失败时已识别的划分单元仍登记为已看 |
| 只读复审，不改状态 | 独立运行 `audit_experiment.py --repo <项目> --plan tasks/T1.json --json`。锁定路线后也适用 |
| 输入或已审结果变了 | 恢复正确原件或回到方案，使用新任务、运行号。记录失效原因，禁止覆盖原结果 |

## 三　选路线与独立确认

开发阶段按方案对照候选模型与基线。若无需独立确认，可直接走 `narrow`。确认前准备 `tasks/C1.json`，`phase` 为 `confirm`，使用新 ID，包含主指标和预设的全部主要比较。每轮只有一个独立确认任务，比较多个方法时在同批脚本与任务中预先展开条件或指标。

~~~powershell
python -X utf8 $Pipe --project $P freeze --task tasks/C1.json --reason "记录开发结果、入选理由和预设判定界限" -- python src/confirm.py
python -X utf8 $Pipe --project $P run --task tasks/C1.json -- python src/confirm.py
~~~

冻结后停止开发选择。启动确认前即记为已查看，失败也不重新开放。没有合适的新保留集时仅报告探索范围。发现意外接触数据但没有划分记录时，主动追加到 `previously_seen_units`。

`docs/decision.json` 示例只说明数据结构。把示例内容替换为核对过的判断。每条论断可以关联多次运行，每次运行都必须出现，反例不得丢弃。`aggregation` 要注明筛选规则、指标和聚合方式。

~~~json
{
  "outcome": "narrow",
  "reason": "只保留开发验证中有依据的条件，报告高负载反例",
  "claims": [{
    "id": "K1", "hypothesis": "H1", "scope": "exploratory",
    "finding": "仅讨论低负载下的表现", "unit": "独立采集会话",
    "limits": "高负载出现反例，未进行独立确认",
    "evidence": [
      {"run_id": "T1-seed42", "stance": "supports", "aggregation": "按独立会话汇总低负载 macro_f1"},
      {"run_id": "T1-seed102", "stance": "contradicts", "aggregation": "保留高负载失效条件的 macro_f1"}
    ]
  }]
}
~~~

执行 `python -X utf8 $Pipe --project $P decide`。证据取 `supports`、`contradicts`、`inconclusive`。`confirmed` 主张必须有独立确认支持。`lock` 至少有一条确认主张。程序核对记录完整性，是否真的支持该判断需根据效应量、反例、误差与不确定性复核。若需回退，可只填 `outcome` 和 `reason`。`supplement` 要求完成一项新开发任务，`redesign` 返回方案并保留暴露记录。

## 四　图表总蓝图

编制 `docs/assets.json`。下例仅示范一图一表，具体图数依论文而定。v1 数组按预计首引排序。`section` 写首引小节和段落，`question` 写该图单独解决的问题。表使用矩形 UTF-8 CSV。结果图与表在 v1 就应有实物。结果图、表和混合图须同时提供 `source` 和 `script` 文件。素材清单可以指向包含每项来源和许可范围的清单文件。

~~~json
{
  "terms": {"F1": "F1 分数", "S": "传感器集合"},
  "figure_style": "本稿同一模型跨图沿用颜色与点形。试验台器件密集，照片编号配右侧清单。",
  "chapters": [
    {"title": "引言", "purpose": "比较最接近的工作并提出假设"},
    {"title": "研究方法", "purpose": "说明表示、算子和预测"},
    {"title": "试验介绍", "purpose": "交代采集、划分与评价"},
    {"title": "结果与讨论", "purpose": "量化误差和失效条件"},
    {"title": "总结", "purpose": "给出证据支持的范围"}
  ],
  "assets": [
    {"id": "flow", "kind": "method", "section": "2.1 第 1 段",
     "title_zh": "多测点信号处理流程", "title_en": "Multi-sensor signal processing",
     "question": "多通道观测怎样变为预测？", "claims": ["K1"],
     "source": "docs/field_sources.md", "file": "figures/flow.png",
     "brief": "按现场、实测信号、特征矩阵和分类结果分区，逐算子给出变量、方向与素材路径"},
    {"id": "scores", "kind": "table", "section": "4.1 第 2 段",
     "title_zh": "不同负载下的表现", "title_en": "Performance across loads",
     "question": "哪些工况下表现不稳定？", "claims": ["K1"],
     "source": "runs/T1/summary.csv", "script": "src/tabulate.py", "file": "tables/scores.csv"}
  ]
}
~~~

执行 `python -X utf8 $Pipe --project $P blueprint`。查看 `docs/03_paper_blueprint.md`、`docs/blueprint.v1.json`、`evidence.csv`。图类型为 `method`、`apparatus`、`protocol`、`mixed`、`result`，表为 `table`。原始指标、计算与图文数值仍需人工或专用脚本复算。

## 五　起草和复核

在 `manuscript/source.md` 写全五章。所有引用使用稳定 ID。下列两段分别放入对应章节。图位和表位独占一段，图题和表题交给程序生成。

~~~markdown
信号处理过程见[[REF:flow]]。

[[FIG:flow]]

不同负载的结果见[[REF:scores]]。

[[TAB:scores]]
~~~

1. `python -X utf8 $Pipe --project $P draft` 生成 `manuscript/draft.v1.md`。核对蓝图内全部 ID 和首次引用顺序。正文修改在源稿完成。
2. 按全文复核图数。可选顶层 `figure_style` 为非空字符串，记录本稿已经选定的共同视觉约定。`revise` 省略它时沿用 v1 的值，若经过明确改版可写入新值。未使用该字段的旧项目保持原行为。程序把约定传到蓝图和精绘任务单，不改已有图片。将 `review` 字段加在 `docs/assets.json` 顶层，写清保留、拆分、合并、移除的理由。每张待绘图填写 `brief`，按图型记录版式、标注、组图理由、术语及素材。方法图写清算子与连线，协议图写清隔离单位与边界。同步修改源稿及面板字母。新增主张先重新决策。
3. `python -X utf8 $Pipe --project $P revise` 生成 `manuscript/draft.v2.md`、`docs/blueprint.v2.json`、`docs/04_codex_flowchart_brief.md`，更新 `evidence.csv` 和含编号对照的蓝图。初稿另存。结果图、表、源稿或任务单变更后重做相应检查。

## 六　回填与终审

- 依据 v2 精绘，论文插图文件不带重复总图题。执行 `python -X utf8 $Pipe --project $P assemble`，得到 `manuscript/assembled.md`。改方法图颜色只需更新插图，再执行合稿与终审。
- 如需 Word，写作技能先排好与 v2 同步的 `manuscript/word_draft.docx`。保留独占正文段落的图位、每个中英文题注各一段、按源稿顺序编好的“图 1”“表 1”等明文引用、实际结果原图及原生表格。原图嵌入字节和 CSV 文本要一致。复杂域、合并单元格、修订、浮动图和跨段图位需单独处理。执行 `assemble --word manuscript/word_draft.docx --width-mm 158`，按版心调整毫米数。该命令使用 python-docx，另存 `manuscript/assembled.docx`，核对嵌入对象与引用。不会自行从 Markdown 排版或调用 MathType。
- 按[稿件核验指南](../../my-sci-paper/references/audit.md)准备 `docs/references.json`、需要时的 `docs/equations.json`，核查原文和逐式来源。渲染复核并保留记录。`close` 的 `--review` 填实际检查记录或路径及局限，程序只核对非空。使用 `--pptx` 时默认覆盖所有图，只有部分图则用 `--ppt-ids` 依实际页次列出 ID。程序核对数量、可编辑对象迹象与显式样式，预期页次写入 `docs/audit/pptx.json`，逐页内容、字体继承和连接符仍需目检。

~~~powershell
python -X utf8 $Pipe --project $P assemble --word manuscript/word_draft.docx --width-mm 158
python -X utf8 $Pipe --project $P close --review "填写实际目检记录" --pptx figures/methods.pptx --ppt-ids flow
python -X utf8 $Pipe --project $P status
~~~

默认终审保持严格。图表段落含 `keepNext` 时，先核实图与题注是否需要同页。确需保留时可执行 `python -X utf8 $Pipe --project $P close --allow-keepnext --review "填写实际核对的图号与同页理由"`，有 PPT 时沿用相应参数。选项仅作用于本次 Word 终审，其他警告、文献和逐式清单仍按原规则检查。终审报告和成功后的 `checkpoints.closed.allow_keepnext` 记录本次选择。

`close` 只检查最后一次合稿的格式。交付 Markdown 时不要声称已验证 Word。各步骤的检查报告在 `docs/audit`。若稿件、插图或证据已更改，旧状态不能作为最新验收凭据。正式交付审核另外使用[七节反馈单](../../codex-architect-loop/templates/feedback.md)。
