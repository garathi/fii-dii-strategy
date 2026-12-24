"""Persistent SQLite daily lock & execution store for Dual-Engine Engine B (15m ORB)."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
from typing import Any, Optional

BACKEND_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BACKEND_DIR / "engine_b_state.db"


def compute_amount_based_lots(
    option_ltp: Optional[float],
    lot_size: int,
    max_capital: float,
    available_cash: Optional[float] = None,
    safety_buffer: float = 2000.0,
    min_valid_ltp: float = 15.0,
    max_lots_guard: int = 10,
) -> tuple[int, str]:
    """Compute whole lots from rupee capital budget rather than a fixed lot count.

    Returns (lots, reason). Never forces 1 lot when unaffordable or quote is invalid.
    """
    if option_ltp is None or option_ltp <= 0:
        return 0, "SKIPPED: Missing or non-positive option LTP"
    if lot_size <= 0:
        return 0, "SKIPPED: Invalid lot size"
    if option_ltp < min_valid_ltp:
        return 0, f"SKIPPED: Option LTP ₹{option_ltp:.2f} below sanity floor ₹{min_valid_ltp:.2f}"

    budget = float(max_capital)
    if available_cash is not None:
        cash_budget = max(0.0, float(available_cash) - float(safety_buffer))
        budget = min(budget, cash_budget)

    lot_cost = float(option_ltp) * int(lot_size)
    if budget < lot_cost:
        return (
            0,
            f"SKIPPED: 1 lot costs ₹{lot_cost:,.2f} ({lot_size} × ₹{option_ltp:.2f}) > budget ₹{budget:,.2f}",
        )

    raw_lots = int(budget // lot_cost)
    lots = max(0, min(raw_lots, int(max_lots_guard)))
    if raw_lots > max_lots_guard:
        return (
            lots,
            f"CAPPED: {lots} lots (₹{lots * lot_cost:,.2f}) by MAX_LOTS_GUARD={max_lots_guard} (raw {raw_lots})",
        )
    return lots, f"OK: {lots} lot(s) = {lots * lot_size} qty (₹{lots * lot_cost:,.2f} / ₹{budget:,.2f} budget)"


class EngineBStore:
    """ACID SQLite store guarding Engine B against duplicate entries and double-sells."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        env_path = os.getenv("ENGINE_B_DB_PATH", "").strip()
        self.db_path = Path(env_path) if (env_path and db_path == DEFAULT_DB_PATH) else Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_locks (
                    trade_date TEXT PRIMARY KEY,
                    locked_for_day INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    close_source TEXT,
                    reason TEXT,
                    symbol TEXT,
                    qty INTEGER DEFAULT 0,
                    entry_order_id TEXT,
                    exit_order_id TEXT,
                    closed_at TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS execution_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_date TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    symbol TEXT,
                    action TEXT,
                    qty INTEGER,
                    price REAL,
                    order_id TEXT,
                    order_tag TEXT,
                    details TEXT
                )
                """
            )

    def get_daily_lock(self, trade_date: str) -> Optional[dict[str, Any]]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM daily_locks WHERE trade_date = ?",
                (trade_date,),
            ).fetchone()
            if not row:
                return None
            return {
                "tradeDate": row["trade_date"],
                "lockedForDay": bool(row["locked_for_day"]),
                "status": row["status"],
                "closeSource": row["close_source"],
                "reason": row["reason"],
                "symbol": row["symbol"],
                "qty": int(row["qty"] or 0),
                "entryOrderId": row["entry_order_id"],
                "exitOrderId": row["exit_order_id"],
                "closedAt": row["closed_at"],
                "updatedAt": row["updated_at"],
            }

    def is_locked_today(self, trade_date: str) -> bool:
        rec = self.get_daily_lock(trade_date)
        return bool(rec and rec.get("lockedForDay"))

    def set_daily_lock(
        self,
        trade_date: str,
        status: str,
        locked_for_day: bool,
        close_source: Optional[str] = None,
        reason: Optional[str] = None,
        symbol: Optional[str] = None,
        qty: int = 0,
        entry_order_id: Optional[str] = None,
        exit_order_id: Optional[str] = None,
        closed_at: Optional[str] = None,
        updated_at: Optional[str] = None,
    ) -> dict[str, Any]:
        now_str = updated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S IST")
        existing = self.get_daily_lock(trade_date) or {}
        # Once locked_for_day is True, never silently unlock it on the same day.
        final_locked = True if existing.get("lockedForDay") else bool(locked_for_day)
        final_entry_id = entry_order_id if entry_order_id is not None else existing.get("entryOrderId")
        final_exit_id = exit_order_id if exit_order_id is not None else existing.get("exitOrderId")
        final_symbol = symbol if symbol is not None else existing.get("symbol")
        final_qty = int(qty) if qty else int(existing.get("qty") or 0)
        final_close_src = close_source if close_source is not None else existing.get("closeSource")
        final_closed_at = closed_at if closed_at is not None else existing.get("closedAt")

        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO daily_locks (
                    trade_date, locked_for_day, status, close_source, reason,
                    symbol, qty, entry_order_id, exit_order_id, closed_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    locked_for_day = excluded.locked_for_day,
                    status = excluded.status,
                    close_source = excluded.close_source,
                    reason = excluded.reason,
                    symbol = excluded.symbol,
                    qty = excluded.qty,
                    entry_order_id = excluded.entry_order_id,
                    exit_order_id = excluded.exit_order_id,
                    closed_at = excluded.closed_at,
                    updated_at = excluded.updated_at
                """,
                (
                    trade_date,
                    1 if final_locked else 0,
                    status,
                    final_close_src,
                    reason,
                    final_symbol,
                    final_qty,
                    final_entry_id,
                    final_exit_id,
                    final_closed_at,
                    now_str,
                ),
            )
        return self.get_daily_lock(trade_date) or {}

    def record_event(
        self,
        trade_date: str,
        event_type: str,
        mode: str,
        symbol: Optional[str] = None,
        action: Optional[str] = None,
        qty: Optional[int] = None,
        price: Optional[float] = None,
        order_id: Optional[str] = None,
        order_tag: Optional[str] = None,
        details: Optional[str] = None,
        ts: Optional[str] = None,
    ) -> None:
        now_str = ts or datetime.now().strftime("%Y-%m-%d %H:%M:%S IST")
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO execution_log (
                    trade_date, ts, event_type, mode, symbol, action,
                    qty, price, order_id, order_tag, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (trade_date, now_str, event_type, mode, symbol, action, qty, price, order_id, order_tag, details),
            )
