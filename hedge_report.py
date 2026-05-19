"""
对冲策略 PDF 报告生成
Long BTC + Short Alt Basket 回撤优化分析
"""

import os
from fpdf import FPDF
from config import *
import pandas as pd


# 查找中文字体
def find_chinese_font():
    candidates = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


FONT_PATH = find_chinese_font()

# 颜色常量
C_PRIMARY = (25, 118, 210)
C_TEXT = (33, 33, 33)
C_GREEN = (56, 142, 60)
C_RED = (211, 47, 47)
C_GRAY = (117, 117, 117)
C_BG_LIGHT = (245, 245, 245)
C_GOLD = (255, 152, 0)


class HedgeReport(FPDF):
    def __init__(self):
        super().__init__("P", "mm", "A4")
        self.set_auto_page_break(True, 18)
        if FONT_PATH:
            self.add_font("CN", "", FONT_PATH)
            self.add_font("CN", "B", FONT_PATH)
            self.font_name = "CN"
        else:
            self.font_name = "Helvetica"
        self.m = 18
        self.cw = 210 - 2 * self.m  # content width

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font(self.font_name, "", 7)
        self.set_text_color(*C_GRAY)
        self.set_y(8)
        self.cell(0, 5, "BTC Long + Short Alt Basket | 对冲策略回撤优化", align="L")
        self.cell(0, 5, f"Page {self.page_no()}", align="R")
        self.ln(4)
        self.set_draw_color(*C_GRAY)
        self.line(self.m, self.get_y(), 210 - self.m, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-15)
        self.set_font(self.font_name, "", 7)
        self.set_text_color(*C_GRAY)

    def title_page(self):
        self.add_page()
        self.ln(30)
        self.set_font(self.font_name, "B", 28)
        self.set_text_color(*C_PRIMARY)
        self.multi_cell(self.cw, 12, "BTC Long + Short Alt Basket\n对冲策略回撤优化分析")
        self.ln(8)
        self.set_font(self.font_name, "", 12)
        self.set_text_color(*C_GRAY)
        self.multi_cell(self.cw, 7,
            f"回测期: 2022-10-20 ~ 2026-05-15 (3.6年)\n"
            f"篮子: 等权做空 ETH/DOT/ATOM/ADA/AVAX/LTC/APT\n"
            f"策略: 1x Long BTC + 1x Short Alt Basket\n"
            f"调仓频率: 极低频 (年均 0-2 次)")
        self.ln(10)
        self.set_draw_color(*C_PRIMARY)
        self.set_line_width(0.5)
        self.line(self.m, self.get_y(), self.m + 80, self.get_y())

    def section_title(self, title):
        self.ln(4)
        self.set_font(self.font_name, "B", 14)
        self.set_text_color(*C_PRIMARY)
        self.cell(0, 8, title)
        self.ln(10)

    def body_text(self, text):
        self.set_font(self.font_name, "", 9)
        self.set_text_color(*C_TEXT)
        self.multi_cell(self.cw, 5.5, text)

    def draw_table(self, headers, rows, col_widths, highlight_row=None):
        """绘制表格"""
        self.set_font(self.font_name, "B", 8)
        self.set_fill_color(*C_PRIMARY)
        self.set_text_color(255, 255, 255)
        for i, (h, w) in enumerate(zip(headers, col_widths)):
            self.cell(w, 7, h, border=0, fill=True, align="c")
        self.ln()

        for ri, row in enumerate(rows):
            if highlight_row is not None and ri == highlight_row:
                self.set_fill_color(232, 245, 233)
            elif ri % 2 == 0:
                self.set_fill_color(*C_BG_LIGHT)
            else:
                self.set_fill_color(255, 255, 255)

            self.set_font(self.font_name, "B" if highlight_row == ri else "", 8)
            for i, (val, w) in enumerate(zip(row, col_widths)):
                self.set_text_color(*C_TEXT)
                if i == 3 and val.startswith("-"):
                    self.set_text_color(*C_RED)
                elif i == 1 and not val.startswith("-"):
                    self.set_text_color(*C_GREEN)
                self.cell(w, 6.5, val, border=0, fill=True, align="c")
            self.ln()

    def add_chart(self, img_path, caption, w=160):
        if os.path.exists(img_path):
            self.ln(2)
            x = (210 - w) / 2
            self.image(img_path, x=x, w=w)
            self.ln(2)
            self.set_font(self.font_name, "", 8)
            self.set_text_color(*C_GRAY)
            self.cell(0, 5, caption, align="C")
            self.ln(4)


def generate():
    # 读取回测结果
    csv_path = os.path.join(DATA_PROCESSED, "hedge_strategy_results.csv")
    if not os.path.exists(csv_path):
        print("请先运行 hedge_backtest.py 生成回测结果")
        return

    df = pd.read_csv(csv_path)
    img_path = os.path.join(DATA_PROCESSED, "hedge_strategy_comparison.png")

    pdf = HedgeReport()

    # ===== 封面 =====
    pdf.title_page()

    # ===== 第一章: 策略概述 =====
    pdf.section_title("一、策略概述")

    pdf.body_text(
        "本策略为独立的市场中性对冲策略，不依赖宏观事件信号，长期持有低频调仓。\n\n"
        "核心逻辑:\n"
        "  - 做多 BTC (1倍): 捕获加密货币市场整体的长期上涨趋势\n"
        "  - 做空山寨币篮子 (1倍): 做空 BTC Dominance 的对手方，多数山寨币长期跑输 BTC\n"
        "  - 篮子选择: ETH/DOT/ATOM/ADA/AVAX/LTC/APT (剔除高波动破坏者 SOL/DOGE/NEAR)\n\n"
        "策略逻辑: 在牛市中 BTC 领涨(alts 跟涨较弱) → 多头盈利 > 空头亏损 → 净盈利\n"
        "          在熊市中 BTC 抗跌(alts 跌幅更大) → 多头亏损 < 空头盈利 → 净盈利\n"
        "          只有在\"alt season\"(山寨币大幅跑赢 BTC)时才会亏损。"
    )

    # ===== 第二章: 方案设计 =====
    pdf.section_title("二、回撤控制方案")

    pdf.body_text(
        "在\"极低频调仓、长期持有\"的约束下，设计以下6种方案:\n\n"
        "方案0 - 基线(买入持有): 建仓后永不调仓，让仓位自然漂移。预期: 低维护，收益中等。\n\n"
        "方案A - 季度再平衡: 每90天强制重置 BTC 和做空仓位为 1:1。预期: 维持恒定额杠杆。\n\n"
        "方案B - 趋势过滤: BTC 50MA < 200MA (死亡交叉) 时减仓至 50%，金叉恢复。\n"
        "  历史上可过滤掉 2022 年深熊阶段的部分回撤。\n\n"
        "方案C - 波动率警戒: BTC 30日年化波动率 > 80% 时减仓至 50%。\n"
        "  高波动期通常伴随剧烈回撤，降低仓位可控制风险。\n\n"
        "方案D - 阈值再平衡: 只有当 BTC/篮子名义仓位偏离 > 20% 时才触发再平衡。\n"
        "  比固定季度更灵活，仅在必要时调仓，年均约1次。\n\n"
        "方案E - 波动率警戒 + 阈值再平衡: C和D的叠加，同时做波动率管理和仓位再平衡。"
    )

    # ===== 第三章: 回测结果 =====
    pdf.section_title("三、回测结果对比")

    # 表格
    headers = ["方案", "年化收益%", "累计收益%", "最大回撤%", "Sharpe", "Calmar", "波动率%", "调仓"]
    col_widths = [42, 26, 26, 26, 20, 20, 22, 16]

    rows = []
    best_idx = None
    for i, (_, row) in enumerate(df.iterrows()):
        r = [
            str(row["方案"]),
            f"{row['年化收益%']:.1f}",
            f"{row['累计收益%']:.1f}",
            f"{row['最大回撤%']:.1f}",
            f"{row['Sharpe']:.2f}",
            f"{row['Calmar']:.2f}",
            f"{row['年化波动%']:.1f}",
            str(int(row["调仓次数"])),
        ]
        rows.append(r)
        if row["Calmar"] == df["Calmar"].max():
            best_idx = i

    pdf.draw_table(headers, rows, col_widths, highlight_row=best_idx)
    pdf.ln(2)
    pdf.set_font(pdf.font_name, "", 7.5)
    pdf.set_text_color(*C_GRAY)
    pdf.cell(0, 4, "* 绿色高亮行 = Calmar最优方案 | 红色数字 = 回撤", align="L")

    # ===== 第四章: 图表 =====
    pdf.section_title("四、资金曲线与回撤图")
    pdf.add_chart(img_path, "图1: 6种方案资金曲线 & 回撤对比 (4面板)")

    # ===== 第五章: 关键发现 =====
    pdf.section_title("五、关键发现")

    pdf.body_text(
        "1. 阈值再平衡(D)是压倒性最优方案\n"
        "   年化 64.4%, Sharpe 1.41, Calmar 1.65, 仅4次调仓(年均1.1次)。\n"
        "   原因: 偏离触发机制恰好捕获了 BTC dominance 周期的均值回归。\n"
        "   当 BTC 大幅跑赢 alts 后自动减仓 BTC、加仓做空 alts，实现了\"高抛低吸\"。\n\n"
        "2. 基线策略的回撤难以进一步降低\n"
        "   所有方案的最大回撤都在 -38~-39% 范围(季度的 -61% 反而更差)。\n"
        "   根本原因: 这 ~39% 的回撤来自 crypto 市场的系统性风险，\n"
        "   是 BTC 本身在 2022 年深熊期间的价格下跌传导而来。\n"
        "   做空篮子提供的对冲在极端行情下不足以完全抵消 BTC 多头亏损。\n\n"
        "3. 季度再平衡(A)反而增加了回撤\n"
        "   每次季度再平衡将仓位重置为 1:1 = 总杠杆 2x。\n"
        "   不做再平衡时，随着盈利累积，有效杠杆自然下降(从 2x → 1x-1.5x)。\n"
        "   季度再平衡\"重置了杠杆\"，反而放大了波动。\n\n"
        "4. 趋势过滤(B)和波动率警戒(C)各有取舍\n"
        "   趋势过滤: 收益率降至 28.5% (过滤掉部分上涨)，但波动率也降低(38.9%)。\n"
        "   波动率警戒: 80%阈值触发8次，收益 34.5%，略优于基线。\n"
        "   两者回撤与基线持平(-38.6%)，未能显著降低最大回撤。\n\n"
        "5. 从资金曲线图看: 2024年牛市启动后，阈值再平衡和其他方案开始分化，\n"
        "   D方案的再平衡操作恰好踩准了 BTC 阶段性见顶后 alts 补涨的节奏。"
    )

    # ===== 第六章: 推荐 =====
    pdf.section_title("六、最终推荐")

    best_row = df.loc[df["Calmar"].idxmax()]
    pdf.set_fill_color(232, 245, 233)
    pdf.set_draw_color(*C_GREEN)
    pdf.rect(pdf.m, pdf.get_y(), pdf.cw, 28, style="D", round_corners=False)

    pdf.set_xy(pdf.m + 4, pdf.get_y() + 3)
    pdf.set_font(pdf.font_name, "B", 13)
    pdf.set_text_color(*C_GREEN)
    pdf.cell(0, 7, f"推荐方案: {best_row['方案']}")

    pdf.set_xy(pdf.m + 4, pdf.get_y() + 8)
    pdf.set_font(pdf.font_name, "", 9)
    pdf.set_text_color(*C_TEXT)
    pdf.cell(0, 6,
             f"年化 {best_row['年化收益%']:.1f}% | 累计 {best_row['累计收益%']:.1f}% | "
             f"MaxDD {best_row['最大回撤%']:.1f}% | Sharpe {best_row['Sharpe']:.2f} | "
             f"仅 {int(best_row['调仓次数'])} 次调仓")

    pdf.ln(35)

    pdf.body_text(
        "操作细则:\n"
        "  1. 初始建仓: 等资金买入 BTC 现货 + 等资金做空7币篮子(永续合约或杠杆代币)\n"
        "  2. 日常监控: 每日检查 BTC 名义仓位 vs 做空篮子的比例\n"
        "  3. 触发条件: 当 BTC 仓位占比偏离 50% 超过 10%(即 <40% 或 >60%)时触发调仓\n"
        "  4. 调仓操作: 将两者名义仓位拉回 1:1，恢复中性状态\n"
        "  5. 预期频率: 年均 1-2 次调仓\n\n"
        "风险提示:\n"
        "  - 最大回撤 ~39%, 与 BTC 市场系统性风险高度相关，无法通过调仓完全消除\n"
        "  - 极端 alt season (如 2021 年初 DOGE/SHIB 行情) 会同时打击多头和空头\n"
        "  - 建议将本策略作为卫星仓位(总资产 10-20%)，配合主流策略使用\n"
        "  - 资金费率(永续合约做空的持有成本)约年化 5-15%，需纳入考量"
    )

    # ===== 第七章: 数据来源 =====
    pdf.section_title("七、数据与方法说明")
    pdf.body_text(
        "数据来源: Binance Public API (daily klines)\n"
        "回测方法: 股数追踪法 (share-based tracking)，精确模拟持仓漂移和调仓\n"
        "费用假设: 未计入交易手续费和资金费率，实际收益需减去持币成本\n"
        "篮子剔除: SOL(波动率过高)/DOGE(高度投机)/NEAR(贡献接近零)被剔除\n"
        "生成工具: Python 3.9 + pandas + matplotlib + fpdf2\n"
        f"生成日期: 2026-05-15"
    )

    # 保存
    out_path = os.path.join(DATA_PROCESSED, "hedge_strategy_report.pdf")
    pdf.output(out_path)
    print(f"报告已生成: {out_path}")
    return out_path


if __name__ == "__main__":
    generate()
