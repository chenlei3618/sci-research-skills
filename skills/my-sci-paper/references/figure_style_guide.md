# SCI 论文绘图与流程图规范（600 DPI 顶刊标准）

## 一、两类图的铁律分工
1. **第 2 章总体流程图 / 模型框架图**
   - **定位**：只呈现抽象信息流（输入信号/特征 → 核心模块 → 输出判定），不出现具体数据集名、batch size、学习率。
   - **风格**：纯白背景、浅灰/浅蓝/浅绿低饱和度模块底色、深灰实线边框与清晰箭头；按“左→右”或“上→下”分阶段用虚线框分组（如 Stage 1 / Stage 2 / Stage 3）。
   - **产出方式**：优先用可编辑矢量代码（Matplotlib/Graphviz/SVG）或 Nano Banana (`image-generator`) 生成高颜值框架底图。
2. **第 4 章实验结果图（曲线、柱状图、混淆矩阵、时频/频谱图、t-SNE、误差带）**
   - **铁律**：100% 由本地 Python 脚本读取真实结果文件（CSV/JSON/NPZ）绘制，严禁手绘或凭空生成结果图。
   - **自检**：出图后必须读取 PNG 肉眼确认：无中文方块乱码、无坐标轴标签截断、图例不遮挡曲线、子图 `(a)(b)(c)` 对齐清晰。

## 二、Matplotlib 顶刊统一样式模板（直接复制进绘图脚本）

```python
import matplotlib.pyplot as plt

# 顶刊低饱和度色盲友好色板（Okabe-Ito / Nature 风格）
SCI_COLORS = [
    "#0072B2",  # 深海蓝（本文方法优先用）
    "#D55E00",  # 砖红/朱红（重点对比/异常）
    "#009E73",  # 青绿
    "#E69F00",  # 琥珀黄
    "#CC79A7",  # 灰紫
    "#56B4E9",  # 天蓝
    "#666666",  # 中性灰（基线/辅助线）
]

def apply_sci_style(lang: str = "zh", single_col: bool = False):
    """统一配置 SCI 600 DPI 绘图风格。"""
    width = 3.5 if single_col else 7.0  # 单栏 8.9cm / 双栏 17.8cm
    plt.rcParams.update({
        "figure.figsize": (width, width * 0.58),
        "figure.dpi": 150,
        "savefig.dpi": 600,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.05,
        "font.family": "sans-serif" if lang == "zh" else "serif",
        "font.sans-serif": ["SimSun", "Microsoft YaHei", "Times New Roman"],
        "font.serif": ["Times New Roman", "DejaVu Serif"],
        "axes.unicode_minus": False,
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.5,
        "legend.frameon": True,
        "legend.framealpha": 0.9,
        "legend.edgecolor": "#CCCCCC",
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "grid.linestyle": "--",
        "grid.alpha": 0.35,
        "lines.linewidth": 1.6,
        "lines.markersize": 5,
    })
```

## 三、常见结果图选型速查
- **主对比实验**：分组柱状图（带误差棒 `mean ± std`）或折线对比图（本文方法用实线+实心标记+主色 `#0072B2`，基线用虚线/点划线）。
- **消融实验**：水平/垂直柱状图 + 顶部标精确数值与相对基线增量（如 `+2.4%`）。
- **多分类/故障分级**：归一化百分比混淆矩阵（蓝白渐变 `Blues`，高值白字低值黑字，标清对角线召回率）。
- **噪声/工况鲁棒性**：带阴影误差带（`fill_between`）的折线图，横轴为 SNR 或工况，纵轴为指标。
- **特征分布**：t-SNE / UMAP 二维散点图，图例放外侧或顶部避免压点。
