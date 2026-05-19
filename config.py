"""对冲策略配置文件"""

import os

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_RAW = os.path.join(ROOT, "data", "raw", "altcoins")
DATA_PROCESSED = os.path.join(ROOT, "data", "processed")

# 篮子币种（已剔除 SOL/DOGE/NEAR）
BASKET_COINS = ["ETH", "DOT", "ATOM", "ADA", "AVAX", "LTC", "APT"]

# 全部可选币种（BTC + 11山寨，XMR已从币安下架排除）
ALL_COINS = ["BTC", "ETH", "SOL", "DOGE", "DOT", "ATOM", "ADA", "AVAX", "LTC", "NEAR", "APT"]

# 时间范围（取所有币种的公共区间）
START_DATE = "2022-10-19"
END_DATE = "2026-05-15"

# 方案参数
# 方案A: 季度再平衡
REBALANCE_QUARTERLY_DAYS = 90  # 约一个季度

# 方案B: 趋势过滤
MA_SHORT = 50
MA_LONG = 200
TREND_REDUCTION = 0.5  # 死叉时减仓至50%

# 方案C: 波动率警戒
VOL_LOOKBACK = 30
VOL_THRESHOLD = 0.80  # 年化80%波动率阈值
VOL_REDUCTION = 0.5

# 方案D: 阈值再平衡
DRIFT_THRESHOLD = 0.20  # 权重偏离>20%触发再平衡
