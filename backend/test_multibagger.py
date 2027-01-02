import unittest
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd

from backend.multibagger_ignition_scanner import (
    evaluate_multibagger_features,
    update_multibagger_ledger,
)

IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _make_synthetic_stage2(
    n_days: int = 260,
    breakout: bool = True,
    rvol_mult: float = 3.8,
    day_gain_pct: float = 5.5,
    nifty_up_6m: float = 0.01,
    price_scale: float = 1.0,
):
    dates = pd.bdate_range(end="2026-12-31", periods=n_days)
    n_prices = np.linspace(20000.0, 20000.0 * (1.0 + nifty_up_6m * 2), n_days)
    nifty_df = pd.DataFrame(
        {"Open": n_prices, "High": n_prices * 1.005, "Low": n_prices * 0.995, "Close": n_prices, "Volume": 1e6},
        index=dates,
    )

    base_end = n_days - 22
    trend = np.linspace(85.0, 148.0, base_end) * price_scale
    box = (np.full(22, 146.0) + np.sin(np.linspace(0, 6, 22)) * 2.0) * price_scale
    closes = np.concatenate([trend, box])
    highs = closes * 1.01
    lows = closes * 0.99
    opens = closes * 0.998
    # Keep daily turnover >= Rs 5Cr even for split-adjusted low prices (e.g. price_scale = 0.05)
    vol_base = max(1_000_000.0, 60_000_000.0 / max(float(closes[-2]), 1.0))
    vols = np.full(n_days, vol_base)
    vols[-21:-1] = vol_base * 0.75  # DryUp <= 0.92

    if breakout:
        prev_c = closes[-2]
        new_c = prev_c * (1.0 + day_gain_pct / 100.0)
        closes[-1] = new_c
        opens[-1] = prev_c * 1.002
        lows[-1] = prev_c
        highs[-1] = new_c * 1.003
        vols[-1] = vols[-51:-1].mean() * rvol_mult

    df = pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols},
        index=dates,
    )
    return df, nifty_df


class TestMultibaggerIgnition(unittest.TestCase):
    def test_detects_strict_vcp_ignition_split_invariant_and_rejects_low_rvol(self):
        # Split-adjusted low price (e.g. Rs 7.5 with >= 2Cr turnover) must still pass!
        df_split, nifty_df = _make_synthetic_stage2(breakout=True, rvol_mult=3.8, day_gain_pct=5.5, price_scale=0.05)
        sig = evaluate_multibagger_features(df_split, nifty_df)
        self.assertIsNotNone(sig)
        self.assertEqual(sig["status"], "EARLY_IGNITION")
        self.assertGreaterEqual(sig["rvol"], 3.3)
        self.assertLessEqual(sig["volDryRatio"], 0.92)
        self.assertLessEqual(sig["base20Pct"], 15.0)
        self.assertGreaterEqual(sig["rs6mPct"], 20.0)

        # Weak volume surge (2.2x < 3.3x) stays COILED_WATCH only
        df_weak, nifty_df2 = _make_synthetic_stage2(breakout=True, rvol_mult=2.2, day_gain_pct=5.5)
        watch = evaluate_multibagger_features(df_weak, nifty_df2)
        self.assertIsNotNone(watch)
        self.assertEqual(watch["status"], "COILED_WATCH")

    def test_e3_lifecycle_22sl_60arm_30trail_and_5d_sma200_unique_dates(self):
        now = datetime(2026, 8, 1, 15, 10, tzinfo=IST_TZ)
        df_ok, nifty_df = _make_synthetic_stage2(breakout=True, rvol_mult=3.8, day_gain_pct=5.5)
        sig = evaluate_multibagger_features(df_ok, nifty_df)
        sig["symbol"] = "KEI"
        sig["capBucket"] = "MIDCAP"

        trades, summary = update_multibagger_ledger([], [sig], {"KEI": df_ok}, now)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["status"], "OPEN")
        entry_px = trades[0]["entryPrice"]
        self.assertAlmostEqual(trades[0]["stopLoss"], entry_px * 0.78, delta=0.05)

        # Cooldown blocks duplicate entry
        trades, _ = update_multibagger_ledger(trades, [sig], {"KEI": df_ok}, now + timedelta(days=5))
        self.assertEqual(len(trades), 1)

        # +70% surge arms -30% peak trail, then -32% drop from peak triggers TRAIL_STOP
        df_surge = df_ok.copy()
        df_surge.iloc[-1, df_surge.columns.get_loc("High")] = entry_px * 1.75
        df_surge.iloc[-1, df_surge.columns.get_loc("Close")] = entry_px * 1.72
        trades, _ = update_multibagger_ledger(trades, [], {"KEI": df_surge}, now + timedelta(days=30))
        self.assertTrue(trades[0]["trailArmed"])
        self.assertEqual(trades[0]["status"], "OPEN")

        df_pull = df_ok.copy()
        df_pull.iloc[-1, df_pull.columns.get_loc("High")] = entry_px * 1.25
        df_pull.iloc[-1, df_pull.columns.get_loc("Close")] = entry_px * 1.20  # <= 1.75 * 0.70 = 1.225
        trades, summary = update_multibagger_ledger(trades, [], {"KEI": df_pull}, now + timedelta(days=45))
        self.assertEqual(trades[0]["status"], "TRAIL_STOP")
        self.assertGreater(trades[0]["netPnl"], 0.0)

        # Test 5-unique-day < SMA200 rule: 5 polls on the SAME barDate count as 1 day, not 5!
        t2_list, _ = update_multibagger_ledger([], [sig], {"KEI": df_ok}, now)
        df_below = df_ok.copy()
        sma200_val = float(df_below["Close"].rolling(200).mean().iloc[-1])
        df_below.iloc[-1, df_below.columns.get_loc("Low")] = entry_px * 0.85   # above -22% SL
        df_below.iloc[-1, df_below.columns.get_loc("Close")] = sma200_val * 0.98  # below SMA200
        for _ in range(5):
            t2_list, _ = update_multibagger_ledger(t2_list, [], {"KEI": df_below}, now + timedelta(days=70))
        self.assertEqual(t2_list[0]["belowSma200Streak"], 1)
        self.assertEqual(t2_list[0]["status"], "OPEN")

        # 4 more distinct trading dates below SMA200 -> triggers SMA200_5D!
        for d_off in range(1, 5):
            df_d = df_below.copy()
            new_idx = list(df_d.index[:-1]) + [df_d.index[-1] + pd.Timedelta(days=d_off)]
            df_d.index = pd.DatetimeIndex(new_idx)
            t2_list, _ = update_multibagger_ledger(t2_list, [], {"KEI": df_d}, now + timedelta(days=70 + d_off))
        self.assertEqual(t2_list[0]["status"], "SMA200_5D")


if __name__ == "__main__":
    unittest.main()
