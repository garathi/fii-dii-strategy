const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const DEFAULT_BACKEND_DIR = path.resolve(__dirname, '..');
const SNAPSHOT_FILENAME = 'live_ledger_snapshot.json';
const UPSTASH_KEY = 'fii_dii:live_ledger_snapshot';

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
  'sahi_vwap_ema_positions.json',
  'multibagger_positions.json',
  'bull_put_positions.json',
  'pullback_mr_positions.json',
  'trade_logs.json',
  'ratio_1x2_alert_state.json',
  'dual_engine_alert_state.json',
  'five_strategy_alert_state.json',
  'propicks_alert_state.json',
  'fno_rsi15_alert_state.json',
  'nifty_btst_alert_state.json',
  'sahi_vwap_ema_alert_state.json',
  'multibagger_alert_state.json',
];

let lastSyncedHash = null;
const persistenceRuntimeState = {
  lastRestoredFrom: null,
  lastRestoredAt: null,
  lastSyncedTo: null,
  lastSyncedAt: null,
  lastError: null,
};

function _readJsonSafe(filePath) {
  if (!filePath || !fs.existsSync(filePath)) return null;
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf-8'));
  } catch (e) {
    return null;
  }
}

function _atomicWriteJson(filePath, payload) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const tmpPath = `${filePath}.tmp`;
  fs.writeFileSync(tmpPath, JSON.stringify(payload, null, 2));
  fs.renameSync(tmpPath, filePath);
}

function _filesHash(filesObj) {
  return crypto.createHash('sha256').update(JSON.stringify(filesObj || {})).digest('hex');
}

function resolvePersistDir() {
  const explicit = (process.env.LEDGER_PERSIST_DIR || '').trim();
  if (explicit) return explicit;
  if (fs.existsSync('/var/data')) {
    try {
      fs.accessSync('/var/data', fs.constants.W_OK);
      return '/var/data/fii-dii-ledger';
    } catch (e) {}
  }
  return null;
}

function getPersistenceConfig() {
  const upstashUrl = (process.env.UPSTASH_REDIS_REST_URL || '').trim().replace(/\/+$/, '');
  const upstashToken = (process.env.UPSTASH_REDIS_REST_TOKEN || '').trim();
  if (upstashUrl && upstashToken) {
    return { mode: 'UPSTASH_REDIS', durable: true, label: 'Upstash Redis REST', url: upstashUrl, token: upstashToken };
  }

  const gistId = (process.env.GITHUB_GIST_ID || '').trim();
  const githubToken = (process.env.GITHUB_TOKEN || '').trim();
  if (gistId && githubToken) {
    return { mode: 'GITHUB_GIST', durable: true, label: `GitHub Gist (${gistId.slice(0, 8)}...)`, gistId, token: githubToken };
  }

  const customUrl = (process.env.PERSIST_SNAPSHOT_URL || '').trim();
  if (customUrl) {
    return {
      mode: 'REMOTE_URL',
      durable: true,
      label: 'Remote JSON Snapshot URL',
      url: customUrl,
      token: (process.env.PERSIST_SNAPSHOT_TOKEN || '').trim(),
    };
  }

  const persistDir = resolvePersistDir();
  if (persistDir) {
    return { mode: 'PERSISTENT_DISK', durable: true, label: `Mounted Disk (${persistDir})`, dir: persistDir };
  }

  return { mode: 'LOCAL_DISK_ONLY', durable: false, label: 'Local Disk Only (Resets on Render Restart)' };
}

function isLedgerDataEmpty(data) {
  if (!data || typeof data !== 'object') return true;
  if (Array.isArray(data)) return data.length === 0;
  if ('activePosition' in data || 'activeWeekly' in data || 'activeOrb' in data || 'closedTrades' in data || 'activePositions' in data || 'openPositions' in data) {
    return (
      !data.activePosition &&
      !data.activeWeekly &&
      !data.activeOrb &&
      (!Array.isArray(data.activePositions) || data.activePositions.length === 0) &&
      (!Array.isArray(data.openPositions) || data.openPositions.length === 0) &&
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
  if ('lastStatusKey' in data || 'lastWeeklyKey' in data || 'below15Keys' in data || 'lastTradeId' in data) {
    return (
      !data.lastStatusKey &&
      !data.lastDailyKey &&
      !data.lastWeeklyKey &&
      !data.lastOrbKey &&
      !data.lastTradeId &&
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
    updatedAtMs: Date.now(),
    files,
  };
}

function _applySnapshotFiles(snap, backendDir = DEFAULT_BACKEND_DIR, { forceOverwrite = false } = {}) {
  if (!snap || !snap.files || typeof snap.files !== 'object') {
    return { restoredFiles: [] };
  }
  const restoredFiles = [];
  for (const name of TRACKED_FILES) {
    const saved = snap.files[name];
    if (!saved || isLedgerDataEmpty(saved)) continue;
    const targetPath = path.join(backendDir, name);
    const current = _readJsonSafe(targetPath);
    if (forceOverwrite || isLedgerDataEmpty(current)) {
      _atomicWriteJson(targetPath, saved);
      restoredFiles.push(name);
    }
  }
  return { restoredFiles };
}

function saveLiveSnapshotToDisk(backendDir = DEFAULT_BACKEND_DIR) {
  const snap = buildCurrentSnapshot(backendDir);
  const snapPath = path.join(backendDir, SNAPSHOT_FILENAME);
  if (Object.keys(snap.files).length > 0) {
    _atomicWriteJson(snapPath, snap);
    const cfg = getPersistenceConfig();
    if (cfg.mode === 'PERSISTENT_DISK') {
      _atomicWriteJson(path.join(cfg.dir, SNAPSHOT_FILENAME), snap);
      persistenceRuntimeState.lastSyncedTo = cfg.mode;
      persistenceRuntimeState.lastSyncedAt = snap.updatedAt;
      persistenceRuntimeState.lastError = null;
    }
  }
  return snap;
}

async function _fetchRemoteSnapshot(cfg) {
  if (cfg.mode === 'UPSTASH_REDIS') {
    const res = await fetch(`${cfg.url}/get/${encodeURIComponent(UPSTASH_KEY)}`, {
      headers: { Authorization: `Bearer ${cfg.token}` },
      signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) throw new Error(`Upstash GET HTTP ${res.status}`);
    const body = await res.json();
    if (!body?.result) return null;
    return typeof body.result === 'string' ? JSON.parse(body.result) : body.result;
  }

  if (cfg.mode === 'GITHUB_GIST') {
    const res = await fetch(`https://api.github.com/gists/${cfg.gistId}`, {
      headers: {
        Authorization: `Bearer ${cfg.token}`,
        Accept: 'application/vnd.github+json',
        'User-Agent': 'fii-dii-strategy-persistence',
      },
      signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) throw new Error(`GitHub Gist GET HTTP ${res.status}`);
    const gist = await res.json();
    const rawContent = gist?.files?.[SNAPSHOT_FILENAME]?.content;
    return rawContent ? JSON.parse(rawContent) : null;
  }

  if (cfg.mode === 'REMOTE_URL') {
    const headers = cfg.token ? { Authorization: `Bearer ${cfg.token}` } : {};
    const res = await fetch(cfg.url, { headers, signal: AbortSignal.timeout(10000) });
    if (!res.ok) throw new Error(`Remote snapshot GET HTTP ${res.status}`);
    const body = await res.json();
    return body?.record && typeof body.record === 'object' ? body.record : body;
  }

  if (cfg.mode === 'PERSISTENT_DISK') {
    return _readJsonSafe(path.join(cfg.dir, SNAPSHOT_FILENAME));
  }

  return null;
}

async function _pushRemoteSnapshot(cfg, snap) {
  if (cfg.mode === 'UPSTASH_REDIS') {
    const res = await fetch(`${cfg.url}/set/${encodeURIComponent(UPSTASH_KEY)}`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${cfg.token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(snap),
      signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) throw new Error(`Upstash SET HTTP ${res.status}`);
    return true;
  }

  if (cfg.mode === 'GITHUB_GIST') {
    const res = await fetch(`https://api.github.com/gists/${cfg.gistId}`, {
      method: 'PATCH',
      headers: {
        Authorization: `Bearer ${cfg.token}`,
        Accept: 'application/vnd.github+json',
        'Content-Type': 'application/json',
        'User-Agent': 'fii-dii-strategy-persistence',
      },
      body: JSON.stringify({
        files: {
          [SNAPSHOT_FILENAME]: {
            content: JSON.stringify(snap, null, 2),
          },
        },
      }),
      signal: AbortSignal.timeout(12000),
    });
    if (!res.ok) throw new Error(`GitHub Gist PATCH HTTP ${res.status}`);
    return true;
  }

  if (cfg.mode === 'REMOTE_URL') {
    const headers = { 'Content-Type': 'application/json' };
    if (cfg.token) headers.Authorization = `Bearer ${cfg.token}`;
    const res = await fetch(cfg.url, {
      method: 'PUT',
      headers,
      body: JSON.stringify(snap),
      signal: AbortSignal.timeout(12000),
    });
    if (!res.ok) throw new Error(`Remote snapshot PUT HTTP ${res.status}`);
    return true;
  }

  if (cfg.mode === 'PERSISTENT_DISK') {
    _atomicWriteJson(path.join(cfg.dir, SNAPSHOT_FILENAME), snap);
    return true;
  }

  return false;
}

async function saveLiveSnapshot(backendDir = DEFAULT_BACKEND_DIR, { force = false } = {}) {
  const snap = saveLiveSnapshotToDisk(backendDir);
  if (Object.keys(snap.files).length === 0) {
    return { snap, remoteSynced: false, reason: 'empty_snapshot' };
  }

  const cfg = getPersistenceConfig();
  if (!cfg.durable) {
    return { snap, remoteSynced: false, mode: cfg.mode };
  }

  const currentHash = _filesHash(snap.files);
  if (!force && currentHash === lastSyncedHash) {
    return { snap, remoteSynced: false, mode: cfg.mode, unchanged: true };
  }

  try {
    await _pushRemoteSnapshot(cfg, snap);
    lastSyncedHash = currentHash;
    persistenceRuntimeState.lastSyncedTo = cfg.mode;
    persistenceRuntimeState.lastSyncedAt = snap.updatedAt;
    persistenceRuntimeState.lastError = null;
    return { snap, remoteSynced: true, mode: cfg.mode };
  } catch (err) {
    persistenceRuntimeState.lastError = err.message;
    console.warn(`⚠️ [PERSISTENCE SYNC ERROR] (${cfg.mode}): ${err.message}`);
    return { snap, remoteSynced: false, mode: cfg.mode, error: err.message };
  }
}

function restoreSnapshotOnBoot(backendDir = DEFAULT_BACKEND_DIR) {
  const cfg = getPersistenceConfig();
  const diskSnap = cfg.mode === 'PERSISTENT_DISK' ? _readJsonSafe(path.join(cfg.dir, SNAPSHOT_FILENAME)) : null;
  const localSnap = _readJsonSafe(path.join(backendDir, SNAPSHOT_FILENAME));
  const snap = (diskSnap && Object.keys(diskSnap.files || {}).length > 0) ? diskSnap : localSnap;
  const res = _applySnapshotFiles(snap, backendDir, { forceOverwrite: Boolean(diskSnap) });
  if (res.restoredFiles.length > 0) {
    persistenceRuntimeState.lastRestoredFrom = diskSnap ? cfg.mode : 'LOCAL_SNAPSHOT_FILE';
    persistenceRuntimeState.lastRestoredAt = new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Kolkata' }) + ' IST';
  }
  return res;
}

async function restoreSnapshotOnBootAsync(backendDir = DEFAULT_BACKEND_DIR) {
  const cfg = getPersistenceConfig();
  let remoteSnap = null;
  if (cfg.durable && cfg.mode !== 'PERSISTENT_DISK') {
    try {
      remoteSnap = await _fetchRemoteSnapshot(cfg);
      persistenceRuntimeState.lastError = null;
    } catch (err) {
      persistenceRuntimeState.lastError = err.message;
      console.warn(`⚠️ [PERSISTENCE RESTORE ERROR] (${cfg.mode}): ${err.message}`);
    }
  } else if (cfg.mode === 'PERSISTENT_DISK') {
    remoteSnap = _readJsonSafe(path.join(cfg.dir, SNAPSHOT_FILENAME));
  }

  const localSnap = _readJsonSafe(path.join(backendDir, SNAPSHOT_FILENAME));
  const localTs = Number(localSnap?.updatedAtMs || 0);
  const remoteTs = Number(remoteSnap?.updatedAtMs || 0);
  const useRemote = Boolean(
    remoteSnap &&
    remoteSnap.files &&
    Object.keys(remoteSnap.files).length > 0 &&
    (remoteTs >= localTs || !localSnap || Object.keys(localSnap.files || {}).length === 0)
  );

  if (useRemote) {
    const res = _applySnapshotFiles(remoteSnap, backendDir, { forceOverwrite: true });
    _atomicWriteJson(path.join(backendDir, SNAPSHOT_FILENAME), remoteSnap);
    lastSyncedHash = _filesHash(remoteSnap.files);
    persistenceRuntimeState.lastRestoredFrom = cfg.mode;
    persistenceRuntimeState.lastRestoredAt = new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Kolkata' }) + ' IST';
    return { ...res, source: cfg.mode };
  }

  const res = _applySnapshotFiles(localSnap, backendDir, { forceOverwrite: false });
  if (res.restoredFiles.length > 0) {
    persistenceRuntimeState.lastRestoredFrom = 'LOCAL_SNAPSHOT_FILE';
    persistenceRuntimeState.lastRestoredAt = new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Kolkata' }) + ' IST';
  }
  return { ...res, source: 'LOCAL_SNAPSHOT_FILE' };
}

function restoreFromPayload(payload, backendDir = DEFAULT_BACKEND_DIR) {
  const filesObj = payload?.files && typeof payload.files === 'object' ? payload.files : payload;
  if (!filesObj || typeof filesObj !== 'object') {
    throw new Error('Invalid snapshot payload');
  }
  const restoredFiles = [];
  for (const name of TRACKED_FILES) {
    if (filesObj[name] && typeof filesObj[name] === 'object') {
      _atomicWriteJson(path.join(backendDir, name), filesObj[name]);
      restoredFiles.push(name);
    }
  }
  const saved = saveLiveSnapshotToDisk(backendDir);
  return { restoredFiles, snapshot: saved };
}

function getPersistenceStatus(backendDir = DEFAULT_BACKEND_DIR) {
  const cfg = getPersistenceConfig();
  const current = buildCurrentSnapshot(backendDir);
  return {
    mode: cfg.mode,
    durable: cfg.durable,
    label: cfg.label,
    trackedFilesCount: TRACKED_FILES.length,
    activeFilesCount: Object.keys(current.files || {}).length,
    activeFiles: Object.keys(current.files || {}),
    snapshotUpdatedAt: current.updatedAt,
    ...persistenceRuntimeState,
  };
}

module.exports = {
  TRACKED_FILES,
  SNAPSHOT_FILENAME,
  isLedgerDataEmpty,
  getPersistenceConfig,
  getPersistenceStatus,
  buildCurrentSnapshot,
  saveLiveSnapshotToDisk,
  saveLiveSnapshot,
  restoreSnapshotOnBoot,
  restoreSnapshotOnBootAsync,
  restoreFromPayload,
};
