const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { getFiiDiiToday, generateHistoricalData } = require('./services/nseScraper');
const { analyzeFiiDiiSentiment } = require('./services/strategyEngine');
const { runBacktest } = require('./services/backtestEngine');
const { isLiveNseMarketHours } = require('./services/nseCalendar');
const {
  sendDualEngineTradeAlert,
  sendRatio1x2Alert,
  sendFnoRsi15Alert,
  sendNiftyBtstBuyingAlert,
  sendSahiVwapEmaAlert,
  sendMultibaggerIgnitionAlert,
  dispatchIndividualTradeNotifications,
  formatContractHtml,
  buildSingleTradeHtml,
  buildProPicksSwingOpenHtml,
  buildFnoRsi15OpenHtml,
  buildNiftyBtstOpenHtml,
  buildSahiVwapOpenHtml,
  buildMultibaggerOpenHtml,
} = require('./services/alertNotifier');
const {
  restoreSnapshotOnBoot,
  restoreSnapshotOnBootAsync,
  saveLiveSnapshot,
  buildCurrentSnapshot,
  getPersistenceStatus,
} = require('./services/ledgerSnapshotService');

async function testBackendEngine() {
  console.log('--- TESTING FII/DII STRATEGY AUTOMATION ENGINE ---');

  // 1. Test Scraper & Data Generator
  const data = await getFiiDiiToday();
  console.log('✓ Scraper fetched today data:', data.today.date, '| FII Net:', data.today.fii.netValue, '| DII Net:', data.today.dii.netValue);

  // 2. Test Sentiment Scoring & Strategy Generator
  const analysis = analyzeFiiDiiSentiment(data.today);
  console.log('✓ Sentiment Score:', analysis.sentimentScore, '| Sentiment:', analysis.sentiment, '| Strategy:', analysis.recommendedStrategy.name);
  console.log('✓ Risk/Reward:', analysis.recommendedStrategy.riskRewardRatio, '| Action:', analysis.recommendedStrategy.actionAdvice);

  // 3. Test Backtest Simulator
  const history = generateHistoricalData(60);
  const backtest = runBacktest(history, 100000);
  console.log('✓ Backtest 60 Days Result | ROI:', backtest.summary.roiPct + '%', '| Win Rate:', backtest.summary.winRate + '%', '| Trades:', backtest.summary.totalTrades);

  // 4. Test Weekend / Holiday / Off-Hours / Non-Activated Notification Gates
  const sundayIst = new Date('2026-12-13T10:00:00+05:30');
  const holidayIst = new Date('2026-12-25T10:00:00+05:30');
  const mondayAfterClose = new Date('2026-12-14T16:00:00+05:30');
  const mondayLive = new Date('2026-12-14T10:00:00+05:30');

  assert.strictEqual(isLiveNseMarketHours(sundayIst), false);
  assert.strictEqual(isLiveNseMarketHours(holidayIst), false);
  assert.strictEqual(isLiveNseMarketHours(mondayAfterClose), false);
  assert.strictEqual(isLiveNseMarketHours(mondayLive), true);

  const pendingRatio = { position: { status: 'PENDING_NEXT_SESSION', legs: [] }, market: {} };
  const rSun = await sendRatio1x2Alert(pendingRatio, {}, { nowOverride: sundayIst, requireActivated: true });
  assert.strictEqual(rSun.skipped, true);

  const rLivePending = await sendRatio1x2Alert(pendingRatio, {}, { nowOverride: mondayLive, requireActivated: true });
  assert.strictEqual(rLivePending.skipped, true);

  const rDualHol = await sendDualEngineTradeAlert({ market: {}, engineAWeeklyVrp: {}, engineBOrb: {} }, {}, { nowOverride: holidayIst });
  assert.strictEqual(rDualHol.skipped, true);

  // Verify EOD exit alert is NOT silenced at 15:30 IST (within 15:35 EOD exit grace window) while still blocked at 16:00
  const tradeLogsFile = path.join(__dirname, 'trade_logs.json');
  const prevTradeLogs = fs.existsSync(tradeLogsFile) ? fs.readFileSync(tradeLogsFile, 'utf-8') : null;
  try {
    const eodPayload = {
      sessionDate: '2026-12-28',
      feedSource: 'TEST',
      optionPriceSource: 'TEST',
      market: { niftySpot: 25250, indiaVix: 14.0, vrp: 0 },
      engineAWeeklyVrp: { status: 'DISABLED', legs: [] },
      engineBOrb: { status: 'CLOSED', direction: 'PE', symbol: 'NIFTY29DEC2625200PE' },
      exitEvents: [{ symbol: 'NIFTY29DEC2625200PE', reason: 'ORB_EOD_EXIT', qty: 650, entryPrice: 25.0, exitPrice: 20.6, charges: 273.94, netPnl: -3133.94 }],
      pnlSummary: { netRealizedPnl: -3133.94, totalNetPnl: -3133.94 },
    };
    const rEod1530 = await sendDualEngineTradeAlert(eodPayload, {}, { nowOverride: new Date('2026-12-28T15:30:00+05:30') });
    assert.strictEqual(Boolean(rEod1530.skipped), false);
    const rEod1600 = await sendDualEngineTradeAlert(eodPayload, {}, { nowOverride: new Date('2026-12-28T16:00:00+05:30') });
    assert.strictEqual(rEod1600.skipped, true);
  } finally {
    if (prevTradeLogs !== null) fs.writeFileSync(tradeLogsFile, prevTradeLogs);
    else if (fs.existsSync(tradeLogsFile)) fs.rmSync(tradeLogsFile, { force: true });
  }

  const rIndAfter = await dispatchIndividualTradeNotifications({ allTrades: [] }, {}, { nowOverride: mondayAfterClose });
  assert.strictEqual(rIndAfter.skipped, true);

  const rFnoHol = await sendFnoRsi15Alert({ goldmineMatches: [{ symbol: 'WAAREEENER', tier: 'GOLDMINE_WATCH' }], callLedger: { allCalls: [] } }, {}, { nowOverride: holidayIst });
  assert.strictEqual(rFnoHol.skipped, true);

  const rBtstHol = await sendNiftyBtstBuyingAlert({ trades: [{ tradeId: 'BTST-1', status: 'OPEN' }], summary: {} }, {}, { nowOverride: holidayIst });
  assert.strictEqual(rBtstHol.skipped, true);

  const rSahiHol = await sendSahiVwapEmaAlert({ trades: [{ tradeId: 'MOD_D-1', status: 'OPEN' }], summary: { combined: {} } }, {}, { nowOverride: holidayIst });
  assert.strictEqual(rSahiHol.skipped, true);

  const rMbHol = await sendMultibaggerIgnitionAlert({ trades: [{ tradeId: 'MB-KEI-1', status: 'OPEN' }], summary: {} }, {}, { nowOverride: holidayIst });
  assert.strictEqual(rMbHol.skipped, true);
  console.log('✓ Weekend, Holiday, Off-Hours & Live-Activation-Only Notification Gates verified!');

  // 5. Test Spaced Bold Contract Formatting & Strategy #3 Multi-Leg Output
  assert.strictEqual(formatContractHtml('NIFTY15DEC2626200CE'), 'Nifty <b>26200</b> CE (15 Dec)');
  const jsb3Html = buildSingleTradeHtml({
    strategyId: 3,
    strategyName: 'JSB #3 Non-Directional 5-Strike Buffer',
    executionMode: 'PAPER',
    instrument: 'Nifty 26250 CE & Nifty 25650 PE',
    side: 'SELL (4-Leg Non-Directional Iron Condor)',
    entryPrice: 42.5,
    stopLoss: '-Rs 6,000',
    target: '+Rs 4,500',
    riskRewardRatio: '1 : 0.75',
    qty: 130,
    entryTime: '2026-12-14 10:00:00 IST',
    reason: 'Skip 5 ATM strikes',
    legDetails: [
      { order: 1, action: 'SELL', role: 'Short OTM Call', instrument: 'Nifty 26250 CE (15 Dec)', qty: 130, entryPrice: 25.4, currentPrice: 25.4 },
      { order: 2, action: 'SELL', role: 'Short OTM Put', instrument: 'Nifty 25650 PE (15 Dec)', qty: 130, entryPrice: 23.1, currentPrice: 23.1 },
    ],
  }, false);
  assert.ok(jsb3Html.includes('Nifty <b>26250</b> CE (15 Dec)'));
  assert.ok(jsb3Html.includes('Nifty <b>25650</b> PE (15 Dec)'));
  assert.ok(jsb3Html.includes('(2 LEGS'));
  assert.ok(jsb3Html.includes('Strategy #3 — NEW TRADE'));

  const fnoOpenHtml = buildFnoRsi15OpenHtml({
    symbol: 'INFY', entryPrice: 1500, currentPrice: 1525, netPnl: 1450, qty: 66,
    stopLoss: 1474.2, targetPrice: 1552.5, hourlyRsiAtEntry: 13.8, latestHeadline: 'Clean',
  });
  assert.ok(fnoOpenHtml.includes('Rec. Buy:') && fnoOpenHtml.includes('₹1500') && fnoOpenHtml.includes('Current:') && fnoOpenHtml.includes('₹1525') && fnoOpenHtml.includes('+₹1,450'));

  const btstOpenHtml = buildNiftyBtstOpenHtml({
    symbol: 'NIFTY12JAN2725650CE', entryPrice: 114.7, currentPrice: 120.5, netPnl: 310, qty: 65,
    capitalDeployed: 7456, stopLoss: 86.03, targetPrice: 166.31, reason: 'Calm breakout',
  });
  assert.ok(btstOpenHtml.includes('Rec. Buy:') && btstOpenHtml.includes('₹114.7') && btstOpenHtml.includes('Current:') && btstOpenHtml.includes('₹120.5') && btstOpenHtml.includes('+₹310'));

  const sahiOpenHtml = buildSahiVwapOpenHtml({
    strategyCode: 'MOD_E', optType: 'CE', symbol: 'NIFTY05JAN2725500CE',
    buyPrice: 91.2, currentPrice: 105.0, netPnl: 820, qty: 65, buyValue: 5928,
    stopLoss: 72.96, targetPrice: 145.92, reason: 'EMA9 cross',
  });
  assert.ok(sahiOpenHtml.includes('Rec. Buy:') && sahiOpenHtml.includes('₹91.2') && sahiOpenHtml.includes('Current:') && sahiOpenHtml.includes('₹105') && sahiOpenHtml.includes('+₹820'));

  const swingOpenHtml = buildProPicksSwingOpenHtml([
    { symbol: 'BEL', qty: 200, entryPrice: 300, currentPrice: 309, unrealizedNetPnl: 1650, stopLoss: 285, target: 330 },
  ], { realizedNetPnl: 0, openMtmNetPnl: 1650, totalNetPnl: 1650 }, '2026-12-29 11:30 IST');
  assert.ok(swingOpenHtml.includes('Rec. Buy:') && swingOpenHtml.includes('₹300') && swingOpenHtml.includes('Current:') && swingOpenHtml.includes('₹309') && swingOpenHtml.includes('+₹1,650'));

  const mbOpenHtml = buildMultibaggerOpenHtml({
    symbol: 'KEI', entryPrice: 600, currentPrice: 630, netPnl: 4800, qty: 166,
    stopLoss: 492, trailActivateAt: 810, rvol: 3.8, base20Pct: 11.4, volDryRatio: 0.78, rs6mPct: 32.5,
  });
  assert.ok(mbOpenHtml.includes('Rec. Buy:') && mbOpenHtml.includes('₹600') && mbOpenHtml.includes('Current:') && mbOpenHtml.includes('₹630') && mbOpenHtml.includes('+₹4,800'));

  console.log('✓ Spaced Bold Contract Formatting & Strategy #3 Leg Breakdown verified!');

  // 6. Test Snapshot File Persistence Restore (No-DB Recovery)
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ledger-snap-'));
  try {
    fs.writeFileSync(path.join(tmpDir, 'live_ledger_snapshot.json'), JSON.stringify({
      updatedAt: '2026-12-14 11:45:00 IST',
      files: {
        'ratio_1x2_positions.json': { activePosition: { tradeId: 'T1', legs: [{ entryLtp: 102.25 }] }, closedTrades: [] },
        'fno_rsi15_calls.json': { calls: [{ callId: 'FNO-T1', symbol: 'INFY', status: 'OPEN', entryPrice: 1500.0 }] },
        'nifty_btst_buying_positions.json': { trades: [{ tradeId: 'BTST-T1', status: 'OPEN', entryPrice: 152.5 }] },
      },
    }));
    fs.writeFileSync(path.join(tmpDir, 'ratio_1x2_positions.json'), JSON.stringify({ activePosition: null, closedTrades: [] }));
    fs.writeFileSync(path.join(tmpDir, 'fno_rsi15_calls.json'), JSON.stringify({ calls: [] }));
    fs.writeFileSync(path.join(tmpDir, 'nifty_btst_buying_positions.json'), JSON.stringify({ trades: [] }));
    const resBoot = restoreSnapshotOnBoot(tmpDir);
    assert.deepStrictEqual(resBoot.restoredFiles, ['ratio_1x2_positions.json', 'fno_rsi15_calls.json', 'nifty_btst_buying_positions.json']);
    const restored = buildCurrentSnapshot(tmpDir);
    assert.strictEqual(restored.files['ratio_1x2_positions.json'].activePosition.legs[0].entryLtp, 102.25);
    assert.strictEqual(restored.files['fno_rsi15_calls.json'].calls[0].status, 'OPEN');
    assert.strictEqual(restored.files['nifty_btst_buying_positions.json'].trades[0].entryPrice, 152.5);

    // 7. Test Durable Persistent Store sync & restart recovery (newer persistent store overrides stale local disk)
    const persistDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ledger-persist-'));
    const prevPersistEnv = process.env.LEDGER_PERSIST_DIR;
    try {
      process.env.LEDGER_PERSIST_DIR = persistDir;
      assert.strictEqual(getPersistenceStatus(tmpDir).durable, true);
      fs.writeFileSync(path.join(tmpDir, 'nifty_btst_buying_positions.json'), JSON.stringify({
        trades: [{ tradeId: 'BTST-T2', status: 'TARGET_HIT', entryPrice: 150.0, exitPrice: 217.5, netPnl: 4320.0 }],
      }));
      const syncRes = await saveLiveSnapshot(tmpDir, { force: true });
      assert.strictEqual(syncRes.remoteSynced, true);

      // Simulate container restart wiping runtime files & reverting local snapshot to stale old timestamp
      fs.rmSync(path.join(tmpDir, 'nifty_btst_buying_positions.json'), { force: true });
      fs.writeFileSync(path.join(tmpDir, 'live_ledger_snapshot.json'), JSON.stringify({
        updatedAt: '2026-12-14 12:42:32 IST',
        updatedAtMs: 1700000000000,
        files: {
          'nifty_btst_buying_positions.json': { trades: [{ tradeId: 'OLD-STALE', status: 'OPEN', entryPrice: 99.0 }] },
        },
      }));
      const asyncBoot = await restoreSnapshotOnBootAsync(tmpDir);
      assert.strictEqual(asyncBoot.source, 'PERSISTENT_DISK');
      const afterRestart = JSON.parse(fs.readFileSync(path.join(tmpDir, 'nifty_btst_buying_positions.json'), 'utf-8'));
      assert.strictEqual(afterRestart.trades[0].tradeId, 'BTST-T2');
      assert.strictEqual(afterRestart.trades[0].netPnl, 4320.0);
    } finally {
      if (prevPersistEnv === undefined) delete process.env.LEDGER_PERSIST_DIR;
      else process.env.LEDGER_PERSIST_DIR = prevPersistEnv;
      fs.rmSync(persistDir, { recursive: true, force: true });
    }
    console.log('✓ Durable persistent store & cross-restart recovery verified!');
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }

  console.log('\n✅ ALL BACKEND TEST PASSING SUCCESSFULLY!');
}

testBackendEngine().catch(err => {
  console.error('❌ Test failed:', err);
  process.exit(1);
});
