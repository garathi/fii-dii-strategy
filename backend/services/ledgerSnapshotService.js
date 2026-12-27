const fs = require('fs');
const path = require('path');

const DEFAULT_BACKEND_DIR = path.resolve(__dirname, '..');
const SNAPSHOT_FILENAME = 'live_ledger_snapshot.json';

const TRACKED_FILES = [
  'ratio_1x2_positions.json',
  'dual_engine_positions.json',
  'jsb1_monthly_positions.json',
  'jsb2_weekly_positions.json',
  'jsb3_nondir_positions.json',
  'jsb4_p1p2_positions.json',
  'jsb5_directional_positions.json',
  'jsb_five_strategy_ledger.json',
  'propicks_swing_positions.json',
  'fno_rsi15_calls.json',
  'nifty_btst_buying_positions.json',
  'ratio_1x2_alert_state.json',
  'dual_engine_alert_state.json',
  'five_strategy_alert_state.json',
  'propicks_alert_state.json',
  'fno_rsi15_alert_state.json',
  'nifty_btst_alert_state.json',
];

function _readJsonSafe(filePath) {
  if (!fs.existsSync(filePath)) return null;
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf-8'));
  } catch (e) {
    return null;
  }
}

function isLedgerDataEmpty(data) {
  if (!data || typeof data !== 'object') return true;
  if ('activePosition' in data || 'activeWeekly' in data || 'activeOrb' in data || 'closedTrades' in data || 'activePositions' in data) {
    return (
      !data.activePosition &&
      !data.activeWeekly &&
      !data.activeOrb &&
      (!Array.isArray(data.activePositions) || data.activePositions.length === 0) &&
      (!Array.isArray(data.closedTrades) || data.closedTrades.length === 0)
    );
  }
  if ('trades' in data) {
    return !Array.isArray(data.trades) || data.trades.length === 0;
  }
  if ('calls' in data) {
    return !Array.isArray(data.calls) || data.calls.length === 0;
  }
  if ('sentKeys' in data) {
    return !Array.isArray(data.sentKeys) || data.sentKeys.length === 0;
  }
  if ('lastStatusKey' in data || 'lastWeeklyKey' in data || 'below15Keys' in data) {
    return (
      !data.lastStatusKey &&
      !data.lastDailyKey &&
      !data.lastWeeklyKey &&
      !data.lastOrbKey &&
      (!Array.isArray(data.below15Keys) || data.below15Keys.length === 0)
    );
  }
  return Object.keys(data).length === 0;
}

function buildCurrentSnapshot(backendDir = DEFAULT_BACKEND_DIR) {
  const files = {};
  for (const name of TRACKED_FILES) {
    const parsed = _readJsonSafe(path.join(backendDir, name));
    if (parsed && !isLedgerDataEmpty(parsed)) {
      files[name] = parsed;
    }
  }
  return {
    updatedAt: new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Kolkata' }) + ' IST',
    files,
  };
}

function saveLiveSnapshotToDisk(backendDir = DEFAULT_BACKEND_DIR) {
  const snap = buildCurrentSnapshot(backendDir);
  const snapPath = path.join(backendDir, SNAPSHOT_FILENAME);
  if (Object.keys(snap.files).length > 0) {
    fs.writeFileSync(snapPath, JSON.stringify(snap, null, 2));
  }
  return snap;
}

function restoreSnapshotOnBoot(backendDir = DEFAULT_BACKEND_DIR) {
  const snapPath = path.join(backendDir, SNAPSHOT_FILENAME);
  const snap = _readJsonSafe(snapPath);
  if (!snap || !snap.files || typeof snap.files !== 'object') {
    return { restoredFiles: [] };
  }
  const restoredFiles = [];
  for (const name of TRACKED_FILES) {
    const saved = snap.files[name];
    if (!saved || isLedgerDataEmpty(saved)) continue;
    const targetPath = path.join(backendDir, name);
    const current = _readJsonSafe(targetPath);
    if (isLedgerDataEmpty(current)) {
      fs.writeFileSync(targetPath, JSON.stringify(saved, null, 2));
      restoredFiles.push(name);
    }
  }
  return { restoredFiles };
}

function restoreFromPayload(payload, backendDir = DEFAULT_BACKEND_DIR) {
  const filesObj = payload?.files && typeof payload.files === 'object' ? payload.files : payload;
  if (!filesObj || typeof filesObj !== 'object') {
    throw new Error('Invalid snapshot payload');
  }
  const restoredFiles = [];
  for (const name of TRACKED_FILES) {
    if (filesObj[name] && typeof filesObj[name] === 'object') {
      fs.writeFileSync(path.join(backendDir, name), JSON.stringify(filesObj[name], null, 2));
      restoredFiles.push(name);
    }
  }
  const saved = saveLiveSnapshotToDisk(backendDir);
  return { restoredFiles, snapshot: saved };
}

module.exports = {
  TRACKED_FILES,
  SNAPSHOT_FILENAME,
  isLedgerDataEmpty,
  buildCurrentSnapshot,
  saveLiveSnapshotToDisk,
  restoreSnapshotOnBoot,
  restoreFromPayload,
};
