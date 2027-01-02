import React, { useState, useEffect } from 'react';
import { Rocket, RefreshCw, Send, ShieldCheck, AlertTriangle, Activity } from 'lucide-react';

export default function MultibaggerTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [notifying, setNotifying] = useState(false);
  const [notice, setNotice] = useState(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/multibagger/status').then(r => r.json());
      if (res.success && res.data) setData(res.data);
    } catch (err) {
      console.error('Error loading Multibagger VCP data:', err);
    }
    setLoading(false);
  };

  useEffect(() => { loadData(); }, []);

  const handleScanNow = async () => {
    setScanning(true);
    setNotice(null);
    try {
      const res = await fetch('/api/multibagger/scan-now', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notify: true }),
      }).then(r => r.json());
      if (res.success && res.data) {
        setData(res.data);
        setNotice(`Scanned ${res.data.downloadedCount || 0} NSE stocks. ${res.alertResult?.sent ? 'Telegram alert sent!' : (res.alertResult?.reason || 'Updated ledger & watchlist.')}`);
      } else {
        setNotice(res.error || 'Scan failed.');
      }
    } catch (e) {
      setNotice(`Scan error: ${e.message}`);
    }
    setScanning(false);
  };

  const handleNotifyNow = async () => {
    setNotifying(true);
    setNotice(null);
    try {
      const res = await fetch('/api/multibagger/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.success && res.data) {
        setData(res.data);
        setNotice(res.alertResult?.sent ? 'Telegram status sent!' : (res.alertResult?.reason || 'Done.'));
      } else {
        setNotice(res.error || 'Notification failed.');
      }
    } catch (e) {
      setNotice(`Notify error: ${e.message}`);
    }
    setNotifying(false);
  };

  if (loading) {
    return (
      <div className="glass-card" style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-secondary)' }}>
        Loading 5x Multibagger Early VCP Ignition Scanner...
      </div>
    );
  }

  const rule = data?.ruleSummary || {};
  const summary = data?.summary || {};
  const trades = data?.trades || [];
  const openTrades = trades.filter(t => t.status === 'OPEN');
  const watchlist = data?.coiledWatchlist || [];
  const fmtSigned = (v) => `${Number(v || 0) >= 0 ? '+' : '-'}₹${Math.abs(Math.round(Number(v || 0))).toLocaleString('en-IN')}`;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      {/* Header */}
      <div className="glass-card" style={{ padding: '1.25rem', borderLeft: '4px solid #f59e0b' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '1.2rem' }}>
              <Rocket size={20} color="#f59e0b" /> 5x Multibagger Pre-Breakout — Early Stage-2 VCP Ignition
            </h2>
            <p style={{ margin: '0.35rem 0 0', fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
              750 Total Market (Nifty 100 + Mid 150 + Small 250 + Micro 250) • Low-Noise ({rule.signalsPerYear || 21.0} signals/yr) • Last updated: {data?.updatedAt || 'N/A'}
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
            <button className="btn-primary" onClick={handleScanNow} disabled={scanning} style={{ padding: '0.55rem 0.9rem', fontSize: '0.85rem' }}>
              <RefreshCw size={15} className={scanning ? 'spin' : ''} /> {scanning ? 'Scanning 750 Stocks...' : 'Scan 750 Total Mkt'}
            </button>
            <button className="btn-secondary" onClick={handleNotifyNow} disabled={notifying} style={{ padding: '0.55rem 0.9rem', fontSize: '0.85rem' }}>
              <Send size={15} /> {notifying ? 'Sending...' : 'Send Telegram Status'}
            </button>
          </div>
        </div>

        {notice && (
          <div style={{ marginTop: '0.8rem', padding: '0.6rem 0.85rem', borderRadius: '8px', background: 'rgba(245, 158, 11, 0.12)', border: '1px solid rgba(245, 158, 11, 0.35)', fontSize: '0.84rem' }}>
            {notice}
          </div>
        )}

        {/* Rule C4 Criteria + Verified 6Y Stats */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.75rem', marginTop: '1rem' }}>
          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(15, 23, 42, 0.45)', border: '1px solid rgba(255,255,255,0.08)' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>6-Yr Verified Backtest ({rule.period || '2021–2026'})</div>
            <div style={{ fontSize: '1.05rem', fontWeight: 700, color: '#34d399', marginTop: '0.2rem' }}>
              PF {rule.profitFactor || 7.63} • WR {rule.winRatePct || 59.5}% • Avg +{rule.avgReturnPct || 38.3}%
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: '0.2rem' }}>
              ROCE {rule.roceOnAvgDeployedPct || 49.6}%/yr • {rule.hits2xPct || 14.5}% Realized 2x+
            </div>
          </div>

          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(15, 23, 42, 0.45)', border: '1px solid rgba(255,255,255,0.08)' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Out-of-Sample Split (Zero Look-Ahead)</div>
            <div style={{ fontSize: '0.9rem', fontWeight: 600, marginTop: '0.2rem' }}>
              2021–23: <span style={{ color: '#34d399' }}>{rule.oos2021_2023?.winRatePct || 66.7}% WR (+{rule.oos2021_2023?.avgReturnPct || 58.3}%)</span>
            </div>
            <div style={{ fontSize: '0.82rem', marginTop: '0.15rem' }}>
              2024–26: <span style={{ color: '#60a5fa' }}>{rule.oos2024_2026?.winRatePct || 50.0}% WR (+{rule.oos2024_2026?.avgReturnPct || 15.5}%)</span>
            </div>
          </div>

          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(15, 23, 42, 0.45)', border: '1px solid rgba(255,255,255,0.08)' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Strict Entry &amp; E3 Exit Mechanism</div>
            <div style={{ fontSize: '0.77rem', lineHeight: 1.45, marginTop: '0.2rem' }}>
              • Entry: Stage-2, DryVol `≤0.92x`, Base `≤15%`, `RS6M ≥+20%`, `RVOL ≥3.3x`, Gain `≥4.5%`<br />
              • Exit (`E3`): `-22%` SL | `+60% → -30%` Trail | `5d &lt; 200 DMA` (after 40 sessions)
            </div>
          </div>
        </div>
      </div>

      {/* Live Paper Scorecard */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.75rem' }}>
        <div className="glass-card" style={{ padding: '0.9rem' }}>
          <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Paper Signals</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{summary.totalTrades ?? 0}</div>
          <div style={{ fontSize: '0.73rem', color: 'var(--text-secondary)' }}>{summary.openTrades ?? 0} open • {summary.closedTrades ?? 0} closed</div>
        </div>
        <div className="glass-card" style={{ padding: '0.9rem' }}>
          <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Win Rate (Closed)</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{summary.winRatePct ?? 0}%</div>
          <div style={{ fontSize: '0.73rem', color: 'var(--text-secondary)' }}>{summary.twoXHits ?? 0} hits ≥2x (+100%)</div>
        </div>
        <div className="glass-card" style={{ padding: '0.9rem' }}>
          <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Realized Net P&amp;L</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 700, color: (summary.realizedNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
            {fmtSigned(summary.realizedNetPnl)}
          </div>
        </div>
        <div className="glass-card" style={{ padding: '0.9rem' }}>
          <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Open Unrealized Net</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 700, color: (summary.unrealizedNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
            {fmtSigned(summary.unrealizedNetPnl)}
          </div>
        </div>
        <div className="glass-card" style={{ padding: '0.9rem' }}>
          <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>Total Net P&amp;L</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 700, color: (summary.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
            {fmtSigned(summary.totalNetPnl)}
          </div>
        </div>
      </div>

      {/* Active Trade Status / Open Trades */}
      {openTrades.length === 0 ? (
        <div className="glass-card" style={{ padding: '1rem 1.25rem', display: 'flex', alignItems: 'center', gap: '0.75rem', border: '1px solid rgba(148, 163, 184, 0.25)' }}>
          <ShieldCheck size={20} color="#60a5fa" />
          <div>
            <div style={{ fontWeight: 700, fontSize: '0.95rem' }}>No Active Trade Right Now</div>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              Strict low-noise mode is active (~21 alerts/yr across 750 Total Market stocks). A real trade only opens on a ≥3.3x RVOL breakout, and exits are tracked automatically (-22% SL, -30% peak trail, or 5d &lt; 200 DMA).
            </div>
          </div>
        </div>
      ) : (
        <div className="glass-card" style={{ padding: '1.1rem' }}>
          <h3 style={{ margin: '0 0 0.75rem', fontSize: '1rem', display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
            <Activity size={17} color="#34d399" /> Open Ignition Trades ({openTrades.length})
          </h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '0.75rem' }}>
            {openTrades.map(t => (
              <div key={t.tradeId} style={{ padding: '0.9rem', borderRadius: '10px', background: 'rgba(15, 23, 42, 0.5)', border: '1px solid rgba(52, 211, 153, 0.35)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 700 }}>
                  <span>{t.symbol} ({t.qty} Qty)</span>
                  <span style={{ color: t.netPnl >= 0 ? '#34d399' : '#f87171' }}>{fmtSigned(t.netPnl)} ({t.returnPct >= 0 ? '+' : ''}{t.returnPct}%)</span>
                </div>
                <div style={{ fontSize: '0.82rem', marginTop: '0.4rem' }}>
                  Rec. Buy: <b>₹{t.entryPrice}</b> → Current: <b>₹{t.currentPrice}</b> (Peak: ₹{t.peakPrice})
                </div>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>
                  SL (-22%): ₹{t.stopLoss} | {t.trailArmed ? `Trail (-30% Peak): ₹${t.trailingStop}` : `Trail Arms (+60%): ₹${t.trailActivateAt}`} | 200DMA: ₹{t.sma200} ({t.belowSma200Streak || 0}/5d)
                </div>
                <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>{t.reason}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Paper Trade Ledger */}
      {trades.length > 0 && (
        <div className="glass-card" style={{ padding: '1.1rem', overflowX: 'auto' }}>
          <h3 style={{ margin: '0 0 0.75rem', fontSize: '1rem' }}>Multibagger Ignition Trade Ledger (₹1L / Trade)</h3>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.1)', textAlign: 'left', color: 'var(--text-secondary)' }}>
                <th style={{ padding: '0.5rem' }}>Symbol</th>
                <th style={{ padding: '0.5rem' }}>Cap</th>
                <th style={{ padding: '0.5rem' }}>Status</th>
                <th style={{ padding: '0.5rem' }}>Rec. Buy</th>
                <th style={{ padding: '0.5rem' }}>Current / Exit</th>
                <th style={{ padding: '0.5rem' }}>Peak</th>
                <th style={{ padding: '0.5rem' }}>SL / Trail / 200DMA</th>
                <th style={{ padding: '0.5rem' }}>Gross</th>
                <th style={{ padding: '0.5rem' }}>Charges</th>
                <th style={{ padding: '0.5rem' }}>Net P&amp;L</th>
              </tr>
            </thead>
            <tbody>
              {trades.map(t => (
                <tr key={t.tradeId} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                  <td style={{ padding: '0.5rem', fontWeight: 700 }}>{t.symbol} <span style={{ fontWeight: 400, color: 'var(--text-secondary)' }}>({t.qty})</span></td>
                  <td style={{ padding: '0.5rem', fontSize: '0.75rem', color: '#fbbf24' }}>{t.capBucket || 'NSE'}</td>
                  <td style={{ padding: '0.5rem' }}>{t.status}</td>
                  <td style={{ padding: '0.5rem' }}>₹{t.entryPrice}</td>
                  <td style={{ padding: '0.5rem' }}>₹{t.status === 'OPEN' ? t.currentPrice : t.exitPrice}</td>
                  <td style={{ padding: '0.5rem' }}>₹{t.peakPrice}</td>
                  <td style={{ padding: '0.5rem' }}>₹{t.trailingStop || t.stopLoss} / ₹{t.sma200 || '-'}</td>
                  <td style={{ padding: '0.5rem' }}>{fmtSigned(t.grossPnl)}</td>
                  <td style={{ padding: '0.5rem' }}>₹{t.charges}</td>
                  <td style={{ padding: '0.5rem', fontWeight: 700, color: t.netPnl >= 0 ? '#34d399' : '#f87171' }}>
                    {fmtSigned(t.netPnl)} ({t.returnPct >= 0 ? '+' : ''}{t.returnPct}%)
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Coiled Watchlist (Informational Only) */}
      <div className="glass-card" style={{ padding: '1.1rem', overflowX: 'auto' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.65rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <h3 style={{ margin: 0, fontSize: '1rem', display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
            <AlertTriangle size={16} color="#fbbf24" /> Coiled Pre-Breakout Watchlist ({watchlist.length} — Wait for RVOL ≥ 3.0x Breakout, NOT Active Trades)
          </h3>
        </div>
        {watchlist.length === 0 ? (
          <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>No coiled Stage-2 bases within 5% of 120d high right now.</div>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.1)', textAlign: 'left', color: 'var(--text-secondary)' }}>
                <th style={{ padding: '0.5rem' }}>Symbol</th>
                <th style={{ padding: '0.5rem' }}>Cap</th>
                <th style={{ padding: '0.5rem' }}>CMP</th>
                <th style={{ padding: '0.5rem' }}>120d Breakout Level</th>
                <th style={{ padding: '0.5rem' }}>Dist to Breakout</th>
                <th style={{ padding: '0.5rem' }}>Base20 Range</th>
                <th style={{ padding: '0.5rem' }}>DryVol Ratio</th>
                <th style={{ padding: '0.5rem' }}>RS 6M vs Nifty</th>
                <th style={{ padding: '0.5rem' }}>Ext vs 200 DMA</th>
              </tr>
            </thead>
            <tbody>
              {watchlist.map(w => (
                <tr key={w.symbol} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                  <td style={{ padding: '0.5rem', fontWeight: 700 }}>{w.symbol}</td>
                  <td style={{ padding: '0.5rem', fontSize: '0.75rem', color: '#fbbf24' }}>{w.capBucket || 'NSE'}</td>
                  <td style={{ padding: '0.5rem' }}>₹{w.price}</td>
                  <td style={{ padding: '0.5rem' }}>₹{w.h120Trigger}</td>
                  <td style={{ padding: '0.5rem', color: w.distTo120HighPct >= 0 ? '#34d399' : '#fbbf24' }}>{w.distTo120HighPct >= 0 ? '+' : ''}{w.distTo120HighPct}%</td>
                  <td style={{ padding: '0.5rem' }}>{w.base20Pct}%</td>
                  <td style={{ padding: '0.5rem' }}>{w.volDryRatio}x</td>
                  <td style={{ padding: '0.5rem', color: '#34d399' }}>+{w.rs6mPct}%</td>
                  <td style={{ padding: '0.5rem' }}>{w.extSma200}x</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
