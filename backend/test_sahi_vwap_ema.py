"""Unit tests for @Sahi_HQ VWAP + 9/21 EMA Mod D & Mod E runner."""

from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sahi_vwap_ema_runner import (
    evaluate_sahi_signals,
    pick_2plus_dte_expiry,
    update_sahi_positions_lifecycle,
)


def _make_daily(ref_d: date, close_px: float) -> pd.DataFrame:
    rows = []
    for i in range(30, 0, -1):
        d = ref_d - timedelta(days=i)
        rows.append({"Date": d, "Open": close_px, "High": close_px + 20, "Low": close_px - 20, "Close": close_px})
    return pd.DataFrame(rows)


def _make_5m_cross(td: date, base: float = 25000.0, jump: float = 90.0) -> pd.DataFrame:
    rows = []
    start = datetime.combine(td, datetime.min.time().replace(hour=9, minute=15))
    # Clear downtrend (E9 < E21) followed by sharp reversal bar crossing E9 > E21 and above VWAP
    prices = [base - 1.5 * i for i in range(20)]
    prices[-1] = prices[-2] + jump
    for idx, p in enumerate(prices):
        ts = start + timedelta(minutes=5 * idx)
        rows.append({"Datetime": ts, "Open": p - 4, "High": p + 5, "Low": p - 6, "Close": p, "Volume": 10000})
    return pd.DataFrame(rows)


class TestSahiVwapEmaModDE(unittest.TestCase):
    def test_mod_d_vs_mod_e_distinct_and_overlap_filtering(self) -> None:
        # 1) Non-expiry Wednesday (2026-12-30), Spot > Daily20EMA(24800), jump=85 crosses E9>E21 with |Spot-VWAP|<=0.35% -> BOTH match!
        wed = datetime(2026, 12, 30, 10, 35)
        d_df = _make_daily(wed.date(), 24800.0)
        i_df = _make_5m_cross(wed.date(), base=25000.0, jump=85.0)
        sig_both = evaluate_sahi_signals(i_df, d_df, wed, vix=14.0)
        self.assertEqual(sig_both["modD"]["signal"], "CE")
        self.assertEqual(sig_both["modE"]["signal"], "CE")
        self.assertTrue(sig_both["overlapConsensus"])

        # 2) Same Bull cross on Tuesday Expiry Day (2026-12-29) -> Mod D skips Expiry, Mod E still fires!
        tue_exp = datetime(2026, 12, 29, 10, 35)
        i_tue = _make_5m_cross(tue_exp.date(), base=25000.0, jump=85.0)
        sig_exp = evaluate_sahi_signals(i_tue, _make_daily(tue_exp.date(), 24800.0), tue_exp, vix=14.0)
        self.assertIsNone(sig_exp["modD"]["signal"])
        self.assertEqual(sig_exp["modE"]["signal"], "CE")
        self.assertFalse(sig_exp["overlapConsensus"])

        # 3) Non-expiry Wednesday with huge >0.60% spike from VWAP -> Mod D allows (with Daily20EMA), Mod E rejects (>0.35% cap)!
        i_ext = _make_5m_cross(wed.date(), base=25000.0, jump=220.0)
        sig_ext = evaluate_sahi_signals(i_ext, d_df, wed, vix=14.0)
        self.assertEqual(sig_ext["modD"]["signal"], "CE")
        self.assertIsNone(sig_ext["modE"]["signal"])
        self.assertFalse(sig_ext["modE"]["vwapCapOk"])

    def test_independent_ledgers_be_lock_target_and_zero_quote_guard(self) -> None:
        wed = datetime(2026, 12, 30, 10, 35)
        exp = pick_2plus_dte_expiry(wed.date())
        self.assertGreaterEqual((exp - wed.date()).days, 2)

        with tempfile.TemporaryDirectory() as tmp:
            pos_file = Path(tmp) / "sahi_pos.json"
            ltp = {"px": 150.0}

            def fake_quote(exp_iso, strike, opt_t, pick_strike=False):
                if pick_strike:
                    return 25000, "PICKED"
                return ltp["px"], "MOCK"

            sig_pack = {
                "spot": 25010.0,
                "vwapDistPct": 0.18,
                "overlapConsensus": True,
                "modD": {"code": "MOD_D", "name": "Mod D", "signal": "CE"},
                "modE": {"code": "MOD_E", "name": "Mod E", "signal": "CE"},
            }
            ledger, sums, evs = update_sahi_positions_lifecycle(sig_pack, wed, fake_quote, positions_path=pos_file)
            self.assertEqual(sums["combined"]["openTrades"], 2)
            self.assertEqual(sums["modD"]["openTrades"], 1)
            self.assertEqual(sums["modE"]["openTrades"], 1)
            self.assertEqual(len(evs), 2)
            self.assertTrue(all(t["buyPrice"] == 150.0 and t["isOverlapConsensus"] for t in ledger["trades"]))

            # Transient zero quote should NOT trigger false SL
            ltp["px"] = 0.0
            _, sums_zero, _ = update_sahi_positions_lifecycle({"overlapConsensus": False, "modD": {"signal": None}, "modE": {"signal": None}}, datetime(2026, 12, 30, 10, 40), fake_quote, positions_path=pos_file)
            self.assertEqual(sums_zero["combined"]["openTrades"], 2)

            # Rally +35% (202.5) activates Breakeven Lock at Cost +2% (153.0), then pullback to 152 triggers BE_STOP!
            ltp["px"] = 202.5
            led_be, _, _ = update_sahi_positions_lifecycle({"overlapConsensus": False, "modD": {"signal": None}, "modE": {"signal": None}}, datetime(2026, 12, 30, 11, 15), fake_quote, positions_path=pos_file)
            self.assertTrue(all(t["breakevenLocked"] and t["stopLoss"] == 153.0 for t in led_be["trades"]))

            ltp["px"] = 152.0
            led_exit, sums_exit, ev_ex = update_sahi_positions_lifecycle({"overlapConsensus": False, "modD": {"signal": None}, "modE": {"signal": None}}, datetime(2026, 12, 30, 11, 30), fake_quote, positions_path=pos_file)
            self.assertEqual(sums_exit["combined"]["openTrades"], 0)
            self.assertEqual(sums_exit["combined"]["closedTrades"], 2)
            self.assertEqual(len(ev_ex), 2)
            self.assertTrue(all(t["status"] == "BE_STOP" and t["exitPrice"] == 152.0 for t in led_exit["trades"]))


if __name__ == "__main__":
    unittest.main()
