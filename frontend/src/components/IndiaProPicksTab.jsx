import React, { useState, useEffect } from 'react';
import { Sparkles, RefreshCw, Bell, AlertTriangle, CheckCircle, TrendingUp, Filter, Upload } from 'lucide-react';
import Loader from './Loader';

export default function IndiaProPicksTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notifying, setNotifying] = useState(false);
  const [toast, setToast] = useState(null);
  const [selectedBasket, setSelectedBasket] = useState('NIFTY20');
  const [signalFilter, setSignalFilter] = useState('STRONG');
  const [showSyncBox, setShowSyncBox] = useState(false);
  const [syncText, setSyncText] = useState('');
  const [syncCode, setSyncCode] = useState('PRO_SCREENER');
  const [syncing, setSyncing] = useState(false);

  const loadData = async (fresh = false) => {
    setLoading(true);
    try {
      const url = fresh ? '/api/propicks-india/scan-now' : '/api/propicks-india/status';
      const opts = fresh
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: false }) }
        : {};
      const res = await fetch(url, opts).then(r => r.json());
      if (res.success && res.data) setData(res.data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const handleNotify = async () => {
    setNotifying(true);
    setToast(null);
    try {
      const res = await fetch('/api/propicks-india/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.success) {
        if (res.data) setData(res.data);
        const sent = res.alertResult?.telegramSent || res.alertResult?.discordSent;
        setToast({ ok: sent, text: sent ? 'India ProPicks -15% & Top Swing Picks alert sent!' : 'Scanned (no webhook responded).' });
      } else {
        setToast({ ok: false, text: res.error || 'Failed to send alert.' });
      }
    } catch (e) {
      setToast({ ok: false, text: e.message });
    } finally {
      setNotifying(false);
    }
  };

  useEffect(() => {
    loadData(false);
  }, []);

  const handleSyncSubmit = async (e) => {
    e.preventDefault();
    if (!syncText.trim()) return;
    setSyncing(true);
    setToast(null);
    try {
      const trimmed = syncText.trim();
      let res;
      if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
        const parsed = JSON.parse(trimmed);
        const baskets = Array.isArray(parsed) ? parsed : (parsed.baskets || [parsed]);
        res = await fetch('/api/propicks-india/update-baskets', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ baskets, mergeByCode: true })
        }).then(r => r.json());
      } else {
        res = await fetch('/api/propicks-india/import-csv', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ csvText: trimmed, basketCode: syncCode, basketName: `InvestingPro Sync (${syncCode})` })
        }).then(r => r.json());
      }
      if (res.success) {
        if (res.data) setData(res.data);
        const addC = res.diff?.added?.length || 0;
        const remC = res.diff?.removed?.length || 0;
        setToast({ ok: true, text: `Synced InvestingPro data! Added: ${addC}, Removed: ${remC}.` });
        setSyncText('');
      } else {
        setToast({ ok: false, text: res.error || 'Sync failed.' });
      }
    } catch (err) {
      setToast({ ok: false, text: err.message });
    } finally {
      setSyncing(false);
    }
  };

  const handleCsvFile = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setSyncText(String(reader.result || ''));
    reader.readAsText(file);
  };

  if (loading && !data) {
    return <Loader message="Scanning 6 India ProPicks AI Baskets with Live Yahoo Technicals..." minHeight="420px" />;
  }

  const below15 = data?.below15PctFlags || [];
  const near15 = data?.near15PctWatch || [];
  const allRanked = data?.allRankedStocks || [];
  const baskets = data?.baskets || [];
  const activeBasket = baskets.find(b => b.code === selectedBasket) || baskets[0];

  const eliteStrong = allRanked.filter(p => p.signal === 'STRONG SWING BUY' && p.shortTermScore >= 75);
  const strongOnly = eliteStrong.length > 0
    ? eliteStrong.slice(0, 5)
    : allRanked.filter(p => p.signal === 'STRONG SWING BUY').slice(0, 5);

  const displayedPicks = signalFilter === 'STRONG' ? strongOnly : allRanked.slice(0, 15);

  const badgeColor = (sig) => {
    if (sig.includes('STRONG SWING BUY') || sig.includes('REVERSAL BUY')) return { bg: 'rgba(52,211,153,0.18)', fg: '#34d399' };
    if (sig.includes('PULLBACK WATCHLIST')) return { bg: 'rgba(56,189,248,0.18)', fg: '#38bdf8' };
    if (sig.includes('FALLING KNIFE') || sig.includes('AVOID')) return { bg: 'rgba(248,113,113,0.18)', fg: '#f87171' };
    return { bg: 'rgba(251,191,36,0.18)', fg: '#fbbf24' };
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem', marginBottom: '2rem' }}>
      {/* Banner */}
      <div className="glass-panel" style={{ padding: '1.5rem', background: 'linear-gradient(135deg, rgba(245,158,11,0.14), rgba(236,72,153,0.14))', border: '1px solid rgba(245,158,11,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.4rem' }}>
              <Sparkles size={22} style={{ color: '#fbbf24' }} />
              <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff' }}>
                India ProPicks AI Monitor &amp; Short-Term Swing Ranker
              </h2>
            </div>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              Tracks 6 India AI Baskets ({data?.totalUniqueStocks} unique stocks) • Multi-Basket Consensus + 20/50 DMA + RSI Scoring • Auto-alerts on ≤ -15% drops &amp; rebalances
            </p>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.4rem' }}>
              Baseline: {data?.baselineDate} • Live Yahoo Matched: {data?.liveYahooMatchedCount}/{data?.totalUniqueStocks} • Updated: {data?.updatedAt}
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => setShowSyncBox(!showSyncBox)}>
              <Upload size={15} /> Sync InvestingPro CSV/JSON
            </button>
            <button className="btn-secondary" onClick={() => loadData(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> Scan Live Prices Now
            </button>
            <button className="btn-primary" onClick={handleNotify} disabled={notifying} style={{ background: 'linear-gradient(135deg, #f59e0b, #d97706)' }}>
              <Bell size={15} /> {notifying ? 'Sending...' : 'Send -15% & Top Picks Alert'}
            </button>
          </div>
        </div>

        {showSyncBox && (
          <form onSubmit={handleSyncSubmit} style={{ marginTop: '1rem', padding: '1rem', borderRadius: '10px', background: 'rgba(0,0,0,0.35)', border: '1px solid var(--border-color)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', flexWrap: 'wrap', gap: '0.5rem' }}>
              <strong style={{ color: '#fff', fontSize: '0.88rem' }}>Upload InvestingPro Screener CSV or Paste Basket JSON (Auto-Diffs Added/Removed + Fair Value/Health)</strong>
              <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                <select value={syncCode} onChange={e => setSyncCode(e.target.value)} style={{ background: '#0f172a', color: '#fff', border: '1px solid var(--border-color)', padding: '0.35rem 0.6rem', borderRadius: '6px', fontSize: '0.78rem' }}>
                  <option value="PRO_SCREENER">PRO_SCREENER (Custom CSV)</option>
                  <option value="NIFTY20">NIFTY20</option>
                  <option value="INB15">INB15</option>
                  <option value="INSG20">INSG20</option>
                  <option value="INMM20">INMM20</option>
                  <option value="INIT15">INIT15</option>
                  <option value="DIVIN15">DIVIN15</option>
                </select>
                <input type="file" accept=".csv,.json,.txt" onChange={handleCsvFile} style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }} />
              </div>
            </div>
            <textarea
              rows={4}
              value={syncText}
              onChange={e => setSyncText(e.target.value)}
              placeholder="Paste CSV exported from InvestingPro (Symbol, Name, Price, Fair Value Upside, Financial Health) or JSON..."
              style={{ width: '100%', background: 'rgba(0,0,0,0.4)', color: '#fff', border: '1px solid var(--border-color)', borderRadius: '8px', padding: '0.6rem', fontSize: '0.78rem', fontFamily: 'monospace' }}
            />
            <div style={{ marginTop: '0.6rem', display: 'flex', justifyContent: 'flex-end' }}>
              <button type="submit" className="btn-primary" disabled={syncing} style={{ padding: '0.45rem 1rem', fontSize: '0.8rem' }}>
                {syncing ? 'Syncing & Diffing...' : 'Sync, Diff & Score Stocks'}
              </button>
            </div>
          </form>
        )}

        {toast && (
          <div style={{
            marginTop: '1rem', padding: '0.65rem 1rem', borderRadius: '8px', fontSize: '0.85rem', fontWeight: 600,
            display: 'flex', alignItems: 'center', gap: '0.5rem',
            background: toast.ok ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.15)',
            border: `1px solid ${toast.ok ? '#34d399' : '#f87171'}`,
            color: toast.ok ? '#34d399' : '#f87171'
          }}>
            {toast.ok ? <CheckCircle size={16} /> : <AlertTriangle size={16} />}
            <span>{toast.text}</span>
          </div>
        )}
      </div>

      {/* <= -15% Flags & Near-Threshold Watch */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '1.5rem' }}>
        <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(248,113,113,0.35)' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#f87171', marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <AlertTriangle size={18} /> Fallen ≥15% Below Recommendation ({below15.length})
          </h3>
          {below15.length === 0 ? (
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>No India AI basket stock is currently down ≥15%.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {below15.map((s, idx) => (
                <div key={`${s.basketCode}-${s.symbol}-${idx}`} style={{ padding: '0.7rem', borderRadius: '8px', background: 'rgba(248,113,113,0.1)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.83rem' }}>
                  <div>
                    <strong style={{ color: '#fff' }}>{s.symbol}</strong> <span style={{ color: 'var(--text-muted)' }}>({s.basketCode})</span>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>{s.name} • Entry ₹{s.entryPrice}</div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontWeight: 800, color: '#f87171' }}>{s.returnFromEntryPct}%</div>
                    <div style={{ fontSize: '0.75rem', color: '#fff' }}>CMP ₹{s.currentPrice}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(251,191,36,0.3)' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fbbf24', marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <AlertTriangle size={18} /> Near -15% Watchlist (-12% to -15%) ({near15.length})
          </h3>
          {near15.length === 0 ? (
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>No stocks currently in the -12% to -15% danger zone.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {near15.map((s, idx) => (
                <div key={`${s.basketCode}-${s.symbol}-${idx}`} style={{ padding: '0.7rem', borderRadius: '8px', background: 'rgba(251,191,36,0.08)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.83rem' }}>
                  <div>
                    <strong style={{ color: '#fff' }}>{s.symbol}</strong> <span style={{ color: 'var(--text-muted)' }}>({s.basketCode})</span>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Entry ₹{s.entryPrice}</div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontWeight: 800, color: '#fbbf24' }}>{s.returnFromEntryPct}%</div>
                    <div style={{ fontSize: '0.75rem', color: '#fff' }}>CMP ₹{s.currentPrice}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Top Short-Term Investment Picks (Compact: Very Strong Only by default) */}
      <div className="glass-panel" style={{ padding: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.85rem', flexWrap: 'wrap', gap: '0.75rem' }}>
          <div>
            <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <TrendingUp size={18} style={{ color: '#34d399' }} /> Top Very Strong Swing Picks (1–6 Week)
            </h3>
            <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
              Filtered to Score ≥ 75 STRONG SWING BUY (above 20 &gt; 50 DMA, healthy RSI, 1:2 Risk-Reward)
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button className={`btn-secondary ${signalFilter === 'STRONG' ? 'btn-primary' : ''}`} onClick={() => setSignalFilter('STRONG')} style={{ padding: '0.35rem 0.75rem', fontSize: '0.78rem' }}>
              <Filter size={13} /> Very Strong ({strongOnly.length})
            </button>
            <button className={`btn-secondary ${signalFilter === 'ALL' ? 'btn-primary' : ''}`} onClick={() => setSignalFilter('ALL')} style={{ padding: '0.35rem 0.75rem', fontSize: '0.78rem' }}>
              Show Top 15
            </button>
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.83rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)', textAlign: 'left' }}>
                <th style={{ padding: '0.55rem' }}>Stock</th>
                <th style={{ padding: '0.55rem' }}>CMP (5D)</th>
                <th style={{ padding: '0.55rem' }}>Score</th>
                <th style={{ padding: '0.55rem' }}>Signal &amp; Setup</th>
                <th style={{ padding: '0.55rem' }}>SL → 1:2 Target</th>
              </tr>
            </thead>
            <tbody>
              {displayedPicks.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ padding: '1rem', color: 'var(--text-muted)', textAlign: 'center' }}>
                    No stock currently qualifies as STRONG SWING BUY (Score ≥ 75). Wait for market pullbacks to reclaim 20 DMA.
                  </td>
                </tr>
              ) : displayedPicks.map(p => {
                const col = badgeColor(p.signal);
                return (
                  <tr key={p.symbol} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                    <td style={{ padding: '0.55rem' }}>
                      <div style={{ fontWeight: 700, color: '#fff' }}>
                        {p.symbol} {p.isNewAdd ? <span style={{ color: '#38bdf8', fontSize: '0.7rem' }}>★NEW</span> : null}
                        <span style={{ color: 'var(--text-muted)', fontWeight: 500, fontSize: '0.72rem', marginLeft: '0.4rem' }}>({p.basketCount}x AI)</span>
                      </div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{p.name}</div>
                    </td>
                    <td style={{ padding: '0.55rem', whiteSpace: 'nowrap' }}>
                      <span style={{ color: '#fff', fontWeight: 700 }}>₹{p.currentPrice}</span>
                      <span style={{ marginLeft: '0.4rem', fontSize: '0.75rem', color: p.ret5dPct >= 0 ? '#34d399' : '#f87171', fontWeight: 600 }}>
                        ({p.ret5dPct >= 0 ? `+${p.ret5dPct}%` : `${p.ret5dPct}%`})
                      </span>
                    </td>
                    <td style={{ padding: '0.55rem', fontWeight: 800, color: '#34d399' }}>{p.shortTermScore}/100</td>
                    <td style={{ padding: '0.55rem' }}>
                      <span style={{ padding: '0.18rem 0.5rem', borderRadius: '5px', background: col.bg, color: col.fg, fontWeight: 700, fontSize: '0.72rem', whiteSpace: 'nowrap' }}>
                        {p.signal}
                      </span>
                      <div style={{ fontSize: '0.71rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                        RSI {p.rsi14}
                        {p.fairValueUpsidePct != null ? ` • FV ${p.fairValueUpsidePct >= 0 ? '+' : ''}${p.fairValueUpsidePct}%` : ''}
                        {p.healthScore != null ? ` • H ${p.healthScore}/5` : ''}
                        {` • ${p.rationale}`}
                      </div>
                    </td>
                    <td style={{ padding: '0.55rem', color: '#fff', whiteSpace: 'nowrap', fontWeight: 700 }}>
                      <span style={{ color: '#f87171' }}>₹{p.stopLoss}</span> → <span style={{ color: '#34d399' }}>₹{p.target}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Basket Explorer: Added / Removed History */}
      <div className="glass-panel" style={{ padding: '1.5rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.75rem' }}>
          <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff' }}>
            India AI Baskets &amp; Rebalance History (Added / Removed)
          </h3>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            {baskets.map(b => (
              <button
                key={b.code}
                className={`btn-secondary ${selectedBasket === b.code ? 'btn-primary' : ''}`}
                onClick={() => setSelectedBasket(b.code)}
                style={{ padding: '0.35rem 0.75rem', fontSize: '0.78rem' }}
              >
                {b.code} ({b.stockCount})
              </button>
            ))}
          </div>
        </div>

        {activeBasket && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1rem' }}>
            <div style={{ padding: '1rem', borderRadius: '10px', background: 'rgba(52,211,153,0.08)', border: '1px solid rgba(52,211,153,0.25)' }}>
              <div style={{ fontWeight: 800, color: '#34d399', marginBottom: '0.5rem', fontSize: '0.9rem' }}>
                + Added on {activeBasket.lastRebalance} ({activeBasket.added.length})
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                {activeBasket.added.map(a => (
                  <span key={a.symbol} style={{ padding: '0.25rem 0.55rem', borderRadius: '6px', background: 'rgba(255,255,255,0.06)', color: '#fff', fontSize: '0.76rem' }}>
                    {a.symbol} (₹{a.entryPrice})
                  </span>
                ))}
              </div>
            </div>
            <div style={{ padding: '1rem', borderRadius: '10px', background: 'rgba(248,113,113,0.08)', border: '1px solid rgba(248,113,113,0.25)' }}>
              <div style={{ fontWeight: 800, color: '#f87171', marginBottom: '0.5rem', fontSize: '0.9rem' }}>
                - Removed on {activeBasket.lastRebalance} ({activeBasket.removed.length})
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                {activeBasket.removed.map(r => (
                  <span key={r.symbol} style={{ padding: '0.25rem 0.55rem', borderRadius: '6px', background: 'rgba(255,255,255,0.06)', color: '#cbd5e1', fontSize: '0.76rem' }}>
                    {r.symbol} ({r.returnPct >= 0 ? `+${r.returnPct}%` : `${r.returnPct}%`})
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
