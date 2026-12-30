# 科研实验记录规范

## 从任务单到运行

以总控已完成 `plan` 的项目为起点。将[任务示例](../templates/research_task.json)按实际情况改写为 `tasks/T1.json`。示例中的工况、种子数量和指标仅演示格式。每单使用同一份代码、同一划分和同一阶段，每个种子对应一个运行目录。开发阶段可以将各折、基线或消融分别派单，注明配对关系。不同任务和每次运行使用唯一标识。

**总控每轮只打开一次保留集。** 独立确认的主对比必须合在同一任务单内，冻结前写清每种方法、工况和指标。可将方法并入工况名，如 `baseline_low`、`candidate_low`，让程序在同一次确认中输出每个计划组合的结果。也可在指标名中区分方法并保留主指标原名。不得先查看一种方法的测试结果再补另一种方法。

- `task_id`、`run_id` 最长 80 个字符，以英文字母或数字起始，只含英文字母、数字、横线或下划线。任务号与所有运行号互异，不依赖大小写区别。
- `objective` 和 `acceptance` 分别写目标和核验条件，引用假设、比较对象和指标定义。通过验收可对应支持或反驳假设的结果。
- `protocol_id`、`data_version` 与方案一致，`split_id` 固定到一个独立单位分配方案。`phase` 取 `explore`、`dev` 或 `confirm`。
- `conditions` 与 `metrics` 各为非空名称列表。`runs` 为运行号与非负整数种子的一一对应清单，`seeds` 若提供应与运行清单完全匹配。种子重复衡量算法波动，统计独立性由实验单位决定。
- `inputs` 列追加的项目相对文件路径，包括入口脚本、依赖实现、配置和相关数据清单。锁定真实输入版本。缺 Git 时总控记录 `unversioned`，务必登记参与计算的源文件及相应摘要。
- 仅独立调用审计程序时，可在任务中补充 `holdout_units` 和 `commit` 约束保留集和代码版本。总控运行按方案核对保留集，任务中若另列保留集应与方案一致。

在项目中完成 `src/evaluate.py` 和相应配置后，用总控运行。`<PIPE>` 指 `sci-research-pipeline/scripts/pipeline.py`。命令参数由调用方显式传入。

~~~powershell
python -X utf8 "<PIPE>" --project "<PROJECT>" task --task tasks/T1.json
python -X utf8 "<PIPE>" --project "<PROJECT>" run --task tasks/T1.json -- python src/evaluate.py --config configs/candidate.json
~~~

总控在项目根目录执行脚本，注入 `SCI_TASK_ID`、`SCI_RUN_ID`、`SCI_SEED`、`SCI_PHASE`、`SCI_RUN_DIR`。读入种子并设置所用框架的随机数生成器。按阶段仅装载允许的训练、验证或测试内容。把结果写入 `SCI_RUN_DIR`。程序失败返回非零退出码，保留失败目录和日志。相同输入的开发任务排除故障后可用 `run --retry --task ...`，更改代码、输入或命令时应另立版本。独立确认必须在开发完成后用 `freeze` 固定任务、输入、命令及理由，按冻结命令执行。测试集一旦打开即记为已使用，失败也不得将其当成未见数据。

## 文件契约

文本使用 UTF-8。总控自动记录每次运行的 `manifest.json` 和 `run.log`，并在所有种子完成后写出汇总。实验代码只需按约定生成两张 CSV 并保留必要的原始预测、诊断和复算脚本。合作方自行运行时也应交付可复核的运行目录与汇总。

| 相对项目路径 | 规范 |
|---|---|
| `runs/<run_id>/manifest.json` | 包含 `run_id`、`task_id`、`protocol_id`、`split_id`、`phase`、`data_version`、`seed`、`commit`、`environment`、`command`、`status`、`metrics_file` 和 `splits_file` |
| `runs/<run_id>/metrics.csv` | 列 `condition,metric,value`，每个工况与指标组合恰有一行，数值有限，选填 `seed` 列须与运行一致 |
| `runs/<run_id>/splits.csv` | 列 `unit_id,split`，每个独立单位仅对应一行。同一任务各运行的分配完全相同 |
| `runs/<task_id>/summary.csv` | 列 `condition,metric,mean`，原精度保存各工况与指标对所有计划种子的算术平均。独立审计可用 `summary_file` 覆盖此路径 |

`command` 是命令参数数组，`environment` 为非空对象，记录解释器、系统及实验所需环境。保留依赖版本、设备等复现所需信息。`commit` 填代码版本。`status` 可记录 `running`、`failed` 或 `completed`，仅最后一种可用于决策。若有 `returncode` 必须为 0。`metrics_file` 和 `splits_file` 均相对本次运行目录。`inputs` 和 `outputs` 如存在，应为项目相对文件路径到 SHA-256 的非空映射，审计逐项核对。

`explore` 和 `dev` 仅允许且须同时包含 `train`、`val`。`confirm` 另须 `test`。同一设备、受试者或采集会话衍生的片段统一使用设计中规定的独立单位 ID，不能按窗口重编号来避开交叉。若外部系统写出其他格式，保留原始记录并提供可复查的转换脚本。

审计对照全体计划种子复算每个均值，使用相对或绝对容差 1e-9。这里的均值用于检查交付完整性。实际论文的估计量与区间按研究设计另行复算。脚本无法发现独立单位重命名、未记录的试验、实际加载与声明不符等问题。审核时抽查原始数据、预处理和训练日志。

## 独立自检

使用新建空目录检查结构和审计器，无需模型、训练数据或第三方 Python 包。

~~~powershell
python -X utf8 "<SKILL>/scripts/demo_experiment.py" --repo "<EMPTY_DIR>"
python -X utf8 "<SKILL>/scripts/audit_experiment.py" --repo "<EMPTY_DIR>" --plan tasks/DEMO.json --json
~~~

示例生成两个种子和两个工况的合成记录，仅作工具测试。禁止用作论文数据。独立审计只读取文件，项目状态由总控管理。
