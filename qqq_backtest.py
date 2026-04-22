"""
QQQ Trend-Layer Strategy Backtest — Interactive Single Window
=============================================================
Signal logic (evaluated at each day's close, executed next day):

  prev_close > MA_mid                          →  TQQQ 100%  (3× leveraged)
  MA_long < prev_close <= MA_mid               →  QLD  100%  (2× leveraged)
  MA_long * thresh < prev_close <= MA_long     →  QQQ  100%  (buffer)
  prev_close <= MA_long * thresh               →  Cash        (bear guard)

No lookahead bias: signals are formed on day i-1 close and executed on day i.

Install:  pip install yfinance pandas numpy matplotlib
Run:      python qqq_backtest.py
"""

import warnings
warnings.filterwarnings("ignore")

import os
import platform
import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.gridspec as gridspec
from matplotlib.widgets import Slider, Button, RadioButtons
from matplotlib.patches import Patch
import yfinance as yf
from datetime import datetime

# ── Output directory: same folder as this script ──────────────────────────
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

def _out(filename):
    path = os.path.join(OUTPUT_DIR, filename)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    return path

# ── MA presets (standard technical-analysis periods) ──────────────────────
MA_OPTIONS     = [5, 10, 20, 30, 50, 60, 100, 120, 150, 200]
START_YEARS    = [2000, 2005, 2010, 2015, 2020]
HEATMAP_THRESH = 0.94          # fixed bear-guard threshold for heatmaps

# ── ETF cost model ─────────────────────────────────────────────────────────
TQQQ_FEE = 0.0086 / 252       # TQQQ expense ratio (annualised / 252)
QLD_FEE  = 0.0095 / 252       # QLD  expense ratio
QQQ_FEE  = 0.0020 / 252       # QQQ  expense ratio
DRAG_3X  = 0.5                 # volatility-decay coefficient for 3× ETF
DRAG_2X  = 0.5                 # volatility-decay coefficient for 2× ETF

# ── Colour palette ─────────────────────────────────────────────────────────
C = dict(
    strategy="#378ADD",
    qqq_bh  ="#888780",
    TQQQ    ="#1D9E75",
    QLD     ="#7F77DD",
    QQQ     ="#BA7517",
    Cash    ="#B4B2A9",
    ma_long ="#D85A30",
    ma_mid  ="#7F77DD",
    dd      ="#D85A30",
    bg      ="#FAFAF8",
)
HOLD_COLORS = {3: C["TQQQ"], 2: C["QLD"], 1: C["QQQ"], 0: C["Cash"]}

# ══════════════════════════════════════════════════════════════════════════
#  Data (cached)
# ══════════════════════════════════════════════════════════════════════════
_CACHE: dict = {}

def fetch_price(start: str = "1999-01-01") -> pd.Series:
    if start in _CACHE:
        return _CACHE[start]
    end = datetime.today().strftime("%Y-%m-%d")
    print(f"  Downloading QQQ  {start} → {end} ...")
    df = yf.download("QQQ", start=start, end=end, auto_adjust=True, progress=False)
    if df.empty:
        raise RuntimeError("Download failed. Check network or yfinance version.")
    s = df["Close"].squeeze()
    s.index = pd.to_datetime(s.index)
    _CACHE[start] = s
    print(f"  {len(s)} trading days loaded.\n")
    return s

# ══════════════════════════════════════════════════════════════════════════
#  Backtest engine  (no lookahead bias)
# ══════════════════════════════════════════════════════════════════════════
def _lev_ret(r: float, mult: int, drag: float, fee: float) -> float:
    """Daily return of a leveraged ETF given underlying return r."""
    return mult * r - drag * (mult - 1) * r**2 - fee


def run_backtest(
    price: pd.Series,
    ma_long: int,
    ma_mid:  int,
    thresh:  float,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """
    Returns (equity, holding, ma_long_series, ma_mid_series).

    Lookahead prevention via .shift(1):
      Signal on row i uses price[i-1], MA_long[i-1], MA_mid[i-1].
      That signal is executed on day i (return = price[i]/price[i-1]-1).
    """
    assert ma_mid < ma_long, "Mid MA must be strictly less than Long MA."

    ml = price.rolling(ma_long).mean()
    mm = price.rolling(ma_mid).mean()

    # Shift by 1 so today's signal only sees yesterday's data
    p_lag  = price.shift(1)
    ml_lag = ml.shift(1)
    mm_lag = mm.shift(1)

    n      = len(price)
    equity = np.ones(n)
    hold   = np.zeros(n, dtype=int)

    for i in range(1, n):
        p  = p_lag.iloc[i]
        vl = ml_lag.iloc[i]
        vm = mm_lag.iloc[i]

        if pd.isna(vl) or pd.isna(vm) or pd.isna(p):
            sig = 0
        elif p <= vl * thresh:
            sig = 0          # Cash  — bear guard triggered
        elif p <= vl:
            sig = 1          # QQQ   — buffer zone
        elif p <= vm:
            sig = 2          # QLD   — moderate trend
        else:
            sig = 3          # TQQQ  — strong uptrend

        hold[i] = sig
        r = (price.iloc[i] - price.iloc[i - 1]) / price.iloc[i - 1]

        if   sig == 3: pr = _lev_ret(r, 3, DRAG_3X, TQQQ_FEE)
        elif sig == 2: pr = _lev_ret(r, 2, DRAG_2X, QLD_FEE)
        elif sig == 1: pr = r - QQQ_FEE
        else:          pr = 0.0

        equity[i] = equity[i - 1] * (1.0 + pr)

    idx = price.index
    return (
        pd.Series(equity,    index=idx),
        pd.Series(hold,      index=idx),
        pd.Series(ml.values, index=idx),
        pd.Series(mm.values, index=idx),
    )


def calc_metrics(equity: pd.Series, hold: pd.Series) -> dict:
    rets   = equity.pct_change().dropna()
    years  = len(equity) / 252
    total  = equity.iloc[-1] / equity.iloc[0] - 1
    cagr   = (equity.iloc[-1] / equity.iloc[0]) ** (1 / max(years, 0.01)) - 1
    peak   = equity.cummax()
    dd     = (equity - peak) / peak
    sharpe = rets.mean() / rets.std() * np.sqrt(252) if rets.std() > 0 else 0.0
    max_dd = dd.min()
    calmar = cagr / abs(max_dd) if max_dd != 0 else 0.0
    hp     = {k: (hold == k).mean() for k in range(4)}
    return dict(total=total, cagr=cagr, max_dd=max_dd,
                sharpe=sharpe, calmar=calmar, dd=dd, hp=hp)


def calc_bh_metrics(price: pd.Series) -> dict:
    """QQQ Buy-and-Hold metrics for the same period (benchmark)."""
    eq   = price / price.iloc[0]
    hold = pd.Series(np.ones(len(price), dtype=int) * 3, index=price.index)  # dummy
    rets  = eq.pct_change().dropna()
    years = len(eq) / 252
    cagr  = (eq.iloc[-1]) ** (1 / max(years, 0.01)) - 1
    peak  = eq.cummax()
    dd    = (eq - peak) / peak
    return dict(cagr=cagr, max_dd=dd.min())


# ══════════════════════════════════════════════════════════════════════════
#  Heatmaps  (benchmark-relative, saved silently)
# ══════════════════════════════════════════════════════════════════════════
def save_heatmaps(price_all: pd.Series) -> None:
    """
    For every start year, scan all valid (MA_long, MA_mid) pairs.
    Each cell shows:
      CAGR heatmap  : strategy CAGR  − QQQ B&H CAGR   (pp excess)
      MaxDD heatmap : strategy MaxDD − QQQ B&H MaxDD   (pp improvement, positive = less drawdown)

    Bear-guard threshold fixed at HEATMAP_THRESH.
    Saves PNG files silently; no popup window.
    """
    import matplotlib as mpl
    orig_backend = mpl.get_backend()
    mpl.use("Agg")

    thresh = HEATMAP_THRESH
    n_long = len(MA_OPTIONS)
    n_mid  = len(MA_OPTIONS)

    for sy in START_YEARS:
        px = price_all[price_all.index >= f"{sy}-01-01"]
        if px.empty:
            continue

        # ── Benchmark ──────────────────────────────────────────────────
        bh = calc_bh_metrics(px)
        bh_cagr  = bh["cagr"]  * 100   # percent
        bh_maxdd = bh["max_dd"] * 100  # percent (negative number)

        cagr_mat  = np.full((n_long, n_mid), np.nan)
        maxdd_mat = np.full((n_long, n_mid), np.nan)

        n_valid = sum(1 for ml in MA_OPTIONS for mm in MA_OPTIONS if mm < ml)
        done = 0
        print(f"  [{sy}] QQQ B&H CAGR={bh_cagr:.2f}%  MaxDD={bh_maxdd:.1f}%")
        print(f"  [{sy}] computing {n_valid} MA pairs ...", end="", flush=True)

        for i, ml in enumerate(MA_OPTIONS):
            for j, mm in enumerate(MA_OPTIONS):
                if mm >= ml:
                    continue
                try:
                    eq, ho, *_ = run_backtest(px, ml, mm, thresh)
                    met = calc_metrics(eq, ho)
                    # Excess CAGR vs benchmark (positive = outperformed)
                    cagr_mat[i, j]  = met["cagr"]  * 100 - bh_cagr
                    # DD improvement vs benchmark (positive = less drawdown)
                    maxdd_mat[i, j] = met["max_dd"] * 100 - bh_maxdd
                    done += 1
                except Exception:
                    pass
        print(f" done ({done} pairs)")

        y_labels = [f"MA{v}" for v in MA_OPTIONS]
        x_labels = [f"MA{v}" for v in MA_OPTIONS]

        configs = [
            (
                cagr_mat,
                "CAGR Excess vs QQQ B&H (pp)",
                "RdYlGn",
                ".1f", "pp",
                "cagr_excess",
                f"Strategy CAGR minus QQQ Buy-and-Hold CAGR  |  Bear thresh ×{thresh}"
                f"\nPositive (green) = strategy outperformed  |  Start year {sy}",
            ),
            (
                maxdd_mat,
                "Max Drawdown Improvement vs QQQ B&H (pp)",
                "RdYlGn",           # green = improved (less drawdown)
                ".1f", "pp",
                "maxdd_improvement",
                f"Strategy MaxDD minus QQQ B&H MaxDD  |  Bear thresh ×{thresh}"
                f"\nPositive (green) = strategy had shallower drawdown  |  Start year {sy}",
            ),
        ]

        for mat, cb_label, cmap, fmt, unit, mkey, title in configs:
            valid = mat[~np.isnan(mat)]
            if len(valid) == 0:
                continue

            # Centre colormap symmetrically around zero
            abs_max = max(abs(valid.min()), abs(valid.max()))
            vmin, vmax = -abs_max, abs_max

            fig, ax = plt.subplots(figsize=(11, 8), facecolor=C["bg"])
            masked = np.ma.masked_invalid(mat)
            im = ax.imshow(masked, cmap=cmap, aspect="auto",
                           vmin=vmin, vmax=vmax, origin="upper")

            ax.set_xticks(range(n_mid))
            ax.set_xticklabels(x_labels, rotation=45, ha="right", fontsize=8)
            ax.set_yticks(range(n_long))
            ax.set_yticklabels(y_labels, fontsize=8)
            ax.set_xlabel("Mid MA  (QLD / TQQQ boundary)", fontsize=9)
            ax.set_ylabel("Long MA  (QQQ / QLD boundary)", fontsize=9)

            # Add zero contour line
            try:
                ax.contour(masked, levels=[0], colors=["#2C2C2A"],
                           linewidths=0.8, linestyles="--")
            except Exception:
                pass

            for i in range(n_long):
                for j in range(n_mid):
                    v = mat[i, j]
                    if np.isnan(v):
                        ax.text(j, i, "—", ha="center", va="center",
                                fontsize=7, color="#cccccc")
                    else:
                        # White text on strongly saturated cells, dark otherwise
                        norm = (v - vmin) / (vmax - vmin + 1e-9)
                        txt_c = "white" if norm < 0.25 or norm > 0.75 else "#2C2C2A"
                        sign  = "+" if v > 0 else ""
                        ax.text(j, i, f"{sign}{v:{fmt}}{unit}",
                                ha="center", va="center",
                                fontsize=7.5, color=txt_c)

            cb = plt.colorbar(im, ax=ax, fraction=0.025, pad=0.02)
            cb.set_label(cb_label, fontsize=8)
            ax.set_title(title, fontsize=10, fontweight="bold", pad=10)

            # Annotation: invalid cells
            ax.text(0.01, -0.08,
                    "Cells above the diagonal (mid MA ≥ long MA) are invalid and shown as —",
                    transform=ax.transAxes, fontsize=7.5, color="#888780")

            plt.tight_layout()
            fname = _out(f"heatmap_{sy}_{mkey}_thresh{thresh}.png")
            plt.savefig(fname, dpi=150, bbox_inches="tight")
            plt.close(fig)
            print(f"    Saved: {fname}")

    mpl.use(orig_backend)
    print(f"\nAll heatmaps saved to: {OUTPUT_DIR}\n")


# ══════════════════════════════════════════════════════════════════════════
#  Interactive window
# ══════════════════════════════════════════════════════════════════════════
class BacktestApp:

    def __init__(self, price_all: pd.Series) -> None:
        self.price_all    = price_all
        self.ma_long_idx  = MA_OPTIONS.index(200)
        self.ma_mid_idx   = MA_OPTIONS.index(50)
        self.thresh       = 0.83
        self.sy_idx       = 4           # default: 2020
        self.view         = "equity"

        self._build_figure()
        self._update()
        plt.show()

    # ── Layout ────────────────────────────────────────────────────────────
    def _build_figure(self) -> None:
        self.fig = plt.figure(figsize=(16, 9), facecolor=C["bg"])
        self.fig.canvas.manager.set_window_title("QQQ Trend-Layer Backtest")

        gs = gridspec.GridSpec(
            1, 2, figure=self.fig,
            width_ratios=[4.2, 1.1],
            left=0.05, right=0.985,
            top=0.90, bottom=0.22,
        )
        self.ax = self.fig.add_subplot(gs[0])
        self.ax.set_facecolor(C["bg"])

        gs_r = gridspec.GridSpecFromSubplotSpec(
            10, 1, subplot_spec=gs[1], hspace=0.65)

        # ── Start year radio ──────────────────────────────────────────────
        ax_sy = self.fig.add_subplot(gs_r[0:2])
        ax_sy.set_facecolor(C["bg"])
        ax_sy.set_title("Start Year", fontsize=8, pad=1)
        self.radio_sy = RadioButtons(
            ax_sy, labels=[str(y) for y in START_YEARS],
            active=4, activecolor=C["strategy"])
        self.radio_sy.on_clicked(self._on_sy)

        # ── Chart type radio ──────────────────────────────────────────────
        ax_view = self.fig.add_subplot(gs_r[3:6])
        ax_view.set_facecolor(C["bg"])
        ax_view.set_title("Chart Type", fontsize=8, pad=1)
        self._view_labels = ["Equity Curve", "MA Lines", "Drawdown", "Holdings"]
        self._view_keys   = ["equity",       "ma",       "drawdown", "holdings"]
        self.radio_view = RadioButtons(
            ax_view, labels=self._view_labels,
            active=0, activecolor=C["strategy"])
        self.radio_view.on_clicked(self._on_view)

        # ── Metrics panel ─────────────────────────────────────────────────
        ax_info = self.fig.add_subplot(gs_r[6:])
        ax_info.axis("off")
        ax_info.set_facecolor(C["bg"])
        self.ax_info = ax_info

        metric_rows = [
            ("Total Return", "total"),
            ("CAGR",         "cagr"),
            ("Max DD",       "max_dd"),
            ("Sharpe",       "sharpe"),
            ("Calmar",       "calmar"),
            ("TQQQ %",       "hp3"),
            ("QLD %",        "hp2"),
            ("QQQ %",        "hp1"),
            ("Cash %",       "hp0"),
        ]
        self._info_rows = metric_rows
        self._info_txt: dict = {}
        for i, (lbl, key) in enumerate(metric_rows):
            y = 0.97 - i * 0.107
            ax_info.text(0.04, y, lbl, transform=ax_info.transAxes,
                         fontsize=8, color="#888780", va="top")
            self._info_txt[key] = ax_info.text(
                0.98, y, "—", transform=ax_info.transAxes,
                fontsize=9, fontweight="bold", ha="right", va="top",
                color="#2C2C2A")
        ax_info.set_title("Metrics", fontsize=8, pad=2)

        # ── Long MA slider ────────────────────────────────────────────────
        ax_sl_ml = self.fig.add_axes([0.05, 0.155, 0.57, 0.025])
        self.sl_long = Slider(
            ax_sl_ml, "Long MA",
            valmin=0, valmax=len(MA_OPTIONS) - 1,
            valinit=self.ma_long_idx, valstep=1,
            color=C["ma_long"])
        self.sl_long.valtext.set_text(f"MA{MA_OPTIONS[self.ma_long_idx]}")
        self.sl_long.on_changed(self._on_slider)

        # ── Mid MA slider ─────────────────────────────────────────────────
        ax_sl_mm = self.fig.add_axes([0.05, 0.115, 0.57, 0.025])
        self.sl_mid = Slider(
            ax_sl_mm, "Mid MA",
            valmin=0, valmax=len(MA_OPTIONS) - 1,
            valinit=self.ma_mid_idx, valstep=1,
            color=C["ma_mid"])
        self.sl_mid.valtext.set_text(f"MA{MA_OPTIONS[self.ma_mid_idx]}")
        self.sl_mid.on_changed(self._on_slider)

        # ── Bear threshold slider ─────────────────────────────────────────
        ax_sl_th = self.fig.add_axes([0.05, 0.075, 0.57, 0.025])
        self.sl_thresh = Slider(
            ax_sl_th, "Bear Thresh x",
            valmin=0.60, valmax=0.98, valinit=0.83, valstep=0.01,
            color="#888780")
        self.sl_thresh.on_changed(self._on_slider)

        # ── Buttons ───────────────────────────────────────────────────────
        ax_b1 = self.fig.add_axes([0.05, 0.025, 0.185, 0.038])
        self.btn_heatmap = Button(
            ax_b1, "Save Heatmaps",
            color="#E6F1FB", hovercolor="#B5D4F4")
        self.btn_heatmap.on_clicked(self._on_heatmap)

        ax_b2 = self.fig.add_axes([0.245, 0.025, 0.185, 0.038])
        self.btn_export = Button(
            ax_b2, "Export Chart",
            color="#EAF3DE", hovercolor="#C0DD97")
        self.btn_export.on_clicked(self._on_export)

    # ── Callbacks ─────────────────────────────────────────────────────────
    def _on_slider(self, _=None) -> None:
        li = int(round(self.sl_long.val))
        mi = int(round(self.sl_mid.val))
        if mi >= li:                       # enforce mid < long
            mi = max(0, li - 1)
            self.sl_mid.set_val(mi)
        self.ma_long_idx = li
        self.ma_mid_idx  = mi
        self.thresh = round(self.sl_thresh.val, 2)
        self.sl_long.valtext.set_text(f"MA{MA_OPTIONS[li]}")
        self.sl_mid.valtext.set_text( f"MA{MA_OPTIONS[mi]}")
        self._update()

    def _on_sy(self, label: str) -> None:
        self.sy_idx = START_YEARS.index(int(label))
        self._update()

    def _on_view(self, label: str) -> None:
        if label in self._view_labels:
            self.view = self._view_keys[self._view_labels.index(label)]
        self._update()

    def _on_heatmap(self, _=None) -> None:
        print("\nGenerating benchmark-relative heatmaps (background, no popup)...")
        print(f"  Save location: {OUTPUT_DIR}")
        save_heatmaps(self.price_all)

    def _on_export(self, _=None) -> None:
        sy = START_YEARS[self.sy_idx]
        ml = MA_OPTIONS[self.ma_long_idx]
        mm = MA_OPTIONS[self.ma_mid_idx]
        fn = _out(f"chart_{sy}_long{ml}_mid{mm}_t{self.thresh}_{self.view}.png")
        self.fig.savefig(fn, dpi=150, bbox_inches="tight")
        print(f"  Exported: {fn}")

    # ── Main update ───────────────────────────────────────────────────────
    def _update(self) -> None:
        sy      = START_YEARS[self.sy_idx]
        ma_long = MA_OPTIONS[self.ma_long_idx]
        ma_mid  = MA_OPTIONS[self.ma_mid_idx]
        thresh  = self.thresh

        price = self.price_all[self.price_all.index >= f"{sy}-01-01"].copy()
        if price.empty:
            return

        try:
            equity, hold, ml_s, mm_s = run_backtest(price, ma_long, ma_mid, thresh)
        except AssertionError:
            return

        m  = calc_metrics(equity, hold)
        bh = calc_bh_metrics(price)
        hp = m["hp"]

        # ── Update metric panel ──────────────────────────────────────────
        def _col(v, key):
            if key == "max_dd":            return C["dd"]
            if key in ("cagr", "total"):   return C["TQQQ"] if v > 0 else C["dd"]
            if key in ("sharpe", "calmar"):return C["TQQQ"] if v > 1 else "#2C2C2A"
            return "#5F5E5A"

        info_vals = dict(
            total  =(f"{m['total']*100:.1f}%",   m["total"]),
            cagr   =(f"{m['cagr']*100:.2f}%",    m["cagr"]),
            max_dd =(f"{m['max_dd']*100:.1f}%",  m["max_dd"]),
            sharpe =(f"{m['sharpe']:.2f}",         m["sharpe"]),
            calmar =(f"{m['calmar']:.2f}",         m["calmar"]),
            hp3    =(f"{hp[3]*100:.1f}%",          None),
            hp2    =(f"{hp[2]*100:.1f}%",          None),
            hp1    =(f"{hp[1]*100:.1f}%",          None),
            hp0    =(f"{hp[0]*100:.1f}%",          None),
        )
        for key, (txt, raw) in info_vals.items():
            t = self._info_txt[key]
            t.set_text(txt)
            t.set_color(_col(raw, key) if raw is not None else "#5F5E5A")

        # ── Redraw main chart ────────────────────────────────────────────
        self.ax.cla()
        self.ax.set_facecolor(C["bg"])

        if   self.view == "equity":   self._draw_equity(price, equity, hold, m, bh)
        elif self.view == "ma":       self._draw_ma(price, ml_s, mm_s, ma_long, ma_mid, thresh, hold)
        elif self.view == "drawdown": self._draw_drawdown(m)
        elif self.view == "holdings": self._draw_holdings(hold)

        excess_cagr = (m["cagr"] - bh["cagr"]) * 100
        excess_dd   = (m["max_dd"] - bh["max_dd"]) * 100
        sign_c = "+" if excess_cagr >= 0 else ""
        sign_d = "+" if excess_dd   >= 0 else ""

        self.fig.suptitle(
            f"QQQ Trend-Layer  |  Start {sy}  |  "
            f"Long MA{ma_long}  ·  Mid MA{ma_mid}  |  Bear Thresh {thresh}\n"
            f"CAGR {m['cagr']*100:.2f}% ({sign_c}{excess_cagr:.1f}pp vs B&H)   "
            f"MaxDD {m['max_dd']*100:.1f}% ({sign_d}{excess_dd:.1f}pp vs B&H)   "
            f"Sharpe {m['sharpe']:.2f}   Calmar {m['calmar']:.2f}",
            fontsize=9.5, y=0.99, color="#444441")

        self.fig.canvas.draw_idle()

    # ── Holding background bands ──────────────────────────────────────────
    def _hold_bg(self, ax, hold: pd.Series) -> None:
        prev_s, prev_d = hold.iloc[0], hold.index[0]
        for i in range(1, len(hold)):
            if hold.iloc[i] != prev_s or i == len(hold) - 1:
                ax.axvspan(prev_d, hold.index[i],
                           alpha=0.07, color=HOLD_COLORS[prev_s], lw=0)
                prev_s, prev_d = hold.iloc[i], hold.index[i]

    # ── Equity curve ──────────────────────────────────────────────────────
    def _draw_equity(self, price, equity, hold, m, bh) -> None:
        ax = self.ax
        bh_nav = price / price.iloc[0]
        self._hold_bg(ax, hold)
        ax.plot(equity.index, equity.values,
                color=C["strategy"], lw=1.8, zorder=3, label="Strategy NAV")
        ax.plot(bh_nav.index, bh_nav.values,
                color=C["qqq_bh"], lw=1.1, ls="--", zorder=2, label="QQQ Buy&Hold")
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"{x:.2f}x"))
        ax.set_ylabel("NAV (log scale)", fontsize=9)
        patches = [
            Patch(color=HOLD_COLORS[3], alpha=0.5, label="TQQQ"),
            Patch(color=HOLD_COLORS[2], alpha=0.5, label="QLD"),
            Patch(color=HOLD_COLORS[1], alpha=0.5, label="QQQ"),
            Patch(color=HOLD_COLORS[0], alpha=0.5, label="Cash"),
        ]
        h, l = ax.get_legend_handles_labels()
        ax.legend(h + patches, l + [p.get_label() for p in patches],
                  fontsize=8, framealpha=0.7, ncol=3, loc="upper left")
        ax.grid(alpha=0.25, lw=0.5)
        ax.set_title("Equity Curve", fontsize=10, pad=6)

    # ── MA lines ──────────────────────────────────────────────────────────
    def _draw_ma(self, price, ml_s, mm_s, ma_long, ma_mid, thresh, hold) -> None:
        ax = self.ax
        self._hold_bg(ax, hold)
        ax.plot(price.index, price.values,
                color="#2C2C2A", lw=0.8, alpha=0.75, label="QQQ")
        ax.plot(ml_s.index, ml_s.values,
                color=C["ma_long"], lw=1.5, label=f"MA{ma_long} (Long)")
        ax.plot(mm_s.index, mm_s.values,
                color=C["ma_mid"], lw=1.5, ls="-.", label=f"MA{ma_mid} (Mid)")
        ax.fill_between(price.index, ml_s * thresh, ml_s,
                        alpha=0.14, color=C["dd"],
                        label=f"Cash zone  x{thresh} → x1.0")
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"${x:.0f}"))
        ax.set_ylabel("QQQ Price (log)", fontsize=9)
        ax.legend(fontsize=8.5, framealpha=0.7)
        ax.grid(alpha=0.25, lw=0.5)
        ax.set_title("QQQ Price & Moving Averages", fontsize=10, pad=6)

    # ── Drawdown ──────────────────────────────────────────────────────────
    def _draw_drawdown(self, m) -> None:
        ax = self.ax
        dd = m["dd"]
        ax.fill_between(dd.index, dd.values * 100, 0,
                        color=C["dd"], alpha=0.35, label="Strategy Drawdown")
        ax.plot(dd.index, dd.values * 100, color=C["dd"], lw=0.9)
        ax.axhline(m["max_dd"] * 100, color=C["ma_mid"], lw=1.1, ls="--",
                   label=f"Max DD  {m['max_dd']*100:.1f}%")
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"{x:.0f}%"))
        ax.set_ylabel("Drawdown (%)", fontsize=9)
        ax.legend(fontsize=8.5, framealpha=0.7)
        ax.grid(alpha=0.25, lw=0.5)
        ax.set_title("Drawdown Curve", fontsize=10, pad=6)

    # ── Yearly holdings ───────────────────────────────────────────────────
    def _draw_holdings(self, hold: pd.Series) -> None:
        ax = self.ax
        hdf = pd.DataFrame({"h": hold.values}, index=hold.index)
        hdf["year"] = hdf.index.year
        yr = (hdf.groupby("year")["h"]
              .value_counts(normalize=True)
              .unstack(fill_value=0))
        for c in range(4):
            if c not in yr.columns:
                yr[c] = 0.0
        yr = yr[[3, 2, 1, 0]]
        labels_map = {3: "TQQQ", 2: "QLD", 1: "QQQ", 0: "Cash"}
        bottom = np.zeros(len(yr))
        for c in [3, 2, 1, 0]:
            vals = yr[c].values * 100
            ax.bar(yr.index, vals, bottom=bottom,
                   color=HOLD_COLORS[c], alpha=0.85,
                   label=labels_map[c], width=0.75)
            for xi, (v, b) in enumerate(zip(vals, bottom)):
                if v > 8:
                    ax.text(yr.index[xi], b + v / 2,
                            f"{v:.0f}%", ha="center", va="center",
                            fontsize=7.5, color="white", fontweight="bold")
            bottom += vals
        ax.set_ylim(0, 108)
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"{x:.0f}%"))
        ax.set_ylabel("Holdings (%)", fontsize=9)
        ax.set_xlabel("Year", fontsize=9)
        ax.legend(fontsize=8.5, framealpha=0.7, ncol=4, loc="upper right")
        ax.grid(axis="y", alpha=0.25, lw=0.5)
        ax.set_title("Yearly Holdings Distribution", fontsize=10, pad=6)


# ══════════════════════════════════════════════════════════════════════════
#  Entry point
# ══════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    if platform.system() == "Darwin":
        matplotlib.use("MacOSX")
    else:
        for backend in ("TkAgg", "Qt5Agg", "Qt6Agg"):
            try:
                matplotlib.use(backend)
                break
            except Exception:
                continue

    print("=" * 60)
    print("  QQQ Trend-Layer Strategy Backtest")
    print(f"  MA options        : {MA_OPTIONS}")
    print(f"  Heatmap threshold : {HEATMAP_THRESH}  (fixed for heatmaps)")
    print(f"  Output directory  : {OUTPUT_DIR}")
    print("=" * 60 + "\n")

    price_all = fetch_price(start="1999-01-01")
    app = BacktestApp(price_all)
