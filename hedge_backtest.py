"""
对冲策略回测引擎
Long BTC (1x) + Short Alt Basket (1x)，低频长期持有

核心方法: 股数追踪法 (share-based tracking)
- 追踪 BTC 持有数量、做空篮子数量、现金余额
- 每次调仓通过买卖改变持仓数量，精确计算 NAV

4种方案:
  0-基线: 买入持有，永不调仓
  A-季度再平衡: 每90天重置1:1仓位
  B-趋势过滤: BTC死叉(50MA<200MA)减仓50%，金叉恢复
  C-波动率警戒: BTC 30日波动率>100%(年化)减仓50%
  D-阈值再平衡: BTC/篮子偏离>20%触发再平衡
"""

import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from config import *

plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Arial Unicode MS", "Heiti SC", "STHeiti"]
plt.rcParams["axes.unicode_minus"] = False


# ============================================================
# 数据加载
# ============================================================

def load_data():
    """加载 BTC + 篮子币种的日线数据，返回价格DataFrame和日收益DataFrame"""
    coins_needed = ["BTC"] + BASKET_COINS
    prices = {}
    rets = {}

    for coin in coins_needed:
        path = os.path.join(DATA_RAW, f"{coin}USDT_daily.csv")
        df = pd.read_csv(path, parse_dates=["timestamp"])
        df = df.set_index("timestamp").sort_index()
        prices[coin] = df["close"]
        rets[coin] = df["close"].pct_change()

    df_price = pd.DataFrame(prices).dropna()
    df_ret = pd.DataFrame(rets).dropna()

    # 对齐到公共日期范围
    common_idx = df_price.index.intersection(df_ret.index)
    common_idx = common_idx[common_idx >= START_DATE]
    common_idx = common_idx[common_idx <= END_DATE]

    df_price = df_price.loc[common_idx]
    df_ret = df_ret.loc[common_idx]

    return df_price, df_ret


# ============================================================
# 指标计算
# ============================================================

def compute_metrics(nav_series, trading_days_per_year=365):
    """计算策略性能指标"""
    rets = nav_series.pct_change().dropna()
    if len(rets) == 0:
        return {}

    years = len(rets) / trading_days_per_year
    cum_ret = nav_series.iloc[-1] / nav_series.iloc[0] - 1
    ann_ret = (1 + cum_ret) ** (1 / years) - 1 if years > 0 else 0
    ann_vol = rets.std() * np.sqrt(trading_days_per_year)
    sharpe = ann_ret / ann_vol if ann_vol > 0 else 0

    running_max = nav_series.expanding().max()
    drawdown = nav_series / running_max - 1
    max_dd = drawdown.min()

    calmar = ann_ret / abs(max_dd) if max_dd != 0 else 0

    return {
        "cum_ret": cum_ret, "ann_ret": ann_ret, "ann_vol": ann_vol,
        "sharpe": sharpe, "max_dd": max_dd, "calmar": calmar,
        "years": years, "nav": nav_series,
    }


def compute_basket_price(prices, basket_coins):
    """篮子价格指数: 等权几何平均(归一化起始=1)"""
    normed = prices[list(basket_coins)].div(prices[list(basket_coins)].iloc[0])
    return normed.mean(axis=1)


# ============================================================
# 策略回测(股数追踪法)
# ============================================================

def simulate(prices, btc_name, basket_price, scale_schedule, scale_override=None):
    """
    股数追踪法模拟

    参数:
      prices: 价格DataFrame (含BTC列)
      btc_name: BTC列名
      basket_price: 篮子价格Series
      scale_schedule: 默认仓位乘数数组 (1.0=满仓, 0.5=半仓)
      scale_override: list of (start_idx, end_idx, scale) 用于临时调仓

    返回: NAV Series
    """
    n = len(prices)
    btc_price = prices[btc_name].values

    # 初始持仓 (以第0天价格为基准)
    btc_units = 1.0 / btc_price[0]      # BTC 持有数量
    short_units = 1.0 / basket_price.iloc[0]  # 做空篮子数量(负债)
    cash = 1.0                           # 做空获得的现金

    nav = np.ones(n)

    for i in range(n):
        btc_val_i = btc_units * btc_price[i]
        short_liab_i = short_units * basket_price.iloc[i]
        nav[i] = btc_val_i + cash - short_liab_i

        # 确定当天结束时的目标仓位乘数
        target_scale = scale_schedule[i]
        if scale_override:
            for start_idx, end_idx, sc in scale_override:
                if start_idx <= i <= end_idx:
                    target_scale = sc
                    break

        # 当前仓位乘数 (以NAV为基准)
        current_nav = nav[i]
        current_btc_exposure = btc_val_i / current_nav if current_nav > 0 else 0
        current_short_exposure = short_liab_i / current_nav if current_nav > 0 else 0

        # 如果需要调整仓位 (简化: 只有当目标与当前偏离>5%才调整)
        if abs(current_btc_exposure - target_scale) > 0.05:
            # 调仓: 卖出/买入BTC, 买回/增做空篮子
            # BTC调整
            target_btc_val = current_nav * target_scale
            btc_delta = target_btc_val - btc_val_i
            btc_units += btc_delta / btc_price[i]
            cash -= btc_delta

            # 篮子调整
            target_short_val = current_nav * target_scale
            short_delta = target_short_val - short_liab_i
            short_units += short_delta / basket_price.iloc[i]
            cash += short_delta

            # 调仓后重新计算
            btc_val_i = btc_units * btc_price[i]
            short_liab_i = short_units * basket_price.iloc[i]
            nav[i] = btc_val_i + cash - short_liab_i

    return pd.Series(nav, index=prices.index)


# ============================================================
# 4种方案
# ============================================================

def run_baseline(prices, btc_name, basket_price):
    """方案0: 买入持有，永不调仓"""
    n = len(prices)
    scale = np.ones(n)  # 始终满仓
    nav = simulate(prices, btc_name, basket_price, scale)
    return compute_metrics(nav)


def run_quarterly_rebalance(prices, btc_name, basket_price):
    """方案A: 每90天强制调仓回 1:1"""
    n = len(prices)
    scale = np.ones(n)

    # 在调仓日设置暂时的低仓位，触发simulate中的调仓逻辑
    # 实际上simulate已经内置了调仓逻辑，scale保持1.0即可
    # 但simulate只在偏离>5%时调仓。季度调仓需要强制调仓。
    # 方案: 直接在simulate基础上增加强制调仓日
    nav = simulate(prices, btc_name, basket_price, scale)

    # 手动插入季度调仓
    btc_price = prices[btc_name].values
    btc_units = 1.0 / btc_price[0]
    short_units = 1.0 / basket_price.iloc[0]
    cash = 1.0
    nav = np.ones(n)
    rebalance_count = 0

    for i in range(n):
        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

        # 季度调仓: 强制重置为1:1
        if i > 0 and i % REBALANCE_QUARTERLY_DAYS == 0:
            cur_nav = nav[i]
            # 卖出/买入BTC至目标
            target_btc = cur_nav
            btc_delta = target_btc - btc_val
            btc_units += btc_delta / btc_price[i]
            cash -= btc_delta

            # 调整做空至目标
            target_short = cur_nav
            short_delta = target_short - short_liab
            short_units += short_delta / basket_price.iloc[i]
            cash += short_delta

            btc_val = btc_units * btc_price[i]
            short_liab = short_units * basket_price.iloc[i]
            nav[i] = btc_val + cash - short_liab
            rebalance_count += 1

    nav_series = pd.Series(nav, index=prices.index)
    metrics = compute_metrics(nav_series)
    metrics["rebalance_count"] = rebalance_count
    return metrics


def run_trend_filter(prices, btc_name, basket_price):
    """方案B: BTC 50MA < 200MA (死叉) 时减仓至50%"""
    btc_price_series = prices[btc_name]

    ma50 = btc_price_series.rolling(MA_SHORT).mean()
    ma200 = btc_price_series.rolling(MA_LONG).mean()

    n = len(prices)
    btc_price = btc_price_series.values
    btc_units = 1.0 / btc_price[0]
    short_units = 1.0 / basket_price.iloc[0]
    cash = 1.0
    nav = np.ones(n)
    transition_count = 0
    prev_state = 1  # 0=死叉半仓, 1=金叉满仓

    for i in range(n):
        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

        # 判断当前状态
        if i >= MA_LONG:
            is_death = ma50.iloc[i] < ma200.iloc[i]
            cur_state = 0 if is_death else 1
        else:
            cur_state = 1  # MA还没算出来, 默认满仓

        if cur_state != prev_state:
            transition_count += 1
            prev_state = cur_state

        # 目标仓位
        target_scale = TREND_REDUCTION if cur_state == 0 else 1.0
        cur_nav = nav[i]
        target_btc = cur_nav * target_scale
        target_short = cur_nav * target_scale

        # 调整至目标
        btc_delta = target_btc - btc_val
        btc_units += btc_delta / btc_price[i] if btc_price[i] > 0 else 0
        cash -= btc_delta

        short_delta = target_short - short_liab
        short_units += short_delta / basket_price.iloc[i] if basket_price.iloc[i] > 0 else 0
        cash += short_delta

        # 重新计算
        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

    nav_series = pd.Series(nav, index=prices.index)
    metrics = compute_metrics(nav_series)
    metrics["transition_count"] = transition_count
    return metrics


def run_volatility_guard(prices, btc_name, basket_price):
    """方案C: BTC 30日年化波动率 > 100% 时减仓至50%"""
    btc_ret = prices[btc_name].pct_change()
    roll_vol = btc_ret.rolling(VOL_LOOKBACK).std() * np.sqrt(365)

    n = len(prices)
    btc_price = prices[btc_name].values
    btc_units = 1.0 / btc_price[0]
    short_units = 1.0 / basket_price.iloc[0]
    cash = 1.0
    nav = np.ones(n)
    transition_count = 0
    prev_state = 1

    for i in range(n):
        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

        if i >= VOL_LOOKBACK:
            is_high_vol = roll_vol.iloc[i] > VOL_THRESHOLD
            cur_state = 0 if is_high_vol else 1
        else:
            cur_state = 1

        if cur_state != prev_state:
            transition_count += 1
            prev_state = cur_state

        target_scale = VOL_REDUCTION if cur_state == 0 else 1.0
        cur_nav = nav[i]
        target_btc = cur_nav * target_scale
        target_short = cur_nav * target_scale

        btc_delta = target_btc - btc_val
        btc_units += btc_delta / btc_price[i] if btc_price[i] > 0 else 0
        cash -= btc_delta

        short_delta = target_short - short_liab
        short_units += short_delta / basket_price.iloc[i] if basket_price.iloc[i] > 0 else 0
        cash += short_delta

        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

    nav_series = pd.Series(nav, index=prices.index)
    metrics = compute_metrics(nav_series)
    metrics["transition_count"] = transition_count
    return metrics


def run_threshold_rebalance(prices, btc_name, basket_price):
    """方案D: BTC/篮子名义仓位偏离 > 20% 触发再平衡"""
    n = len(prices)
    btc_price = prices[btc_name].values
    btc_units = 1.0 / btc_price[0]
    short_units = 1.0 / basket_price.iloc[0]
    cash = 1.0
    nav = np.ones(n)
    rebalance_count = 0

    for i in range(n):
        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

        # 检查偏离
        total_exposure = btc_val + short_liab
        if total_exposure > 0:
            btc_weight = btc_val / total_exposure
            drift = abs(btc_weight - 0.5)

            if drift > DRIFT_THRESHOLD / 2:  # 偏离>10%
                cur_nav = nav[i]
                target_btc = cur_nav
                target_short = cur_nav

                btc_delta = target_btc - btc_val
                btc_units += btc_delta / btc_price[i] if btc_price[i] > 0 else 0
                cash -= btc_delta

                short_delta = target_short - short_liab
                short_units += short_delta / basket_price.iloc[i] if basket_price.iloc[i] > 0 else 0
                cash += short_delta

                btc_val = btc_units * btc_price[i]
                short_liab = short_units * basket_price.iloc[i]
                nav[i] = btc_val + cash - short_liab
                rebalance_count += 1

    nav_series = pd.Series(nav, index=prices.index)
    metrics = compute_metrics(nav_series)
    metrics["rebalance_count"] = rebalance_count
    return metrics


def run_combined_vol_threshold(prices, btc_name, basket_price):
    """方案E: 波动率警戒 + 阈值再平衡 叠加"""
    btc_ret = prices[btc_name].pct_change()
    roll_vol = btc_ret.rolling(VOL_LOOKBACK).std() * np.sqrt(365)

    n = len(prices)
    btc_price = prices[btc_name].values
    btc_units = 1.0 / btc_price[0]
    short_units = 1.0 / basket_price.iloc[0]
    cash = 1.0
    nav = np.ones(n)
    transition_count = 0
    rebalance_count = 0
    prev_vol_state = 1

    for i in range(n):
        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

        # 波动率状态
        if i >= VOL_LOOKBACK:
            is_high_vol = roll_vol.iloc[i] > VOL_THRESHOLD
            cur_vol_state = 0 if is_high_vol else 1
        else:
            cur_vol_state = 1

        if cur_vol_state != prev_vol_state:
            transition_count += 1
            prev_vol_state = cur_vol_state

        vol_scale = VOL_REDUCTION if cur_vol_state == 0 else 1.0

        cur_nav = nav[i]
        target_btc = cur_nav * vol_scale
        target_short = cur_nav * vol_scale

        # 阈值再平衡 (满仓时检查偏离)
        need_rebalance = False
        if vol_scale > 0.99:
            total_exp = btc_val + short_liab
            if total_exp > 0:
                btc_weight = btc_val / total_exp
                if abs(btc_weight - 0.5) > DRIFT_THRESHOLD / 2:
                    need_rebalance = True

        if need_rebalance:
            target_btc = cur_nav
            target_short = cur_nav
            rebalance_count += 1

        btc_delta = target_btc - btc_val
        btc_units += btc_delta / btc_price[i] if btc_price[i] > 0 else 0
        cash -= btc_delta

        short_delta = target_short - short_liab
        short_units += short_delta / basket_price.iloc[i] if basket_price.iloc[i] > 0 else 0
        cash += short_delta

        btc_val = btc_units * btc_price[i]
        short_liab = short_units * basket_price.iloc[i]
        nav[i] = btc_val + cash - short_liab

    nav_series = pd.Series(nav, index=prices.index)
    metrics = compute_metrics(nav_series)
    metrics["transition_count"] = transition_count
    metrics["rebalance_count"] = rebalance_count
    return metrics


# ============================================================
# 运行 & 输出
# ============================================================

def run_all(prices, btc_name, basket_price):
    """运行全部方案"""
    print("=" * 60)
    print("对冲策略回撤优化回测 (股数追踪法)")
    print(f"回测期: {prices.index[0].date()} ~ {prices.index[-1].date()}")
    print(f"交易日数: {len(prices)}")
    print(f"篮子币种: {', '.join(BASKET_COINS)}")
    print("=" * 60)

    results = {}

    print("\n[0] 基线: 买入持有 永不调仓...")
    results["0-基线(买入持有)"] = run_baseline(prices, btc_name, basket_price)

    print("[A] 季度再平衡 (每90天)...")
    results["A-季度再平衡"] = run_quarterly_rebalance(prices, btc_name, basket_price)

    print("[B] 趋势过滤 (死亡交叉减仓)...")
    results["B-趋势过滤"] = run_trend_filter(prices, btc_name, basket_price)

    print("[C] 波动率警戒 (80%阈值)...")
    results["C-波动率警戒"] = run_volatility_guard(prices, btc_name, basket_price)

    print("[D] 阈值再平衡 (偏离>20%)...")
    results["D-阈值再平衡"] = run_threshold_rebalance(prices, btc_name, basket_price)

    print("[E] 波动率警戒+阈值再平衡...")
    results["E-波动率+阈值"] = run_combined_vol_threshold(prices, btc_name, basket_price)

    return results


def print_table(results):
    """打印对比表"""
    print("\n" + "=" * 115)
    header = (f"{'方案':<24} {'年化收益%':>10} {'累计收益%':>10} {'最大回撤%':>10} "
              f"{'Sharpe':>8} {'Calmar':>8} {'年化波动%':>10} {'调仓次数':>10}")
    print(header)
    print("-" * 115)

    baseline = results.get("0-基线(买入持有)", {})
    base_dd = baseline.get("max_dd", 0)

    for name, m in results.items():
        if not m:
            continue
        reb_val = m.get("rebalance_count", 0)
        tr_val = m.get("transition_count", 0)
        reb = reb_val + tr_val
        dd_improve = ""
        if name != "0-基线(买入持有)" and base_dd != 0:
            dd_change = (m["max_dd"] - base_dd) / abs(base_dd) * 100
            dd_improve = f" ({dd_change:+.0f}%)"

        print(f"{name:<24} {m['ann_ret']*100:>10.2f} {m['cum_ret']*100:>10.2f} "
              f"{m['max_dd']*100:>10.2f}{dd_improve:<10} {m['sharpe']:>8.2f} "
              f"{m['calmar']:>8.2f} {m['ann_vol']*100:>10.2f} {reb:>10}")

    print("-" * 115)


def plot_results(results, basket_coins):
    """绘制资金曲线对比图"""
    fig, axes = plt.subplots(2, 2, figsize=(18, 12))
    colors = ["gray", "#2196F3", "#FF9800", "#E91E63", "#4CAF50", "#9C27B0"]
    line_styles = [":", "-", "-", "-", "-", "-"]

    # Panel 1: 全期资金曲线
    ax = axes[0, 0]
    for idx, (name, m) in enumerate(results.items()):
        if not m or "nav" not in m:
            continue
        nav = m["nav"]
        ax.plot(nav.index, nav.values, label=name, color=colors[idx % len(colors)],
                linewidth=2.0 if idx > 0 else 1.5, alpha=0.9 if idx > 0 else 0.5,
                linestyle=line_styles[idx])
    ax.set_title("资金曲线 (全期)", fontsize=13, fontweight="bold")
    ax.set_ylabel("净值 ($)")
    ax.legend(fontsize=7, loc="upper left")
    ax.grid(True, alpha=0.3)

    # Panel 2: 回撤曲线
    ax = axes[0, 1]
    for idx, (name, m) in enumerate(results.items()):
        if not m or "nav" not in m:
            continue
        nav = m["nav"]
        running_max = nav.expanding().max()
        dd = (nav / running_max - 1) * 100
        ax.plot(dd.index, dd.values, label=name, color=colors[idx % len(colors)],
                linewidth=1.0, alpha=0.8)
    ax.set_title("回撤曲线", fontsize=13, fontweight="bold")
    ax.set_ylabel("回撤 %")
    ax.axhline(y=0, color="black", linewidth=0.5, linestyle="--")
    ax.legend(fontsize=7, loc="lower left")
    ax.grid(True, alpha=0.3)

    # Panel 3: 2024+资金曲线 (归一化)
    ax = axes[1, 0]
    mask = list(results.values())[0]["nav"].index >= "2024-01-01"
    for idx, (name, m) in enumerate(results.items()):
        if not m or "nav" not in m:
            continue
        nav = m["nav"][mask]
        if len(nav) == 0:
            continue
        nav = nav / nav.iloc[0]
        ax.plot(nav.index, nav.values, label=name, color=colors[idx % len(colors)],
                linewidth=2.0 if idx > 0 else 1.5, alpha=0.9 if idx > 0 else 0.5)
    ax.set_title("资金曲线 (2024年起, 归一化)", fontsize=13, fontweight="bold")
    ax.set_ylabel("净值 (1.0起)")
    ax.legend(fontsize=7, loc="upper left")
    ax.grid(True, alpha=0.3)

    # Panel 4: 柱状图对比
    ax = axes[1, 1]
    names = []
    ann_rets = []
    max_dds = []
    for name, m in results.items():
        if not m:
            continue
        short_name = name.split("-")[0] if "-" in name else name[:6]
        names.append(short_name)
        ann_rets.append(m["ann_ret"] * 100)
        max_dds.append(abs(m["max_dd"]) * 100)

    x = np.arange(len(names))
    width = 0.35
    bars1 = ax.bar(x - width/2, ann_rets, width, label="年化收益%", color="#4CAF50", alpha=0.8)
    bars2 = ax.bar(x + width/2, max_dds, width, label="最大回撤%", color="#F44336", alpha=0.8)
    ax.set_title("收益 vs 回撤", fontsize=13, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(names, fontsize=8)
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3, axis="y")
    # 标注数值
    for bar in bars1:
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                f"{bar.get_height():.1f}", ha="center", fontsize=6)
    for bar in bars2:
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                f"{bar.get_height():.1f}", ha="center", fontsize=6)

    fig.suptitle(f"对冲策略回撤优化 | BTC Long + Short [{', '.join(basket_coins)}]",
                 fontsize=15, fontweight="bold", y=1.01)
    plt.tight_layout()
    out_path = os.path.join(DATA_PROCESSED, "hedge_strategy_comparison.png")
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"\n图表已保存: {out_path}")
    return out_path


def print_best(results):
    """输出最优推荐"""
    sorted_by_calmar = sorted(
        [(n, m) for n, m in results.items() if m],
        key=lambda x: x[1]["calmar"], reverse=True
    )
    sorted_by_sharpe = sorted(
        [(n, m) for n, m in results.items() if m],
        key=lambda x: x[1]["sharpe"], reverse=True
    )
    sorted_by_dd = sorted(
        [(n, m) for n, m in results.items() if m],
        key=lambda x: abs(x[1]["max_dd"])
    )

    print("\n" + "=" * 60)
    print("综合排名 (Calmar = 年化收益 / |最大回撤|)")
    print("=" * 60)
    for i, (name, m) in enumerate(sorted_by_calmar):
        print(f"  #{i+1} {name:<24} Calmar={m['calmar']:.3f}  "
              f"Sharpe={m['sharpe']:.3f}  MaxDD={m['max_dd']*100:.1f}%  "
              f"年化={m['ann_ret']*100:.1f}%")

    best = sorted_by_calmar[0]
    print(f"\n推荐: **{best[0]}** — Calmar最优, 年化{best[1]['ann_ret']*100:.1f}%, "
          f"回撤{best[1]['max_dd']*100:.1f}%")

    best_dd = sorted_by_dd[0]
    if best_dd[0] != best[0]:
        print(f"若优先最小化回撤: **{best_dd[0]}** (MaxDD={best_dd[1]['max_dd']*100:.1f}%)")


def main():
    # 加载数据
    prices, rets = load_data()
    print(f"数据: {len(prices)} 行, {prices.index[0].date()} ~ {prices.index[-1].date()}")

    btc_name = "BTC"
    basket_price = compute_basket_price(prices, BASKET_COINS)

    # 运行全部方案
    results = run_all(prices, btc_name, basket_price)

    # 输出
    print_table(results)
    plot_results(results, BASKET_COINS)
    print_best(results)

    # 保存CSV
    summary = []
    for name, m in results.items():
        if not m:
            continue
        summary.append({
            "方案": name,
            "年化收益%": round(m["ann_ret"] * 100, 2),
            "累计收益%": round(m["cum_ret"] * 100, 2),
            "最大回撤%": round(m["max_dd"] * 100, 2),
            "Sharpe": round(m["sharpe"], 3),
            "Calmar": round(m["calmar"], 3),
            "年化波动%": round(m["ann_vol"] * 100, 2),
            "调仓次数": m.get("rebalance_count", 0) + m.get("transition_count", 0),
        })
    df_summary = pd.DataFrame(summary)
    csv_path = os.path.join(DATA_PROCESSED, "hedge_strategy_results.csv")
    df_summary.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"\n结果已保存: {csv_path}")


if __name__ == "__main__":
    main()
