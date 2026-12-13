const axios = require('axios');
const path = require('path');
const fs = require('fs');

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

async function sendDualEngineTradeAlert(dualData, settings = {}, options = {}) {
  const { forceAsOfNow = false } = options;
  if (!dualData || !dualData.market) {
    return { sent: false, reason: 'No dual-engine data available' };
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

  const weeklyChanged = wk.vrpQualified && prev.lastWeeklyKey !== weeklyKey;
  const orbTriggered = Boolean(orb.direction) && prev.lastOrbKey !== orbKey;
  const hasExits = exitEvents.length > 0;

  if (!forceAsOfNow && !weeklyChanged && !orbTriggered && !hasExits) {
    return { sent: false, skipped: true, reason: 'No new Dual-Engine entry or exit signal' };
  }

  let header = '📊 <b>NIFTY DUAL-ENGINE TRADE STATUS (AS OF NOW)</b>';
  if (hasExits && !forceAsOfNow) {
    header = '🚨 <b>NIFTY DUAL-ENGINE EXIT TRIGGERED</b>';
  } else if ((weeklyChanged || orbTriggered) && !forceAsOfNow) {
    header = '🚀 <b>NIFTY DUAL-ENGINE ENTRY SIGNAL TRIGGERED</b>';
  }

  const exitLines = exitEvents.map(ev =>
    `  • <b>${escapeHtml(ev.reason)}</b> | <code>${escapeHtml(ev.symbol)}</code> (${ev.qty} qty)\n` +
    `    Entry ₹${ev.entryPrice} → Exit ₹${ev.exitPrice} | Gross: ₹${ev.grossPnl} | Charges: ₹${ev.charges} | <b>Net: ₹${ev.netPnl}</b>`
  ).join('\n');

  const legLines = (wk.legs || [])
    .map(l => `  ${l.order}. <b>${escapeHtml(l.action)}</b> <code>${escapeHtml(l.symbol)}</code> x${l.qty} @ ₹${l.ltp}${l.slPrice ? ` (SL ₹${l.slPrice})` : ''}`)
    .join('\n');

  const orbLine = orb.direction
    ? `🎯 <b>SIGNAL:</b> BUY <code>${escapeHtml(orb.symbol)}</code> x${orb.qty} @ ₹${orb.ltp}\n` +
      `   Entry Spot: ${orb.entrySpot} | SL Spot: ${orb.slSpot} | 1R Trail: ${orb.trailTriggerSpot}`
    : `👀 <b>Status:</b> ${escapeHtml(orb.status)}\n` +
      (orb.symbol ? `   Candidate Strikes: <code>${escapeHtml(orb.symbol)}</code>` : '');

  const openPnlLines = [];
  if (activeWk) {
    openPnlLines.push(`  • Weekly Strangle Open P&amp;L: <b>₹${activeWk.totalPnl}</b> (Exp: ${escapeHtml(activeWk.expiryDate)})`);
  }
  if (activeOrb && activeOrb.status === 'OPEN') {
    openPnlLines.push(`  • 15m ORB Open P&amp;L: <b>₹${activeOrb.unrealizedPnl}</b> (${escapeHtml(activeOrb.symbol)} @ ₹${activeOrb.currentLtp})`);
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

async function sendProPicksIndiaAlert(proData, settings = {}, options = {}) {
  const { forceAsOfNow = false } = options;
  if (!proData) return { sent: false, reason: 'No ProPicks India data' };

  const prev = getProPicksAlertState();
  const below15 = proData.below15PctFlags || [];
  const near15 = proData.near15PctWatch || [];
  const topPicks = (proData.shortTermTopPicks || []).slice(0, 5);
  const diff = proData.rebalanceDiff || null;

  const currentKeys = below15.map(s => `${s.basketCode}:${s.symbol}`);
  const newBelow15 = below15.filter(s => !prev.below15Keys.includes(`${s.basketCode}:${s.symbol}`));
  const diffStamp = diff?.timestamp || null;
  const hasNewDiff = Boolean(diffStamp && diffStamp !== prev.lastDiffStamp);

  if (!forceAsOfNow && newBelow15.length === 0 && !hasNewDiff) {
    return { sent: false, skipped: true, reason: 'No new <= -15% drop or basket change' };
  }

  const belowLines = below15.length
    ? below15.map(s => `  • <b>${escapeHtml(s.symbol)}</b> (${escapeHtml(s.basketCode)}): Entry ₹${s.entryPrice} → ₹${s.currentPrice} (<b>${s.returnFromEntryPct}%</b>)`).join('\n')
    : '  • None currently below -15%';

  const nearLines = near15.length
    ? near15.slice(0, 5).map(s => `  • ${escapeHtml(s.symbol)} (${escapeHtml(s.basketCode)}): ${s.returnFromEntryPct}% (₹${s.currentPrice})`).join('\n')
    : '';

  const topLines = topPicks.map(p =>
    `  • <b>${escapeHtml(p.symbol)}</b> [Score ${p.shortTermScore}/100 | ${p.basketCount} baskets] — <b>${escapeHtml(p.signal)}</b>\n` +
    `    CMP ₹${p.currentPrice} | RSI ${p.rsi14} | SL ₹${p.stopLoss} | Target ₹${p.target}`
  ).join('\n');

  let diffBlock = '';
  if (diff && ((diff.added || []).length || (diff.removed || []).length)) {
    const addTxt = (diff.added || []).map(a => `${a.basketCode}:${a.symbol}`).join(', ') || 'None';
    const remTxt = (diff.removed || []).map(r => `${r.basketCode}:${r.symbol}`).join(', ') || 'None';
    diffBlock = `\n🔄 <b>REBALANCE CHANGES DETECTED</b>\n  • <b>Added:</b> ${escapeHtml(addTxt)}\n  • <b>Removed:</b> ${escapeHtml(remTxt)}\n`;
  }

  const msgHtml =
    `🇮🇳 <b>INVESTINGPRO INDIA AI BASKETS SCAN</b>\n\n` +
    `🔴 <b>STOCKS FALLEN ≥15% BELOW RECOMMENDATION</b>\n${belowLines}\n` +
    (nearLines ? `\n🟡 <b>NEAR -15% WATCHLIST (-12% to -15%)</b>\n${nearLines}\n` : '') +
    diffBlock +
    `\n🏆 <b>TOP 5 SHORT-TERM SWING PICKS (AI Consensus + DMA + RSI)</b>\n${topLines}\n\n` +
    `<i>Updated: ${escapeHtml(proData.updatedAt)}</i>`;

  const results = { sent: false, telegramSent: false, discordSent: false, messagePreview: msgHtml.replace(/<[^>]+>/g, '') };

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
      await axios.post(settings.discordWebhookUrl, { embeds: [{ title: 'India ProPicks AI Scan', description: results.messagePreview, color: 3447003 }] }, { timeout: 5000 });
      results.discordSent = true;
      results.sent = true;
    } catch (e) {
      results.discordError = e.message;
    }
  }

  if (results.sent) {
    saveProPicksAlertState({ below15Keys: currentKeys, lastDiffStamp: diffStamp || prev.lastDiffStamp });
  }
  return results;
}

module.exports = {
  triggerSignalAlert,
  getExecutedTrades,
  evaluateHourlyAlerts,
  sendDualEngineTradeAlert,
  sendProPicksIndiaAlert
};
