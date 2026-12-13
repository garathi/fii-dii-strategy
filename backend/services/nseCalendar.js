/**
 * NSE Market Trading Calendar (weekends + official NSE holidays).
 */

const NSE_HOLIDAYS = {
  '2025-02-26': 'Mahashivratri',
  '2025-03-14': 'Holi',
  '2025-03-31': 'Id-Ul-Fitr',
  '2025-04-10': 'Shri Mahavir Jayanti',
  '2025-04-14': 'Dr. Baba Saheb Ambedkar Jayanti',
  '2025-04-18': 'Good Friday',
  '2025-05-01': 'Maharashtra Day',
  '2025-08-15': 'Independence Day',
  '2025-08-27': 'Ganesh Chaturthi',
  '2025-10-02': 'Mahatma Gandhi Jayanti',
  '2025-10-21': 'Diwali Laxmi Pujan',
  '2025-10-22': 'Diwali Balipratipada',
  '2025-11-05': 'Guru Nanak Jayanti',
  '2025-12-25': 'Christmas',
  '2026-01-26': 'Republic Day',
  '2026-03-03': 'Holi',
  '2026-03-26': 'Shri Ram Navami',
  '2026-03-31': 'Shri Mahavir Jayanti',
  '2026-04-03': 'Good Friday',
  '2026-04-14': 'Dr. Baba Saheb Ambedkar Jayanti',
  '2026-05-01': 'Maharashtra Day',
  '2026-05-28': 'Bakri Id',
  '2026-06-26': 'Muharram',
  '2026-09-14': 'Ganesh Chaturthi',
  '2026-10-02': 'Mahatma Gandhi Jayanti',
  '2026-10-20': 'Dussehra',
  '2026-11-10': 'Diwali Balipratipada',
  '2026-11-24': 'Guru Nanak Jayanti',
  '2026-12-25': 'Christmas',
};

function getIstNow(now = new Date()) {
  const utc = now.getTime() + now.getTimezoneOffset() * 60000;
  return new Date(utc + 3600000 * 5.5);
}

function toIsoDate(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function isNseTradingDay(d) {
  const day = d.getDay();
  if (day === 0 || day === 6) return false;
  return !NSE_HOLIDAYS[toIsoDate(d)];
}

function nextNseTradingDay(d, inclusive = false) {
  const cur = new Date(d);
  if (!inclusive) cur.setDate(cur.getDate() + 1);
  while (!isNseTradingDay(cur)) {
    cur.setDate(cur.getDate() + 1);
  }
  return cur;
}

function getDeploymentSchedule(now = new Date()) {
  const istNow = getIstNow(now);
  const isoToday = toIsoDate(istNow);
  const holidayName = NSE_HOLIDAYS[isoToday] || null;
  const tradingToday = isNseTradingDay(istNow);
  const hh = istNow.getHours();
  const mm = istNow.getMinutes();

  const isAfterHours = hh > 15 || (hh === 15 && mm >= 25);
  const isPreMarket = hh < 9 || (hh === 9 && mm < 15);
  const isMarketOpen = tradingToday && !isAfterHours && !isPreMarket;

  let targetDate = new Date(istNow);
  let timeString = isMarketOpen ? 'NOW (Live Market)' : '09:30 AM IST';
  let suffix = '';

  if (tradingToday && !isAfterHours) {
    suffix = ' (Today)';
  } else {
    targetDate = nextNseTradingDay(istNow, false);
    const reason = holidayName || (istNow.getDay() === 0 || istNow.getDay() === 6 ? 'Weekend' : 'After Market');
    suffix = ` (Next Trading Day, ${reason})`;
    timeString = '09:30 AM IST';
  }

  const formattedDate = targetDate.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });

  return {
    istNow,
    isTradingDayToday: tradingToday,
    holidayName,
    isMarketOpen,
    isPreMarket: tradingToday && isPreMarket,
    deploymentDateIso: toIsoDate(targetDate),
    deploymentDate: `${formattedDate}${suffix} @ ${timeString}`,
  };
}

function isLiveNseMarketHours(now = new Date()) {
  const istNow = getIstNow(now);
  if (!isNseTradingDay(istNow)) return false;
  const mins = istNow.getHours() * 60 + istNow.getMinutes();
  return mins >= (9 * 60 + 15) && mins <= (15 * 60 + 25);
}

module.exports = {
  NSE_HOLIDAYS,
  getIstNow,
  toIsoDate,
  isNseTradingDay,
  isLiveNseMarketHours,
  nextNseTradingDay,
  getDeploymentSchedule,
};
