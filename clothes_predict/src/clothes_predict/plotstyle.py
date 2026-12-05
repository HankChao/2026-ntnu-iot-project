"""實驗圖的共用樣式：顏色固定跟著方法走（EKF 藍、最佳 ML 橘、其他灰），每張圖有「問題」標題和「結論」副標題。"""
import matplotlib.pyplot as plt
from matplotlib import transforms

from .data import setup_font

EKF = "#257de0"        # 類別色 1
ML = "#f47230"         # 類別色 2（B1 選出的最佳 ML）
OTHER = "#b4b4b4"      # 不強調的方法
OTHER_DARK = "#7a7a7a"
TEXT = "#191919"
TEXT2 = "#666666"
# 狀態色（只用在「有效／反向／飽和／太平」這種好壞判斷）
GOOD, BAD, SAT, FLAT = "#2e9e57", "#d64550", "#9a9a9a", "#ececec"


def apply():
    setup_font()
    plt.rcParams.update({
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#bbbbbb", "axes.labelcolor": TEXT, "axes.titlesize": 11, "axes.titleweight": "normal",
        "axes.titlelocation": "left", "axes.grid": True, "grid.color": "#eeeeee", "grid.linewidth": 0.8,
        "xtick.color": TEXT2, "ytick.color": TEXT2, "legend.frameon": False, "legend.fontsize": 9,
        "axes.axisbelow": True, "figure.facecolor": "white", "savefig.facecolor": "white",
    })


def titles(fig, title, subtitle=None):
    """左上角：粗體標題（這張圖回答的問題）＋灰色副標題（結論或怎麼讀，可多行）。"""
    base = transforms.offset_copy(fig.transFigure, fig=fig, x=10, y=-10, units="points")
    fig.text(0, 1, title, fontsize=14, weight="bold", color=TEXT, va="top", transform=base)
    n = 0
    if subtitle:
        sub = transforms.offset_copy(fig.transFigure, fig=fig, x=10, y=-32, units="points")
        fig.text(0, 1, subtitle, fontsize=10, color=TEXT2, va="top", transform=sub, linespacing=1.5)
        n = subtitle.count("\n") + 1
    fig._header_pt = 40 + 17 * n


def save(fig, path):
    top = 1 - getattr(fig, "_header_pt", 20) / (fig.get_figheight() * 72)
    fig.tight_layout(rect=(0, 0, 1, top))
    fig.savefig(path, dpi=120)
    plt.close(fig)
