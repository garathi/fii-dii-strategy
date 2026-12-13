"""NSE Market Trading Calendar (weekends + official NSE holidays)."""

from datetime import date, datetime, time, timedelta
from typing import Any

# Official NSE equity & F&O trading holidays (YYYY-MM-DD)
NSE_HOLIDAYS: dict[str, str] = {
    # 2025
    "2025-02-26": "Mahashivratri",
    "2025-03-14": "Holi",
    "2025-03-31": "Id-Ul-Fitr",
    "2025-04-10": "Shri Mahavir Jayanti",
    "2025-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2025-04-18": "Good Friday",
    "2025-05-01": "Maharashtra Day",
    "2025-08-15": "Independence Day",
    "2025-08-27": "Ganesh Chaturthi",
    "2025-10-02": "Mahatma Gandhi Jayanti",
    "2025-10-21": "Diwali Laxmi Pujan",
    "2025-10-22": "Diwali Balipratipada",
    "2025-11-05": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2025-12-25": "Christmas",
    # 2026
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali Balipratipada",
    "2026-11-24": "Guru Nanak Jayanti",
    "2026-12-25": "Christmas",
}


def get_holiday_name(d: date) -> str | None:
    return NSE_HOLIDAYS.get(d.isoformat())


def is_nse_trading_day(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    return d.isoformat() not in NSE_HOLIDAYS


def next_nse_trading_day(ref_date: date, inclusive: bool = False) -> date:
    cur = ref_date if inclusive else (ref_date + timedelta(days=1))
    while not is_nse_trading_day(cur):
        cur += timedelta(days=1)
    return cur


def prev_nse_trading_day(ref_date: date, inclusive: bool = True) -> date:
    cur = ref_date if inclusive else (ref_date - timedelta(days=1))
    while not is_nse_trading_day(cur):
        cur -= timedelta(days=1)
    return cur


def next_tuesday_expiry(ref_date: date) -> date:
    """Return upcoming Tuesday NIFTY weekly expiry, shifted to prior trading day if holiday."""
    target_wd = 1 if ref_date >= date(2025, 9, 1) else 3
    days_ahead = (target_wd - ref_date.weekday()) % 7
    raw_exp = ref_date + timedelta(days=days_ahead)
    return prev_nse_trading_day(raw_exp, inclusive=True)


def get_deployment_schedule(now_ist: datetime) -> dict[str, Any]:
    """Determine accurate same-day or next valid NSE trading-day deployment schedule."""
    today = now_ist.date()
    t = now_ist.time()
    trading_today = is_nse_trading_day(today)
    holiday_name = get_holiday_name(today)

    is_pre_market = trading_today and t < time(9, 15)
    is_live_market = trading_today and time(9, 15) <= t <= time(15, 25)
    is_after_hours = trading_today and t > time(15, 25)

    if trading_today and not is_after_hours:
        deploy_date = today
        if is_live_market:
            deploy_label = f"{deploy_date.strftime('%d %b %Y')} (Today) @ NOW (Live Market)"
            window_status = "LIVE_MARKET_SAME_DAY"
        else:
            deploy_label = f"{deploy_date.strftime('%d %b %Y')} (Today) @ 09:30 AM IST"
            window_status = "PRE_MARKET_SAME_DAY"
    else:
        deploy_date = next_nse_trading_day(today, inclusive=False)
        reason = holiday_name or ("Weekend" if today.weekday() >= 5 else "Market Closed")
        deploy_label = f"{deploy_date.strftime('%d %b %Y')} (Next Trading Day, {reason}) @ 09:30 AM IST"
        window_status = "CLOSED_NEXT_TRADING_DAY"

    return {
        "isTradingDayToday": trading_today,
        "todayHolidayName": holiday_name,
        "isLiveMarket": is_live_market,
        "isPreMarket": is_pre_market,
        "windowStatus": window_status,
        "signalDate": today.isoformat(),
        "signalDateFormatted": today.strftime("%d %b %Y"),
        "deploymentDate": deploy_date.isoformat(),
        "deploymentDateFormatted": deploy_date.strftime("%d %b %Y"),
        "deploymentDisplay": deploy_label,
    }
