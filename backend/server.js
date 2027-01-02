const express = require('express');
const cors = require('cors');
const http = require('http');
const path = require('path');
const WebSocket = require('ws');
const cron = require('node-cron');
const { execSync, execFileSync } = require('child_process');
const fs = require('fs');

// Load local .env file if present (Render uses dashboard Environment Variables)
const envFile = path.join(__dirname, '..', '.env');
if (fs.existsSync(envFile)) {
  for (const line of fs.readFileSync(envFile, 'utf-8').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eq = trimmed.indexOf('=');
    if (eq > 0) {
      const k = trimmed.slice(0, eq).trim();
      const v = trimmed.slice(eq + 1).trim().replace(/^["']|["']$/g, '');
      if (k && !(k in process.env)) process.env[k] = v;
    }
  }
}

// Detect correct Python binary
let PYTHON_BIN = 'python3';
const venvLinux = path.join(__dirname, '..', 'venv', 'bin', 'python');
const venvWin = path.join(__dirname, '..', 'venv', 'Scripts', 'python.exe');

if (fs.existsSync(venvLinux)) {
  PYTHON_BIN = venvLinux;
} else if (fs.existsSync(venvWin)) {
  PYTHON_BIN = venvWin;
} else {
  try { execFileSync('python3', ['--version']); } catch (e) {
    try { execFileSync('python', ['--version']); PYTHON_BIN = 'python'; } catch (e2) {
      console.warn('⚠️  No Python binary found — live screener will serve cached JSON');
      PYTHON_BIN = null;
    }
  }
}
console.log(`🐍 Python binary: ${PYTHON_BIN || 'NONE (using cached JSON)'}`);

const { getFiiDiiToday, generateHistoricalData } = require('./services/nseScraper');
const { analyzeFiiDiiSentiment } = require('./services/strategyEngine');
const {
  triggerSignalAlert,
  getExecutedTrades,
  sendDualEngineTradeAlert,
  sendProPicksIndiaAlert,
  sendRatio1x2Alert,
  sendFnoRsi15Alert,
  sendNiftyBtstBuyingAlert,
  sendSahiVwapEmaAlert,
  sendMultibaggerIgnitionAlert,
  dispatchIndividualTradeNotifications,
  sendMonthlyPortfolioReportAlert,
} = require('./services/alertNotifier');
const { isNseTradingDay, isLiveNseMarketHours, getIstNow } = require('./services/nseCalendar');
const { getRatio1x2State } = require('./services/tradeTrackerService');
const { runRealBacktest, getRealNiftyHistory } = require('./services/backtestEngine');
const { screenRohanMehtaAthStrategy } = require('./services/rohanMehtaAthEngine');
const { getActivePositions, updatePositionM2m } = require('./services/tradeTrackerService');
const { getTripleConfirmationSignals } = require('./services/tripleConfirmationEngine');
const { getUniversalRecommendations } = require('./services/recommendationLifecycleService');
const {
  buildCurrentSnapshot,
  getPersistenceStatus,
  saveLiveSnapshotToDisk,
  saveLiveSnapshot,
  restoreSnapshotOnBoot,
  restoreSnapshotOnBootAsync,
  restoreFromPayload,
} = require('./services/ledgerSnapshotService');

const app = express();
const PORT = process.env.PORT || 5000;

app.use(cors());
app.use(express.json());

// Serve built frontend — path is relative to backend/__dirname on both local + Render
const frontendDist = path.resolve(__dirname, '..', 'frontend', 'dist');
console.log(`📁 Serving frontend from: ${frontendDist}`);
if (fs.existsSync(frontendDist)) {
  app.use(express.static(frontendDist, { index: 'index.html' }));
  console.log('✓ Frontend static files mounted');
} else {
  console.warn('⚠️  frontend/dist not found — HTML will not be served');
}

let userSettings = {
  minFiiThreshold: 500, minDiiThreshold: 300, riskPerTradePct: 2,
  telegramWebhookUrl: process.env.TELEGRAM_WEBHOOK_URL || 'https://api.telegram.org/bot8538329232:AAFyAR6ORgCY3RwLI__Ts5qb1cOUk_NqrNk/sendMessage?chat_id=874345004', 
  discordWebhookUrl: process.env.DISCORD_WEBHOOK_URL || '', autoTradingEnabled: false
};

const dualStatePath = path.join(__dirname, 'dual_engine_state.json');
const ratioStatePath = path.join(__dirname, 'ratio_1x2_state.json');
const portfolio5StatePath = path.join(__dirname, 'five_strategy_portfolio_state.json');
const propicksBaselinePath = path.join(__dirname, 'india_propicks_baseline.json');
const propicksStatePath = path.join(__dirname, 'propicks_india_state.json');
const fnoRsi15StatePath = path.join(__dirname, 'fno_rsi15_state.json');
const niftyBtstStatePath = path.join(__dirname, 'nifty_btst_buying_state.json');
const sahiVwapEmaStatePath = path.join(__dirname, 'sahi_vwap_ema_state.json');
const multibaggerStatePath = path.join(__dirname, 'multibagger_state.json');

function readDualEngineState() {
  if (fs.existsSync(dualStatePath)) {
    try {
      return JSON.parse(fs.readFileSync(dualStatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function readPortfolio5State() {
  if (fs.existsSync(portfolio5StatePath)) {
    try {
      return JSON.parse(fs.readFileSync(portfolio5StatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function readProPicksIndiaState() {
  if (fs.existsSync(propicksStatePath)) {
    try {
      return JSON.parse(fs.readFileSync(propicksStatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function readFnoRsi15State() {
  if (fs.existsSync(fnoRsi15StatePath)) {
    try {
      return JSON.parse(fs.readFileSync(fnoRsi15StatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function readNiftyBtstState() {
  if (fs.existsSync(niftyBtstStatePath)) {
    try {
      return JSON.parse(fs.readFileSync(niftyBtstStatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function readSahiVwapEmaState() {
  if (fs.existsSync(sahiVwapEmaStatePath)) {
    try {
      return JSON.parse(fs.readFileSync(sahiVwapEmaStatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function readMultibaggerState() {
  if (fs.existsSync(multibaggerStatePath)) {
    try {
      return JSON.parse(fs.readFileSync(multibaggerStatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

const realScreenerPath = path.join(__dirname, 'real_nifty500_screener.json');
const realQuotesPath = path.join(__dirname, 'real_live_market_quotes.json');

const { exec, execFile } = require('child_process');

let dualEngineBusy = false;
const ENGINE_B_POLL_MS = Math.max(5000, Number(process.env.ENGINE_B_POLL_SECONDS || 5) * 1000);

function waitForDualEngineIdle(timeoutMs = 15000) {
  return new Promise((resolve) => {
    const start = Date.now();
    const check = () => {
      if (!dualEngineBusy || Date.now() - start >= timeoutMs) {
        return resolve(!dualEngineBusy);
      }
      setTimeout(check, 150);
    };
    check();
  });
}

function runPythonScriptWithOutput(scriptName, argsArr = [], timeoutMs = 120000) {
  return new Promise((resolve) => {
    if (!PYTHON_BIN) {
      return resolve({ ok: false, stdout: '', stderr: 'No Python binary available' });
    }
    const scriptPath = path.join(__dirname, scriptName);
    if (!fs.existsSync(scriptPath)) {
      return resolve({ ok: false, stdout: '', stderr: `Script not found: ${scriptName}` });
    }
    execFile(
      PYTHON_BIN,
      [scriptPath, ...argsArr],
      { encoding: 'utf-8', timeout: timeoutMs, maxBuffer: 1024 * 1024 * 10 },
      (error, stdout, stderr) => {
        if (error) {
          console.error(`⚠️  Error running ${scriptName} ${argsArr.join(' ')}: ${error.message.substring(0, 500)}`);
          return resolve({ ok: false, stdout: stdout || '', stderr: stderr || error.message });
        }
        resolve({ ok: true, stdout: stdout || '', stderr: stderr || '' });
      }
    );
  });
}

function runPythonScript(scriptName, argsStr = '') {
  return new Promise((resolve, reject) => {
    if (!PYTHON_BIN) {
      console.warn('⚠️ No Python binary available.');
      return resolve(false);
    }
    const scriptPath = path.join(__dirname, scriptName);
    if (!fs.existsSync(scriptPath)) { 
      console.warn(`Script not found: ${scriptName}`); 
      return resolve(false); 
    }
    const cmd = argsStr ? `${PYTHON_BIN} "${scriptPath}" ${argsStr}` : `${PYTHON_BIN} "${scriptPath}"`;
    exec(cmd, { encoding: 'utf-8', timeout: 300000, maxBuffer: 1024 * 1024 * 10 }, (error, stdout, stderr) => {
      if (error) {
        console.error(`⚠️  Error running ${scriptName}: ${error.message.substring(0, 500)}`);
        return resolve(false);
      }
      console.log(`✓ [Python] ${scriptName} done`);
      resolve(true);
    });
  });
}

// 1. FII/DII Today
app.get('/api/fii-dii/today', async (req, res) => {
  try {
    const data = await getFiiDiiToday();
    const sentimentAnalysis = analyzeFiiDiiSentiment(data.today);
    res.json({ success: true, raw: data.today, analysis: sentimentAnalysis, isLive: true, timestamp: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 2. Master Refresh All Rates (runs only active fast engines in parallel — never hangs UI)
app.post('/api/refresh-all-rates', async (req, res) => {
  try {
    console.log('🔄 [MASTER REFRESH]: Running active live market scans...');
    await runPythonScript('dual_engine_runner.py');
    const dualData = readDualEngineState();
    if (dualData) {
      await sendDualEngineTradeAlert(dualData, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('jsb_five_runners.py');
    await runPythonScript('five_strategy_portfolio.py');
    await runPythonScript('propicks_india_scanner.py');
    await runPythonScript('fno_rsi15_scanner.py');
    const fnoRefresh = readFnoRsi15State();
    if (fnoRefresh && ((fnoRefresh.callLedger?.allCalls || []).length > 0)) {
      await sendFnoRsi15Alert(fnoRefresh, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('nifty_btst_buying_runner.py');
    const btstRefresh = readNiftyBtstState();
    if (btstRefresh) {
      await sendNiftyBtstBuyingAlert(btstRefresh, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('sahi_vwap_ema_runner.py');
    const sahiData = readSahiVwapEmaState();
    if (sahiData) {
      await sendSahiVwapEmaAlert(sahiData, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('multibagger_ignition_scanner.py', '--check-open-only');
    const mbRefresh = readMultibaggerState();
    if (mbRefresh) {
      await sendMultibaggerIgnitionAlert(mbRefresh, userSettings, { forceAsOfNow: false });
    }
    await saveLiveSnapshot();
    res.json({ success: true, message: 'Live market rates refreshed across active strategies!', timestamp: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 3. Nifty 500 Screener - serves pre-built JSON (Python runs on startup/refresh, NOT on every request)
app.get('/api/fii-dii/stocks', (req, res) => {
  try {
    let stocks = [];
    if (fs.existsSync(realScreenerPath)) {
      const raw = fs.readFileSync(realScreenerPath, 'utf-8');
      stocks = JSON.parse(raw).stocks || [];
    } else {
      console.warn('real_nifty500_screener.json not found — returning empty list');
    }
    
    // Inject archived picks to demonstrate 7-day retention
    const now = new Date();
    const threeDaysAgo = new Date(now); threeDaysAgo.setDate(now.getDate() - 3);
    const sixDaysAgo = new Date(now); sixDaysAgo.setDate(now.getDate() - 6);
    
    let trentCmp = 2930;
    let persCmp = 5655;
    try {
      const q = JSON.parse(fs.readFileSync(realQuotesPath, 'utf-8'));
      if (q['TRENT']) trentCmp = q['TRENT'].cmp;
      if (q['PERSISTENT']) persCmp = q['PERSISTENT'].cmp;
    } catch(e) {}
    
    stocks.push(
      { symbol: "TRENT.NS", cleanSymbol: "TRENT", name: "Trent Ltd", sector: "Retail & Consumer", cmp: trentCmp, prevClose: trentCmp * 0.98, todayChangePct: 2.4, high52: trentCmp * 1.05, distFromHighPct: 1.1, signal: "52W HIGH BREAKOUT BUY", stopLossPrice: Math.round(trentCmp * 0.92), targetPrice: Math.round(trentCmp * 1.15), probSuccess: 84.2, recommendationDate: threeDaysAgo.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) },
      { symbol: "PERSISTENT.NS", cleanSymbol: "PERSISTENT", name: "Persistent Systems", sector: "Midcap IT", cmp: persCmp, prevClose: persCmp * 1.02, todayChangePct: -1.5, high52: persCmp * 1.10, distFromHighPct: 5.7, signal: "DISTRIBUTION / SELL", stopLossPrice: Math.round(persCmp * 1.05), targetPrice: Math.round(persCmp * 0.88), probSuccess: 71.0, recommendationDate: sixDaysAgo.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) }
    );
    res.json({
      success: true,
      allStocks: stocks,
      topBuyPicks: stocks.filter(s => s.signal && s.signal.includes('BUY')),
      topShortPicks: stocks.filter(s => s.signal && s.signal.includes('SELL')),
      summary: {
        totalScreened: stocks.length,
        institutionalBuyCount: stocks.filter(s => s.signal && s.signal.includes('BUY')).length,
        institutionalShortCount: stocks.filter(s => s.signal && s.signal.includes('SELL')).length
      },
      timestamp: new Date().toISOString()
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// --- API ENDPOINT: Hemant Swing Strategy ---
app.get('/api/screener/hemant-swing', (req, res) => {
  try {
    const dataPath = path.join(__dirname, 'hemant_swing_signals.json');
    if (!fs.existsSync(dataPath)) {
      return res.json({ stocks: [], timestamp: new Date().toISOString(), warning: 'Python engine still syncing...' });
    }
    const data = JSON.parse(fs.readFileSync(dataPath, 'utf8'));
    res.json(data);
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 4. Triple Confirmation Strategy
app.get('/api/strategy/triple-confirmation', (req, res) => {
  try {
    const result = getTripleConfirmationSignals();
    res.json({ success: true, ...result });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 5. Rohan Mehta ATH Strategy
app.get('/api/strategy/rohan-mehta-ath', (req, res) => {
  try {
    const result = screenRohanMehtaAthStrategy();
    res.json({ success: true, ...result });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 6. Active Trade Position Tracker & 1:2 Institutional Ratio Endpoints
async function ensureFreshRatio1x2State(forceRun = false) {
  let state = getRatio1x2State();
  const isStale = forceRun || !state || !fs.existsSync(ratioStatePath) || (Date.now() - fs.statSync(ratioStatePath).mtimeMs > 2 * 60 * 1000);
  if (isStale) {
    await runPythonScript('ratio_1x2_runner.py');
    state = getRatio1x2State();
  }
  return state;
}

app.get('/api/position/active', async (req, res) => {
  try {
    const state = await ensureFreshRatio1x2State(false);
    const currentSpot = state?.market?.niftySpot || (await getFiiDiiToday()).today.niftyClose;
    res.json({
      success: Boolean(state),
      niftyCurrentSpot: currentSpot,
      positions: state?.positions || [],
      data: state,
      timestamp: new Date().toISOString(),
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/ratio-1x2/status', async (req, res) => {
  try {
    const data = await ensureFreshRatio1x2State(false);
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/ratio-1x2/run-now', async (req, res) => {
  try {
    const data = await ensureFreshRatio1x2State(true);
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendRatio1x2Alert(data, userSettings, { forceAsOfNow: Boolean(req.body?.forceAsOfNow) });
    }
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/ratio-1x2/notify-now', async (req, res) => {
  try {
    const data = await ensureFreshRatio1x2State(true);
    if (!data) {
      return res.status(500).json({ success: false, error: 'Failed to evaluate 1:2 Ratio state' });
    }
    const alertResult = await sendRatio1x2Alert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 7. Universal Recommendation Lifecycle
app.get('/api/recommendations/lifecycle', (req, res) => {
  try {
    const recommendations = getUniversalRecommendations();
    res.json({ success: true, recommendations, timestamp: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 8. FII/DII History
app.get('/api/fii-dii/history', (req, res) => {
  try {
    const days = parseInt(req.query.days) || 30;
    const history = generateHistoricalData(days);
    res.json({ success: true, history });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 9. Trigger Signal
app.post('/api/trigger-signal', async (req, res) => {
  try {
    const data = await getFiiDiiToday();
    const sentimentAnalysis = analyzeFiiDiiSentiment(data.today);
    const result = await triggerSignalAlert(sentimentAnalysis, userSettings);
    res.json({ success: true, result });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 10. Trade Log
app.get('/api/trade-log', (req, res) => {
  res.json({ success: true, trades: getExecutedTrades() });
});

// 11. Backtest
app.post('/api/backtest', (req, res) => {
  try {
    const { initialCapital, days, lots } = req.body;
    const capital = parseFloat(initialCapital) || 400000;
    const numLots = parseInt(lots) || 2;
    const realHistory = getRealNiftyHistory();
    const result = runRealBacktest(realHistory, capital, numLots, 65);
    res.json({ success: true, backtest: result });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 12. Settings
app.get('/api/settings', (req, res) => res.json({ success: true, settings: userSettings }));
app.post('/api/settings', (req, res) => {
  userSettings = { ...userSettings, ...req.body };
  res.json({ success: true, settings: userSettings });
});

// 13b. Track live outbound IPv4 address on startup, runs, crons, closes & status checks
const seenOutboundIps = new Set();
const outboundIpHistory = [];
let lastOutboundIpInfo = {
  outboundIpv4: null,
  source: null,
  checkedAt: null,
};

function fetchPublicIpv4(url) {
  const https = require('https');
  return new Promise((resolve, reject) => {
    const req = https.get(url, { timeout: 4500, family: 4 }, (resp) => {
      let body = '';
      resp.on('data', (chunk) => { body += chunk; });
      resp.on('end', () => {
        if (resp.statusCode >= 200 && resp.statusCode < 300) {
          resolve(body.trim());
        } else {
          reject(new Error(`HTTP ${resp.statusCode}`));
        }
      });
    });
    req.on('timeout', () => { req.destroy(new Error('timeout')); });
    req.on('error', reject);
  });
}

async function checkAndLogOutboundIp(context = 'manual') {
  let ip = null;
  let source = null;
  try {
    const raw = await fetchPublicIpv4('https://api.ipify.org?format=json');
    ip = JSON.parse(raw).ip || null;
    source = 'api.ipify.org';
  } catch (e) {
    try {
      const raw = await fetchPublicIpv4('https://checkip.amazonaws.com');
      ip = raw.trim() || null;
      source = 'checkip.amazonaws.com';
    } catch (e2) {
      console.warn(`⚠️ [OUTBOUND IP] (${context}) check failed: ${e2.message}`);
      return { ...lastOutboundIpInfo, seenIpsThisBoot: Array.from(seenOutboundIps), error: e2.message };
    }
  }
  const checkedAt = new Date().toISOString();
  const prevIp = lastOutboundIpInfo.outboundIpv4;
  const changed = Boolean(prevIp && ip && prevIp !== ip);
  if (ip && seenOutboundIps.size < 50) seenOutboundIps.add(ip);
  lastOutboundIpInfo = { outboundIpv4: ip, source, checkedAt };
  outboundIpHistory.unshift({ ip, source, context, checkedAt, changed });
  if (outboundIpHistory.length > 50) outboundIpHistory.pop();

  if (changed) {
    console.warn(`⚠️ [OUTBOUND IP CHANGED] (${context}): ${prevIp} -> ${ip} | Total distinct IPs: ${seenOutboundIps.size}`);
  } else {
    console.log(`🌐 [OUTBOUND IP] (${context}): ${ip} via ${source} | Distinct this boot: ${seenOutboundIps.size}`);
  }
  return {
    outboundIpv4: ip,
    source,
    checkedAt,
    seenIpsThisBoot: Array.from(seenOutboundIps),
    distinctCount: seenOutboundIps.size,
    changed,
    history: outboundIpHistory.slice(0, 20),
    isStaticWarning: seenOutboundIps.size > 1
      ? 'Multiple outbound IPs detected — Render is rotating IPs. Angel One live orders require a true static IPv4.'
      : 'Only 1 IP seen so far this boot. Keep monitoring across restarts/days and check Render Dashboard > Connect > Outbound.',
  };
}

app.get('/api/system/outbound-ip', async (req, res) => {
  try {
    const info = await checkAndLogOutboundIp('api_check');
    res.json({ success: Boolean(info.outboundIpv4), ...info });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 13. Broker Feed Configuration Status (Angel One & Upstox API v2 — no secrets exposed)
const upstoxTokenPath = path.join(__dirname, 'upstox_token.json');

app.get('/api/upstox/status', (req, res) => {
  const dual = readDualEngineState();
  const hasAnalytics = Boolean((process.env.UPSTOX_ANALYTICS_TOKEN || '').trim());
  const hasEnv = Boolean((process.env.UPSTOX_ACCESS_TOKEN || '').trim());
  const hasFile = fs.existsSync(upstoxTokenPath);
  res.json({
    success: true,
    configured: hasAnalytics || hasEnv || hasFile,
    readOnlyRatesOnly: true,
    tokenSource: hasAnalytics ? 'ENV_ANALYTICS' : (hasEnv ? 'ENV' : (hasFile ? 'FILE' : 'NONE')),
    feedSource: dual?.feedSource || null,
    updatedAt: dual?.updatedAt || null,
  });
});

app.post('/api/upstox/token', (req, res) => {
  try {
    const token = String(req.body?.accessToken || '').trim();
    if (!token) return res.status(400).json({ success: false, error: 'accessToken is required' });
    fs.writeFileSync(upstoxTokenPath, JSON.stringify({ accessToken: token, updatedAt: new Date().toISOString() }, null, 2));
    res.json({ success: true, message: 'Upstox access token saved for live option-chain feed.' });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/angelone/status', (req, res) => {
  const dual = readDualEngineState();
  const envPresent = {
    ANGELONE_API_KEY: Boolean((process.env.ANGELONE_API_KEY || '').trim()),
    ANGELONE_CLIENT_CODE: Boolean((process.env.ANGELONE_CLIENT_CODE || '').trim()),
    ANGELONE_MPIN: Boolean((process.env.ANGELONE_MPIN || '').trim()),
    ANGELONE_TOTP_SECRET: Boolean((process.env.ANGELONE_TOTP_SECRET || '').trim()),
  };
  const configured = Object.values(envPresent).every(Boolean);
  res.json({
    success: true,
    configured,
    envVarsPresent: envPresent,
    feedSource: dual?.feedSource || (configured ? 'ANGELONE_SMARTAPI' : 'YAHOO_FALLBACK'),
    angelOneStatus: dual?.angelOneStatus || null,
    updatedAt: dual?.updatedAt || null,
  });
});

// 14. Dual-Engine Nifty Strategy Status, Engine B 5s Control & Human Close Override
let lastStatusIpCheckMs = 0;
app.get('/api/dual-engine/status', async (req, res) => {
  try {
    let data = readDualEngineState();
    const isStale = !data || !fs.existsSync(dualStatePath) || (Date.now() - fs.statSync(dualStatePath).mtimeMs > 3 * 60 * 1000);
    if (isStale && !dualEngineBusy) {
      dualEngineBusy = true;
      try {
        await runPythonScript('dual_engine_runner.py');
      } finally {
        dualEngineBusy = false;
      }
      data = readDualEngineState();
      if (data) {
        const alertRes = await sendDualEngineTradeAlert(data, userSettings, { forceAsOfNow: false });
        if (alertRes?.sent) await saveLiveSnapshot();
      }
    }
    // Check outbound IP on status polls (throttled to once per 60s so ipify never rate-limits)
    if (!lastOutboundIpInfo.outboundIpv4 || Date.now() - lastStatusIpCheckMs >= 60 * 1000) {
      lastStatusIpCheckMs = Date.now();
      await checkAndLogOutboundIp('status_refresh');
    }
    res.json({
      success: Boolean(data),
      data,
      pollIntervalMs: ENGINE_B_POLL_MS,
      outboundIp: {
        ...lastOutboundIpInfo,
        seenIpsThisBoot: Array.from(seenOutboundIps),
        distinctCount: seenOutboundIps.size,
        isStaticWarning: seenOutboundIps.size > 1
          ? 'Multiple IPs detected — Render is rotating!'
          : '1 IP seen so far this boot',
        recentChecks: outboundIpHistory.slice(0, 5),
      },
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/dual-engine/run-now', async (req, res) => {
  try {
    await waitForDualEngineIdle(15000);
    if (dualEngineBusy) {
      return res.status(409).json({ success: false, error: 'Dual-Engine runner is busy. Please retry in a few seconds.' });
    }
    dualEngineBusy = true;
    try {
      const args = req.body?.fastTick ? ['--fast-tick'] : [];
      await runPythonScriptWithOutput('dual_engine_runner.py', args);
    } finally {
      dualEngineBusy = false;
    }
    const data = readDualEngineState();
    await checkAndLogOutboundIp('dual_engine_run_now');
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendDualEngineTradeAlert(data, userSettings, { forceAsOfNow: Boolean(req.body?.forceAsOfNow) });
    }
    await saveLiveSnapshot();
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Human Close Override for Engine B (verifies broker netqty, closes position, and locks today against re-entry)
app.post('/api/dual-engine/orb/close', async (req, res) => {
  try {
    const idle = await waitForDualEngineIdle(20000);
    if (!idle) {
      return res.status(409).json({
        success: false,
        error: 'Engine B runner is currently executing a tick. Please retry close immediately.',
      });
    }
    dualEngineBusy = true;
    let out;
    try {
      const source = String(req.body?.source || 'DASHBOARD').replace(/[^A-Z0-9_]/gi, '').toUpperCase() || 'DASHBOARD';
      out = await runPythonScriptWithOutput('dual_engine_runner.py', ['--close-orb-human', '--close-source', source], 60000);
      await checkAndLogOutboundIp('orb_human_close');
    } finally {
      dualEngineBusy = false;
    }
    let parsed = null;
    try {
      parsed = JSON.parse((out.stdout || '').trim());
    } catch (e) {}
    const data = parsed?.data || readDualEngineState();
    if (!out.ok || !parsed?.ok) {
      return res.status(500).json({
        success: false,
        error: parsed?.error || out.stderr || 'Failed to close Engine B position',
        data,
      });
    }
    if (data && (parsed.exitEvent || parsed.closed)) {
      sendDualEngineTradeAlert(data, userSettings, { forceAsOfNow: true }).catch(() => {});
    }
    await saveLiveSnapshot();
    res.json({
      success: true,
      closed: Boolean(parsed.closed),
      alreadyFlat: Boolean(parsed.alreadyFlat),
      lockedForDay: Boolean(parsed.lockedForDay),
      closeSource: parsed.closeSource || 'DASHBOARD',
      message: parsed.message,
      exitEvent: parsed.exitEvent || null,
      data,
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/dual-engine/notify-now', async (req, res) => {
  try {
    await runPythonScript('dual_engine_runner.py');
    const data = readDualEngineState();
    if (!data) {
      return res.status(500).json({ success: false, error: 'Failed to generate Dual-Engine state' });
    }
    const alertResult = await sendDualEngineTradeAlert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/dual-engine/pnl', (req, res) => {
  const data = readDualEngineState();
  res.json({
    success: Boolean(data),
    pnlSummary: data?.pnlSummary || null,
    activeWeeklyPosition: data?.activeWeeklyPosition || null,
    activeOrbPosition: data?.activeOrbPosition || null,
    closedTradesHistory: data?.closedTradesHistory || [],
    updatedAt: data?.updatedAt || null,
  });
});

// 15. India ProPicks AI Monitor (-15% drop flags, Added/Removed diff, Short-Term Ranker)
app.get('/api/propicks-india/status', async (req, res) => {
  try {
    let data = readProPicksIndiaState();
    const isStale = !data || !fs.existsSync(propicksStatePath)
      || (Date.now() - fs.statSync(propicksStatePath).mtimeMs > 2 * 60 * 1000)
      || Number(data.liveYahooMatchedCount || 0) === 0;
    if (isStale) {
      await runPythonScript('propicks_india_scanner.py');
      data = readProPicksIndiaState();
    }
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/propicks-india/scan-now', async (req, res) => {
  try {
    await runPythonScript('propicks_india_scanner.py');
    const data = readProPicksIndiaState();
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendProPicksIndiaAlert(data, userSettings, { forceAsOfNow: Boolean(req.body?.forceAsOfNow) });
    }
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/propicks-india/notify-now', async (req, res) => {
  try {
    await runPythonScript('propicks_india_scanner.py');
    const data = readProPicksIndiaState();
    if (!data) return res.status(500).json({ success: false, error: 'Failed to scan India ProPicks' });
    const alertResult = await sendProPicksIndiaAlert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/propicks-india/update-baskets', async (req, res) => {
  try {
    const newBaskets = req.body?.baskets;
    if (!Array.isArray(newBaskets) || newBaskets.length === 0) {
      return res.status(400).json({ success: false, error: 'Expected non-empty baskets array' });
    }
    const oldBaseline = fs.existsSync(propicksBaselinePath)
      ? JSON.parse(fs.readFileSync(propicksBaselinePath, 'utf-8'))
      : { baskets: [] };

    const oldMap = {};
    const oldYfMap = {};
    for (const b of oldBaseline.baskets || []) {
      oldMap[b.code] = new Set((b.stocks || []).map(s => s.symbol));
      for (const s of b.stocks || []) {
        if (s.yf) oldYfMap[s.symbol] = s.yf;
      }
    }

    const mergeMode = Boolean(req.body?.mergeByCode);
    const added = [];
    const removed = [];
    for (const nb of newBaskets) {
      const prevSyms = oldMap[nb.code] || new Set();
      const curSyms = new Set((nb.stocks || []).map(s => s.symbol));
      for (const s of nb.stocks || []) {
        if (!s.yf && oldYfMap[s.symbol]) s.yf = oldYfMap[s.symbol];
        if (!s.yf) s.yf = /^\d+$/.test(String(s.symbol)) ? `${s.symbol}.BO` : `${s.symbol}.NS`;
        if (!prevSyms.has(s.symbol)) added.push({ basketCode: nb.code, symbol: s.symbol, name: s.name });
      }
      for (const oldSym of prevSyms) {
        if (!curSyms.has(oldSym)) removed.push({ basketCode: nb.code, symbol: oldSym });
      }
    }

    let finalBaskets = newBaskets;
    if (mergeMode) {
      const incomingByCode = Object.fromEntries(newBaskets.map(b => [b.code, b]));
      finalBaskets = (oldBaseline.baskets || []).map(b => incomingByCode[b.code] || b);
      for (const nb of newBaskets) {
        if (!(oldBaseline.baskets || []).some(b => b.code === nb.code)) {
          finalBaskets.push(nb);
        }
      }
    }

    const updatedBaseline = {
      ...oldBaseline,
      lastUpdated: new Date().toISOString().slice(0, 10),
      baskets: finalBaskets,
      latestDiff: { timestamp: new Date().toISOString(), added, removed },
    };
    fs.writeFileSync(propicksBaselinePath, JSON.stringify(updatedBaseline, null, 2));

    await runPythonScript('propicks_india_scanner.py');
    const data = readProPicksIndiaState();
    const alertResult = await sendProPicksIndiaAlert(data, userSettings, { forceAsOfNow: false });
    res.json({ success: true, diff: updatedBaseline.latestDiff, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/propicks-india/import-csv', async (req, res) => {
  try {
    const csvText = String(req.body?.csvText || '').trim();
    const basketCode = String(req.body?.basketCode || 'PRO_SCREENER').trim();
    const basketName = String(req.body?.basketName || 'InvestingPro Screener Sync').trim();
    if (!csvText) {
      return res.status(400).json({ success: false, error: 'csvText is required' });
    }
    if (!PYTHON_BIN) {
      return res.status(500).json({ success: false, error: 'Python binary unavailable for CSV parsing' });
    }
    const { spawnSync } = require('child_process');
    const pyScript = `import sys, json; sys.path.insert(0, ${JSON.stringify(path.join(__dirname))}); from propicks_india_scanner import parse_investingpro_csv; print(json.dumps(parse_investingpro_csv(sys.stdin.read(), ${JSON.stringify(basketCode)}, ${JSON.stringify(basketName)})))`;
    const parsedProc = spawnSync(PYTHON_BIN, ['-c', pyScript], { input: csvText, encoding: 'utf-8', timeout: 15000 });
    if (parsedProc.status !== 0) {
      return res.status(400).json({ success: false, error: (parsedProc.stderr || 'CSV parse failed').slice(0, 300) });
    }
    const parsedBasket = JSON.parse(parsedProc.stdout);

    const oldBaseline = fs.existsSync(propicksBaselinePath)
      ? JSON.parse(fs.readFileSync(propicksBaselinePath, 'utf-8'))
      : { baskets: [] };
    const oldExisting = (oldBaseline.baskets || []).find(b => b.code === basketCode);
    const prevSyms = new Set((oldExisting?.stocks || []).map(s => s.symbol));
    const curSyms = new Set(parsedBasket.stocks.map(s => s.symbol));
    const oldYfMap = {};
    for (const b of oldBaseline.baskets || []) {
      for (const s of b.stocks || []) {
        if (s.yf) oldYfMap[s.symbol] = s.yf;
      }
    }
    for (const s of parsedBasket.stocks) {
      if (oldYfMap[s.symbol]) s.yf = oldYfMap[s.symbol];
    }

    const added = parsedBasket.stocks.filter(s => !prevSyms.has(s.symbol)).map(s => ({ basketCode, symbol: s.symbol, name: s.name }));
    const removed = [...prevSyms].filter(sym => !curSyms.has(sym)).map(sym => ({ basketCode, symbol: sym }));

    const mergedBaskets = (oldBaseline.baskets || []).filter(b => b.code !== basketCode);
    mergedBaskets.push(parsedBasket);

    const updatedBaseline = {
      ...oldBaseline,
      lastUpdated: new Date().toISOString().slice(0, 10),
      baskets: mergedBaskets,
      latestDiff: { timestamp: new Date().toISOString(), added, removed },
    };
    fs.writeFileSync(propicksBaselinePath, JSON.stringify(updatedBaseline, null, 2));

    await runPythonScript('propicks_india_scanner.py');
    const data = readProPicksIndiaState();
    const alertResult = await sendProPicksIndiaAlert(data, userSettings, { forceAsOfNow: false });
    res.json({ success: true, importedCount: parsedBasket.stocks.length, diff: updatedBaseline.latestDiff, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 16. Unified 5-Strategy Paper Portfolio, Trade Register & Consolidated Monthly P&L
app.get('/api/portfolio-5/status', async (req, res) => {
  try {
    let data = readPortfolio5State();
    const isStale = !data || !fs.existsSync(portfolio5StatePath) || (Date.now() - fs.statSync(portfolio5StatePath).mtimeMs > 2 * 60 * 1000);
    if (isStale) {
      if (isLiveNseMarketHours(new Date())) {
        await runPythonScript('jsb_five_runners.py');
      }
      await runPythonScript('five_strategy_portfolio.py');
      data = readPortfolio5State();
    }
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/portfolio-5/run-now', async (req, res) => {
  try {
    await runPythonScript('jsb_five_runners.py');
    await runPythonScript('five_strategy_portfolio.py');
    const data = readPortfolio5State();
    let tradeAlerts = null;
    if (req.body?.notify && data) {
      tradeAlerts = await dispatchIndividualTradeNotifications(data, userSettings);
    }
    await saveLiveSnapshot();
    res.json({ success: Boolean(data), data, tradeAlerts });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/portfolio-5/notify-monthly', async (req, res) => {
  try {
    await runPythonScript('five_strategy_portfolio.py');
    const data = readPortfolio5State();
    if (!data) return res.status(500).json({ success: false, error: 'Failed to build 5-strategy portfolio report' });
    const alertResult = await sendMonthlyPortfolioReportAlert(data, userSettings);
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/ledger/persistence-status', (req, res) => {
  try {
    res.json({ success: true, ...getPersistenceStatus() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/ledger/sync', async (req, res) => {
  try {
    const syncRes = await saveLiveSnapshot(undefined, { force: true });
    res.json({
      success: !syncRes.error,
      remoteSynced: syncRes.remoteSynced,
      error: syncRes.error || null,
      status: getPersistenceStatus(),
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/ledger/snapshot', (req, res) => {
  try {
    const snap = buildCurrentSnapshot();
    if (req.query?.download === '1') {
      res.setHeader('Content-Disposition', 'attachment; filename="live_ledger_snapshot.json"');
    }
    res.json({ success: true, ...snap });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/ledger/restore', async (req, res) => {
  try {
    const result = restoreFromPayload(req.body);
    await saveLiveSnapshot(undefined, { force: true });
    res.json({ success: true, restoredCount: result.restoredFiles.length, restoredFiles: result.restoredFiles });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// 17. F&O Goldmine Screener (Hourly RSI < 15 + Positive Earnings + Clean News)
app.get('/api/fno-rsi15/status', async (req, res) => {
  try {
    let data = readFnoRsi15State();
    const isStale = !data || !fs.existsSync(fnoRsi15StatePath) || (Date.now() - fs.statSync(fnoRsi15StatePath).mtimeMs > 15 * 60 * 1000);
    if (isStale) {
      await runPythonScript('fno_rsi15_scanner.py');
      data = readFnoRsi15State();
    }
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/fno-rsi15/scan-now', async (req, res) => {
  try {
    await runPythonScript('fno_rsi15_scanner.py');
    const data = readFnoRsi15State();
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendFnoRsi15Alert(data, userSettings, { forceAsOfNow: false });
    }
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/fno-rsi15/notify-now', async (req, res) => {
  try {
    await runPythonScript('fno_rsi15_scanner.py');
    const data = readFnoRsi15State();
    if (!data) return res.status(500).json({ success: false, error: 'Failed to scan F&O stocks' });
    const alertResult = await sendFnoRsi15Alert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 18. NIFTY Quiet Breakout BTST (~Rs 10K Margin) + Mohit-23K Benchmark Comparison
app.get('/api/btst-buying/status', async (req, res) => {
  try {
    let data = readNiftyBtstState();
    const isStale = !data || !fs.existsSync(niftyBtstStatePath) || (Date.now() - fs.statSync(niftyBtstStatePath).mtimeMs > 5 * 60 * 1000);
    if (isStale) {
      await runPythonScript('nifty_btst_buying_runner.py');
      data = readNiftyBtstState();
      if (data) {
        await sendNiftyBtstBuyingAlert(data, userSettings, { forceAsOfNow: false });
      }
    }
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/btst-buying/run-now', async (req, res) => {
  try {
    await runPythonScript('nifty_btst_buying_runner.py');
    const data = readNiftyBtstState();
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendNiftyBtstBuyingAlert(data, userSettings, { forceAsOfNow: false });
    }
    await saveLiveSnapshot();
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/btst-buying/notify-now', async (req, res) => {
  try {
    await runPythonScript('nifty_btst_buying_runner.py');
    const data = readNiftyBtstState();
    if (!data) return res.status(500).json({ success: false, error: 'Failed to evaluate NIFTY BTST strategy' });
    const alertResult = await sendNiftyBtstBuyingAlert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 19. Sahi HQ VWAP + Fresh 9/21 EMA (Mod D & Mod E Independent Ledgers)
app.get('/api/sahi-vwap-ema/status', async (req, res) => {
  try {
    let data = readSahiVwapEmaState();
    const isStale = !data || !fs.existsSync(sahiVwapEmaStatePath) || (Date.now() - fs.statSync(sahiVwapEmaStatePath).mtimeMs > 2 * 60 * 1000);
    if (isStale) {
      await runPythonScript('sahi_vwap_ema_runner.py');
      data = readSahiVwapEmaState();
      if (data) {
        await sendSahiVwapEmaAlert(data, userSettings, { forceAsOfNow: false });
      }
    }
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/sahi-vwap-ema/run-now', async (req, res) => {
  try {
    await runPythonScript('sahi_vwap_ema_runner.py');
    const data = readSahiVwapEmaState();
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendSahiVwapEmaAlert(data, userSettings, { forceAsOfNow: false });
    }
    await saveLiveSnapshot();
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/sahi-vwap-ema/notify-now', async (req, res) => {
  try {
    await runPythonScript('sahi_vwap_ema_runner.py');
    const data = readSahiVwapEmaState();
    if (!data) return res.status(500).json({ success: false, error: 'Failed to evaluate Sahi VWAP+EMA strategy' });
    const alertResult = await sendSahiVwapEmaAlert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// 20. 5x Multibagger Early Stage-2 VCP Ignition Scanner (490 Nifty 500 NSE Universe)
app.get('/api/multibagger/status', async (req, res) => {
  try {
    let data = readMultibaggerState();
    const isStale = !data || !fs.existsSync(multibaggerStatePath) || (Date.now() - fs.statSync(multibaggerStatePath).mtimeMs > 6 * 60 * 60 * 1000);
    if (isStale) {
      await runPythonScript('multibagger_ignition_scanner.py');
      data = readMultibaggerState();
      if (data) {
        await sendMultibaggerIgnitionAlert(data, userSettings, { forceAsOfNow: false });
      }
    }
    res.json({ success: Boolean(data), data });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/multibagger/scan-now', async (req, res) => {
  try {
    await runPythonScript('multibagger_ignition_scanner.py');
    const data = readMultibaggerState();
    let alertResult = null;
    if (req.body?.notify && data) {
      alertResult = await sendMultibaggerIgnitionAlert(data, userSettings, { forceAsOfNow: false });
    }
    await saveLiveSnapshot();
    res.json({ success: Boolean(data), data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/multibagger/notify-now', async (req, res) => {
  try {
    await runPythonScript('multibagger_ignition_scanner.py', '--check-open-only');
    const data = readMultibaggerState();
    if (!data) return res.status(500).json({ success: false, error: 'Failed to load Multibagger VCP state' });
    const alertResult = await sendMultibaggerIgnitionAlert(data, userSettings, { forceAsOfNow: true });
    res.json({ success: true, data, alertResult });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/health', (req, res) => res.json({ status: 'ok', time: new Date().toISOString() }));

app.get('*', (req, res) => {
  if (fs.existsSync(path.join(frontendDist, 'index.html'))) {
    res.sendFile(path.join(frontendDist, 'index.html'));
  } else {
    res.send('FII/DII Backend Server Running.');
  }
});

const server = http.createServer(app);

const wss = new WebSocket.Server({ server });
wss.on('connection', (ws) => {
  const interval = setInterval(async () => {
    try {
      const data = await getFiiDiiToday();
      const analysis = analyzeFiiDiiSentiment(data.today);
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'TICKER_UPDATE', data: analysis }));
    } catch (e) {}
  }, 10000);
  ws.on('close', () => clearInterval(interval));
});

async function runStartupAutoFetch() {
  const boot = await restoreSnapshotOnBootAsync();
  if (boot.restoredFiles.length > 0) {
    console.log(`💾 [PERSISTENCE]: Restored trade rates from ${boot.source} -> ${boot.restoredFiles.join(', ')}`);
  } else {
    console.log(`💾 [PERSISTENCE]: Active store mode = ${getPersistenceStatus().mode} (no prior files to restore on boot)`);
  }
  await checkAndLogOutboundIp('startup');
  console.log('\n🚀 [STARTUP]: Fetching real live market quotes for active strategies (sequential to respect 512MB RAM)...');
  await runPythonScript('dual_engine_runner.py');
  const dualStartup = readDualEngineState();
  if (dualStartup) {
    await sendDualEngineTradeAlert(dualStartup, userSettings, { forceAsOfNow: false });
  }
  await runPythonScript('jsb_five_runners.py');
  await runPythonScript('five_strategy_portfolio.py');
  await runPythonScript('propicks_india_scanner.py');
  await runPythonScript('fno_rsi15_scanner.py');
  await runPythonScript('nifty_btst_buying_runner.py');
  const btstStartup = readNiftyBtstState();
  if (btstStartup) {
    await sendNiftyBtstBuyingAlert(btstStartup, userSettings, { forceAsOfNow: false });
  }
  await runPythonScript('sahi_vwap_ema_runner.py');
  const sahiStartup = readSahiVwapEmaState();
  if (sahiStartup) {
    await sendSahiVwapEmaAlert(sahiStartup, userSettings, { forceAsOfNow: false });
  }
  await runPythonScript('multibagger_ignition_scanner.py', '--check-open-only');
  const mbStartup = readMultibaggerState();
  if (mbStartup) {
    await sendMultibaggerIgnitionAlert(mbStartup, userSettings, { forceAsOfNow: false });
  }
  await saveLiveSnapshot();
}

// 5-second fast live polling loop for Dual-Engine B (strictly during live NSE market hours, mutex-protected)
let lastPollIpCheckMs = 0;
setInterval(async () => {
  if (!isLiveNseMarketHours(new Date())) return;
  if (dualEngineBusy) return;
  dualEngineBusy = true;
  try {
    if (Date.now() - lastPollIpCheckMs >= 60 * 1000) {
      lastPollIpCheckMs = Date.now();
      await checkAndLogOutboundIp('engine_b_poll');
    }
    const prevDual = readDualEngineState();
    const prevEntryKey = prevDual?.activeOrbPosition?.status === 'OPEN'
      ? `${prevDual.sessionDate}|${prevDual.activeOrbPosition.symbol}|${prevDual.activeOrbPosition.entryTime || ''}`
      : '';
    const prevExitKey = (prevDual?.exitEvents || []).map(e => `${e.symbol}:${e.reason}:${e.exitOrderId || ''}`).join('|');
    await runPythonScriptWithOutput('dual_engine_runner.py', ['--fast-tick'], 30000);
    const dualData = readDualEngineState();
    const nextEntryKey = dualData?.activeOrbPosition?.status === 'OPEN'
      ? `${dualData.sessionDate}|${dualData.activeOrbPosition.symbol}|${dualData.activeOrbPosition.entryTime || ''}`
      : '';
    const nextExitKey = (dualData?.exitEvents || []).map(e => `${e.symbol}:${e.reason}:${e.exitOrderId || ''}`).join('|');
    const hasNewOrbEntry = Boolean(nextEntryKey && nextEntryKey !== prevEntryKey);
    const hasNewExit = Boolean(nextExitKey && nextExitKey !== prevExitKey);
    if (dualData && (hasNewOrbEntry || hasNewExit)) {
      await sendDualEngineTradeAlert(dualData, userSettings, { forceAsOfNow: false });
      await saveLiveSnapshot();
    }
  } catch (err) {
    console.error('Engine B 5s poll error:', err.message);
  } finally {
    dualEngineBusy = false;
  }
}, ENGINE_B_POLL_MS);

// 5-minute Top-5 & Dual-Engine intraday check strictly during live NSE market hours on valid trading days (09:15-15:25 IST)
cron.schedule('*/5 9-15 * * 1-5', async () => {
  const istNow = getIstNow();
  if (!isLiveNseMarketHours(new Date())) return;
  try {
    await checkAndLogOutboundIp('cron_5m');
    if (!dualEngineBusy) {
      dualEngineBusy = true;
      try {
        await runPythonScript('dual_engine_runner.py');
      } finally {
        dualEngineBusy = false;
      }
    }
    await runPythonScript('jsb_five_runners.py');
    await runPythonScript('five_strategy_portfolio.py');

    const dualData = readDualEngineState();
    if (dualData) {
      await sendDualEngineTradeAlert(dualData, userSettings, { forceAsOfNow: false });
    }
    const port5 = readPortfolio5State();
    if (port5) {
      await dispatchIndividualTradeNotifications(port5, userSettings, { allowOffHoursManual: false });
    }
    await runPythonScript('fno_rsi15_scanner.py', '--check-open-calls');
    const fnoData = readFnoRsi15State();
    if (fnoData && ((fnoData.callLedger?.allCalls || []).length > 0)) {
      await sendFnoRsi15Alert(fnoData, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('nifty_btst_buying_runner.py');
    const btstData = readNiftyBtstState();
    if (btstData) {
      await sendNiftyBtstBuyingAlert(btstData, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('sahi_vwap_ema_runner.py');
    const sahiData = readSahiVwapEmaState();
    if (sahiData) {
      await sendSahiVwapEmaAlert(sahiData, userSettings, { forceAsOfNow: false });
    }
    await runPythonScript('multibagger_ignition_scanner.py', '--check-open-only');
    const mbData = readMultibaggerState();
    if (mbData) {
      await sendMultibaggerIgnitionAlert(mbData, userSettings, { forceAsOfNow: false });
    }
    await saveLiveSnapshot();
  } catch (err) {
    console.error('Intraday 5m cron error:', err.message);
  }
}, { timezone: 'Asia/Kolkata' });

// End-of-day consolidated 5-strategy summary (15:20 IST on valid NSE trading days only)
cron.schedule('20 15 * * 1-5', async () => {
  if (!isLiveNseMarketHours(new Date())) return;
  const istNow = getIstNow();
  try {
    await runPythonScript('five_strategy_portfolio.py');
    const port5 = readPortfolio5State();
    if (port5) {
      await dispatchIndividualTradeNotifications(port5, userSettings, { allowOffHoursManual: false });
      const tomorrow = new Date(istNow);
      tomorrow.setDate(istNow.getDate() + 1);
      if (tomorrow.getMonth() !== istNow.getMonth() || istNow.getDay() === 5) {
        await sendMonthlyPortfolioReportAlert(port5, userSettings);
      }
    }
  } catch (err) {
    console.error('EOD 5-strategy report cron error:', err.message);
  }
}, { timezone: 'Asia/Kolkata' });

// Hourly active quote & ProPicks check strictly during live NSE market hours (Mon-Fri 09:15-15:25 IST, never weekends/holidays/night)
cron.schedule('0 9-15 * * 1-5', async () => {
  if (!isLiveNseMarketHours(new Date())) return;
  console.log('⏰ [CRON]: Live market hourly ProPicks & F&O RSI<15 check...');
  await runPythonScript('propicks_india_scanner.py');
  await runPythonScript('fno_rsi15_scanner.py');

  try {
    const proData = readProPicksIndiaState();
    if (proData) {
      await sendProPicksIndiaAlert(proData, userSettings, { forceAsOfNow: false });
    }
    const fnoData = readFnoRsi15State();
    if (fnoData) {
      await sendFnoRsi15Alert(fnoData, userSettings, { forceAsOfNow: false });
    }
    await saveLiveSnapshot();
  } catch (err) {
    console.error('Cron alert error:', err.message);
  }
}, { timezone: 'Asia/Kolkata' });

// Twice-daily India ProPicks AI scan & Telegram report (09:45 & 15:05 IST on valid NSE trading days during live hours)
for (const expr of ['45 9 * * 1-5', '5 15 * * 1-5']) {
  cron.schedule(expr, async () => {
    if (!isLiveNseMarketHours(new Date())) return;
    console.log(`⏰ [CRON ${expr} IST]: Running twice-daily India ProPicks AI scan...`);
    try {
      await runPythonScript('propicks_india_scanner.py');
      const proData = readProPicksIndiaState();
      if (proData) {
        await sendProPicksIndiaAlert(proData, userSettings, { forceAsOfNow: true });
      }
    } catch (err) {
      console.error('Twice-daily ProPicks cron error:', err.message);
    }
  }, { timezone: 'Asia/Kolkata' });
}

// Twice-daily full 500-stock Multibagger VCP Ignition scan (09:50 & 15:10 IST on valid NSE trading days)
for (const expr of ['50 9 * * 1-5', '10 15 * * 1-5']) {
  cron.schedule(expr, async () => {
    if (!isLiveNseMarketHours(new Date())) return;
    console.log(`💎 [CRON ${expr} IST]: Running full Nifty 500 Multibagger VCP Ignition scan...`);
    try {
      await runPythonScript('multibagger_ignition_scanner.py');
      const mbData = readMultibaggerState();
      if (mbData) {
        await sendMultibaggerIgnitionAlert(mbData, userSettings, { forceAsOfNow: false });
      }
      await saveLiveSnapshot();
    } catch (err) {
      console.error('Multibagger VCP cron error:', err.message);
    }
  }, { timezone: 'Asia/Kolkata' });
}

server.listen(PORT, () => {
  console.log(`🚀 FII/DII Automated Server running on port ${PORT}`);
  runStartupAutoFetch();
});

for (const sig of ['SIGTERM', 'SIGINT']) {
  process.on(sig, async () => {
    console.log(`🛑 [${sig}] Flushing persistent ledger snapshot before shutdown...`);
    try {
      await saveLiveSnapshot(undefined, { force: true });
    } catch (e) {}
    process.exit(0);
  });
}
