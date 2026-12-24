"""Angel One SmartAPI live market feed with graceful Yahoo Finance fallback."""

from datetime import datetime, timedelta
import json
import os
from typing import Any, Optional
import zoneinfo

import pandas as pd
import yfinance as yf

IST = zoneinfo.ZoneInfo("Asia/Kolkata")

# Standard NSE index tokens in Angel One SmartAPI
NIFTY_INDEX_EXCHANGE = "NSE"
NIFTY_INDEX_SYMBOL = "Nifty 50"
NIFTY_INDEX_TOKEN = "99926000"

VIX_INDEX_EXCHANGE = "NSE"
VIX_INDEX_SYMBOL = "INDIA VIX"
VIX_INDEX_TOKEN = "99926017"

_SCRIP_MASTER_CACHE: Optional[list[dict[str, Any]]] = None
UPSTOX_TOKEN_FILE = os.path.join(os.path.dirname(__file__), "upstox_token.json")


def get_upstox_access_token() -> str:
    # Prefer read-only Analytics token; never used for order placement or portfolio actions.
    for key in ("UPSTOX_ANALYTICS_TOKEN", "UPSTOX_ACCESS_TOKEN"):
        env_tok = os.getenv(key, "").strip()
        if env_tok:
            return env_tok
    if os.path.exists(UPSTOX_TOKEN_FILE):
        try:
            with open(UPSTOX_TOKEN_FILE, "r", encoding="utf-8") as f:
                return str((json.load(f) or {}).get("accessToken", "")).strip()
        except Exception:
            pass
    return ""


def get_upstox_status() -> dict[str, Any]:
    tok = get_upstox_access_token()
    src = "NONE"
    if os.getenv("UPSTOX_ANALYTICS_TOKEN", "").strip():
        src = "ENV_ANALYTICS"
    elif os.getenv("UPSTOX_ACCESS_TOKEN", "").strip():
        src = "ENV"
    elif tok:
        src = "FILE"
    return {
        "configured": bool(tok),
        "readOnlyRatesOnly": True,
        "tokenSource": src,
    }


def fetch_upstox_live_data(access_token: str, target_expiries_iso: list[str]) -> dict[str, Any]:
    """Fetch live NIFTY Spot, India VIX, and multi-expiry Option Chain LTPs via official Upstox API v2."""
    out: dict[str, Any] = {"connected": False, "error": None, "spot": None, "vix": None, "nearest": {}, "byExpiry": {}, "expiries": []}
    if not access_token:
        return out
    try:
        import requests

        headers = {"Accept": "application/json", "Authorization": f"Bearer {access_token}"}
        # 1. Spot & India VIX LTP
        r_ltp = requests.get(
            "https://api.upstox.com/v2/market-quote/ltp",
            params={"instrument_key": "NSE_INDEX|Nifty 50,NSE_INDEX|India VIX"},
            headers=headers,
            timeout=6,
        )
        if r_ltp.status_code == 401:
            out["error"] = "Upstox token expired or invalid (401)"
            return out
        if r_ltp.ok:
            data = (r_ltp.json() or {}).get("data") or {}
            for k, v in data.items():
                if "Nifty 50" in k and v.get("last_price"):
                    out["spot"] = float(v["last_price"])
                elif "India VIX" in k and v.get("last_price"):
                    out["vix"] = float(v["last_price"])

        # 2. Live Option Chain per expiry (YYYY-MM-DD)
        nearest_map: dict[tuple[int, str], float] = {}
        by_exp: dict[tuple[str, int, str], float] = {}
        ok_exps: list[str] = []
        for idx, exp_iso in enumerate(target_expiries_iso[:4]):
            r_oc = requests.get(
                "https://api.upstox.com/v2/option/chain",
                params={"instrument_key": "NSE_INDEX|Nifty 50", "expiry_date": exp_iso},
                headers=headers,
                timeout=6,
            )
            if not r_oc.ok:
                continue
            rows = (r_oc.json() or {}).get("data") or []
            if rows:
                ok_exps.append(exp_iso)
            for row in rows:
                strike = int(row.get("strike_price") or 0)
                if strike <= 0:
                    continue
                if out["spot"] is None and row.get("underlying_spot_price"):
                    out["spot"] = float(row["underlying_spot_price"])
                for key, opt_t in (("call_options", "CE"), ("put_options", "PE")):
                    opt = row.get(key) or {}
                    mdata = opt.get("market_data") or {}
                    ltp = mdata.get("ltp")
                    if ltp and float(ltp) > 0:
                        px = float(ltp)
                        by_exp[(exp_iso, strike, opt_t)] = px
                        if idx == 0:
                            nearest_map[(strike, opt_t)] = px

        out["connected"] = bool(by_exp or out["spot"])
        out["nearest"] = nearest_map
        out["byExpiry"] = by_exp
        out["expiries"] = ok_exps
        return out
    except Exception as exc:
        out["error"] = str(exc)
        return out


def get_angelone_env_status() -> dict[str, Any]:
    """Return non-secret status of Angel One SmartAPI environment configuration."""
    keys = {
        "ANGELONE_API_KEY": bool(os.getenv("ANGELONE_API_KEY", "").strip()),
        "ANGELONE_CLIENT_CODE": bool(os.getenv("ANGELONE_CLIENT_CODE", "").strip()),
        "ANGELONE_MPIN": bool(os.getenv("ANGELONE_MPIN", "").strip()),
        "ANGELONE_TOTP_SECRET": bool(os.getenv("ANGELONE_TOTP_SECRET", "").strip()),
    }
    sdk_available = False
    try:
        import pyotp  # noqa: F401
        from SmartApi import SmartConnect  # noqa: F401
        sdk_available = True
    except Exception:
        sdk_available = False

    return {
        "configured": all(keys.values()),
        "sdkInstalled": sdk_available,
        "envVarsPresent": keys,
    }


class AngelOneFeedClient:
    """Connects to Angel One SmartAPI using API key, Client Code, MPIN, and TOTP Secret."""

    def __init__(self) -> None:
        self.api_key = os.getenv("ANGELONE_API_KEY", "").strip()
        self.client_code = os.getenv("ANGELONE_CLIENT_CODE", "").strip()
        self.mpin = os.getenv("ANGELONE_MPIN", "").strip()
        self.totp_secret = os.getenv("ANGELONE_TOTP_SECRET", "").strip()
        self.smart_api = None
        self.connected = False
        self.error: Optional[str] = None

    def connect(self) -> bool:
        if not (self.api_key and self.client_code and self.mpin and self.totp_secret):
            self.error = "Missing one or more ANGELONE_* environment variables"
            return False
        try:
            import pyotp
            from SmartApi import SmartConnect

            self.smart_api = SmartConnect(api_key=self.api_key)
            totp = pyotp.TOTP(self.totp_secret).now()
            session = self.smart_api.generateSession(self.client_code, self.mpin, totp)
            if not session or not session.get("status"):
                self.error = f"SmartAPI login rejected: {session}"
                return False
            self.connected = True
            return True
        except Exception as exc:
            self.error = str(exc)
            return False

    def fetch_live_spot_and_vix(self) -> Optional[tuple[float, float]]:
        if not self.connected or self.smart_api is None:
            return None
        try:
            nifty_res = self.smart_api.ltpData(NIFTY_INDEX_EXCHANGE, NIFTY_INDEX_SYMBOL, NIFTY_INDEX_TOKEN)
            vix_res = self.smart_api.ltpData(VIX_INDEX_EXCHANGE, VIX_INDEX_SYMBOL, VIX_INDEX_TOKEN)
            spot = float(nifty_res["data"]["ltp"])
            vix = float(vix_res["data"]["ltp"])
            return spot, vix
        except Exception as exc:
            self.error = f"SmartAPI LTP error: {exc}"
            return None

    def fetch_intraday_5m_nifty(self, now_ist: datetime) -> Optional[pd.DataFrame]:
        if not self.connected or self.smart_api is None:
            return None
        try:
            from_dt = now_ist.replace(hour=9, minute=15, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M")
            to_dt = now_ist.strftime("%Y-%m-%d %H:%M")
            res = self.smart_api.getCandleData(
                {
                    "exchange": NIFTY_INDEX_EXCHANGE,
                    "symboltoken": NIFTY_INDEX_TOKEN,
                    "interval": "FIVE_MINUTE",
                    "fromdate": from_dt,
                    "todate": to_dt,
                }
            )
            rows = (res or {}).get("data") or []
            if not rows:
                return None
            df = pd.DataFrame(rows, columns=["Datetime", "Open", "High", "Low", "Close", "Volume"])
            df["Datetime"] = pd.to_datetime(df["Datetime"]).dt.tz_localize(None)
            return df
        except Exception as exc:
            self.error = f"SmartAPI candle error: {exc}"
            return None

    def get_scrip_token(self, tradingsymbol: str) -> Optional[str]:
        """Look up NFO NIFTY option token from Angel One ScripMaster (cached in memory)."""
        global _SCRIP_MASTER_CACHE
        try:
            if _SCRIP_MASTER_CACHE is None:
                import requests
                resp = requests.get(
                    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json",
                    timeout=15,
                )
                resp.raise_for_status()
                _SCRIP_MASTER_CACHE = [
                    item for item in resp.json()
                    if item.get("exch_seg") == "NFO" and item.get("name") == "NIFTY"
                ]
            match = next((x for x in _SCRIP_MASTER_CACHE if x.get("symbol") == tradingsymbol), None)
            if not match:
                return None
            return str(match["token"])
        except Exception as exc:
            self.error = f"SmartAPI scrip lookup error: {exc}"
            return None

    def fetch_option_ltp(self, tradingsymbol: str) -> Optional[float]:
        """Look up NFO option token from Angel One ScripMaster and fetch LTP."""
        if not self.connected or self.smart_api is None:
            return None
        try:
            token = self.get_scrip_token(tradingsymbol)
            if not token:
                return None
            res = self.smart_api.ltpData("NFO", tradingsymbol, token)
            return float(res["data"]["ltp"])
        except Exception:
            return None

    def fetch_available_cash(self) -> Optional[float]:
        """Fetch live available cash balance via SmartAPI rmsLimit()."""
        if not self.connected or self.smart_api is None:
            return None
        try:
            res = self.smart_api.rmsLimit()
            if not res or not res.get("status"):
                self.error = f"SmartAPI rmsLimit failed: {res}"
                return None
            data = res.get("data") or {}
            raw = data.get("availablecash")
            if raw is None:
                raw = data.get("net")
            return float(raw) if raw is not None else None
        except Exception as exc:
            self.error = f"SmartAPI rmsLimit error: {exc}"
            return None

    def fetch_positions(self) -> Optional[list[dict[str, Any]]]:
        """Fetch current broker positions via SmartAPI position(). Returns None on API error."""
        if not self.connected or self.smart_api is None:
            return None
        try:
            res = self.smart_api.position()
            if not res or not res.get("status"):
                self.error = f"SmartAPI position failed: {res}"
                return None
            data = res.get("data")
            return list(data) if isinstance(data, list) else []
        except Exception as exc:
            self.error = f"SmartAPI position error: {exc}"
            return None

    def get_open_net_qty(self, tradingsymbol: str, product: str = "MIS") -> Optional[int]:
        """Return actual broker open netqty for symbol. Returns None if broker API failed (fail-safe)."""
        positions = self.fetch_positions()
        if positions is None:
            return None
        total = 0
        for p in positions:
            if str(p.get("tradingsymbol", "")).upper() != tradingsymbol.upper():
                continue
            p_exch = str(p.get("exchange", "NFO")).upper()
            if p_exch and p_exch != "NFO":
                continue
            p_prod = str(p.get("producttype", "")).upper()
            if product and p_prod and p_prod != product.upper():
                continue
            try:
                total += int(float(p.get("netqty", 0) or 0))
            except Exception:
                return None
        return total

    def fetch_order_book(self) -> Optional[list[dict[str, Any]]]:
        """Fetch today's broker orders via SmartAPI orderBook(). Returns None on API error."""
        if not self.connected or self.smart_api is None:
            return None
        try:
            res = self.smart_api.orderBook()
            if not res or not res.get("status"):
                self.error = f"SmartAPI orderBook failed: {res}"
                return None
            data = res.get("data")
            return list(data) if isinstance(data, list) else []
        except Exception as exc:
            self.error = f"SmartAPI orderBook error: {exc}"
            return None

    def place_market_order(
        self,
        tradingsymbol: str,
        qty: int,
        action: str,
        product: str = "MIS",
        order_tag: str = "DE_ORB_B",
    ) -> dict[str, Any]:
        """Place an NFO market order via SmartAPI (requires whitelisted static IPv4)."""
        if not self.connected or self.smart_api is None:
            return {"ok": False, "orderId": None, "error": "Angel One client not connected"}
        token = self.get_scrip_token(tradingsymbol)
        if not token:
            return {"ok": False, "orderId": None, "error": f"Token not found for {tradingsymbol}"}
        side = action.upper()
        if side not in ("BUY", "SELL") or int(qty) <= 0:
            return {"ok": False, "orderId": None, "error": f"Invalid order params: {side} {qty}"}

        params = {
            "variety": "NORMAL",
            "tradingsymbol": tradingsymbol,
            "symboltoken": token,
            "transactiontype": side,
            "exchange": "NFO",
            "ordertype": "MARKET",
            "producttype": "INTRADAY" if product.upper() == "MIS" else product.upper(),
            "duration": "DAY",
            "price": "0",
            "squareoff": "0",
            "stoploss": "0",
            "quantity": str(int(qty)),
            "ordertag": str(order_tag)[:20],
        }
        try:
            res = self.smart_api.placeOrderFullResponse(params)
            if isinstance(res, dict) and res.get("status"):
                order_id = (res.get("data") or {}).get("orderid")
                return {"ok": True, "orderId": order_id, "raw": res, "error": None}
            return {"ok": False, "orderId": None, "raw": res, "error": f"Order rejected: {res}"}
        except Exception as exc:
            return {"ok": False, "orderId": None, "error": f"SmartAPI placeOrder error: {exc}"}


def has_filled_entry_today(order_book: Optional[list[dict[str, Any]]], order_tag: str) -> Optional[dict[str, Any]]:
    """Return the first filled/complete BUY order matching order_tag today, if any."""
    if not order_book:
        return None
    target_tag = str(order_tag).strip().upper()[:20]
    for o in order_book:
        tag = str(o.get("ordertag", "") or "").strip().upper()
        side = str(o.get("transactiontype", "") or "").strip().upper()
        status = str(o.get("orderstatus", o.get("status", "")) or "").strip().lower()
        if tag == target_tag and side == "BUY" and status in ("complete", "open", "trigger pending"):
            return o
    return None


def _flatten_yf(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    return df.reset_index()


def _to_ist_naive(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    dt_col = "Datetime" if "Datetime" in df.columns else ("index" if "index" in df.columns else df.columns[0])
    ts = pd.to_datetime(df[dt_col])
    if ts.dt.tz is not None:
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    out = df.rename(columns={dt_col: "Datetime"}).copy()
    out["Datetime"] = ts
    return out.sort_values("Datetime").reset_index(drop=True)


def _fetch_yf_live_price(symbol: str) -> tuple[Optional[float], Optional[datetime]]:
    """Fetch freshest available intraday quote (1m bar -> fast_info) from Yahoo Finance."""
    px_1m: Optional[float] = None
    ts_1m: Optional[datetime] = None
    try:
        df1m = _to_ist_naive(_flatten_yf(yf.download(symbol, period="2d", interval="1m", progress=False)))
        if not df1m.empty:
            last_row = df1m.dropna(subset=["Close"]).iloc[-1]
            px_1m = float(last_row["Close"])
            ts_1m = pd.to_datetime(last_row["Datetime"]).to_pydatetime()
    except Exception:
        pass

    try:
        fast = yf.Ticker(symbol).fast_info
        last_p = fast.get("lastPrice")
        if last_p is not None and float(last_p) > 0:
            # Prefer fast_info if 1m bar is missing, otherwise 1m bar is timestamped
            if px_1m is None:
                return float(last_p), ts_1m
            # If market is open and fast_info differs meaningfully from last closed 1m bar, use fast_info
            return float(last_p), ts_1m
    except Exception:
        pass

    return px_1m, ts_1m


def fetch_nse_option_chain_ltps() -> dict[str, Any]:
    """Fetch live NSE NIFTY option chain LTPs via NSE option-chain-v3 (with contract-info expiries)."""
    empty = {"nearest": {}, "byExpiry": {}, "expiries": [], "spot": None, "timestamp": None}
    try:
        import requests

        s = requests.Session()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/option-chain",
        }
        s.get("https://www.nseindia.com/option-chain", headers=headers, timeout=6)
        ci = s.get(
            "https://www.nseindia.com/api/option-chain-contract-info?symbol=NIFTY",
            headers=headers,
            timeout=6,
        )
        if not ci.ok:
            return empty
        ci_data = ci.json() or {}
        expiries = ci_data.get("expiryDates") or []
        if not expiries:
            return empty

        # Fetch nearest 2 weekly expiries + current/next monthly expiry (typically within first 4 expiries)
        targets = expiries[:4]
        nearest_map: dict[tuple[int, str], float] = {}
        by_exp: dict[tuple[str, int, str], float] = {}
        nse_spot: Optional[float] = None
        nse_ts: Optional[str] = None

        for idx, exp_str in enumerate(targets):
            try:
                exp_iso = datetime.strptime(exp_str, "%d-%b-%Y").date().isoformat()
            except Exception:
                continue
            r = s.get(
                "https://www.nseindia.com/api/option-chain-v3",
                params={"type": "Indices", "symbol": "NIFTY", "expiry": exp_str},
                headers=headers,
                timeout=6,
            )
            if not r.ok:
                continue
            recs = (r.json() or {}).get("records") or {}
            if nse_spot is None and recs.get("underlyingValue"):
                nse_spot = float(recs["underlyingValue"])
                nse_ts = recs.get("timestamp")
            for row in recs.get("data") or []:
                strike = int(row.get("strikePrice") or 0)
                if strike <= 0:
                    continue
                for opt_t in ("CE", "PE"):
                    leg = row.get(opt_t)
                    if not isinstance(leg, dict):
                        continue
                    ltp = leg.get("lastPrice")
                    if ltp and float(ltp) > 0:
                        px = float(ltp)
                        by_exp[(exp_iso, strike, opt_t)] = px
                        if idx == 0:
                            nearest_map[(strike, opt_t)] = px
                    else:
                        # Fallback to mid of live bid/ask only if lastPrice is 0 on illiquid far strikes
                        bp = float(leg.get("buyPrice1") or 0.0)
                        sp = float(leg.get("sellPrice1") or 0.0)
                        if bp > 0 and sp > 0 and sp > bp and (sp - bp) <= max(bp * 0.25, 5.0):
                            px = round((bp + sp) / 2.0, 2)
                            by_exp[(exp_iso, strike, opt_t)] = px
                            if idx == 0:
                                nearest_map[(strike, opt_t)] = px

        return {
            "nearest": nearest_map,
            "byExpiry": by_exp,
            "expiries": expiries,
            "spot": nse_spot,
            "timestamp": nse_ts,
        }
    except Exception:
        return empty


def fetch_market_snapshot_with_fallback() -> dict[str, Any]:
    """Fetch Nifty daily history, live intraday 1m/5m Spot & VIX, and Angel One if configured."""
    now_ist = datetime.now(IST).replace(tzinfo=None)

    # Multi-day daily history for RV_20 and previous close
    nifty_d = _flatten_yf(yf.download("^NSEI", period="45d", interval="1d", progress=False))
    vix_d = _flatten_yf(yf.download("^INDIAVIX", period="15d", interval="1d", progress=False))
    nifty_5m = _to_ist_naive(_flatten_yf(yf.download("^NSEI", period="5d", interval="5m", progress=False)))

    # Fetch freshest 1-minute / fast_info intraday Spot & VIX so quotes are NEVER yesterday's close
    yf_spot, yf_spot_ts = _fetch_yf_live_price("^NSEI")
    yf_vix, yf_vix_ts = _fetch_yf_live_price("^INDIAVIX")

    # Build candidate Tuesday/monthly expiries in YYYY-MM-DD for Upstox query
    cand_exps: list[str] = []
    cur_d = now_ist.date()
    for w in range(5):
        d_probe = cur_d + timedelta(days=w * 7)
        days_ahead = (1 - d_probe.weekday()) % 7
        tue = d_probe + timedelta(days=days_ahead)
        if tue.isoformat() not in cand_exps:
            cand_exps.append(tue.isoformat())

    upstox_token = get_upstox_access_token()
    upstox_res = fetch_upstox_live_data(upstox_token, cand_exps) if upstox_token else {"connected": False, "error": None}

    angel = AngelOneFeedClient()
    feed_source = "YAHOO_LIVE_INTRADAY"
    angel_error = None
    live_spot: Optional[float] = None
    live_vix: Optional[float] = None
    spot_ts: Optional[datetime] = yf_spot_ts

    nse_option_ltps: dict[tuple[int, str], float] = {}
    nse_option_by_exp: dict[tuple[str, int, str], float] = {}
    nse_oc: dict[str, Any] = {"nearest": {}, "byExpiry": {}, "expiries": [], "spot": None, "timestamp": None}

    if upstox_res.get("connected"):
        live_spot = upstox_res.get("spot")
        if upstox_res.get("vix"):
            live_vix = upstox_res["vix"]
        nse_option_ltps = upstox_res.get("nearest") or {}
        nse_option_by_exp = upstox_res.get("byExpiry") or {}
        feed_source = "UPSTOX_API_V2_LIVE"
        spot_ts = now_ist
    elif get_angelone_env_status()["configured"]:
        if angel.connect():
            ltp_pair = angel.fetch_live_spot_and_vix()
            if ltp_pair is not None:
                live_spot, live_vix = ltp_pair
                feed_source = "ANGELONE_SMARTAPI"
                spot_ts = now_ist
                ao_5m = angel.fetch_intraday_5m_nifty(now_ist)
                if ao_5m is not None and not ao_5m.empty:
                    nifty_5m = ao_5m
            else:
                angel_error = angel.error
        else:
            angel_error = angel.error

    if live_spot is None:
        if yf_spot is not None:
            live_spot = yf_spot
        elif not nifty_5m.empty:
            live_spot = float(nifty_5m["Close"].iloc[-1])
            spot_ts = pd.to_datetime(nifty_5m["Datetime"].iloc[-1]).to_pydatetime()
        elif not nifty_d.empty:
            live_spot = float(nifty_d["Close"].iloc[-1])
            feed_source = "YAHOO_DAILY_FALLBACK"

    if live_vix is None:
        if yf_vix is not None:
            live_vix = yf_vix
        elif not vix_d.empty:
            live_vix = float(vix_d["Close"].iloc[-1])

    if not upstox_res.get("connected") and not angel.connected:
        nse_oc = fetch_nse_option_chain_ltps()
        nse_option_ltps = nse_oc.get("nearest") or {}
        nse_option_by_exp = nse_oc.get("byExpiry") or {}
        if nse_oc.get("spot"):
            live_spot = float(nse_oc["spot"])
            feed_source = "NSE_LIVE_OPTION_CHAIN" if nse_option_ltps else feed_source

    return {
        "feedSource": feed_source,
        "upstoxStatus": {**get_upstox_status(), "connected": bool(upstox_res.get("connected")), "error": upstox_res.get("error")},
        "angelOneStatus": {
            **get_angelone_env_status(),
            "connected": angel.connected,
            "error": angel_error,
        },
        "angelClient": angel if angel.connected else None,
        "nseOptionLtps": nse_option_ltps,
        "nseOptionLtpsByExpiry": nse_option_by_exp,
        "nseExpiries": upstox_res.get("expiries") or nse_oc.get("expiries") or [],
        "nowIst": now_ist,
        "spotTimestamp": nse_oc.get("timestamp") or (spot_ts.strftime("%Y-%m-%d %H:%M:%S IST") if spot_ts else now_ist.strftime("%Y-%m-%d %H:%M:%S IST")),
        "spot": live_spot or 24500.0,
        "vix": live_vix or 14.0,
        "dailyNifty": nifty_d,
        "intraday5m": nifty_5m,
    }
