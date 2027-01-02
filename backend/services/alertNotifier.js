const axios = require('axios');
const path = require('path');
const fs = require('fs');
const { isLiveNseMarketHours, isNseTradingDay, getIstNow } = require('./nseCalendar');

// Persistent trade log
const LOG_FILE = path.join(__dirname, '..', 'trade_logs.json');

function getExecutedTrades() {
  if (fs.existsSync(LOG_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(LOG_FILE, 'utf-8'));
    } catch (e) {}
  }
  return [];
}

function saveExecutedTrades(trades) {
  fs.writeFileSync(LOG_FILE, JSON.stringify(trades, null, 2));
}

async function triggerSignalAlert(signalData, settings = {}) {
  const trades = getExecutedTrades();
  
  const logEntry = {
    id: 'TRD-' + Date.now().toString().slice(-6),
    timestamp: new Date().toLocaleDateString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
    sentiment: signalData.sentiment,
    score: signalData.sentimentScore,
    strategyName: signalData.recommendedStrategy.name,
    combinedNet: signalData.combinedNet,
    status: 'EXECUTED_MOCK',
    legs: signalData.recommendedStrategy.legs
  };
  
  trades.unshift(logEntry);
  if (trades.length > 50) trades.pop();
  saveExecutedTrades(trades);

  const results = {
    mockExecution: true,
    tradeLog: logEntry,
    telegramSent: false,
    discordSent: false
  };

  // Telegram Notification
  if (settings.telegramWebhookUrl) {
    try {
      const msg = `🚨 *FII & DII SIGNAL TRIGGERED* 🚨\n\n` +
                  `*Sentiment:* ${signalData.sentiment} (Score: ${signalData.sentimentScore})\n` +
                  `*FII Net:* ₹${signalData.fiiNet} Cr | *DII Net:* ₹${signalData.diiNet} Cr\n` +
                  `*Strategy:* ${signalData.recommendedStrategy.name}\n` +
                  `*Action Advice:* ${signalData.recommendedStrategy.actionAdvice}`;
      await axios.post(settings.telegramWebhookUrl, { text: msg }, { timeout: 3000 });
      results.telegramSent = true;
    } catch (e) {
      results.telegramError = e.message;
    }
  }

  // Discord Notification
  if (settings.discordWebhookUrl) {
    try {
      const embed = {
        title: `FII/DII Strategy Alert: ${signalData.sentiment}`,
        description: signalData.recommendedStrategy.actionAdvice,
        color: signalData.sentiment.includes('BULLISH') ? 65280 : (signalData.sentiment.includes('BEARISH') ? 16711680 : 16753920),
        fields: [
          { name: 'FII Net Flow', value: `₹${signalData.fiiNet} Cr`, inline: true },
          { name: 'DII Net Flow', value: `₹${signalData.diiNet} Cr`, inline: true },
          { name: 'Strategy', value: signalData.recommendedStrategy.name, inline: false }
        ]
      };
      await axios.post(settings.discordWebhookUrl, { embeds: [embed] }, { timeout: 3000 });
      results.discordSent = true;
    } catch (e) {
      results.discordError = e.message;
    }
  }

  return results;
}

const STATE_FILE = path.join(__dirname, '..', 'alert_state.json');

function getAlertState() {
  if (fs.existsSync(STATE_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(STATE_FILE, 'utf-8'));
    } catch (e) {
      return { lastFiiSentiment: null, rohanMehtaPicks: [], tripleConfirmationPicks: [] };
    }
  }
  return { lastFiiSentiment: null, rohanMehtaPicks: [], tripleConfirmationPicks: [] };
}

function saveAlertState(state) {
  fs.writeFileSync(STATE_FILE, JSON.stringify(state, null, 2));
}

async function evaluateHourlyAlerts(fiiData, rohanData, tripleData, settings) {
  const state = getAlertState();
  const currentRohanPicks = (rohanData?.strictQualifiers || []).map(s => s.symbol);
  const currentTriplePicks = (tripleData?.buySignals || []).map(s => s.symbol);
  
  const newRohanPicks = currentRohanPicks.filter(sym => !state.rohanMehtaPicks.includes(sym));
  const newTriplePicks = currentTriplePicks.filter(sym => !state.tripleConfirmationPicks.includes(sym));
  
  const sentimentChanged = fiiData?.sentiment !== state.lastFiiSentiment;

  // If nothing new, don't alert
  if (!sentimentChanged && newRohanPicks.length === 0 && newTriplePicks.length === 0) {
    console.log("⏰ [CRON]: No new strategies or stocks identified. Skipping Telegram alert to prevent spam.");
    return false;
  }

  let msg = `🚨 *HOURLY MARKET SCAN UPDATE* 🚨\n\n`;

  if (sentimentChanged) {
    msg += `📊 *FII/DII Shift:*\n`;
    msg += `New Sentiment: ${fiiData.sentiment} (Score: ${fiiData.sentimentScore})\n`;
    msg += `FII Net: ₹${fiiData.fiiNet} Cr | DII Net: ₹${fiiData.diiNet} Cr\n\n`;
  }

  if (newRohanPicks.length > 0) {
    msg += `🔥 *New Rohan Mehta ATH Additions:*\n`;
    msg += newRohanPicks.join(', ') + `\n\n`;
  }

  if (newTriplePicks.length > 0) {
    msg += `🎯 *New Triple Confirmation Additions:*\n`;
    msg += newTriplePicks.join(', ') + `\n\n`;
  }
  
  msg += `_View full details on your live dashboard._`;

  if (settings.telegramWebhookUrl) {
    try {
      await axios.post(settings.telegramWebhookUrl, { text: msg, parse_mode: "Markdown" }, { timeout: 3000 });
      console.log("⏰ [CRON]: Telegram alert sent successfully!");
      
      // Save new state
      state.lastFiiSentiment = fiiData?.sentiment;
      state.rohanMehtaPicks = [...new Set([...state.rohanMehtaPicks, ...newRohanPicks])];
      state.tripleConfirmationPicks = [...new Set([...state.tripleConfirmationPicks, ...newTriplePicks])];
      saveAlertState(state);
      
      return true;
    } catch (e) {
      console.error("⏰ [CRON]: Telegram webhook failed:", e.message);
    }
  }
  return false;
}

const DUAL_STATE_FILE = path.join(__dirname, '..', 'dual_engine_alert_state.json');

function getDualAlertState() {
  if (fs.existsSync(DUAL_STATE_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(DUAL_STATE_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { lastWeeklyKey: null, lastOrbKey: null, lastExitKey: null };
}

function saveDualAlertState(state) {
  fs.writeFileSync(DUAL_STATE_FILE, JSON.stringify(state, null, 2));
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function formatContractHtml(raw) {
  let s = String(raw ?? '').trim();
  if (!s) return '';
  // Convert squished NIFTY15DEC2626200CE -> Nifty <b>26200</b> CE (15 Dec)
  s = s.replace(
    /\bNIFTY(\d{2})([A-Z]{3})\d{2}(\d{4,5})(CE|PE)\b/gi,
    (_, dd, mmm, strike, opt) => {
      const mCap = mmm.charAt(0).toUpperCase() + mmm.slice(1).toLowerCase();
      return `Nifty <b>${strike}</b> ${opt.toUpperCase()} (${dd} ${mCap})`;
    }
  );
  // Convert compact 26200CE / 26200PE -> <b>26200</b> CE
  s = s.replace(/\b(\d{4,5})(CE|PE)\b/gi, (_, strike, opt) => `<b>${strike}</b> ${opt.toUpperCase()}`);
  // Bold any remaining spaced Nifty 26200 CE strike number
  s = s.replace(/\bNifty\s+(?!<b>)(\d{4,5})\s+(CE|PE)\b/gi, (_, strike, opt) => `Nifty <b>${strike}</b> ${opt.toUpperCase()}`);
  // Escape non-tag text while keeping our <b>...</b> bold strike tags intact
  return s
    .replace(/<b>/g, '@@B@@')
    .replace(/<\/b>/g, '@@EB@@')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/@@B@@/g, '<b>')
    .replace(/@@EB@@/g, '</b>');
}

async function sendDualEngineTradeAlert(dualData, settings = {}, options = {}) {
  const { forceAsOfNow = false, nowOverride = null } = options;
  if (!dualData || !dualData.market) {
    return { sent: false, reason: 'No dual-engine data available' };
  }
  const nowRef = nowOverride || new Date();
  const exitEvents = dualData.exitEvents || [];
  const hasExitsRaw = exitEvents.length > 0;
  // Allow legitimate same-day EOD square-off exit alerts up to 15:35 IST on NSE trading days
  const istNowRef = getIstNow(nowRef);
  const istMinsRef = istNowRef.getHours() * 60 + istNowRef.getMinutes();
  const inExtendedExitWindow = hasExitsRaw && isNseTradingDay(istNowRef) && istMinsRef >= (9 * 60 + 15) && istMinsRef <= (15 * 60 + 35);
  if (!forceAsOfNow && !isLiveNseMarketHours(nowRef) && !inExtendedExitWindow) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const prev = getDualAlertState();
  const wk = dualData.engineAWeeklyVrp || {};
  const orb = dualData.engineBOrb || {};
  const mkt = dualData.market || {};
  const pnl = dualData.pnlSummary || {};
  const activeWk = dualData.activeWeeklyPosition;
  const activeOrb = dualData.activeOrbPosition;

  const weeklyKey = `${dualData.sessionDate}|${wk.status}|${(wk.legs || []).map(l => `${l.symbol}@${l.ltp}`).join(',')}`;
  const orbKey = activeOrb?.status === 'OPEN'
    ? `${dualData.sessionDate}|${activeOrb.symbol}|${activeOrb.entryTime || ''}`
    : `${dualData.sessionDate}|${orb.direction || 'WAIT'}|${orb.symbol || ''}`;
  const exitKey = exitEvents.map(e => `${dualData.sessionDate}|${e.symbol}:${e.reason}:${e.exitPrice}:${e.exitOrderId || ''}`).join('|');

  const weeklyActivated = Boolean(activeWk) && prev.lastWeeklyKey !== weeklyKey;
  const orbActivated = Boolean(activeOrb && activeOrb.status === 'OPEN') && prev.lastOrbKey !== orbKey;
  const hasExits = hasExitsRaw && (!exitKey || prev.lastExitKey !== exitKey);

  if (!forceAsOfNow && !weeklyActivated && !orbActivated && !hasExits) {
    return { sent: false, skipped: true, reason: 'No live Dual-Engine activation or exit signal' };
  }

  let header = '📊 <b>NIFTY 15m ORB (ENGINE B)</b>';
  if (hasExits && !forceAsOfNow) {
    header = '🚨 <b>NIFTY 15m ORB — EXIT</b>';
  } else if ((weeklyActivated || orbActivated) && !forceAsOfNow) {
    header = '🚀 <b>NIFTY 15m ORB — ENTRY</b>';
  }

  const exitLines = exitEvents.map(ev =>
    `• <b>${escapeHtml(ev.reason)}</b>: ${formatContractHtml(ev.symbol)} × ${ev.qty}\n` +
    `  ₹${ev.entryPrice} → ₹${ev.exitPrice} | Chg ₹${ev.charges} | <b>Net: ₹${ev.netPnl}</b>`
  ).join('\n');

  const legLines = (wk.legs || [])
    .map(l => _formatTicketLegHtml({
      action: l.action,
      symbol: l.symbol,
      qty: l.qty,
      entryRate: activeWk ? (l.entryLtp ?? l.ltp) : l.ltp,
      currentRate: l.currentLtp ?? l.ltp,
    }))
    .join('\n\n');

  const wkSection = activeWk
    ? `🛡 <b>Weekly VRP (${escapeHtml(wk.status)}):</b> Net Credit ${wk.netCreditPts} pts\n\n${legLines}\n\n<i>Exit: ${escapeHtml(wk.exitGuidance || '')}</i>\n\n`
    : '';

  const orbLine = orb.direction
    ? `⚡ <b>15m ORB SIGNAL</b>\n` +
      _formatTicketLegHtml({
        action: 'BUY',
        symbol: activeOrb?.symbol || orb.symbol,
        qty: activeOrb?.qty || orb.qty,
        entryRate: activeOrb?.entryLtp ?? activeOrb?.entryPrice ?? orb.ltp,
        currentRate: activeOrb?.currentLtp ?? orb.ltp,
        explicitPnl: activeOrb?.unrealizedPnl,
      }) +
      `\nSpot ${orb.entrySpot} | SL ${orb.slSpot} | Trail ${orb.trailTriggerSpot}`
    : `⚡ <b>15m ORB:</b> ${escapeHtml(orb.status)} (Range ${orb.orLow ?? 'N/A'}–${orb.orHigh ?? 'N/A'})`;

  const openPnlLines = [];
  if (activeWk) openPnlLines.push(`Weekly Open: <b>₹${activeWk.totalPnl}</b>`);
  if (activeOrb && activeOrb.status === 'OPEN') openPnlLines.push(`ORB Open: <b>₹${activeOrb.unrealizedPnl}</b>`);

  const msgHtml =
    `${header}\n` +
    `<b>Spot:</b> ₹${mkt.niftySpot} | <b>VIX:</b> ${mkt.indiaVix}% | <code>${escapeHtml(dualData.optionPriceSource)}</code>\n` +
    (hasExits ? `\n🔴 <b>Exits:</b>\n${exitLines}\n` : '') +
    `\n${wkSection}${orbLine}\n\n` +
    `💰 <b>P&amp;L:</b> ${openPnlLines.length ? openPnlLines.join(' | ') + ' | ' : ''}Realized: <b>₹${pnl.netRealizedPnl ?? 0}</b> | Net: <b>₹${pnl.totalNetPnl ?? 0}</b>\n` +
    `<i>${escapeHtml(dualData.spotTimestamp || dualData.updatedAt)}</i>`;

  const plainMsg = msgHtml.replace(/<[^>]+>/g, '');

  const trades = getExecutedTrades();
  const logEntry = {
    id: 'DUAL-' + Date.now().toString().slice(-6),
    timestamp: new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }),
    sentiment: hasExits ? exitEvents.map(e => e.reason).join('+') : (orb.direction ? `ORB_${orb.direction}` : (wk.vrpQualified ? 'VRP_ACTIVE' : 'WATCHING')),
    score: mkt.vrp,
    strategyName: `Dual-Engine (${dualData.feedSource})`,
    combinedNet: hasExits ? exitEvents.reduce((acc, e) => acc + (e.netPnl || 0), 0) : (pnl.totalNetPnl ?? 0),
    status: hasExits ? 'EXIT_EXECUTED' : (forceAsOfNow ? 'AS_OF_NOW_ALERT' : 'SIGNAL_ALERT'),
    legs: hasExits
      ? exitEvents.map(e => `${e.reason}: ${e.symbol} Net ₹${e.netPnl}`)
      : (wk.legs || []).map(l => `${l.action} ${l.symbol} @ ${l.ltp}`)
  };
  trades.unshift(logEntry);
  if (trades.length > 50) trades.pop();
  saveExecutedTrades(trades);

  const results = {
    sent: false,
    telegramSent: false,
    discordSent: false,
    tradeLog: logEntry,
    messagePreview: plainMsg
  };

  if (settings.telegramWebhookUrl) {
    try {
      await axios.post(settings.telegramWebhookUrl, { text: msgHtml, parse_mode: 'HTML' }, { timeout: 5000 });
      results.telegramSent = true;
      results.sent = true;
    } catch (e) {
      results.telegramError = e.response?.data?.description || e.message;
    }
  }

  if (settings.discordWebhookUrl) {
    try {
      await axios.post(
        settings.discordWebhookUrl,
        {
          embeds: [
            {
              title: forceAsOfNow ? 'Nifty Dual-Engine Status (As of Now)' : 'Nifty Dual-Engine Trade Signal',
              description: plainMsg,
              color: orb.direction === 'CE' ? 3447003 : (orb.direction === 'PE' ? 15158332 : 10181046)
            }
          ]
        },
        { timeout: 5000 }
      );
      results.discordSent = true;
      results.sent = true;
    } catch (e) {
      results.discordError = e.message;
    }
  }

  if (results.sent) {
    saveDualAlertState({
      lastWeeklyKey: weeklyKey,
      lastOrbKey: orbKey,
      lastExitKey: exitKey || prev.lastExitKey || null,
    });
  }
  return results;
}

const PROPICKS_STATE_FILE = path.join(__dirname, '..', 'propicks_alert_state.json');

function getProPicksAlertState() {
  if (fs.existsSync(PROPICKS_STATE_FILE)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(PROPICKS_STATE_FILE, 'utf-8'));
      return { below15Keys: [], lastDiffStamp: null, swingOpenKeys: [], ...parsed };
    } catch (e) {}
  }
  return { below15Keys: [], lastDiffStamp: null, swingOpenKeys: [] };
}

function _formatSignedRupees(val) {
  const num = Number(val || 0);
  const rounded = Math.round(num);
  return `${rounded >= 0 ? '+' : '-'}₹${Math.abs(rounded).toLocaleString('en-IN')}`;
}

function saveProPicksAlertState(st) {
  fs.writeFileSync(PROPICKS_STATE_FILE, JSON.stringify(st, null, 2));
}

function buildProPicksSwingOpenHtml(newSwingOpens, swingPnl = {}, updatedAt = '') {
  const newLines = newSwingOpens.map(o =>
    `  • <b>${escapeHtml(o.symbol)}</b> (${o.qty} qty)\n` +
    `    Rec. Buy: <b>₹${o.entryPrice}</b> | Current: <b>₹${o.currentPrice}</b> | Net P&amp;L: <b>${_formatSignedRupees(o.unrealizedNetPnl ?? 0)}</b>\n` +
    `    SL: ₹${o.stopLoss} → Target: ₹${o.target}`
  ).join('\n');
  return (
    `🟢 <b>[SWING ENTRY] NEW STRONG SWING PICK OPENED</b>\n\n` +
    `${newLines}\n\n` +
    `💰 <b>Swing Ledger:</b> Realized Net <b>₹${swingPnl.realizedNetPnl ?? 0}</b> | Open MTM <b>₹${swingPnl.openMtmNetPnl ?? 0}</b> | Total Net <b>₹${swingPnl.totalNetPnl ?? 0}</b>\n` +
    `<i>Updated: ${escapeHtml(updatedAt)}</i>`
  );
}

function buildFnoRsi15OpenHtml(c) {
  const curPx = c.currentPrice ?? c.entryPrice;
  const openNet = c.netPnl ?? 0;
  return (
    `🟢 <b>NEW F&amp;O RSI&lt;15 CALL OPENED: ${escapeHtml(c.symbol)}</b>\n\n` +
    `• <b>Rec. Buy:</b> ₹${c.entryPrice} | <b>Current:</b> ₹${curPx} | <b>Net P&amp;L:</b> <b>${_formatSignedRupees(openNet)}</b>\n` +
    `• <b>Qty:</b> ${c.qty} (₹1L Paper) | <b>SL:</b> ₹${c.stopLoss} (-${c.slPct ?? 1.72}%) | <b>Target:</b> ₹${c.targetPrice} (+${c.targetPct ?? 3.5}%)\n` +
    `• <b>Risk:Reward:</b> ${escapeHtml(c.riskReward || '1 : 2.0')} | 1H RSI: ${c.hourlyRsiAtEntry}\n` +
    `• <b>News:</b> <i>${escapeHtml(String(c.latestHeadline || 'Clean').slice(0, 85))}</i>`
  );
}

function buildNiftyBtstOpenHtml(t) {
  const curPx = t.currentPrice ?? t.entryPrice;
  const openNet = t.netPnl ?? 0;
  return (
    `🟢 <b>NEW NIFTY QUIET BTST CALL OPENED</b>\n\n` +
    `• <b>Buy Contract:</b> ${formatContractHtml(t.symbol)}\n` +
    `• <b>Rec. Buy:</b> <b>₹${t.entryPrice}</b> | <b>Current:</b> <b>₹${curPx}</b> | <b>Net P&amp;L:</b> <b>${_formatSignedRupees(openNet)}</b>\n` +
    `• <b>Qty:</b> ${t.qty} | <b>Capital:</b> ₹${t.capitalDeployed} | <b>SL (-25%):</b> ₹${t.stopLoss} | <b>Target (+45%):</b> ₹${t.targetPrice}\n` +
    `• <b>Setup:</b> ${escapeHtml(t.reason || 'Calm breakout')}`
  );
}

function buildSahiVwapOpenHtml(t, tag = '', overlapTag = '') {
  const buyPx = t.buyPrice ?? t.entryPrice;
  const curPx = t.currentPrice ?? buyPx;
  const openNet = t.netPnl ?? 0;
  const resolvedTag = tag || (t.strategyCode === 'MOD_D' ? 'Mod D (Daily 20EMA)' : 'Mod E (VWAP<=0.35%)');
  return (
    `🚀 <b>SAHI VWAP+EMA — NEW ${escapeHtml(t.optType)} SIGNAL (${escapeHtml(resolvedTag)})${overlapTag}</b>\n\n` +
    `• <b>Buy Contract:</b> ${formatContractHtml(t.symbol)}\n` +
    `• <b>Rec. Buy:</b> <b>₹${buyPx}</b> | <b>Current:</b> <b>₹${curPx}</b> | <b>Net P&amp;L:</b> <b>${_formatSignedRupees(openNet)}</b>\n` +
    `• <b>Qty:</b> ${t.qty} | <b>Value:</b> ₹${t.buyValue ?? t.capitalDeployed}\n` +
    `• <b>SL (-20%):</b> ₹${t.stopLoss} | <b>BE Lock (+30%):</b> Cost+2% | <b>Target (+60%):</b> ₹${t.targetPrice}\n` +
    `• <b>Setup:</b> ${escapeHtml(t.reason || '')}`
  );
}

function buildMultibaggerOpenHtml(t) {
  const curPx = t.currentPrice ?? t.entryPrice;
  const openNet = t.netPnl ?? 0;
  const capBadge = t.capBucket ? ` [${escapeHtml(t.capBucket)}]` : '';
  return (
    `🚀 <b>5x MULTIBAGGER VCP IGNITION: ${escapeHtml(t.symbol)}${capBadge}</b>\n\n` +
    `• <b>Rec. Buy:</b> <b>₹${t.entryPrice}</b> | <b>Current:</b> <b>₹${curPx}</b> | <b>Net P&amp;L:</b> <b>${_formatSignedRupees(openNet)}</b>\n` +
    `• <b>Qty:</b> ${t.qty} (₹1L Paper) | <b>SL (-22%):</b> ₹${t.stopLoss} | <b>Trail Arm (+60%):</b> ₹${t.trailActivateAt}\n` +
    `• <b>Trend Exit:</b> 5d &lt; SMA200 (₹${t.sma200 ?? 'N/A'}) | RVOL <b>${t.rvol}x</b> | Base20 ${t.base20Pct}% | RS6M +${t.rs6mPct}%`
  );
}

async function _dispatchNotification(settings, title, msgHtml, color = 3447003) {
  const plain = msgHtml.replace(/<[^>]+>/g, '');
  const out = { telegramSent: false, discordSent: false };
  if (settings.telegramWebhookUrl) {
    try {
      await axios.post(settings.telegramWebhookUrl, { text: msgHtml, parse_mode: 'HTML' }, { timeout: 5000 });
      out.telegramSent = true;
    } catch (e) {
      out.telegramError = e.response?.data?.description || e.message;
    }
  }
  if (settings.discordWebhookUrl) {
    try {
      await axios.post(settings.discordWebhookUrl, { embeds: [{ title, description: plain, color }] }, { timeout: 5000 });
      out.discordSent = true;
    } catch (e) {
      out.discordError = e.message;
    }
  }
  return out;
}

async function sendProPicksIndiaAlert(proData, settings = {}, options = {}) {
  const { forceAsOfNow = false, nowOverride = null } = options;
  if (!proData) return { sent: false, reason: 'No ProPicks India data' };
  if (!forceAsOfNow && !isLiveNseMarketHours(nowOverride || new Date())) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const prev = getProPicksAlertState();
  const below15 = proData.below15PctFlags || [];
  const near15 = proData.near15PctWatch || [];
  const ranked = proData.shortTermTopPicks || [];
  const eliteStrong = ranked.filter(p => p.signal === 'STRONG SWING BUY' && Number(p.shortTermScore || 0) >= 75);
  const topPicks = (eliteStrong.length > 0
    ? eliteStrong
    : ranked.filter(p => p.signal === 'STRONG SWING BUY')
  ).slice(0, 5);
  const diff = proData.rebalanceDiff || null;
  const swingExits = proData.swingExitEvents || [];
  const swingOpen = proData.swingOpenPositions || [];
  const swingPnl = proData.swingPnlSummary || {};
  const basketPnl = proData.basketPnlSummary || [];

  const currentKeys = below15.map(s => `${s.basketCode}:${s.symbol}`);
  const newBelow15 = below15.filter(s => !prev.below15Keys.includes(`${s.basketCode}:${s.symbol}`));
  const diffStamp = diff?.timestamp || null;
  const hasNewDiff = Boolean(diffStamp && diffStamp !== prev.lastDiffStamp);
  const hasSwingExits = swingExits.length > 0;
  const currentSwingOpenKeys = swingOpen.map(o => `${o.symbol}:${o.entryDate || o.entryPrice}`);
  const newSwingOpens = swingOpen.filter(o => !prev.swingOpenKeys.includes(`${o.symbol}:${o.entryDate || o.entryPrice}`));

  if (!forceAsOfNow && newBelow15.length === 0 && !hasNewDiff && !hasSwingExits && newSwingOpens.length === 0) {
    return { sent: false, skipped: true, reason: 'No new <= -15% drop, rebalance change, swing entry, or swing exit' };
  }

  const messagesSent = [];
  let anySent = false;
  let anyTg = false;
  let anyDc = false;

  // 1) Purpose-built Message A: <= -15% Drop Alert (Stock-only info, no basket clutter)
  if (newBelow15.length > 0 || (forceAsOfNow && below15.length > 0)) {
    const seen = new Set();
    const uniqueBelow = (newBelow15.length > 0 ? newBelow15 : below15).filter(s => {
      if (seen.has(s.symbol)) return false;
      seen.add(s.symbol);
      return true;
    });
    const items = uniqueBelow.map(s => {
      const lossOn1L = Math.round(100_000 * (s.returnFromEntryPct / 100));
      return `  • <b>${escapeHtml(s.symbol)}</b> (${escapeHtml(s.name)}): Entry ₹${s.entryPrice} → Live ₹${s.currentPrice} (<b>${s.returnFromEntryPct}%</b> | <b>₹${lossOn1L}</b> per ₹1L)`;
    }).join('\n');

    const seenNear = new Set();
    const uniqueNear = near15.filter(s => {
      if (seenNear.has(s.symbol)) return false;
      seenNear.add(s.symbol);
      return true;
    });
    const nearTxt = uniqueNear.length
      ? `\n🟡 <b>Near -15% Watch (-12% to -15%):</b>\n` + uniqueNear.slice(0, 4).map(s => `  • <b>${escapeHtml(s.symbol)}</b> (${escapeHtml(s.name)}): ${s.returnFromEntryPct}% @ ₹${s.currentPrice}`).join('\n')
      : '';
    const msgA =
      `🔴 <b>[DROP ALERT] STOCKS FALLEN ≥15% BELOW ENTRY</b>\n\n` +
      `${items}\n` +
      `${nearTxt}\n\n` +
      `📌 <i>Rule: Wait for price to reclaim 20 DMA before reversal entry.</i>\n` +
      `<i>Updated: ${escapeHtml(proData.updatedAt)}</i>`;
    const rA = await _dispatchNotification(settings, 'Stock -15% Drop Alert', msgA, 15158332);
    messagesSent.push({ type: 'BELOW_15_DROP_ALERT', ...rA });
    anySent = anySent || rA.telegramSent || rA.discordSent;
    anyTg = anyTg || rA.telegramSent;
    anyDc = anyDc || rA.discordSent;
  }

  // 2) Purpose-built Message B: Stock Additions / Removals
  if (hasNewDiff && ((diff?.added || []).length || (diff?.removed || []).length)) {
    const addTxt = (diff.added || []).map(a => `  + <b>${escapeHtml(a.symbol)}</b>${a.name ? ` (${escapeHtml(a.name)})` : ''}`).join('\n') || '  • None';
    const remTxt = (diff.removed || []).map(r => `  - <b>${escapeHtml(r.symbol)}</b>${r.name ? ` (${escapeHtml(r.name)})` : ''}`).join('\n') || '  • None';
    const msgB =
      `🔄 <b>[STOCK CHANGES] NEWLY ADDED &amp; REMOVED STOCKS</b>\n\n` +
      `🟢 <b>Added:</b>\n${addTxt}\n\n` +
      `🔴 <b>Removed:</b>\n${remTxt}\n\n` +
      `<i>Updated: ${escapeHtml(proData.updatedAt)}</i>`;
    const rB = await _dispatchNotification(settings, 'Stock Additions & Removals', msgB, 3447003);
    messagesSent.push({ type: 'REBALANCE_CHANGE_ALERT', ...rB });
    anySent = anySent || rB.telegramSent || rB.discordSent;
    anyTg = anyTg || rB.telegramSent;
    anyDc = anyDc || rB.discordSent;
  }

  // 3) Purpose-built Message C: Short-Term Swing Trade Exit & Exact P&L
  if (hasSwingExits) {
    const exLines = swingExits.map(ex =>
      `  • <b>${escapeHtml(ex.exitReason)}</b> | <b>${escapeHtml(ex.symbol)}</b> (${ex.qty} qty)\n` +
      `    Entry ₹${ex.entryPrice} → Exit ₹${ex.exitPrice} (${ex.returnPct >= 0 ? '+' : ''}${ex.returnPct}%)\n` +
      `    Gross: ₹${ex.grossPnl} | Charges: ₹${ex.charges} | <b>Net P&amp;L: ₹${ex.netPnl}</b>`
    ).join('\n');
    const msgC =
      `🚨 <b>[SWING EXIT] SHORT-TERM TRADE CLOSED + EXACT P&amp;L</b>\n\n` +
      `${exLines}\n\n` +
      `💰 <b>Cumulative Swing Ledger:</b> Realized Net <b>₹${swingPnl.realizedNetPnl ?? 0}</b> | Open MTM <b>₹${swingPnl.openMtmNetPnl ?? 0}</b> | Total Net <b>₹${swingPnl.totalNetPnl ?? 0} (${swingPnl.roiPct ?? 0}%)</b> | Win Rate <b>${swingPnl.winRatePct ?? 0}%</b>\n` +
      `<i>Updated: ${escapeHtml(proData.updatedAt)}</i>`;
    const rC = await _dispatchNotification(settings, 'Swing Exit & P&L', msgC, 15105570);
    messagesSent.push({ type: 'SWING_EXIT_PNL_ALERT', ...rC });
    anySent = anySent || rC.telegramSent || rC.discordSent;
    anyTg = anyTg || rC.telegramSent;
    anyDc = anyDc || rC.discordSent;
  }

  // 4) Purpose-built Message E: New Swing Buy Position(s) Opened
  if (newSwingOpens.length > 0) {
    const msgE = buildProPicksSwingOpenHtml(newSwingOpens, swingPnl, proData.updatedAt);
    const rE = await _dispatchNotification(settings, 'New Strong Swing Pick Opened', msgE, 3066993);
    messagesSent.push({ type: 'SWING_ENTRY_ALERT', ...rE });
    anySent = anySent || rE.telegramSent || rE.discordSent;
    anyTg = anyTg || rE.telegramSent;
    anyDc = anyDc || rE.discordSent;
  }

  // 5) Purpose-built Message D: Stock-Only Short-Term Swing Picks & Exact Profit/Loss
  if (forceAsOfNow) {
    const topLines = topPicks.map(p =>
      `  • <b>${escapeHtml(p.symbol)}</b> (${escapeHtml(p.name)}) — <b>${escapeHtml(p.signal)}</b> [${p.shortTermScore}/100]\n` +
      `    Current ₹${p.currentPrice} | 20DMA ₹${p.dma20} | RSI ${p.rsi14} | SL ₹${p.stopLoss} → Target ₹${p.target}`
    ).join('\n');

    const openLines = swingOpen.length
      ? swingOpen.map(o =>
        `  • <b>${escapeHtml(o.symbol)}</b> (${o.qty} qty): Rec. Buy ₹${o.entryPrice} → Current ₹${o.currentPrice} (${o.returnPct >= 0 ? '+' : ''}${o.returnPct}%) | Net P&amp;L: <b>${_formatSignedRupees(o.unrealizedNetPnl ?? 0)}</b>`
      ).join('\n')
      : '  • No open swing positions';

    const msgD =
      `🏆 <b>[STOCK PICKS &amp; P&amp;L] TOP SHORT-TERM STOCKS</b>\n\n` +
      `📈 <b>Top 5 Short-Term Swing Stocks:</b>\n${topLines}\n\n` +
      `📊 <b>Tracked Paper Positions (₹1L/stock, Max ₹5L):</b>\n${openLines}\n\n` +
      `💰 <b>Exact Profit &amp; Loss Summary:</b>\n` +
      `  • Realized Net: <b>₹${swingPnl.realizedNetPnl ?? 0}</b> (${swingPnl.closedCount ?? 0} closed, Win Rate ${swingPnl.winRatePct ?? 0}%)\n` +
      `  • Open MTM Net: <b>₹${swingPnl.openMtmNetPnl ?? 0}</b> | <b>Total Net P&amp;L: ₹${swingPnl.totalNetPnl ?? 0} (${swingPnl.roiPct ?? 0}%)</b>\n\n` +
      `<i>Live Yahoo Prices • Updated: ${escapeHtml(proData.updatedAt)}</i>`;

    const rD = await _dispatchNotification(settings, 'Top Short-Term Stocks & P&L', msgD, 3066993);
    messagesSent.push({ type: 'SWING_PICKS_AND_PNL_REPORT', ...rD });
    anySent = anySent || rD.telegramSent || rD.discordSent;
    anyTg = anyTg || rD.telegramSent;
    anyDc = anyDc || rD.discordSent;
  }

  if (anySent) {
    saveProPicksAlertState({
      below15Keys: currentKeys,
      lastDiffStamp: diffStamp || prev.lastDiffStamp,
      swingOpenKeys: currentSwingOpenKeys,
    });
  }
  return { sent: anySent, telegramSent: anyTg, discordSent: anyDc, messagesSent };
}

const RATIO_STATE_FILE = path.join(__dirname, '..', 'ratio_1x2_alert_state.json');

function getRatioAlertState() {
  if (fs.existsSync(RATIO_STATE_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(RATIO_STATE_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { lastDailyKey: null, lastStatusKey: null };
}

function saveRatioAlertState(st) {
  fs.writeFileSync(RATIO_STATE_FILE, JSON.stringify(st, null, 2));
}

async function sendRatio1x2Alert(ratioData, settings = {}, options = {}) {
  const { forceAsOfNow = false, requireActivated = false, nowOverride = null } = options;
  if (!ratioData || !ratioData.position) {
    return { sent: false, reason: 'No 1:2 Ratio data available' };
  }
  const refNow = nowOverride || new Date();
  if (!forceAsOfNow && !isLiveNseMarketHours(refNow)) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const prev = getRatioAlertState();
  const pos = ratioData.position;
  const mkt = ratioData.market || {};
  const pnl = ratioData.pnlSummary || {};
  const exitEvents = ratioData.exitEvents || [];
  const todayIso = ratioData.schedule?.signalDate || new Date().toISOString().slice(0, 10);
  const statusKey = `${todayIso}|${pos.status}|${pos.tradeId}|${pos.deployedAtIst || 'PENDING'}`;

  const isActivated = pos.status === 'ACTIVE_DEPLOYED';
  const hasExits = exitEvents.length > 0;
  const statusChanged = prev.lastStatusKey !== statusKey;

  if (requireActivated && !isActivated && !hasExits) {
    return { sent: false, skipped: true, reason: '1:2 Ratio not activated during live market hours' };
  }
  if (!forceAsOfNow && ((!isActivated && !hasExits) || !statusChanged)) {
    return { sent: false, skipped: true, reason: '1:2 Ratio not activated or status unchanged' };
  }

  let header = '🛡 <b>1:2 NIFTY RATIO</b>';
  if (hasExits) {
    header = '🚨 <b>1:2 NIFTY RATIO — CLOSED</b>';
  } else if (pos.status === 'ACTIVE_DEPLOYED' && statusChanged && !forceAsOfNow) {
    header = '🚀 <b>1:2 NIFTY RATIO — DEPLOYED</b>';
  }

  const exitLines = exitEvents.map(ev =>
    `• <b>${escapeHtml(ev.exitReason)}</b> | Spot ₹${ev.entrySpotPrice} → ₹${ev.exitSpotPrice}\n` +
    `  Charges: ₹${ev.charges} | <b>Net P&amp;L: ₹${ev.netPnl}</b>`
  ).join('\n');

  const legLines = (pos.legs || []).map(l => _formatTicketLegHtml({
    action: l.action,
    symbol: l.symbol,
    qty: l.qty,
    entryRate: l.entryLtp,
    currentRate: l.currentLtp,
    explicitPnl: l.entryLtp != null ? l.legM2m : null,
  })).join('\n\n');

  const msgHtml =
    `${header} [<code>${escapeHtml(pos.status)}</code>]\n` +
    `<b>NIFTY:</b> ₹${mkt.niftySpot} | <b>VIX:</b> ${mkt.indiaVix}% | <b>Exp:</b> ${escapeHtml(pos.expiryDate)} | <code>${escapeHtml(ratioData.optionPriceSource)}</code>\n` +
    (hasExits ? `\n🔴 <b>Exit:</b>\n${exitLines}\n` : '') +
    `\n<b>Margin: ₹${Number(pos.marginRequired || 0).toLocaleString('en-IN')} (${pos.buyLots || 2}B + ${pos.sellLots || 4}S)</b>\n\n` +
    `${legLines}\n\n` +
    `💰 <b>Open Net: ₹${pnl.openNetPnl ?? 0}</b> (MTM ₹${pnl.openGrossPnl ?? 0} - Chg ₹${pnl.openEstimatedCharges ?? 0})\n` +
    `🎯 Target: +₹${Number(pos.targetPnl || 0).toLocaleString('en-IN')} | SL: -₹${Number(pos.maxRiskRs || 0).toLocaleString('en-IN')}\n` +
    `<i>${escapeHtml(ratioData.spotTimestamp || ratioData.updatedAt)}</i>`;

  const res = await _dispatchNotification(settings, '1:2 Ratio Daily Report', msgHtml, hasExits ? 15158332 : 3447003);
  const sent = Boolean(res.telegramSent || res.discordSent);
  if (sent) {
    saveRatioAlertState({ lastDailyKey: todayIso, lastStatusKey: statusKey });
  }
  return { sent, ...res, messagePreview: msgHtml.replace(/<[^>]+>/g, '') };
}

const FIVE_ALERT_STATE_FILE = path.join(__dirname, '..', 'five_strategy_alert_state.json');

function getFiveAlertState() {
  if (fs.existsSync(FIVE_ALERT_STATE_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(FIVE_ALERT_STATE_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { sentKeys: [] };
}

function saveFiveAlertState(st) {
  st.sentKeys = (st.sentKeys || []).slice(-1000);
  fs.writeFileSync(FIVE_ALERT_STATE_FILE, JSON.stringify(st, null, 2));
}

function _formatTicketLegHtml({ action, symbol, qty, entryRate, currentRate, explicitPnl = null }) {
  const act = String(action || 'BUY').toUpperCase();
  const isSell = act === 'SELL';
  const badge = isSell ? '🔴 <b>SELL</b>' : '🟢 <b>BUY</b>';
  const absQty = Math.abs(Number(qty || 0));
  const hasEntry = entryRate !== null && entryRate !== undefined && !Number.isNaN(Number(entryRate));
  const ent = hasEntry ? Number(entryRate) : null;
  const cur = currentRate !== null && currentRate !== undefined && !Number.isNaN(Number(currentRate)) ? Number(currentRate) : ent;
  const val = Math.round((hasEntry ? ent : (cur || 0)) * absQty);
  const pnl = explicitPnl !== null && explicitPnl !== undefined
    ? Number(explicitPnl)
    : (hasEntry && cur !== null ? (isSell ? (ent - cur) * absQty : (cur - ent) * absQty) : 0);
  const pnlStr = `${pnl >= 0 ? '+' : '-'}₹${Math.abs(Math.round(pnl)).toLocaleString('en-IN')}`;
  const rateLine = hasEntry
    ? `${isSell ? 'Sell Rate' : 'Buy Rate'}: <b>₹${ent}</b> | Current: <b>₹${cur}</b> | P&amp;L: <b>${pnlStr}</b>`
    : `Current Rate: <b>₹${cur ?? 0}</b> | <i>Locks at Deploy</i>`;
  return (
    `${badge}\n` +
    `${formatContractHtml(symbol)}\n` +
    `Value: ₹${val.toLocaleString('en-IN')} (${absQty} Qty)\n` +
    `${rateLine}`
  );
}

function buildSingleTradeHtml(trade, isExit = false) {
  const mode = escapeHtml(trade.executionMode || 'PAPER');
  const title = isExit
    ? `🏁 <b>Strategy #${trade.strategyId} — CLOSED</b> [${mode}]`
    : `📣 <b>Strategy #${trade.strategyId} — NEW TRADE</b> [${mode}]`;
  const hasLegs = Array.isArray(trade.legDetails) && trade.legDetails.length > 0;
  const legRows = hasLegs
    ? `\n\n<b>Option Legs (${trade.legDetails.length} LEGS):</b>\n\n` +
      trade.legDetails.map(ld => _formatTicketLegHtml({
        action: ld.action,
        symbol: ld.instrument,
        qty: ld.qty,
        entryRate: ld.entryPrice,
        currentRate: ld.currentPrice,
      })).join('\n\n')
    : `\n\n` + _formatTicketLegHtml({
        action: trade.side,
        symbol: trade.instrument,
        qty: trade.qty,
        entryRate: trade.entryPrice,
        currentRate: isExit ? trade.exitPrice : trade.currentPrice,
        explicitPnl: isExit ? trade.netPnl : trade.unrealizedNetPnl,
      });

  if (isExit) {
    return (
      `${title}\n` +
      `<b>${escapeHtml(trade.strategyName)}</b>` +
      `${legRows}\n\n` +
      `• Net: ₹${trade.entryPrice} → ₹${trade.exitPrice} (${escapeHtml(trade.exitReason)})\n` +
      `• Charges: ₹${trade.charges} | <b>Net P&amp;L: ₹${trade.netPnl}</b>\n` +
      `<i>Closed: ${escapeHtml(trade.exitTime)}</i>`
    );
  }

  return (
    `${title}\n` +
    `<b>${escapeHtml(trade.strategyName)}</b>` +
    `${legRows}\n\n` +
    `• <b>Target:</b> ${escapeHtml(trade.target)} | <b>SL:</b> ${escapeHtml(trade.stopLoss)}\n` +
    `• <b>Time:</b> ${escapeHtml(trade.entryTime)}\n` +
    `• <b>Why:</b> ${formatContractHtml(trade.reason)}`
  );
}

async function dispatchIndividualTradeNotifications(portfolioReport, settings = {}, options = {}) {
  const { allowOffHoursManual = false, nowOverride = null } = options;
  const refNow = nowOverride || new Date();
  if (!allowOffHoursManual && !isLiveNseMarketHours(refNow)) {
    return { count: 0, dispatched: [], skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }
  const todayIso = getIstNow(refNow).toISOString().slice(0, 10);
  const trades = portfolioReport?.allTrades || [];
  const st = getFiveAlertState();
  const sentSet = new Set(st.sentKeys || []);
  const dispatched = [];

  // Process chronologically oldest -> newest; notify only trades activated/closed on the current trading day
  const ordered = [...trades].reverse();
  for (const t of ordered) {
    const entryDay = String(t.entryTime || '').slice(0, 10);
    const entryKey = `${t.tradeId}:ENTRY`;
    if (!sentSet.has(entryKey) && t.status === 'OPEN' && (allowOffHoursManual || entryDay === todayIso)) {
      const html = buildSingleTradeHtml(t, false);
      const r = await _dispatchNotification(settings, `Strategy #${t.strategyId} Entry`, html, 3066993);
      if (r.telegramSent || r.discordSent) {
        sentSet.add(entryKey);
        dispatched.push({ tradeId: t.tradeId, event: 'ENTRY', strategyId: t.strategyId, ...r });
      }
    }
    const exitDay = String(t.exitTime || '').slice(0, 10);
    const exitKey = `${t.tradeId}:EXIT`;
    if (!sentSet.has(exitKey) && t.status === 'CLOSED' && (allowOffHoursManual || exitDay === todayIso)) {
      const html = buildSingleTradeHtml(t, true);
      const r = await _dispatchNotification(settings, `Strategy #${t.strategyId} Exit`, html, Number(t.netPnl || 0) >= 0 ? 3066993 : 15158332);
      if (r.telegramSent || r.discordSent) {
        sentSet.add(exitKey);
        sentSet.add(entryKey);
        dispatched.push({ tradeId: t.tradeId, event: 'EXIT', strategyId: t.strategyId, ...r });
      }
    }
  }

  saveFiveAlertState({ sentKeys: [...sentSet] });
  return { count: dispatched.length, dispatched };
}

async function sendMonthlyPortfolioReportAlert(portfolioReport, settings = {}) {
  if (!portfolioReport) return { sent: false, reason: 'No portfolio report available' };
  const p = portfolioReport.periodPnl || {};
  const matrix = portfolioReport.monthlyMatrix || [];
  const tot = portfolioReport.monthlyTotals || {};
  const monthLabel = portfolioReport.disclosures?.monthLabel || 'Current Month';

  const rows = matrix.map(m =>
    `• <b>S${m.strategyId}</b>: ${m.totalTrades}T (${m.winRatePct}% WR) | <b>Net ₹${m.netPnl}</b>`
  ).join('\n');

  const topRank = (portfolioReport.rankingAndDiagnostics || [])[0];
  const html =
    `📊 <b>5-STRATEGY P&amp;L (${escapeHtml(monthLabel)})</b> [PAPER]\n\n` +
    `<b>Realized:</b> Daily <b>₹${p.daily?.netPnl ?? 0}</b> | Weekly <b>₹${p.weekly?.netPnl ?? 0}</b> | Monthly <b>₹${p.monthly?.netPnl ?? 0}</b>\n` +
    `<b>Open MTM:</b> <b>₹${p.openUnrealizedMtm ?? 0}</b> (${p.openPositionsCount ?? 0} open)\n\n` +
    `<b>Strategies (${tot.totalTrades ?? 0} closed • Net ₹${tot.netPnl ?? 0}):</b>\n${rows}\n` +
    (topRank ? `\n🏆 <b>Top Ranked:</b> S${topRank.strategyId} ${escapeHtml(topRank.name)}\n` : '\n') +
    `<i>${escapeHtml(portfolioReport.updatedAt)}</i>`;

  const r = await _dispatchNotification(settings, '5-Strategy Monthly P&L Report', html, 3447003);
  return { sent: Boolean(r.telegramSent || r.discordSent), ...r };
}

const FNO_RSI15_ALERT_FILE = path.join(__dirname, '..', 'fno_rsi15_alert_state.json');

function getFnoRsi15AlertState() {
  if (fs.existsSync(FNO_RSI15_ALERT_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(FNO_RSI15_ALERT_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { sentKeys: [] };
}

function saveFnoRsi15AlertState(st) {
  st.sentKeys = (st.sentKeys || []).slice(-500);
  fs.writeFileSync(FNO_RSI15_ALERT_FILE, JSON.stringify(st, null, 2));
}

async function sendFnoRsi15Alert(fnoData, settings = {}, options = {}) {
  const { forceAsOfNow = false, nowOverride = null } = options;
  if (!fnoData) return { sent: false, reason: 'No F&O RSI<15 data available' };
  const refNow = nowOverride || new Date();
  if (!forceAsOfNow && !isLiveNseMarketHours(refNow)) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const todayIso = getIstNow(refNow).toISOString().slice(0, 10);
  const st = getFnoRsi15AlertState();
  const sentSet = new Set(st.sentKeys || []);
  const callLedger = fnoData.callLedger || {};
  const callSummary = callLedger.summary || {};
  const allCalls = callLedger.allCalls || [];

  let exitAlertsSent = 0;
  let openAlertsSent = 0;
  const dispatchedDetails = [];

  // 1. Immediate individual Telegram alerts when a Call closes (TARGET HIT / SL HIT / TIMEOUT) or opens today
  const chronologicalCalls = [...allCalls].reverse();
  for (const c of chronologicalCalls) {
    const isClosed = c.status && c.status !== 'OPEN';
    const exitKey = `CALL:${c.callId}:EXIT:${c.status}`;
    const entryKey = `CALL:${c.callId}:OPEN`;
    const entryDay = String(c.entryTime || '').slice(0, 10);
    const exitDay = String(c.exitTime || '').slice(0, 10);

    if (isClosed && !sentSet.has(exitKey) && (forceAsOfNow || exitDay === todayIso)) {
      const icon = c.status === 'TARGET_HIT' ? '🎯' : (c.status === 'SL_HIT' ? '🛑' : '⏱️');
      const net = Number(c.netPnl || 0);
      const sign = net >= 0 ? '+' : '';
      const html =
        `${icon} <b>F&amp;O RSI&lt;15 ${escapeHtml(c.status.replace('_', ' '))}: ${escapeHtml(c.symbol)}</b>\n\n` +
        `• <b>Entry:</b> ₹${c.entryPrice} (${escapeHtml(c.entryTime)})\n` +
        `• <b>Exit:</b> ₹${c.exitPrice} (${escapeHtml(c.exitReason || c.status)})\n` +
        `• <b>Qty:</b> ${c.qty} | <b>Charges:</b> ₹${c.charges ?? 0}\n` +
        `• <b>Net P&amp;L:</b> <b>${sign}₹${net} (${sign}${c.returnPct ?? 0}%)</b>\n\n` +
        `📊 <i>Ledger: ${callSummary.totalCalls ?? 0} Calls • 🎯 ${callSummary.targetHits ?? 0} Target • 🛑 ${callSummary.slHits ?? 0} SL • Net ₹${callSummary.totalNetPnl ?? 0}</i>`;
      const color = c.status === 'TARGET_HIT' ? 3066993 : (c.status === 'SL_HIT' ? 15158332 : 15844367);
      const r = await _dispatchNotification(settings, `F&O RSI<15 ${c.status}: ${c.symbol}`, html, color);
      if (r.telegramSent || r.discordSent) {
        sentSet.add(exitKey);
        sentSet.add(entryKey);
        exitAlertsSent += 1;
        dispatchedDetails.push({ callId: c.callId, status: c.status });
      }
    } else if (c.status === 'OPEN' && !sentSet.has(entryKey) && (forceAsOfNow || entryDay === todayIso)) {
      const html = buildFnoRsi15OpenHtml(c);
      const r = await _dispatchNotification(settings, `New F&O RSI<15 Call: ${c.symbol}`, html, 3066993);
      if (r.telegramSent || r.discordSent) {
        sentSet.add(entryKey);
        openAlertsSent += 1;
        dispatchedDetails.push({ callId: c.callId, status: 'OPEN' });
      }
    }
  }

  // 2. Screener summary alert for Goldmine Ready / Watch candidates
  const matches = fnoData.goldmineMatches || [];
  const toSend = forceAsOfNow
    ? matches
    : matches.filter(m => !sentSet.has(`${todayIso}:${m.symbol}:${m.tier}`));

  let screenerSent = false;
  let lastDispatchRes = {};
  if (toSend.length > 0) {
    const rows = toSend.slice(0, 8).map(m => {
      const tag = m.tier === 'GOLDMINE_READY' ? '🟢 <b>BUY READY</b>' : '🟡 <b>WATCH 1H GREEN</b>';
      return (
        `${tag} <b>${escapeHtml(m.symbol)}</b>\n` +
        `  Rec. Entry: <b>₹${m.entryTrigger ?? m.price}</b> | Current: <b>₹${m.price}</b> (${m.dayChangePct >= 0 ? '+' : ''}${m.dayChangePct}%)\n` +
        `  1H RSI: <b>${m.hourlyRsi}</b> | Daily RSI: ${m.dailyRsi} | EPS: ₹${m.trailingEps ?? 'Pos'}\n` +
        `  SL: ₹${m.stopLoss} (-${m.slPct ?? 1.72}%) | Target: ₹${m.targetPrice} (+${m.targetPct ?? 3.5}%)\n` +
        `  News: <i>${escapeHtml(String(m.latestHeadline || 'Clean').slice(0, 85))}</i>`
      );
    }).join('\n\n');

    const html =
      `💎 <b>F&amp;O GOLDMINE SCREENER (1H RSI &lt; 15)</b>\n` +
      `<i>Calls: ${callSummary.totalCalls ?? 0} | Open: ${callSummary.openCalls ?? 0} | 🎯 ${callSummary.targetHits ?? 0} | 🛑 ${callSummary.slHits ?? 0} | Net ₹${callSummary.totalNetPnl ?? 0}</i>\n\n` +
      `${rows}\n\n` +
      `<i>${escapeHtml(fnoData.updatedAt || '')}</i>`;

    lastDispatchRes = await _dispatchNotification(settings, 'F&O Goldmine RSI < 15 Alert', html, 3066993);
    screenerSent = Boolean(lastDispatchRes.telegramSent || lastDispatchRes.discordSent);
    if (screenerSent) {
      for (const m of toSend) sentSet.add(`${todayIso}:${m.symbol}:${m.tier}`);
    }
  }

  const totalDispatched = exitAlertsSent + openAlertsSent + (screenerSent ? toSend.length : 0);
  if (totalDispatched > 0) {
    saveFnoRsi15AlertState({ sentKeys: [...sentSet] });
  }

  if (totalDispatched === 0) {
    return {
      sent: false,
      skipped: true,
      reason: matches.length
        ? 'Already notified today (no new Target/SL hits or Goldmine entries)'
        : 'No open call exits or Daily<30 + 1H<15 Goldmine stocks right now',
    };
  }
  return {
    sent: true,
    count: totalDispatched,
    exitAlertsSent,
    openAlertsSent,
    screenerSent,
    dispatchedDetails,
    ...lastDispatchRes,
  };
}

const NIFTY_BTST_ALERT_FILE = path.join(__dirname, '..', 'nifty_btst_alert_state.json');

function getNiftyBtstAlertState() {
  if (fs.existsSync(NIFTY_BTST_ALERT_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(NIFTY_BTST_ALERT_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { sentKeys: [] };
}

function saveNiftyBtstAlertState(st) {
  st.sentKeys = (st.sentKeys || []).slice(-500);
  fs.writeFileSync(NIFTY_BTST_ALERT_FILE, JSON.stringify(st, null, 2));
}

async function sendNiftyBtstBuyingAlert(btstData, settings = {}, options = {}) {
  const { forceAsOfNow = false, nowOverride = null } = options;
  if (!btstData) return { sent: false, reason: 'No NIFTY Quiet BTST data available' };
  const refNow = nowOverride || new Date();
  if (!forceAsOfNow && !isLiveNseMarketHours(refNow)) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const todayIso = getIstNow(refNow).toISOString().slice(0, 10);
  const st = getNiftyBtstAlertState();
  const sentSet = new Set(st.sentKeys || []);
  const trades = btstData.trades || [];
  const summary = btstData.summary || {};

  let dispatched = 0;
  let lastRes = {};
  for (const t of [...trades].reverse()) {
    const isClosed = t.status && t.status !== 'OPEN';
    const openKey = `BTST:${t.tradeId}:OPEN`;
    const exitKey = `BTST:${t.tradeId}:EXIT:${t.status}`;
    const entryDay = String(t.entryTime || '').slice(0, 10);
    const exitDay = String(t.exitTime || '').slice(0, 10);

    if (isClosed && !sentSet.has(exitKey) && (forceAsOfNow || exitDay === todayIso)) {
      const icon = t.status === 'TARGET_HIT' ? '🎯' : (t.status === 'SL_HIT' ? '🛑' : '⏰');
      const net = Number(t.netPnl || 0);
      const sign = net >= 0 ? '+' : '';
      const html =
        `${icon} <b>NIFTY QUIET BTST ${escapeHtml(t.status.replace('_', ' '))}</b>\n\n` +
        `• <b>Contract:</b> ${formatContractHtml(t.symbol)}\n` +
        `• <b>Entry:</b> ₹${t.entryPrice} | <b>Exit:</b> ₹${t.exitPrice} (${escapeHtml(t.exitReason || t.status)})\n` +
        `• <b>Qty:</b> ${t.qty} | <b>Charges:</b> ₹${t.charges ?? 0}\n` +
        `• <b>Net P&amp;L:</b> <b>${sign}₹${net} (${sign}${t.returnPct ?? 0}%)</b>\n\n` +
        `📊 <i>BTST Ledger: ${summary.totalTrades ?? 0}T • WR ${summary.winRatePct ?? 0}% • Net ₹${summary.totalNetPnl ?? 0}</i>`;
      const color = net >= 0 ? 3066993 : 15158332;
      lastRes = await _dispatchNotification(settings, `NIFTY Quiet BTST ${t.status}`, html, color);
      if (lastRes.telegramSent || lastRes.discordSent) {
        sentSet.add(exitKey);
        sentSet.add(openKey);
        dispatched += 1;
      }
    } else if (t.status === 'OPEN' && !sentSet.has(openKey) && (forceAsOfNow || entryDay === todayIso)) {
      const html = buildNiftyBtstOpenHtml(t);
      lastRes = await _dispatchNotification(settings, 'New NIFTY Quiet BTST Call', html, 3066993);
      if (lastRes.telegramSent || lastRes.discordSent) {
        sentSet.add(openKey);
        dispatched += 1;
      }
    }
  }

  if (dispatched === 0 && forceAsOfNow) {
    const sig = btstData.signal || {};
    const html =
      `📊 <b>NIFTY QUIET BTST STATUS (~₹10K Margin)</b>\n\n` +
      `• <b>Spot:</b> ₹${btstData.spot} (VIX ${btstData.vix}%) | <b>Signal:</b> ${escapeHtml(sig.status || 'MONITORING')}\n` +
      `• <b>Live Ledger:</b> ${summary.totalTrades ?? 0}T (${summary.openTrades ?? 0} open) • WR ${summary.winRatePct ?? 0}% • Net ₹${summary.totalNetPnl ?? 0}\n` +
      `<i>${escapeHtml(btstData.updatedAt || '')}</i>`;
    lastRes = await _dispatchNotification(settings, 'NIFTY Quiet BTST Status', html, 3447003);
    if (lastRes.telegramSent || lastRes.discordSent) {
      return { sent: true, count: 1, statusOnly: true, ...lastRes };
    }
  }

  if (dispatched > 0) {
    saveNiftyBtstAlertState({ sentKeys: [...sentSet] });
    return { sent: true, count: dispatched, ...lastRes };
  }
  return { sent: false, skipped: true, reason: 'No new NIFTY BTST entries or exits today' };
}

const SAHI_VWAP_ALERT_FILE = path.join(__dirname, '..', 'sahi_vwap_ema_alert_state.json');

function getSahiVwapAlertState() {
  if (fs.existsSync(SAHI_VWAP_ALERT_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(SAHI_VWAP_ALERT_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { sentKeys: [] };
}

function saveSahiVwapAlertState(st) {
  st.sentKeys = (st.sentKeys || []).slice(-600);
  fs.writeFileSync(SAHI_VWAP_ALERT_FILE, JSON.stringify(st, null, 2));
}

async function sendSahiVwapEmaAlert(sahiData, settings = {}, options = {}) {
  const { forceAsOfNow = false, nowOverride = null } = options;
  if (!sahiData) return { sent: false, reason: 'No Sahi VWAP+EMA data available' };
  const refNow = nowOverride || new Date();
  const istNow = getIstNow(refNow);
  const istMins = istNow.getHours() * 60 + istNow.getMinutes();
  const trades = sahiData.trades || [];
  const todayIso = istNow.toISOString().slice(0, 10);
  const hasTodayExit = trades.some(t => t.status && t.status !== 'OPEN' && String(t.exitTime || '').slice(0, 10) === todayIso);
  const inExitWindow = hasTodayExit && isNseTradingDay(istNow) && istMins >= (9 * 60 + 15) && istMins <= (15 * 60 + 35);
  if (!forceAsOfNow && !isLiveNseMarketHours(refNow) && !inExitWindow) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const st = getSahiVwapAlertState();
  const sentSet = new Set(st.sentKeys || []);
  const summary = sahiData.summary?.combined || {};

  let dispatched = 0;
  let lastRes = {};
  for (const t of [...trades].reverse()) {
    const isClosed = t.status && t.status !== 'OPEN';
    const openKey = `SAHI:${t.tradeId}:OPEN`;
    const exitKey = `SAHI:${t.tradeId}:EXIT:${t.status}`;
    const entryDay = String(t.entryTime || '').slice(0, 10);
    const exitDay = String(t.exitTime || '').slice(0, 10);
    const tag = t.strategyCode === 'MOD_D' ? 'Mod D (Daily 20EMA)' : 'Mod E (VWAP<=0.35%)';
    const overlapTag = t.isOverlapConsensus ? ' [A+ OVERLAP]' : '';

    if (isClosed && !sentSet.has(exitKey) && (forceAsOfNow || exitDay === todayIso)) {
      const icon = t.status === 'TARGET_HIT' ? '🎯' : (t.status === 'BE_STOP' ? '🛡' : (t.status === 'SL_HIT' ? '🛑' : '⏰'));
      const net = Number(t.netPnl || 0);
      const sign = net >= 0 ? '+' : '';
      const html =
        `${icon} <b>SAHI VWAP+EMA — ${escapeHtml(tag)} ${escapeHtml(t.status.replace('_', ' '))}</b>\n\n` +
        `• <b>Contract:</b> ${formatContractHtml(t.symbol)}\n` +
        `• <b>Buy:</b> ₹${t.buyPrice ?? t.entryPrice} → <b>Exit:</b> ₹${t.exitPrice} (${escapeHtml(t.exitReason || t.status)})\n` +
        `• <b>Qty:</b> ${t.qty} | <b>Charges:</b> ₹${t.charges ?? 0}\n` +
        `• <b>Net P&amp;L:</b> <b>${sign}₹${net} (${sign}${t.returnPct ?? 0}%)</b>\n\n` +
        `📊 <i>Combined: ${summary.totalTrades ?? 0}T • WR ${summary.winRatePct ?? 0}% • Net ₹${summary.totalNetPnl ?? 0}</i>`;
      const color = net >= 0 ? 3066993 : 15158332;
      lastRes = await _dispatchNotification(settings, `Sahi VWAP+EMA ${t.strategyCode} ${t.status}`, html, color);
      if (lastRes.telegramSent || lastRes.discordSent) {
        sentSet.add(exitKey);
        sentSet.add(openKey);
        dispatched += 1;
      }
    } else if (t.status === 'OPEN' && !sentSet.has(openKey) && (forceAsOfNow || entryDay === todayIso)) {
      const html = buildSahiVwapOpenHtml(t, tag, overlapTag);
      lastRes = await _dispatchNotification(settings, `Sahi VWAP+EMA ${t.strategyCode} Entry`, html, 3066993);
      if (lastRes.telegramSent || lastRes.discordSent) {
        sentSet.add(openKey);
        dispatched += 1;
      }
    }
  }

  if (dispatched === 0 && forceAsOfNow) {
    const dSig = sahiData.signals?.modD || {};
    const eSig = sahiData.signals?.modE || {};
    const html =
      `📊 <b>SAHI VWAP+EMA (MOD D &amp; MOD E) STATUS</b>\n\n` +
      `• <b>Spot:</b> ₹${sahiData.spot} | <b>VWAP:</b> ₹${sahiData.signals?.vwap ?? 'N/A'} (${sahiData.signals?.vwapDistPct ?? 0}%)\n` +
      `• <b>Mod D:</b> ${escapeHtml(dSig.status || 'WATCHING')}\n` +
      `• <b>Mod E:</b> ${escapeHtml(eSig.status || 'WATCHING')}\n` +
      `• <b>Combined P&amp;L:</b> ${summary.totalTrades ?? 0}T (${summary.openTrades ?? 0} open) • WR ${summary.winRatePct ?? 0}% • Net ₹${summary.totalNetPnl ?? 0}\n` +
      `<i>${escapeHtml(sahiData.updatedAt || '')}</i>`;
    lastRes = await _dispatchNotification(settings, 'Sahi VWAP+EMA Status', html, 3447003);
    if (lastRes.telegramSent || lastRes.discordSent) {
      return { sent: true, count: 1, statusOnly: true, ...lastRes };
    }
  }

  if (dispatched > 0) {
    saveSahiVwapAlertState({ sentKeys: [...sentSet] });
    return { sent: true, count: dispatched, ...lastRes };
  }
  return { sent: false, skipped: true, reason: 'No new Sahi VWAP+EMA entries or exits today' };
}

const MB_ALERT_STATE_FILE = path.join(__dirname, '..', 'multibagger_alert_state.json');

function getMbAlertState() {
  if (fs.existsSync(MB_ALERT_STATE_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(MB_ALERT_STATE_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { sentKeys: [] };
}

function saveMbAlertState(st) {
  st.sentKeys = (st.sentKeys || []).slice(-600);
  fs.writeFileSync(MB_ALERT_STATE_FILE, JSON.stringify(st, null, 2));
}

async function sendMultibaggerIgnitionAlert(mbData, settings = {}, options = {}) {
  const { forceAsOfNow = false, nowOverride = null } = options;
  if (!mbData) return { sent: false, reason: 'No Multibagger Ignition data available' };
  const refNow = nowOverride || new Date();
  if (!forceAsOfNow && !isLiveNseMarketHours(refNow)) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const todayIso = getIstNow(refNow).toISOString().slice(0, 10);
  const st = getMbAlertState();
  const sentSet = new Set(st.sentKeys || []);
  const trades = mbData.trades || [];
  const summary = mbData.summary || {};

  let dispatched = 0;
  let lastRes = {};
  for (const t of [...trades].reverse()) {
    const isClosed = t.status && t.status !== 'OPEN';
    const openKey = `MB:${t.tradeId}:OPEN`;
    const exitKey = `MB:${t.tradeId}:EXIT:${t.status}`;
    const entryDay = String(t.entryTime || '').slice(0, 10);
    const exitDay = String(t.exitTime || '').slice(0, 10);

    if (isClosed && !sentSet.has(exitKey) && (forceAsOfNow || exitDay === todayIso)) {
      const net = Number(t.netPnl || 0);
      const icon = net >= 0 ? '🏆' : '🛑';
      const html =
        `${icon} <b>5x MULTIBAGGER VCP — ${escapeHtml(t.status.replace('_', ' '))}: ${escapeHtml(t.symbol)}</b>\n\n` +
        `• <b>Rec. Buy:</b> ₹${t.entryPrice} → <b>Exit:</b> ₹${t.exitPrice} (${t.returnPct >= 0 ? '+' : ''}${t.returnPct}%)\n` +
        `• <b>Qty:</b> ${t.qty} | <b>Charges:</b> ₹${t.charges ?? 0} | <b>Net P&amp;L:</b> <b>${_formatSignedRupees(net)}</b>\n\n` +
        `📊 <i>Ledger: ${summary.totalTrades ?? 0}T • WR ${summary.winRatePct ?? 0}% • Net ₹${summary.totalNetPnl ?? 0}</i>`;
      lastRes = await _dispatchNotification(settings, `Multibagger ${t.status}: ${t.symbol}`, html, net >= 0 ? 3066993 : 15158332);
      if (lastRes.telegramSent || lastRes.discordSent) {
        sentSet.add(exitKey);
        sentSet.add(openKey);
        dispatched += 1;
      }
    } else if (t.status === 'OPEN' && !sentSet.has(openKey) && (forceAsOfNow || entryDay === todayIso)) {
      const html = buildMultibaggerOpenHtml(t);
      lastRes = await _dispatchNotification(settings, `New Multibagger VCP Ignition: ${t.symbol}`, html, 3066993);
      if (lastRes.telegramSent || lastRes.discordSent) {
        sentSet.add(openKey);
        dispatched += 1;
      }
    }
  }

  if (dispatched === 0 && forceAsOfNow) {
    const watchCount = (mbData.coiledWatchlist || []).length;
    const html =
      `💎 <b>5x MULTIBAGGER VCP SCAN STATUS (750 Total Market)</b>\n\n` +
      `• <b>Rule (E3):</b> Stage-2 + Base ≤15% + DryVol ≤0.92 + RVOL ≥3.3x + RS6M ≥20% | Exit: -22% SL / 5d &lt; SMA200\n` +
      `• <b>Today Ignitions:</b> ${(mbData.ignitionSignals || []).length} | <b>Coiled Watchlist:</b> ${watchCount}\n` +
      `• <b>Paper Ledger:</b> ${summary.totalTrades ?? 0}T (${summary.openTrades ?? 0} open) • WR ${summary.winRatePct ?? 0}% • Net ₹${summary.totalNetPnl ?? 0}\n` +
      `<i>${escapeHtml(mbData.updatedAt || '')}</i>`;
    lastRes = await _dispatchNotification(settings, '5x Multibagger VCP Status', html, 3447003);
    if (lastRes.telegramSent || lastRes.discordSent) {
      return { sent: true, count: 1, statusOnly: true, ...lastRes };
    }
  }

  if (dispatched > 0) {
    saveMbAlertState({ sentKeys: [...sentSet] });
    return { sent: true, count: dispatched, ...lastRes };
  }
  return { sent: false, skipped: true, reason: 'No new Multibagger VCP ignitions or exits today' };
}

module.exports = {
  triggerSignalAlert,
  getExecutedTrades,
  evaluateHourlyAlerts,
  sendDualEngineTradeAlert,
  sendProPicksIndiaAlert,
  sendRatio1x2Alert,
  sendFnoRsi15Alert,
  sendNiftyBtstBuyingAlert,
  sendSahiVwapEmaAlert,
  sendMultibaggerIgnitionAlert,
  dispatchIndividualTradeNotifications,
  sendMonthlyPortfolioReportAlert,
  formatContractHtml,
  buildSingleTradeHtml,
  buildProPicksSwingOpenHtml,
  buildFnoRsi15OpenHtml,
  buildNiftyBtstOpenHtml,
  buildSahiVwapOpenHtml,
  buildMultibaggerOpenHtml,
};
