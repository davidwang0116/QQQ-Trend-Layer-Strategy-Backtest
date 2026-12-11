# region imports
from AlgorithmImports import *
# endregion

from fees import FeeInit
# QQQ Trend-Layer rotation -- QuantConnect LEAN port (real QQQ / QLD / TQQQ data)
#   prev close > MA_mid                      -> TQQQ 100%
#   MA_long < prev close <= MA_mid           -> QLD  100%
#   MA_long*thresh < prev close <= MA_long   -> QQQ  100%
#   prev close <= MA_long*thresh             -> cash
# Signal on the daily close, orders fill at the next open.

PARAMS = {"ma_long": 200, "ma_mid": 50, "thresh": 0.83,
          "start": "2010-03-01", "end": "2026-12-09", "cash": 100000}


class TrendLayer(QCAlgorithm):
    def initialize(self):
        p = PARAMS
        self.ma_long_n = int(self.get_parameter("ma_long", p["ma_long"]))
        self.ma_mid_n = int(self.get_parameter("ma_mid", p["ma_mid"]))
        self.thresh = float(self.get_parameter("thresh", p["thresh"]))
        s = datetime.strptime(self.get_parameter("start", p["start"]), "%Y-%m-%d")
        e = datetime.strptime(self.get_parameter("end", p["end"]), "%Y-%m-%d")
        self.set_start_date(s.year, s.month, s.day)
        self.set_end_date(e.year, e.month, e.day)
        self.set_cash(p["cash"])
        self.set_brokerage_model(BrokerageName.INTERACTIVE_BROKERS_BROKERAGE, AccountType.MARGIN)  # margin acct: no T+1 settlement lock; weights stay <= 99%
        self.set_security_initializer(FeeInit(self))
        self.qqq = self.add_equity("QQQ", Resolution.DAILY).symbol
        self.qld = self.add_equity("QLD", Resolution.DAILY).symbol
        self.tqqq = self.add_equity("TQQQ", Resolution.DAILY).symbol
        self.ml = self.sma(self.qqq, self.ma_long_n, Resolution.DAILY)
        self.mm = self.sma(self.qqq, self.ma_mid_n, Resolution.DAILY)
        self.set_benchmark(self.qqq)
        self.set_warm_up(self.ma_long_n + 5, Resolution.DAILY)
        self.state = None
        self.count = {"TQQQ": 0, "QLD": 0, "QQQ": 0, "CASH": 0}

    def on_data(self, data):
        if self.is_warming_up or not self.ml.is_ready or not self.mm.is_ready:
            return
        if not data.bars.contains_key(self.qqq):
            return
        px = data.bars[self.qqq].close
        vl, vm = self.ml.current.value, self.mm.current.value
        if px <= vl * self.thresh:
            st = "CASH"
        elif px <= vl:
            st = "QQQ"
        elif px <= vm:
            st = "QLD"
        else:
            st = "TQQQ"
        self.count[st] += 1
        if st == self.state:
            return
        self.state = st
        targets = []
        for name, sym in (("QQQ", self.qqq), ("QLD", self.qld), ("TQQQ", self.tqqq)):
            targets.append(PortfolioTarget(sym, 0.98 if name == st else 0.0))
        self.set_holdings(targets)

    def on_end_of_algorithm(self):
        n = max(sum(self.count.values()), 1)
        for k, v in self.count.items():
            self.set_runtime_statistic(f"{k}%", f"{100*v/n:.1f}")
