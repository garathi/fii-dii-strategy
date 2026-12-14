const axios = require('axios');
const path = require('path');
const fs = require('fs');
const { isLiveNseMarketHours, getIstNow } = require('./nseCalendar');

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
  return { lastWeeklyKey: null, lastOrbKey: null };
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
  if (!forceAsOfNow && !isLiveNseMarketHours(nowOverride || new Date())) {
    return { sent: false, skipped: true, reason: 'Outside live NSE market hours (weekend/holiday/closed)' };
  }

  const prev = getDualAlertState();
  const wk = dualData.engineAWeeklyVrp || {};
  const orb = dualData.engineBOrb || {};
  const mkt = dualData.market || {};
  const exitEvents = dualData.exitEvents || [];
  const pnl = dualData.pnlSummary || {};
  const activeWk = dualData.activeWeeklyPosition;
  const activeOrb = dualData.activeOrbPosition;

  const weeklyKey = `${dualData.sessionDate}|${wk.status}|${(wk.legs || []).map(l => `${l.symbol}@${l.ltp}`).join(',')}`;
  const orbKey = `${dualData.sessionDate}|${orb.direction || 'WAIT'}|${orb.symbol || ''}`;

  const weeklyActivated = Boolean(activeWk) && prev.lastWeeklyKey !== weeklyKey;
  const orbActivated = Boolean(orb.direction && activeOrb) && prev.lastOrbKey !== orbKey;
  const hasExits = exitEvents.length > 0;

  if (!forceAsOfNow && !weeklyActivated && !orbActivated && !hasExits) {
    return { sent: false, skipped: true, reason: 'No live Dual-Engine activation or exit signal' };
  }

  let header = '📊 <b>NIFTY DUAL-ENGINE TRADE STATUS (AS OF NOW)</b>';
  if (hasExits && !forceAsOfNow) {
    header = '🚨 <b>NIFTY DUAL-ENGINE EXIT TRIGGERED</b>';
  } else if ((weeklyActivated || orbActivated) && !forceAsOfNow) {
    header = '🚀 <b>NIFTY DUAL-ENGINE ENTRY SIGNAL TRIGGERED</b>';
  }

  const exitLines = exitEvents.map(ev =>
    `  • <b>${escapeHtml(ev.reason)}</b> | ${formatContractHtml(ev.symbol)} (${ev.qty} qty)\n` +
    `    Entry ₹${ev.entryPrice} → Exit ₹${ev.exitPrice} | Gross: ₹${ev.grossPnl} | Charges: ₹${ev.charges} | <b>Net: ₹${ev.netPnl}</b>`
  ).join('\n');

  const legLines = (wk.legs || [])
    .map(l => `  ${l.order}. <b>${escapeHtml(l.action)}</b> ${formatContractHtml(l.symbol)} x${l.qty} @ ₹${l.ltp}${l.slPrice ? ` (SL ₹${l.slPrice})` : ''}`)
    .join('\n');

  const orbLine = orb.direction
    ? `🎯 <b>SIGNAL:</b> BUY ${formatContractHtml(orb.symbol)} x${orb.qty} @ ₹${orb.ltp}\n` +
      `   Entry Spot: ${orb.entrySpot} | SL Spot: ${orb.slSpot} | 1R Trail: ${orb.trailTriggerSpot}`
    : `👀 <b>Status:</b> ${escapeHtml(orb.status)}\n` +
      (orb.symbol ? `   Candidate Strikes: ${formatContractHtml(orb.symbol)}` : '');

  const openPnlLines = [];
  if (activeWk) {
    openPnlLines.push(`  • Weekly Strangle Open P&amp;L: <b>₹${activeWk.totalPnl}</b> (Exp: ${escapeHtml(activeWk.expiryDate)})`);
  }
  if (activeOrb && activeOrb.status === 'OPEN') {
    openPnlLines.push(`  • 15m ORB Open P&amp;L: <b>₹${activeOrb.unrealizedPnl}</b> (${formatContractHtml(activeOrb.symbol)} @ ₹${activeOrb.currentLtp})`);
  }

  const msgHtml =
    `${header}\n\n` +
    `<b>Session:</b> ${escapeHtml(dualData.sessionDate)} | <b>Feed:</b> <code>${escapeHtml(dualData.feedSource)}</code> (${escapeHtml(dualData.optionPriceSource)})\n` +
    `<b>Spot Time:</b> ${escapeHtml(dualData.spotTimestamp || dualData.updatedAt)}\n` +
    `<b>NIFTY Spot:</b> ₹${mkt.niftySpot} | <b>VIX:</b> ${mkt.indiaVix}% | <b>RV20:</b> ${mkt.rv20}% | <b>VRP:</b> ${mkt.vrp}%\n` +
    `<b>Next Expiry:</b> ${escapeHtml(mkt.nextExpiry)}${mkt.isExpiryDay ? ' (EXPIRY DAY)' : ''}\n\n` +
    (hasExits ? `🔴 <b>EXIT ACTIONS EXECUTED</b>\n${exitLines}\n\n` : '') +
    `🛡 <b>ENGINE A — Weekly VRP Strangle</b>\n` +
    `<b>Status:</b> ${escapeHtml(wk.status)}\n` +
    `<b>Lots:</b> ${wk.lots} (${dualData.corePortfolio?.lotSize || 65}/lot) | <b>Est. Net Credit:</b> ${wk.netCreditPts} pts\n` +
    `${legLines}\n` +
    `📌 <b>When to Exit (Weekly):</b> ${escapeHtml(wk.exitGuidance || '')}\n\n` +
    `⚡ <b>ENGINE B — 15m ORB Option Buying</b>\n` +
    `<b>15m Range:</b> ${orb.orLow ?? 'N/A'} – ${orb.orHigh ?? 'N/A'} (${orb.orRange ?? 0} pts)\n` +
    `${orbLine}\n` +
    `📌 <b>When to Exit (ORB):</b> ${escapeHtml(orb.exitGuidance || '')}\n\n` +
    `💰 <b>PROFIT &amp; LOSS LEDGER</b>\n` +
    (openPnlLines.length ? `${openPnlLines.join('\n')}\n` : '  • No live open positions right now\n') +
    `  • Realized Net P&amp;L: <b>₹${pnl.netRealizedPnl ?? 0}</b> (${pnl.totalClosedTrades ?? 0} trades, Win Rate ${pnl.winRatePct ?? 0}%)\n` +
    `  • Open MTM P&amp;L: <b>₹${pnl.openUnrealizedPnl ?? 0}</b> | <b>Total Net P&amp;L: ₹${pnl.totalNetPnl ?? 0} (${pnl.roiPct ?? 0}%)</b>\n\n` +
    `<i>Updated: ${escapeHtml(dualData.updatedAt)}</i>`;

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
    saveDualAlertState({ lastWeeklyKey: weeklyKey, lastOrbKey: orbKey });
  }
  return results;
}

const PROPICKS_STATE_FILE = path.join(__dirname, '..', 'propicks_alert_state.json');

function getProPicksAlertState() {
  if (fs.existsSync(PROPICKS_STATE_FILE)) {
    try {
      return JSON.parse(fs.readFileSync(PROPICKS_STATE_FILE, 'utf-8'));
    } catch (e) {}
  }
  return { below15Keys: [], lastDiffStamp: null };
}

function saveProPicksAlertState(st) {
  fs.writeFileSync(PROPICKS_STATE_FILE, JSON.stringify(st, null, 2));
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

  if (!forceAsOfNow && newBelow15.length === 0 && !hasNewDiff && !hasSwingExits) {
    return { sent: false, skipped: true, reason: 'No new <= -15% drop, rebalance change, or swing exit' };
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

  // 4) Purpose-built Message D: Stock-Only Short-Term Swing Picks & Exact Profit/Loss
  if (forceAsOfNow) {
    const topLines = topPicks.map(p =>
      `  • <b>${escapeHtml(p.symbol)}</b> (${escapeHtml(p.name)}) — <b>${escapeHtml(p.signal)}</b> [${p.shortTermScore}/100]\n` +
      `    Live ₹${p.currentPrice} | 20DMA ₹${p.dma20} | RSI ${p.rsi14} | SL ₹${p.stopLoss} → Target ₹${p.target}`
    ).join('\n');

    const openLines = swingOpen.length
      ? swingOpen.map(o =>
        `  • <b>${escapeHtml(o.symbol)}</b> (${o.qty} qty): Entry ₹${o.entryPrice} → Live ₹${o.currentPrice} (${o.returnPct >= 0 ? '+' : ''}${o.returnPct}%) | Net MTM: <b>₹${o.unrealizedNetPnl}</b>`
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
    saveProPicksAlertState({ below15Keys: currentKeys, lastDiffStamp: diffStamp || prev.lastDiffStamp });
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

  let header = '🛡 <b>[1:2 RATIO SPREAD] DAILY DEPLOYMENT &amp; P&amp;L</b>';
  if (hasExits) {
    header = '🚨 <b>[1:2 RATIO SPREAD] EXIT TRIGGERED + EXACT P&amp;L</b>';
  } else if (pos.status === 'ACTIVE_DEPLOYED' && statusChanged && !forceAsOfNow) {
    header = '🚀 <b>[1:2 RATIO SPREAD] DEPLOYED AT LIVE RATE</b>';
  }

  const exitLines = exitEvents.map(ev =>
    `  • <b>${escapeHtml(ev.exitReason)}</b> | Spot ₹${ev.entrySpotPrice} → ₹${ev.exitSpotPrice}\n` +
    `    Gross: ₹${ev.grossPnl} | Charges: ₹${ev.charges} | <b>Net P&amp;L: ₹${ev.netPnl}</b>`
  ).join('\n');

  const legLines = (pos.legs || []).map(l => {
    const absQty = Math.abs(Number(l.qty || 0));
    const entryTxt = l.entryLtp != null ? `Deploy ₹${l.entryLtp}` : 'Deploy Pending';
    const deltaTxt = l.entryLtp != null
      ? ` (Δ ${l.variancePerUnit >= 0 ? '+' : ''}₹${l.variancePerUnit} | MTM <b>₹${l.legM2m}</b>)`
      : ' (Preview LTP — rate locks at deploy)';
    return `  • <b>${escapeHtml(l.action)}</b> ${formatContractHtml(l.symbol)} × ${absQty} Qty | ${entryTxt} → Live ₹${l.currentLtp}${deltaTxt}`;
  }).join('\n');

  const msgHtml =
    `${header}\n\n` +
    `<b>Status:</b> <code>${escapeHtml(pos.status)}</code>\n` +
    `<b>Deploy Schedule:</b> ${escapeHtml(pos.deploymentDate)}\n` +
    (pos.deployedAtIst ? `<b>Deployed At:</b> ${escapeHtml(pos.deployedAtIst)} (Spot ₹${pos.entrySpotPrice})\n` : '') +
    `<b>Size:</b> ${pos.totalLots || 6} Total Lots (${pos.buyLots || 2} Buy + ${pos.sellLots || 4} Sell = ${pos.totalTradedQty || 390} Qty) | <b>Est. Margin:</b> ₹${Number(pos.marginRequired || 0).toLocaleString('en-IN')}\n` +
    `<b>Live NIFTY Spot:</b> ₹${mkt.niftySpot} | <b>VIX:</b> ${mkt.indiaVix}% | <b>Expiry:</b> ${escapeHtml(pos.expiryDate)}\n` +
    `<b>Spot Time:</b> ${escapeHtml(ratioData.spotTimestamp || ratioData.updatedAt)} | <b>Feed:</b> <code>${escapeHtml(ratioData.optionPriceSource)}</code>\n\n` +
    (hasExits ? `🔴 <b>CLOSED TRADE SUMMARY</b>\n${exitLines}\n\n` : '') +
    `📊 <b>OPTION LEGS (DEPLOY RATE vs CURRENT LIVE RATE)</b>\n` +
    `${legLines}\n\n` +
    `💰 <b>EXACT PROFIT &amp; LOSS (AFTER 2026 CHARGES)</b>\n` +
    `  • Open Gross MTM: <b>₹${pnl.openGrossPnl ?? 0}</b> | Est. Charges: <b>₹${pnl.openEstimatedCharges ?? 0}</b> | <b>Open Net: ₹${pnl.openNetPnl ?? 0}</b>\n` +
    `  • Realized Net: <b>₹${pnl.realizedNetPnl ?? 0}</b> (${pnl.totalClosedTrades ?? 0} closed, Win Rate ${pnl.winRatePct ?? 0}%)\n` +
    `  • <b>Total Net P&amp;L: ₹${pnl.totalNetPnl ?? 0}</b> (ROI on Margin: ${pnl.roiOnMarginPct ?? 0}%)\n\n` +
    `📌 <i>${escapeHtml(pos.squareOffNotes || '')}</i>\n` +
    `<i>Updated: ${escapeHtml(ratioData.updatedAt)}</i>`;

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

function buildSingleTradeHtml(trade, isExit = false) {
  const badge = isExit ? '🏁 <b>TRADE CLOSED</b>' : '📣 <b>NEW TRADE SIGNAL</b>';
  const mode = escapeHtml(trade.executionMode || 'PAPER');
  const stratLabel = `Strategy #${trade.strategyId} — ${escapeHtml(trade.strategyName)}`;
  const legRows = Array.isArray(trade.legDetails) && trade.legDetails.length > 0
    ? `\n\n📋 <b>EXACT LEGS TO EXECUTE (${trade.legDetails.length} LEGS):</b>\n` +
      trade.legDetails.map(ld => {
        const pxTxt = isExit
          ? `Entry ₹${ld.entryPrice} → Exit ₹${ld.currentPrice}`
          : `@ ₹${ld.entryPrice}` + (ld.currentPrice != null && ld.currentPrice !== ld.entryPrice ? ` (Live ₹${ld.currentPrice})` : '');
        return `  ${ld.order}. <b>${escapeHtml(ld.action)}</b> ${formatContractHtml(ld.instrument)} × ${ld.qty} Qty ${pxTxt} <i>[${escapeHtml(ld.role)}]</i>`;
      }).join('\n')
    : '';
  const pnlBlock = isExit
    ? `\n<b>Exit Price:</b> ₹${trade.exitPrice} | <b>Exit Time:</b> ${escapeHtml(trade.exitTime)}` +
      `\n<b>Exit Reason:</b> ${escapeHtml(trade.exitReason)}` +
      `\n<b>Gross P&amp;L:</b> ₹${trade.grossPnl} | <b>Charges:</b> ₹${trade.charges} | <b>Net P&amp;L: ₹${trade.netPnl}</b>`
    : `\n<b>Status:</b> OPEN (Unrealized MTM only — not counted in realized P&amp;L)`;

  return (
    `${badge} [<code>${mode}</code>]\n\n` +
    `<b>Strategy:</b> ${stratLabel}\n` +
    `<b>Instrument:</b> ${formatContractHtml(trade.instrument)}\n` +
    `<b>Signal:</b> <b>${escapeHtml(trade.side)}</b>\n` +
    `<b>Entry Price (Net):</b> ₹${trade.entryPrice}\n` +
    `<b>Stop-Loss:</b> ${escapeHtml(trade.stopLoss)}\n` +
    `<b>Target Price:</b> ${escapeHtml(trade.target)}\n` +
    `<b>Risk : Reward:</b> ${escapeHtml(trade.riskRewardRatio)}\n` +
    `<b>Quantity:</b> ${trade.qty} Qty/leg\n` +
    `<b>Date &amp; Time:</b> ${escapeHtml(trade.entryTime)}\n` +
    `<b>Reason:</b> ${formatContractHtml(trade.reason)}` +
    `${legRows}\n` +
    `${pnlBlock}`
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
    `  • <b>S${m.strategyId} ${escapeHtml(m.name)}</b>: ${m.totalTrades}T (${m.winningTrades}W/${m.losingTrades}L, WR ${m.winRatePct}%) | Chg ₹${m.charges} | <b>Net ₹${m.netPnl}</b>`
  ).join('\n');

  const ranks = (portfolioReport.rankingAndDiagnostics || []).map((r, i) =>
    `  ${i + 1}. <b>S${r.strategyId} ${escapeHtml(r.name)}</b> — Score ${r.riskAdjustedScore} (${escapeHtml(r.rankingBasis)})`
  ).join('\n');

  const html =
    `📊 <b>[CONSOLIDATED 5-STRATEGY P&amp;L REPORT — ${escapeHtml(monthLabel)}]</b> [<code>PAPER</code>]\n\n` +
    `📅 <b>Realized P&amp;L (Closed Trades Only, Net of 2026 Charges):</b>\n` +
    `  • Daily: <b>₹${p.daily?.netPnl ?? 0}</b> (${p.daily?.trades ?? 0} trades)\n` +
    `  • Weekly: <b>₹${p.weekly?.netPnl ?? 0}</b> (${p.weekly?.trades ?? 0} trades)\n` +
    `  • Monthly: <b>₹${p.monthly?.netPnl ?? 0}</b> (${p.monthly?.trades ?? 0} trades)\n` +
    `  • YTD: <b>₹${p.ytd?.netPnl ?? 0}</b> (${p.ytd?.trades ?? 0} trades)\n` +
    `  • Open Unrealized MTM (Separate): <b>₹${p.openUnrealizedMtm ?? 0}</b> (${p.openPositionsCount ?? 0} open)\n\n` +
    `📈 <b>Strategy Breakdown (${escapeHtml(monthLabel)}):</b>\n${rows}\n` +
    `  • <b>TOTAL:</b> ${tot.totalTrades ?? 0}T (${tot.winningTrades ?? 0}W/${tot.losingTrades ?? 0}L, WR ${tot.winRatePct ?? 0}%) | Chg ₹${tot.charges ?? 0} | <b>Net ₹${tot.netPnl ?? 0}</b>\n\n` +
    `🏆 <b>Risk-Adjusted Ranking:</b>\n${ranks}\n\n` +
    `<i>Updated: ${escapeHtml(portfolioReport.updatedAt)}</i>`;

  const r = await _dispatchNotification(settings, '5-Strategy Monthly P&L Report', html, 3447003);
  return { sent: Boolean(r.telegramSent || r.discordSent), ...r };
}

module.exports = {
  triggerSignalAlert,
  getExecutedTrades,
  evaluateHourlyAlerts,
  sendDualEngineTradeAlert,
  sendProPicksIndiaAlert,
  sendRatio1x2Alert,
  dispatchIndividualTradeNotifications,
  sendMonthlyPortfolioReportAlert,
  formatContractHtml,
  buildSingleTradeHtml,
};
