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

## QuantConnect Backtest (real QQQ / QLD / TQQQ data, Dec 2026)

The same rotation rule was re-run on QuantConnect's LEAN engine; the code is in [`qc/`](qc/). Differences from the local tool:

- **Real ETFs, not simulated leverage:** QC total-return daily data for QQQ, QLD and TQQQ. The window therefore starts on 2010-03-01, after TQQQ's launch, and runs to 2026-12-09. Starting capital is $100,000.
- **Execution:** signal on the daily close, fill at the **next open** (the local tool fills at the next close).
- **Costs:** 2 bp of traded value per order. Idle cash earns nothing.
- **Sharpe** uses QC's US Treasury risk-free rate, so it is not comparable with the local tool's Sharpe.

| Strategy | Full 2010-03 → 2026-12<br>CAGR / Max DD / Sharpe | In-sample 2010-03 → 2018<br>CAGR / Max DD / Sharpe | Out-of-sample 2019 → 2026-12<br>CAGR / Max DD / Sharpe | Final equity | Orders |
|---|---|---|---|---:|---:|
| QQQ buy & hold | 18.09% / −35.1% / 0.69 | 15.92% / −22.8% / 0.75 | 20.41% / −34.8% / 0.65 | $1,629,782 | 1 |
| QLD buy & hold | 29.78% / −63.7% / 0.73 | 28.59% / −42.4% / 0.80 | 30.88% / −63.2% / 0.69 | $7,951,484 | 1 |
| TQQQ buy & hold | **37.39%** / −81.7% / **0.78** | **39.43%** / −58.1% / **0.86** | 34.79% / −81.2% / 0.74 | $20,700,495 | 1 |
| Trend-Layer, MA200 / MA50 / 0.83 (default) | 25.97% / −64.5% / 0.65 | 23.31% / −44.4% / 0.65 | 29.11% / −64.5% / 0.66 | $4,823,741 | 675 |
| Trend-Layer, MA150 / MA100 / 0.80 (in-sample pick) | 31.33% / −58.5% / 0.73 | 28.10% / −43.4% / 0.74 | **35.15%** / −58.5% / **0.75** | $9,700,818 | 516 |

With the default settings the strategy holds TQQQ 68% of the time, QLD 16%, QQQ 15% and cash 1%.

**How the simple optimisation was done:** [`qc/gridscan.py`](qc/gridscan.py) (parameter `which=trend`) runs inside QC on the same data. It scans long MA ∈ {100, 150, 200, 250} × mid MA ∈ {20, 30, 50, 100} × bear threshold ∈ {0.80, 0.83, 0.86, 0.90, 0.94, 0.97, 1.00}, 105 valid combinations in all (mid MA must be shorter than long MA). The pick is the one with the best **in-sample (2010-03 → 2018) Sharpe**, and the out-of-sample window is reported untouched. For the default parameters the scanner gives 26.6% full-period CAGR against 26.0% from LEAN.

**Findings:**

1. **On real ETFs the default rotation trails plain TQQQ and QLD buy-and-hold on CAGR.** It cuts the worst drawdown from −81.7% (TQQQ) to −64.5%, but that is no better than simply holding QLD (−63.7%), and it gives up about 4 points of CAGR and needs 675 orders to get there.
2. **The in-sample pick (MA150 / MA100 / 0.80) also improved out of sample:** 35.2% CAGR, Sharpe 0.75 and −58.5% max DD, against 29.1% / 0.66 / −64.5% for the default and 34.8% / 0.74 / −81.2% for TQQQ. It is the only version here with a materially shallower drawdown than TQQQ at a similar return.
3. **Caveats:** the top eight in-sample rows all use long MA = 150, and the pick's bear threshold sits at the bottom of the grid (0.80), which means the cash guard almost never fires. So the improvement comes from the TQQQ/QLD switch, not from the bear guard. There is only one out-of-sample window, and it includes 2022, so treat this as one validation and not a proof.

To reproduce, create a Python project on QC with `qc/main.py` and `qc/fees.py`. The parameters `ma_long`, `ma_mid`, `thresh`, `start` and `end` can be set as project parameters. `qc/buyhold.py` is the benchmark: put it in its own project as `main.py`.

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
