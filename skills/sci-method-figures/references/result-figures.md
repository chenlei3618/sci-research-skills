# 真实来源与结果图复核

## 从证据到图表

1. **锁定数据身份**。读取项目的证据记录与对应运行清单，核对实验版本、划分、样本、模型、工况、种子、单位和所需指标。只有任务已完成、证据仍有效的记录可用于正式结果。历史项目没有运行清单时记录原始文件、作者提供的计算口径与可验证范围。
2. **按输入类型记录变换**。在任务单或作图记录中用“面板｜来源｜筛选条件｜变换与单位｜绘图脚本｜输出｜复核人或状态”逐项登记。多源图可在蓝图的 `source` 字段指定一份索引文件，索引逐项指向真实素材与数据。文件与脚本路径按项目根目录解析，保留输入数据的版本或摘要。不可用一个空索引替代素材。
3. **复算关键数值**。从运行数据重新计算图表里的均值、差值、误差范围和关键结论，对照正文及表格。缺行、重复记录、失效运行、分母不一致、数据非有限或统计口径冲突时，定位到具体面板，暂停对应结论。实测照片保留设备、视角与裁切范围，热图注明色标和归一化范围。模拟扰动、定性矩阵与实测证据分开标注。
4. **留存结果**。优先从原始 CSV、JSON、NPZ 等输入，通过本地脚本生成结果图和作图数据。仅能取得已有图片时保留原面板及图号，明确缺少数据、无法复算。禁止依据图片猜测精确数字，禁止生成虚构实验结果。复用真实测试集结果作图不构成再次调参的依据。

## 常见误读

| 类型 | 作图与核验 |
|---|---|
| 主对比、消融 | 标明样本数与独立单位。注明误差是样本标准差、标准误还是置信区间。百分率相减标“百分点”，相对变化需明确分母。 |
| 抗噪与鲁棒性 | 横轴按数值间距绘制。包含 Clean 等分类条件时明确采用离散轴。缺失实验显示为缺失，不用连线跨过缺项暗示实测。 |
| 分类热图 | 标明行列类别、计数或归一化方式、色条范围。多折基线差值从未舍入的列值计算，均值列按文中规则单独复算。 |
| 特征降维 | 保存训练种子、投影种子、距离度量与投影超参数。区分原始特征空间指标和二维投影视觉分离。 |
| 记录与分段 | 用区间端点复算占比。训练窗有重叠时切勿当成独立重复。计算有效窗口数时扣除隔离带。长度占比按声明的分母复算，区分整条记录与剔除隔离带后的可用时长。 |
| 计算代价 | 写明硬件、批量与是否计入采集传输。采用对数轴、气泡面积等视觉编码须给单位和图例。 |

例如某记录共 30,720 点，有效验证段为 [19,456, 24,576)，对应 5,120 点。按整条记录的长度计算，占比为 16.67%。若旧图标为 20%，对照原始协议确定分母并记录改动。该示例不规定其他论文的划分比例。

## 无期刊模板时的绘图起点

按本技能第 4 节和[构图与风格选择](design-choices.md)安排颜色与布局。结果图保持白底，英文和数字加粗，轴线、刻度和文字优先黑色。允许多色多形、浅灰网格以及有定义的误差带和预热区。颜色数量取决于实际比较对象。在最终版心设置尺寸，再按作者偏好导出 600 DPI PNG、可编辑 PDF 或 SVG 与缩印预览。印刷宽度为 175 mm 时，600 DPI 位图约需 4,134 像素宽。照片单独核对其有效分辨率，放大位图不会增加原始细节。

```python
import matplotlib.pyplot as plt

def apply_sci_style(lang="en", single_col=False):
    family = "Times New Roman"
    width = (85 if single_col else 175) / 25.4
    plt.rcParams.update({
        "figure.figsize": (width, width * 0.58),
        "figure.dpi": 150, "savefig.dpi": 600,
        "figure.facecolor": "white", "axes.facecolor": "white",
        "savefig.facecolor": "white", "savefig.transparent": False,
        "legend.facecolor": "white", "legend.frameon": False,
        "axes.edgecolor": "black", "axes.labelcolor": "black",
        "xtick.color": "black", "ytick.color": "black", "text.color": "black",
        "grid.color": "#E2E4E7", "axes.grid": False,
        "font.family": [family, "SimSun"] if lang == "zh" else [family],
        "font.size": 9, "font.weight": "bold",
        "axes.labelweight": "bold", "axes.titleweight": "bold",
        "mathtext.fontset": "custom", "mathtext.rm": family + ":bold",
        "mathtext.it": family + ":italic:bold", "mathtext.bf": family + ":bold",
        "mathtext.bfit": family + ":italic:bold",
        "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5,
        "axes.linewidth": 0.8, "lines.linewidth": 1.5, "lines.markersize": 5,
        "pdf.fonttype": 42, "svg.fonttype": "none",
    })
```

在项目脚本中按稳定方法名或类别 ID 保存本稿选定的颜色、线型与点形。各面板按 ID 查找，不能因缺一条曲线或图例排序就改变含义。弱化或取消无助于读数的网格。判断组图时先说清唯一比较问题，再决定共享图例、并列、局部标值或拆图。

字体缺失或数学符号回退时记录实际结果。检查刻度、单位、负号、上下标和图题。结果图的标题统一放在下方，插入稿件时另导出不含总图题的版本。保留脚本、所用数据、图注和实际导出尺寸。
