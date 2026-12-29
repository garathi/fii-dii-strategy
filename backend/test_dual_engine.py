"""Unit tests for Dual-Engine persistent position tracking, exits, and P&L ledger."""

from datetime import date, datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from angelone_feed import has_filled_entry_today
from dual_engine_runner import (
    close_orb_position_by_human,
    compute_pnl_summary,
    estimate_2026_order_charges,
    load_positions_ledger,
    save_positions_ledger,
    update_positions_for_tick,
)
from engine_b_store import EngineBStore, compute_amount_based_lots


class FakeBrokerClient:
    """In-memory fake Angel One client to verify order tags and zero double-sell behavior."""

    def __init__(self, net_qty: int = 0, order_book=None, ltp: float = 110.0) -> None:
        self.connected = True
        self.net_qty = net_qty
        self.order_book = order_book if order_book is not None else []
        self.ltp = ltp
        self.placed_orders: list[dict] = []

    def get_open_net_qty(self, tradingsymbol: str, product: str = "MIS"):
        return self.net_qty

    def fetch_order_book(self):
        return list(self.order_book)

    def fetch_option_ltp(self, tradingsymbol: str):
        return self.ltp

    def place_market_order(self, tradingsymbol: str, qty: int, action: str, product: str = "MIS", order_tag: str = "DE_ORB_B"):
        self.placed_orders.append({
            "symbol": tradingsymbol,
            "qty": qty,
            "action": action,
            "product": product,
            "order_tag": order_tag,
        })
        if action.upper() == "BUY":
            self.net_qty += int(qty)
            self.order_book.append({
                "tradingsymbol": tradingsymbol,
                "quantity": qty,
                "transactiontype": "BUY",
                "orderstatus": "complete",
                "ordertag": order_tag,
                "orderid": f"ORD-{len(self.placed_orders)}",
            })
        else:
            self.net_qty -= int(qty)
        return {"ok": True, "orderId": f"ORD-{len(self.placed_orders)}", "error": None}


class TestDualEnginePositionsAndPnl(unittest.TestCase):
    def test_2026_charges_estimation(self) -> None:
        chg_sell = estimate_2026_order_charges(price=100.0, qty=65, side="SELL")
        # 20 brokerage + 9.75 STT + 2.309 NSE + 0.0065 SEBI + 4.017 GST + 32.5 slippage
        self.assertAlmostEqual(chg_sell, 68.58, places=1)

    def test_weekly_strangle_entry_leg_sl_and_expiry_exit(self) -> None:
        ledger = {"activeWeekly": None, "activeOrb": None, "closedTrades": []}
        d_entry = date(2026, 12, 10)
        d_exp = date(2026, 12, 15)
        cand_legs = [
            {"order": 1, "action": "BUY", "product": "NRML", "symbol": "NIFTY15DEC2626600CE", "strike": 26600, "type": "CE", "qty": 130, "ltp": 2.0, "slPrice": None},
            {"order": 2, "action": "BUY", "product": "NRML", "symbol": "NIFTY15DEC2624600PE", "strike": 24600, "type": "PE", "qty": 130, "ltp": 2.0, "slPrice": None},
            {"order": 3, "action": "SELL", "product": "NRML", "symbol": "NIFTY15DEC2626000CE", "strike": 26000, "type": "CE", "qty": 130, "ltp": 30.0, "slPrice": 54.0},
            {"order": 4, "action": "SELL", "product": "NRML", "symbol": "NIFTY15DEC2625200PE", "strike": 25200, "type": "PE", "qty": 130, "ltp": 30.0, "slPrice": 54.0},
        ]

        # Tick 1: Open weekly position at 09:30
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 10, 9, 30), d_entry, 25600.0, 15.0,
            True, d_exp, False, 2, cand_legs, {}, lambda k, t: (30.0 if k in (26000, 25200) else 2.0, "TEST"),
        )
        self.assertIsNotNone(ledger["activeWeekly"])
        self.assertEqual(exits, [])
        # Legacy Engine A test fixture assumes Rs 15L capital (2% = Rs 30,000 cap)
        ledger["activeWeekly"]["maxWeeklyLossCap"] = 30000.0

        # Tick 2: Short CE hits SL at 60.0 -> triggers WEEKLY_LEG_SL
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 11, 0), date(2026, 12, 11), 25950.0, 16.0,
            True, d_exp, False, 2, cand_legs, {}, lambda k, t: (60.0 if k == 26000 else (12.0 if k == 25200 else 1.0), "TEST"),
        )
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0]["reason"], "WEEKLY_LEG_SL")
        self.assertEqual(exits[0]["symbol"], "NIFTY15DEC2626000CE")
        self.assertLess(exits[0]["netPnl"], 0.0)

        # Tick 3: Expiry Tuesday 15:15 -> closes remaining legs and archives to closedTrades
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 15, 15, 15), d_exp, 25600.0, 14.0,
            True, d_exp, True, 2, cand_legs, {}, lambda k, t: (0.05, "TEST"),
        )
        self.assertIsNone(ledger["activeWeekly"])
        self.assertEqual(exits[0]["reason"], "WEEKLY_EXPIRY_EXIT")
        self.assertEqual(len(ledger["closedTrades"]), 1)

    def test_orb_entry_trailing_sl_and_pnl_summary(self) -> None:
        ledger = {"activeWeekly": None, "activeOrb": None, "closedTrades": []}
        d1 = date(2026, 12, 11)
        orb_trigger = {
            "direction": "CE",
            "symbol": "NIFTY15DEC2625700CE",
            "strike": 25700,
            "ltp": 200.0,
            "lots": 2,
            "qty": 130,
            "entrySpot": 25700.0,
            "slSpot": 25640.0,
            "trailTriggerSpot": 25760.0,
        }

        # Open ORB CE at 09:40
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 9, 40), d1, 25700.0, 14.8,
            False, date(2026, 12, 15), False, 2, [], orb_trigger, lambda k, t: (200.0, "TEST"),
        )
        self.assertEqual(ledger["activeOrb"]["status"], "OPEN")
        self.assertEqual(exits, [])

        # Price rallies +120 pts to 25820 -> activates trail SL at 25760 (> entry 25700)
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 11, 0), d1, 25820.0, 14.5,
            False, date(2026, 12, 15), False, 2, [], orb_trigger, lambda k, t: (280.0, "TEST"),
        )
        self.assertTrue(ledger["activeOrb"]["trailingActive"])
        self.assertEqual(ledger["activeOrb"]["slSpot"], 25760.0)
        self.assertGreater(ledger["activeOrb"]["unrealizedPnl"], 0.0)

        # Pullback hits trailing SL at 25755 -> triggers ORB_TRAIL_SL with profit
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 11, 12, 15), d1, 25755.0, 14.6,
            False, date(2026, 12, 15), False, 2, [], orb_trigger, lambda k, t: (238.0, "TEST"),
        )
        self.assertEqual(ledger["activeOrb"]["status"], "CLOSED")
        self.assertEqual(exits[0]["reason"], "ORB_TRAIL_SL")
        self.assertGreater(exits[0]["netPnl"], 0.0)

        summary = compute_pnl_summary(ledger, 1_500_000.0)
        self.assertEqual(summary["totalClosedTrades"], 1)
        self.assertEqual(summary["winningTrades"], 1)
        self.assertEqual(summary["winRatePct"], 100.0)
        self.assertGreater(summary["netRealizedPnl"], 0.0)

    def test_amount_based_sizing_for_18k_budget(self) -> None:
        lots, _ = compute_amount_based_lots(90.0, lot_size=65, max_capital=18000.0)
        self.assertEqual(lots, 3)  # 3 * 5850 = 17,550

        lots, _ = compute_amount_based_lots(100.0, lot_size=65, max_capital=18000.0)
        self.assertEqual(lots, 2)  # 2 * 6500 = 13,000 (3 = 19,500 > 18,000)

        lots, _ = compute_amount_based_lots(250.0, lot_size=65, max_capital=18000.0)
        self.assertEqual(lots, 1)  # 1 * 16,250

        lots, note = compute_amount_based_lots(300.0, lot_size=65, max_capital=18000.0)
        self.assertEqual(lots, 0)
        self.assertIn("SKIPPED", note)

        lots, note = compute_amount_based_lots(1.0, lot_size=65, max_capital=18000.0, min_valid_ltp=15.0)
        self.assertEqual(lots, 0)
        self.assertIn("sanity floor", note)

        # Broker cash buffer caps sizing cleanly
        lots, _ = compute_amount_based_lots(100.0, lot_size=65, max_capital=18000.0, available_cash=10000.0, safety_buffer=2000.0)
        self.assertEqual(lots, 1)  # budget = 8,000 -> 1 lot

        # Max lots guard caps extreme penny-eligible option
        lots, note = compute_amount_based_lots(16.0, lot_size=65, max_capital=18000.0, min_valid_ltp=15.0, max_lots_guard=10)
        self.assertEqual(lots, 10)
        self.assertIn("CAPPED", note)

    def test_engine_a_disabled_mode(self) -> None:
        ledger = {"activeWeekly": None, "activeOrb": None, "closedTrades": []}
        cand_legs = [
            {"order": 1, "action": "BUY", "product": "NRML", "symbol": "NIFTY15DEC2626600CE", "strike": 26600, "type": "CE", "qty": 65, "ltp": 2.0, "slPrice": None},
        ]
        ledger, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 10, 9, 30), date(2026, 12, 10), 25600.0, 15.0,
            True, date(2026, 12, 15), False, 1, cand_legs, {}, lambda k, t: (2.0, "TEST"),
            enable_engine_a=False,
        )
        self.assertIsNone(ledger["activeWeekly"])
        self.assertEqual(exits, [])

    def test_human_close_locks_today_even_after_json_wipe_and_unlocks_next_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pos_path = tmp_dir / "positions.json"
            state_path = tmp_dir / "state.json"
            db_path = tmp_dir / "engine_b.db"
            store = EngineBStore(db_path)

            d1 = date(2026, 12, 24)
            d2 = date(2026, 12, 25)
            orb_trigger = {
                "direction": "CE",
                "symbol": "NIFTY29DEC2625000CE",
                "strike": 25000,
                "ltp": 100.0,
                "lots": 2,
                "qty": 130,
                "entrySpot": 25000.0,
                "slSpot": 24950.0,
                "trailTriggerSpot": 25050.0,
            }

            ledger = load_positions_ledger(pos_path)
            ledger, _ = update_positions_for_tick(
                ledger, datetime(2026, 12, 24, 9, 35), d1, 25000.0, 14.0,
                False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (100.0, "TEST"),
                enable_engine_a=False, store=store, execution_mode="PAPER",
            )
            save_positions_ledger(ledger, pos_path)
            self.assertEqual(ledger["activeOrb"]["status"], "OPEN")

            state_path.write_text(json.dumps({"engineBConfig": {}, "engineBOrb": {}}), encoding="utf-8")

            # Human closes from UI
            res = close_orb_position_by_human(
                positions_path=pos_path,
                state_path=state_path,
                db_path=db_path,
                close_source="DASHBOARD",
                execution_mode="PAPER",
                quote_price_override=120.0,
                now_ist=datetime(2026, 12, 24, 10, 15),
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["closed"])
            self.assertTrue(res["lockedForDay"])

            # Simulate ephemeral JSON wipe mid-day — SQLite lock MUST still block re-entry!
            pos_path.unlink()
            wiped_ledger = load_positions_ledger(pos_path)
            wiped_ledger, _ = update_positions_for_tick(
                wiped_ledger, datetime(2026, 12, 24, 10, 20), d1, 25020.0, 14.0,
                False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (125.0, "TEST"),
                enable_engine_a=False, store=store, execution_mode="PAPER",
            )
            self.assertIsNone(wiped_ledger["activeOrb"])

            # Next trading day unlocks cleanly
            next_day_ledger, _ = update_positions_for_tick(
                wiped_ledger, datetime(2026, 12, 25, 9, 35), d2, 25000.0, 14.0,
                False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (100.0, "TEST"),
                enable_engine_a=False, store=store, execution_mode="PAPER",
            )
            self.assertIsNotNone(next_day_ledger["activeOrb"])
            self.assertEqual(next_day_ledger["activeOrb"]["status"], "OPEN")

    def test_live_broker_manual_close_never_double_sells_and_orderbook_blocks_reentry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pos_path = tmp_dir / "positions.json"
            state_path = tmp_dir / "state.json"
            db_path = tmp_dir / "engine_b.db"
            store = EngineBStore(db_path)
            broker = FakeBrokerClient(net_qty=0, order_book=[], ltp=100.0)

            d1 = date(2026, 12, 24)
            orb_trigger = {
                "direction": "CE",
                "symbol": "NIFTY29DEC2625000CE",
                "strike": 25000,
                "ltp": 100.0,
                "lots": 2,
                "qty": 130,
                "entrySpot": 25000.0,
                "slSpot": 24950.0,
                "trailTriggerSpot": 25050.0,
            }

            # Live BUY placed
            ledger = load_positions_ledger(pos_path)
            ledger, _ = update_positions_for_tick(
                ledger, datetime(2026, 12, 24, 9, 35), d1, 25000.0, 14.0,
                False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (100.0, "TEST"),
                enable_engine_a=False, store=store, broker_client=broker, execution_mode="LIVE", order_tag="DE_ORB_B",
            )
            save_positions_ledger(ledger, pos_path)
            self.assertEqual(len(broker.placed_orders), 1)
            self.assertEqual(broker.placed_orders[0]["action"], "BUY")
            self.assertEqual(broker.net_qty, 130)

            # Human closes manually inside Angel One mobile app -> net_qty drops to 0
            broker.net_qty = 0

            # Next tick reconciles broker net_qty == 0 -> NO SELL sent, locked for today!
            ledger, exits = update_positions_for_tick(
                ledger, datetime(2026, 12, 24, 9, 36), d1, 24940.0, 14.0,
                False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (70.0, "TEST"),
                enable_engine_a=False, store=store, broker_client=broker, execution_mode="LIVE", order_tag="DE_ORB_B",
            )
            self.assertEqual(len(broker.placed_orders), 1)  # ZERO SELL orders sent!
            self.assertEqual(exits[0]["reason"], "HUMAN_CLOSE_BROKER_MANUAL")
            self.assertEqual(exits[0]["action"], "NO_ORDER_ALREADY_FLAT")
            self.assertTrue(store.is_locked_today(d1.isoformat()))

            # Even if BOTH JSON and SQLite are wiped, broker orderBook tag DE_ORB_B blocks re-entry!
            fresh_store = EngineBStore(tmp_dir / "fresh.db")
            self.assertIsNotNone(has_filled_entry_today(broker.fetch_order_book(), "DE_ORB_B"))
            fresh_ledger, _ = update_positions_for_tick(
                {"activeWeekly": None, "activeOrb": None, "closedTrades": []},
                datetime(2026, 12, 24, 10, 0), d1, 25010.0, 14.0,
                False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (105.0, "TEST"),
                enable_engine_a=False, store=fresh_store, broker_client=broker, execution_mode="LIVE", order_tag="DE_ORB_B",
            )
            self.assertIsNone(fresh_ledger["activeOrb"])
            self.assertEqual(len(broker.placed_orders), 1)  # Still only the 1 original BUY!

            # Also confirm UI close when broker is already flat sends zero SELLs
            state_path.write_text("{}", encoding="utf-8")
            ledger["activeOrb"]["status"] = "OPEN"
            save_positions_ledger(ledger, pos_path)
            res = close_orb_position_by_human(
                positions_path=pos_path,
                state_path=state_path,
                db_path=db_path,
                close_source="DASHBOARD",
                execution_mode="LIVE",
                broker_client=broker,
                now_ist=datetime(2026, 12, 24, 10, 5),
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["closeSource"], "BROKER_MANUAL")
            self.assertEqual(len(broker.placed_orders), 1)

    def test_blocks_late_afternoon_instant_eod_orb_entry(self) -> None:
        ledger = {"activeWeekly": None, "activeOrb": None, "closedTrades": []}
        orb_trigger = {
            "direction": "PE",
            "symbol": "NIFTY29DEC2625200PE",
            "strike": 25200,
            "ltp": 20.6,
            "lots": 10,
            "qty": 650,
            "entrySpot": 25250.0,
            "slSpot": 25300.0,
            "trailTriggerSpot": 25200.0,
        }
        # Wakeup at 15:18 IST MUST NOT open a phantom trade just to close it at 20.6->20.6 in same tick!
        ledger_after, exits = update_positions_for_tick(
            ledger, datetime(2026, 12, 28, 15, 18), date(2026, 12, 28), 25250.0, 14.0,
            False, date(2026, 12, 29), False, 1, [], orb_trigger, lambda k, t: (20.6, "TEST"),
            enable_engine_a=False,
        )
        self.assertIsNone(ledger_after["activeOrb"])
        self.assertEqual(exits, [])
        self.assertEqual(ledger_after["closedTrades"], [])


if __name__ == "__main__":
    unittest.main()
