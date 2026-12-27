"""Unit tests for NIFTY Quiet Breakout BTST Strategy & Live Comparison Tracker."""

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from nifty_btst_buying_runner import (
    evaluate_btst_signal,
    pick_12plus_dte_expiry,
    update_btst_positions_lifecycle,
)


def _make_daily_and_intraday(session_dt: datetime, open_px: float, cur_px: float, prev_high: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    prev_day = pd.Timestamp(session_dt.date()) - pd.Timedelta(days=1)
    daily_df = pd.DataFrame({
        "Date": [prev_day - pd.Timedelta(days=2), prev_day - pd.Timedelta(days=1), prev_day],
        "Open": [prev_high - 120, prev_high - 80, prev_high - 60],
        "High": [prev_high - 40, prev_high - 20, prev_high],
        "Low": [prev_high - 160, prev_high - 130, prev_high - 110],
        "Close": [prev_high - 70, prev_high - 40, prev_high - 15],
    })

    # 30 bars prior + today session gently rising from open_px -> cur_px so 9>21 EMA and RSI in 52-68
    prev_bars = pd.date_range(prev_day.replace(hour=9, minute=15), periods=25, freq="15min")
    prev_closes = np.array([open_px - 80 + (idx % 3 - 1) * 18.0 + idx * 3.0 for idx in range(25)])
    today_bars = pd.date_range(datetime.combine(session_dt.date(), datetime.min.time().replace(hour=9, minute=15)), end=session_dt, freq="15min")
    # Realistic choppy-uptrend climb so Wilder RSI lands cleanly inside 52-68
    n_t = len(today_bars)
    t_closes = np.linspace(open_px, cur_px, n_t)
    for idx in range(1, n_t - 2):
        t_closes[idx] += (-12.0 if idx % 2 == 1 else 6.0)
    t_closes[-2] = cur_px - 12.0
    t_closes[-1] = cur_px
    all_ts = list(prev_bars) + list(today_bars)
    all_c = list(prev_closes) + list(t_closes)
    df_i = pd.DataFrame({
        "Datetime": all_ts,
        "Open": [c - 1.5 for c in all_c],
        "High": [c + 3.0 for c in all_c],
        "Low": [c - 3.0 for c in all_c],
        "Close": all_c,
    })
    first_today_idx = len(prev_bars)
    df_i.loc[first_today_idx, "Open"] = open_px
    return daily_df, df_i


class TestNiftyBtstBuying(unittest.TestCase):
    def test_blocks_tuesday_and_overstretched_chase_allows_calm_breakout(self) -> None:
        # Monday 2026-12-21 at 14:45 -> calm +0.35% breakout above prev_high 25050
        mon_1445 = datetime(2026, 12, 21, 14, 45)
        d_df, i_df = _make_daily_and_intraday(mon_1445, open_px=25000.0, cur_px=25088.0, prev_high=25050.0)
        sig_mon = evaluate_btst_signal(i_df, d_df, mon_1445)
        self.assertEqual(sig_mon["signal"], "CE")
        self.assertFalse(sig_mon["isTuesdayBlocked"])

        # Same setup on Tuesday 2026-12-22 14:45 MUST be blocked
        tue_1445 = datetime(2026, 12, 22, 14, 45)
        d_tue, i_tue = _make_daily_and_intraday(tue_1445, open_px=25000.0, cur_px=25088.0, prev_high=25050.0)
        sig_tue = evaluate_btst_signal(i_tue, d_tue, tue_1445)
        self.assertIsNone(sig_tue["signal"])
        self.assertTrue(sig_tue["isTuesdayBlocked"])

        # Overstretched +1.2% chase on Wednesday MUST NOT trigger (rejects late chase!)
        wed_1445 = datetime(2026, 12, 23, 14, 45)
        d_wed, i_wed = _make_daily_and_intraday(wed_1445, open_px=25000.0, cur_px=25300.0, prev_high=25050.0)
        sig_wed = evaluate_btst_signal(i_wed, d_wed, wed_1445)
        self.assertIsNone(sig_wed["signal"])

    def test_12plus_dte_expiry_and_lifecycle_target_sl_morning_exit(self) -> None:
        mon = datetime(2026, 12, 21, 14, 45)
        exp = pick_12plus_dte_expiry(mon.date())
        self.assertGreaterEqual((exp - mon.date()).days, 12)

        with tempfile.TemporaryDirectory() as tmp:
            pos_file = Path(tmp) / "btst_pos.json"
            ltp_holder = {"px": 150.0}

            def fake_quote(exp_iso, strike, opt_t, pick_strike=False):
                if pick_strike:
                    return 25100, "PICKED"
                return ltp_holder["px"], "MOCK"

            sig = {"signal": "CE", "spot": 25090.0, "moveFromOpenPct": 0.36, "rsi14": 60.0}
            led_open, sum_open = update_btst_positions_lifecycle(sig, mon, fake_quote, positions_path=pos_file)
            self.assertEqual(sum_open["totalTrades"], 1)
            self.assertEqual(sum_open["openTrades"], 1)
            t0 = led_open["trades"][0]
            self.assertEqual(t0["buyPrice"], 150.0)
            self.assertEqual(t0["buyValue"], 150.0 * 65)
            self.assertEqual(t0["currentPrice"], 150.0)

            # Transient zero quote should NOT falsely trigger SL
            ltp_holder["px"] = 0.0
            led_bad, sum_bad = update_btst_positions_lifecycle({"signal": None}, datetime(2026, 12, 21, 15, 0), fake_quote, positions_path=pos_file)
            self.assertEqual(sum_bad["openTrades"], 1)
            self.assertEqual(led_bad["trades"][0]["buyPrice"], 150.0)

            # Mark-to-market price gain while still OPEN maintains buyPrice + updates currentPrice & unrealizedPnl
            ltp_holder["px"] = 175.0
            led_mtm, sum_mtm = update_btst_positions_lifecycle({"signal": None}, datetime(2026, 12, 21, 15, 10), fake_quote, positions_path=pos_file)
            t_mtm = led_mtm["trades"][0]
            self.assertEqual(t_mtm["buyPrice"], 150.0)
            self.assertEqual(t_mtm["currentPrice"], 175.0)
            self.assertGreater(t_mtm["unrealizedPnl"], 1400.0)
            self.assertGreater(sum_mtm["unrealizedNetPnl"], 1400.0)

            # Target hit (+45% above 150 = 217.5 -> test 222.0) on next morning 09:30
            tue_0930 = datetime(2026, 12, 22, 9, 30)
            ltp_holder["px"] = 222.0
            led_closed, sum_closed = update_btst_positions_lifecycle({"signal": None}, tue_0930, fake_quote, positions_path=pos_file)
            t_cl = led_closed["trades"][0]
            self.assertEqual(t_cl["buyPrice"], 150.0)
            self.assertEqual(t_cl["exitPrice"], 222.0)
            self.assertGreater(t_cl["realizedPnl"], 3500.0)
            self.assertEqual(sum_closed["openTrades"], 0)
            self.assertEqual(sum_closed["closedTrades"], 1)
            self.assertEqual(sum_closed["wins"], 1)
            self.assertGreater(sum_closed["realizedNetPnl"], 3500.0)


if __name__ == "__main__":
    unittest.main()
