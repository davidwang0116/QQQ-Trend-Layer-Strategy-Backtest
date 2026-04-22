# QQQ Trend-Layer Strategy Backtest

An interactive, single-window backtesting tool for a three-tier leveraged ETF rotation strategy based on QQQ moving averages.

---

## Strategy Logic

Signals are evaluated at each day's **close** and executed at the **next day's close** — no lookahead bias.

| Condition (previous close) | Position |
|---|---|
| `price > MA_mid` | **TQQQ** 100% — 3× leveraged, strong uptrend |
| `MA_long < price ≤ MA_mid` | **QLD** 100% — 2× leveraged, moderate trend |
| `MA_long × thresh < price ≤ MA_long` | **QQQ** 100% — buffer zone, weak trend |
| `price ≤ MA_long × thresh` | **Cash** — bear guard triggered |

- **Long MA** separates the QQQ/QLD boundary (default MA200, adjustable)
- **Mid MA** separates the QLD/TQQQ boundary (default MA50, adjustable)
- **Bear threshold** controls how far below Long MA triggers a full cash exit (default 0.83)

---

## Features

### Interactive Window
- **Start Year** selector: 2000 / 2005 / 2010 / 2015 / 2020
- **Chart Type** toggle: Equity Curve · MA Lines · Drawdown · Holdings
- **Long MA slider**: snap to standard periods — MA5, 10, 20, 30, 50, 60, 100, 120, 150, 200
- **Mid MA slider**: same preset periods; auto-clamped to stay below Long MA
- **Bear Thresh slider**: 0.60 → 0.98 (step 0.01)
- **Metrics panel**: Total Return, CAGR, Max Drawdown, Sharpe, Calmar, per-position time allocation
- **Title bar**: shows excess CAGR and Max DD improvement vs QQQ Buy-and-Hold in real time

### Heatmaps (Save Heatmaps button)
Scans all valid `(Long MA, Mid MA)` combinations across all five start years and saves two sets of PNG heatmaps:

| File | What it shows |
|---|---|
| `heatmap_{year}_cagr_excess_thresh0.94.png` | Strategy CAGR **minus** QQQ B&H CAGR (percentage points). Green = outperformed. |
| `heatmap_{year}_maxdd_improvement_thresh0.94.png` | Strategy Max Drawdown **minus** QQQ B&H Max Drawdown (pp). Green = shallower drawdown. |

The bear threshold for heatmaps is fixed at **0.94** (configurable via `HEATMAP_THRESH` in the script). The colormap is symmetric around zero, with a dashed contour at the break-even line. Invalid cells (mid MA ≥ long MA) display `—`.

### Export Current Chart
Saves the currently displayed chart as a PNG to the script's directory.

---

## No Lookahead Bias

A common backtest pitfall is using the same day's close price to both generate the signal and record the return. This inflates results for short moving averages (MA5/MA10 respond strongly to the current close).

This tool corrects for this with a one-day signal lag (`.shift(1)`):

```
Day i-1 close  →  compute MA, compare price  →  generate signal
Day i   close  →  execute signal, record return
```

---

## Installation

```bash
pip install yfinance pandas numpy matplotlib
```

Python ≥ 3.10 recommended.

---

## Usage

```bash
python qqq_backtest.py
```

On first run the script downloads QQQ adjusted close prices from Yahoo Finance (1999-01-01 to today) and caches them in memory for the session.

Output files (charts, heatmaps) are saved to the **same directory as the script**.

---

## Configuration

All key parameters are at the top of `qqq_backtest.py`:

| Constant | Default | Description |
|---|---|---|
| `MA_OPTIONS` | `[5,10,20,30,50,60,100,120,150,200]` | Selectable MA periods |
| `START_YEARS` | `[2000,2005,2010,2015,2020]` | Backtest start years |
| `HEATMAP_THRESH` | `0.94` | Fixed bear-guard threshold for heatmaps |
| `OUTPUT_DIR` | script directory | Where PNG files are saved |
| `TQQQ_FEE` | `0.86% / 252` | TQQQ daily expense ratio |
| `QLD_FEE` | `0.95% / 252` | QLD daily expense ratio |
| `QQQ_FEE` | `0.20% / 252` | QQQ daily expense ratio |
| `DRAG_3X` | `0.5` | Volatility-decay coefficient for 3× ETF |
| `DRAG_2X` | `0.5` | Volatility-decay coefficient for 2× ETF |

---

## ETF Cost Model

Each day's return is adjusted for expense ratio and volatility decay:

```
r_strategy = mult × r_qqq  −  drag × (mult−1) × r_qqq²  −  daily_fee
```

The quadratic term approximates the daily rebalancing drag inherent to constant-leverage ETFs. This is a simplified model — actual TQQQ/QLD tracking error varies with market conditions.

---

## Limitations & Disclaimers

- **Simulated leverage**: The model approximates TQQQ/QLD returns from QQQ daily returns. Actual ETF performance differs due to swap costs, intraday rebalancing, and tracking error.
- **Execution assumption**: Signals execute at next-day close. In practice, slippage and end-of-day liquidity may cause differences.
- **No transaction costs**: The model does not include brokerage commissions or bid-ask spread.
- **Data source**: Yahoo Finance via `yfinance`. QQQ data starts from March 1999.
- **Past performance**: Backtested results do not guarantee future returns. Leveraged ETFs carry significant risk of large drawdowns.

---

## License

MIT
