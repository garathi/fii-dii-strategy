"""1:2 Institutional Ratio Spread + VIX Circuit Breaker runner with accurate deployment dates and entry-vs-current P&L."""

from datetime import date, datetime, time, timedelta
import json
import os
from pathlib import Path
import sys
from typing import Any, Optional

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from angelone_feed import fetch_market_snapshot_with_fallback
from dual_engine_runner import (
    _angel_option_symbol,
    _bsm_price_and_delta,
    _iv_with_skew,
    estimate_2026_order_charges,
)
from nse_calendar import get_deployment_schedule, is_nse_trading_day, next_tuesday_expiry

STATE_FILE = BACKEND_DIR / "ratio_1x2_state.json"
POSITIONS_FILE = BACKEND_DIR / "ratio_1x2_positions.json"

LOT_SIZE = int(os.getenv("RATIO_LOT_SIZE", os.getenv("DUAL_ENGINE_LOT_SIZE", "65")))
DEFAULT_LOTS = int(os.getenv("RATIO_DEFAULT_LOTS", "2"))
VIX_CIRCUIT_BREAKER = float(os.getenv("RATIO_VIX_STOP", "18.5"))


def load_ratio_ledger(path: Path = POSITIONS_FILE) -> dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"activePosition": None, "closedTrades": []}


def save_ratio_ledger(ledger: dict[str, Any], path: Path = POSITIONS_FILE) -> None:
    ledger["closedTrades"] = ledger.get("closedTrades", [])[-100:]
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def compute_ratio_pnl_summary(ledger: dict[str, Any], margin_required: float = 90_000.0) -> dict[str, Any]:
    closed = ledger.get("closedTrades", [])
    wins = [t for t in closed if float(t.get("netPnl", 0.0)) > 0]
    losses = [t for t in closed if float(t.get("netPnl", 0.0)) < 0]
    realized_gross = round(sum(float(t.get("grossPnl", 0.0)) for t in closed), 2)
    realized_charges = round(sum(float(t.get("charges", 0.0)) for t in closed), 2)
    realized_net = round(sum(float(t.get("netPnl", 0.0)) for t in closed), 2)

    active = ledger.get("activePosition")
    open_gross = round(float(active.get("grossM2mPnl", 0.0)), 2) if active else 0.0
    open_charges = round(float(active.get("estimatedCharges", 0.0)), 2) if active else 0.0
    open_net = round(float(active.get("netM2mPnl", 0.0)), 2) if active else 0.0
    total_net = round(realized_net + open_net, 2)

    return {
        "totalClosedTrades": len(closed),
        "winningTrades": len(wins),
        "losingTrades": len(losses),
        "winRatePct": round((len(wins) / len(closed) * 100.0), 1) if closed else 0.0,
        "realizedGrossPnl": realized_gross,
        "realizedCharges": realized_charges,
        "realizedNetPnl": realized_net,
        "openGrossPnl": open_gross,
        "openEstimatedCharges": open_charges,
        "openNetPnl": open_net,
        "totalNetPnl": total_net,
        "roiOnMarginPct": round((total_net / margin_required * 100.0), 2) if margin_required > 0 else 0.0,
    }


def _compute_leg_mtm(action: str, entry_px: float, cur_px: float, abs_qty: int) -> float:
    if action == "BUY":
        return round((cur_px - entry_px) * abs_qty, 2)
    return round((entry_px - cur_px) * abs_qty, 2)


def estimate_ratio_margin(sets: int, spot: float, lot_size: int) -> float:
    """Realistic NSE NRML margin for 1:2 Ratio Spread (per set = 1 BUY + 2 SELL = 3 lots).

    1 hedged spread pair (~Rs 28k/set) + 1 unhedged extra short CE lot (~11% notional/lot).
    """
    hedged_spread_margin = 28_000.0 * sets
    naked_short_margin = max(110_000.0, round(spot * lot_size * 0.068, -3)) * sets
    return round(hedged_spread_margin + naked_short_margin, 0)


def update_ratio_position_for_tick(
    ledger: dict[str, Any],
    now_ist: datetime,
    spot: float,
    vix: float,
    expiry: date,
    candidate_legs: list[dict[str, Any]],
    lots: int,
    lot_size: int,
    quote_fn: Any,
    force_deploy: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Manage 1:2 Ratio deployment (trading days only) and exact entry-vs-current P&L."""
    exit_events: list[dict[str, Any]] = []
    today = now_ist.date()
    t = now_ist.time()
    trading_today = is_nse_trading_day(today)
    is_live_window = trading_today and time(9, 20) <= t <= time(15, 15)
    is_expiry_today = today == expiry
    margin_req = estimate_ratio_margin(lots, spot, lot_size)
    buy_lots = lots
    sell_lots = lots * 2
    total_lots = buy_lots + sell_lots
    total_traded_qty = (buy_lots + sell_lots) * lot_size

    active = ledger.get("activePosition")

    # 1. Deploy ONLY on an active NSE trading day during market hours (never weekends/holidays/prev-day rates)
    if active is None and vix < VIX_CIRCUIT_BREAKER and not is_expiry_today and (is_live_window or (force_deploy and trading_today)):
        buy_leg = candidate_legs[0]
        sell_leg = candidate_legs[1]
        buy_qty = abs(int(buy_leg["qty"]))
        sell_qty = abs(int(sell_leg["qty"]))
        spread_width = max(int(sell_leg["strike"]) - int(buy_leg["strike"]), 100)

        entry_net_per_qty = round(float(buy_leg["ltp"]) - 2.0 * float(sell_leg["ltp"]), 2)
        entry_charges = round(
            estimate_2026_order_charges(float(buy_leg["ltp"]), buy_qty, "BUY")
            + estimate_2026_order_charges(float(sell_leg["ltp"]), sell_qty, "SELL"),
            2,
        )
        est_exit_charges = round(
            estimate_2026_order_charges(float(buy_leg["ltp"]), buy_qty, "SELL")
            + estimate_2026_order_charges(float(sell_leg["ltp"]), sell_qty, "BUY"),
            2,
        )
        total_est_charges = round(entry_charges + est_exit_charges, 2)

        # Max profit occurs at short strike = (spread_width - entry_net_per_qty) * buy_qty
        max_profit_rs = round(max((spread_width - entry_net_per_qty) * buy_qty, 5_000.0), 2)
        target_pnl_rs = round(max_profit_rs * 0.50, 2)
        max_loss_cap_rs = round(margin_req * 0.20, 2)  # 20% of margin circuit stop

        legs_state = [
            {
                "order": 1,
                "action": "BUY",
                "type": "BUY_CALL",
                "optionType": "CE",
                "symbol": buy_leg["symbol"],
                "strike": int(buy_leg["strike"]),
                "lots": lots,
                "qty": buy_qty,
                "entryLtp": float(buy_leg["ltp"]),
                "currentLtp": float(buy_leg["ltp"]),
                "entrySource": buy_leg.get("source", "LIVE"),
                "variancePerUnit": 0.0,
                "legM2m": 0.0,
            },
            {
                "order": 2,
                "action": "SELL",
                "type": "SELL_CALL",
                "optionType": "CE",
                "symbol": sell_leg["symbol"],
                "strike": int(sell_leg["strike"]),
                "lots": lots * 2,
                "qty": -sell_qty,
                "entryLtp": float(sell_leg["ltp"]),
                "currentLtp": float(sell_leg["ltp"]),
                "entrySource": sell_leg.get("source", "LIVE"),
                "variancePerUnit": 0.0,
                "legM2m": 0.0,
            },
        ]

        active = {
            "tradeId": f"RATIO-{today.strftime('%Y%m%d')}-{now_ist.strftime('%H%M')}",
            "strategyName": "1:2 Institutional Ratio Spread + VIX Circuit Breaker",
            "signalDate": today.isoformat(),
            "deploymentDate": today.isoformat(),
            "deployedAtIst": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "expiryDate": expiry.isoformat(),
            "entrySpotPrice": round(spot, 2),
            "entryVix": round(vix, 2),
            "lots": lots,
            "sets": lots,
            "buyLots": buy_lots,
            "sellLots": sell_lots,
            "totalLots": total_lots,
            "lotSize": lot_size,
            "totalQty": buy_qty,
            "totalTradedQty": total_traded_qty,
            "marginRequired": margin_req,
            "entryNetCostPerQty": entry_net_per_qty,
            "totalCreditCollected": round(-entry_net_per_qty * buy_qty, 2),
            "maxProfitRs": max_profit_rs,
            "targetPnl": target_pnl_rs,
            "maxRiskRs": max_loss_cap_rs,
            "entryCharges": entry_charges,
            "estimatedCharges": total_est_charges,
            "grossM2mPnl": 0.0,
            "netM2mPnl": round(-total_est_charges, 2),
            "status": "ACTIVE_DEPLOYED",
            "legs": legs_state,
        }
        ledger["activePosition"] = active

    # 2. Mark-to-market & exit monitoring for currently deployed position
    elif active is not None:
        stored_exp = date.fromisoformat(active["expiryDate"])
        force_expiry_exit = (today > stored_exp) or (today == stored_exp and t >= time(15, 15))

        gross_sum = 0.0
        exit_charges_sum = 0.0
        for leg in active["legs"]:
            cur_px, px_src = quote_fn(int(leg["strike"]), leg["optionType"])
            abs_q = abs(int(leg["qty"]))
            leg["currentLtp"] = float(cur_px)
            leg["currentSource"] = px_src
            leg["variancePerUnit"] = round(float(cur_px) - float(leg["entryLtp"]), 2)
            leg_mtm = _compute_leg_mtm(leg["action"], float(leg["entryLtp"]), float(cur_px), abs_q)
            leg["legM2m"] = leg_mtm
            gross_sum += leg_mtm
            ex_side = "SELL" if leg["action"] == "BUY" else "BUY"
            exit_charges_sum += estimate_2026_order_charges(float(cur_px), abs_q, ex_side)

        gross_sum = round(gross_sum, 2)
        total_charges = round(float(active.get("entryCharges", 0.0)) + exit_charges_sum, 2)
        net_running = round(gross_sum - total_charges, 2)

        active["grossM2mPnl"] = gross_sum
        active["estimatedCharges"] = total_charges
        active["netM2mPnl"] = net_running

        exit_reason: Optional[str] = None
        if vix >= VIX_CIRCUIT_BREAKER:
            exit_reason = f"VIX_CIRCUIT_BREAKER (VIX {vix:.2f}% >= {VIX_CIRCUIT_BREAKER}%)"
        elif net_running >= float(active["targetPnl"]):
            exit_reason = "TARGET_50PCT_HIT"
        elif net_running <= -float(active["maxRiskRs"]):
            exit_reason = "MAX_LOSS_STOP_HIT"
        elif force_expiry_exit:
            exit_reason = "EXPIRY_EXIT"

        if exit_reason:
            closed_row = {
                "tradeId": active["tradeId"],
                "signalDate": active["signalDate"],
                "deploymentDate": active["deploymentDate"],
                "deployedAtIst": active["deployedAtIst"],
                "exitDate": now_ist.strftime("%Y-%m-%d %H:%M IST"),
                "expiryDate": active["expiryDate"],
                "entrySpotPrice": active["entrySpotPrice"],
                "exitSpotPrice": round(spot, 2),
                "qty": active["totalQty"],
                "exitReason": exit_reason,
                "grossPnl": gross_sum,
                "charges": total_charges,
                "netPnl": net_running,
                "legs": [
                    {
                        "action": l["action"],
                        "symbol": l["symbol"],
                        "qty": l["qty"],
                        "entryLtp": l["entryLtp"],
                        "exitLtp": l["currentLtp"],
                        "legM2m": l["legM2m"],
                    }
                    for l in active["legs"]
                ],
            }
            ledger.setdefault("closedTrades", []).append(closed_row)
            exit_events.append(closed_row)
            ledger["activePosition"] = None

    return ledger, exit_events


def evaluate_ratio_1x2(
    positions_path: Path = POSITIONS_FILE,
    state_path: Path = STATE_FILE,
    force_deploy: bool = False,
) -> dict[str, Any]:
    snap = fetch_market_snapshot_with_fallback()
    spot = float(snap["spot"])
    vix = float(snap["vix"])
    now_ist: datetime = snap["nowIst"]
    spot_timestamp: str = snap.get("spotTimestamp") or now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    angel = snap.get("angelClient")
    nse_option_ltps: dict[tuple[int, str], float] = snap.get("nseOptionLtps") or {}
    nse_option_by_exp: dict[tuple[str, int, str], float] = snap.get("nseOptionLtpsByExpiry") or {}

    schedule = get_deployment_schedule(now_ist)
    deploy_date = date.fromisoformat(schedule["deploymentDate"])
    expiry = next_tuesday_expiry(deploy_date)
    if deploy_date == expiry and now_ist.time() >= time(15, 0):
        expiry = next_tuesday_expiry(deploy_date + timedelta(days=1))

    dte_days = max((expiry - now_ist.date()).days * 5.0 / 7.0, 0.5)
    dte_years = dte_days / 252.0
    atm_iv = max(vix / 100.0, 0.08)

    atm = int(round(spot / 50.0) * 50)
    strike_buy = atm
    strike_sell = atm + 250

    live_src = "LIVE_UPSTOX" if snap.get("feedSource") == "UPSTOX_API_V2_LIVE" else "LIVE_NSE_OPTION_CHAIN"

    def _quote(strike: int, opt_type: str) -> tuple[float, str]:
        sym = _angel_option_symbol(expiry, strike, opt_type)
        if angel is not None:
            live_px = angel.fetch_option_ltp(sym)
            if live_px is not None:
                return live_px, "LIVE_ANGELONE"
        exp_key = (expiry.isoformat(), int(strike), opt_type)
        if exp_key in nse_option_by_exp:
            return nse_option_by_exp[exp_key], live_src
        if (int(strike), opt_type) in nse_option_ltps:
            return nse_option_ltps[(int(strike), opt_type)], live_src
        iv = _iv_with_skew(atm_iv, spot, strike, dte_days)
        px, _ = _bsm_price_and_delta(spot, strike, dte_years, iv, opt_type)
        return px, "BSM_FROM_LIVE_1M_SPOT_VIX"

    buy_px, px_src = _quote(strike_buy, "CE")
    sell_px, _ = _quote(strike_sell, "CE")
    buy_qty = DEFAULT_LOTS * LOT_SIZE
    sell_qty = buy_qty * 2

    candidate_legs = [
        {
            "order": 1,
            "action": "BUY",
            "type": "BUY_CALL",
            "optionType": "CE",
            "symbol": _angel_option_symbol(expiry, strike_buy, "CE"),
            "strike": strike_buy,
            "lots": DEFAULT_LOTS,
            "qty": buy_qty,
            "ltp": buy_px,
            "source": px_src,
        },
        {
            "order": 2,
            "action": "SELL",
            "type": "SELL_CALL",
            "optionType": "CE",
            "symbol": _angel_option_symbol(expiry, strike_sell, "CE"),
            "strike": strike_sell,
            "lots": DEFAULT_LOTS * 2,
            "qty": -sell_qty,
            "ltp": sell_px,
            "source": px_src,
        },
    ]

    ledger = load_ratio_ledger(positions_path)
    ledger, exit_events = update_ratio_position_for_tick(
        ledger=ledger,
        now_ist=now_ist,
        spot=spot,
        vix=vix,
        expiry=expiry,
        candidate_legs=candidate_legs,
        lots=DEFAULT_LOTS,
        lot_size=LOT_SIZE,
        quote_fn=_quote,
        force_deploy=force_deploy,
    )
    save_ratio_ledger(ledger, positions_path)

    active = ledger.get("activePosition")
    est_margin = estimate_ratio_margin(DEFAULT_LOTS, spot, LOT_SIZE)
    margin_req = float(active["marginRequired"]) if active else est_margin
    pnl_summary = compute_ratio_pnl_summary(ledger, margin_req)

    preview_entry_net = round(buy_px - 2.0 * sell_px, 2)
    preview_max_profit = round(max((250 - preview_entry_net) * buy_qty, 5_000.0), 2)
    buy_lots = DEFAULT_LOTS
    sell_lots = DEFAULT_LOTS * 2
    total_lots = buy_lots + sell_lots
    total_traded_qty = (buy_lots + sell_lots) * LOT_SIZE

    if active:
        display_pos = {
            **active,
            "currentSpotPrice": round(spot, 2),
            "currentVix": round(vix, 2),
            "currentM2mPnl": active["netM2mPnl"],
            "netM2mRs": active["netM2mPnl"],
            "squareOffNotes": (
                f"Deployed on {active['deployedAtIst']} at Spot ₹{active['entrySpotPrice']:,.2f}. "
                f"Target 50% (+₹{active['targetPnl']:,.0f}) | Stop -₹{active['maxRiskRs']:,.0f} | "
                f"VIX Circuit >= {VIX_CIRCUIT_BREAKER}% | Hard Exit {active['expiryDate']} 15:15 IST."
            ),
        }
    else:
        display_pos = {
            "tradeId": "PENDING-NEXT-SESSION",
            "strategyName": "1:2 Institutional Ratio Spread + VIX Circuit Breaker",
            "underlyingSymbol": "NIFTY 50",
            "signalDate": schedule["signalDateFormatted"],
            "deploymentDate": schedule["deploymentDisplay"],
            "deployedAtIst": None,
            "expiryDate": expiry.isoformat(),
            "currentSpotPrice": round(spot, 2),
            "entrySpotPrice": None,
            "currentVix": round(vix, 2),
            "lots": DEFAULT_LOTS,
            "sets": DEFAULT_LOTS,
            "buyLots": buy_lots,
            "sellLots": sell_lots,
            "totalLots": total_lots,
            "lotSize": LOT_SIZE,
            "totalQty": buy_qty,
            "totalTradedQty": total_traded_qty,
            "marginRequired": margin_req,
            "maxProfitRs": preview_max_profit,
            "maxRiskRs": round(margin_req * 0.20, 2),
            "netM2mRs": 0.0,
            "currentM2mPnl": 0.0,
            "grossM2mPnl": 0.0,
            "estimatedCharges": 0.0,
            "totalCreditCollected": round(-preview_entry_net * buy_qty, 2),
            "targetPnl": round(preview_max_profit * 0.50, 2),
            "status": "PENDING_NEXT_SESSION",
            "squareOffNotes": (
                f"No active deployed position yet (awaiting {schedule['deploymentDisplay']}). "
                f"Entry rates lock ONLY at live deployment on a valid NSE trading day — never on weekends, holidays, or yesterday's prices."
            ),
            "legs": [
                {
                    "type": "BUY_CALL",
                    "action": "BUY",
                    "optionType": "CE",
                    "symbol": candidate_legs[0]["symbol"],
                    "strike": strike_buy,
                    "qty": buy_qty,
                    "entryLtp": None,
                    "currentLtp": buy_px,
                    "variancePerUnit": 0.0,
                    "legM2m": 0.0,
                },
                {
                    "type": "SELL_CALL",
                    "action": "SELL",
                    "optionType": "CE",
                    "symbol": candidate_legs[1]["symbol"],
                    "strike": strike_sell,
                    "qty": -sell_qty,
                    "entryLtp": None,
                    "currentLtp": sell_px,
                    "variancePerUnit": 0.0,
                    "legM2m": 0.0,
                },
            ],
        }

    result = {
        "updatedAt": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "spotTimestamp": spot_timestamp,
        "feedSource": snap["feedSource"],
        "optionPriceSource": px_src,
        "schedule": schedule,
        "market": {
            "niftySpot": round(spot, 2),
            "indiaVix": round(vix, 2),
            "nextExpiry": expiry.isoformat(),
        },
        "position": display_pos,
        "positions": [display_pos],
        "exitEvents": exit_events,
        "pnlSummary": pnl_summary,
        "closedTradesHistory": list(reversed(ledger.get("closedTrades", [])[-25:])),
    }
    state_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    data = evaluate_ratio_1x2()
    print(json.dumps(data, indent=2))
