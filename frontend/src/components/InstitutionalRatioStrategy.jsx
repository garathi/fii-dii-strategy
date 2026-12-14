import React, { useState, useEffect } from 'react';
import { ShieldCheck, Calendar, Clock, RefreshCw, AlertTriangle, DollarSign, Bell, Radio, CheckCircle } from 'lucide-react';
import Loader from './Loader';

function formatInr(val) {
  const num = Number(val || 0);
  const sign = num > 0 ? '+' : (num < 0 ? '-' : '');
  return `${sign}₹${Math.abs(num).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function formatSpacedContract(raw) {
  const s = String(raw || '');
  const m = s.match(/^NIFTY(\d{2})([A-Z]{3})\d{2}(\d{4,5})(CE|PE)$/i);
  if (m) {
    const mCap = m[2].charAt(0).toUpperCase() + m[2].slice(1).toLowerCase();
    return (
      <span>
        Nifty <strong style={{ color: '#fff', fontSize: '0.95em' }}>{m[3]}</strong> {m[4].toUpperCase()} ({m[1]} {mCap})
      </span>
    );
  }
  return <span>{s}</span>;
}

export default function InstitutionalRatioStrategy() {
  const [ratioState, setRatioState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);
  const [notifying, setNotifying] = useState(false);
  const [notifyToast, setNotifyToast] = useState(null);

  const fetchStrategyData = (runFresh = false) => {
    setLoading(true);
    setFetchError(null);
    const url = runFresh ? '/api/ratio-1x2/run-now' : '/api/ratio-1x2/status';
    const opts = runFresh
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: false }) }
      : {};
    fetch(url, opts)
      .then(async res => {
        if (!res.ok) throw new Error(`Server returned HTTP ${res.status} (Render may be waking up or redeploying)`);
        return res.json();
      })
      .then(res => {
        if (res.success && res.data) setRatioState(res.data);
        else setFetchError(res.error || '1:2 Ratio state unavailable');
      })
      .catch(err => {
        console.error(err);
        setFetchError(err.message || 'Unable to reach 1:2 Ratio API');
      })
      .finally(() => setLoading(false));
  };

  const handleNotifyNow = async () => {
    setNotifying(true);
    setNotifyToast(null);
    try {
      const res = await fetch('/api/ratio-1x2/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.success) {
        if (res.data) setRatioState(res.data);
        const tg = res.alertResult?.telegramSent;
        const dc = res.alertResult?.discordSent;
        setNotifyToast({
          ok: tg || dc,
          text: (tg || dc)
            ? `Separate 1:2 Ratio Telegram alert sent (${[tg && 'Telegram', dc && 'Discord'].filter(Boolean).join(' + ')})!`
            : '1:2 snapshot evaluated locally (no webhook responded).'
        });
      } else {
        setNotifyToast({ ok: false, text: res.error || 'Failed to send alert.' });
      }
    } catch (e) {
      setNotifyToast({ ok: false, text: e.message });
    } finally {
      setNotifying(false);
    }
  };

  useEffect(() => {
    fetchStrategyData(false);
  }, []);

  if (loading && !ratioState) {
    return <Loader message="Evaluating 1:2 Institutional Ratio Spread & Live Option Chain..." />;
  }

  if (!ratioState) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', border: '1px solid rgba(248,113,113,0.4)' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', marginBottom: '0.75rem' }} />
        <h3 style={{ color: '#fff', fontWeight: 700, marginBottom: '0.4rem' }}>1:2 Institutional Ratio Data Temporarily Unavailable</h3>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1rem' }}>
          {fetchError || 'Backend did not return 1:2 Ratio data yet.'}
        </p>
        <button className="btn-primary" onClick={() => fetchStrategyData(true)}>
          <RefreshCw size={15} /> Retry &amp; Refresh Live Rates
        </button>
      </div>
    );
  }

  const pos = ratioState?.position;
  const mkt = ratioState?.market || {};
  const pnl = ratioState?.pnlSummary || {};
  const isDeployed = pos?.status === 'ACTIVE_DEPLOYED';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem', marginBottom: '2rem' }}>
      {/* Header & Deployment Calendar */}
      <div className="glass-panel" style={{ padding: '1.75rem', background: 'linear-gradient(135deg, rgba(56,189,248,0.12), rgba(37,99,235,0.12))', border: '1px solid rgba(56,189,248,0.3)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--accent-cyan)', fontSize: '0.8rem', fontWeight: 700, textTransform: 'uppercase' }}>
              <ShieldCheck size={18} /> Institutional Hedged Alpha Model
            </div>
            <h2 style={{ fontSize: '1.4rem', fontWeight: 800, color: '#fff', marginTop: '0.35rem' }}>
              1:2 Institutional Ratio Spread + VIX Circuit Strategy
            </h2>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', marginTop: '0.65rem', flexWrap: 'wrap' }}>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.75rem', fontWeight: 700,
                background: isDeployed ? 'rgba(52,211,153,0.18)' : 'rgba(251,191,36,0.18)',
                color: isDeployed ? '#34d399' : '#fbbf24',
                border: `1px solid ${isDeployed ? 'rgba(52,211,153,0.4)' : 'rgba(251,191,36,0.4)'}`
              }}>
                {isDeployed ? 'ACTIVE DEPLOYED (RATE LOCKED)' : 'AWAITING VALID TRADING SESSION'}
              </span>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.75rem', fontWeight: 700,
                background: 'rgba(56,189,248,0.15)', color: '#38bdf8', border: '1px solid rgba(56,189,248,0.35)'
              }}>
                <Radio size={13} /> {ratioState?.feedSource} ({ratioState?.optionPriceSource})
              </span>
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                NIFTY Spot: ₹{mkt.niftySpot?.toLocaleString('en-IN')} • VIX: {mkt.indiaVix}% • {ratioState?.spotTimestamp || ratioState?.updatedAt}
              </span>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => fetchStrategyData(true)} disabled={loading}>
              <RefreshCw size={14} className={loading ? 'spin' : ''} /> Refresh Live Rates
            </button>
            <button className="btn-primary" onClick={handleNotifyNow} disabled={notifying} style={{ background: 'linear-gradient(135deg, #0284c7, #2563eb)' }}>
              <Bell size={14} /> {notifying ? 'Sending...' : 'Send Daily 1:2 Alert Now'}
            </button>
          </div>
        </div>

        {notifyToast && (
          <div style={{
            marginTop: '1rem', padding: '0.65rem 1rem', borderRadius: '8px', fontSize: '0.85rem', fontWeight: 600,
            display: 'flex', alignItems: 'center', gap: '0.5rem',
            background: notifyToast.ok ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.15)',
            border: `1px solid ${notifyToast.ok ? '#34d399' : '#f87171'}`,
            color: notifyToast.ok ? '#34d399' : '#f87171'
          }}>
            {notifyToast.ok ? <CheckCircle size={16} /> : <AlertTriangle size={16} />}
            <span>{notifyToast.text}</span>
          </div>
        )}

        {/* Accurate NSE Trading-Day Schedule Grid */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '0.85rem', marginTop: '1.25rem' }}>
          <div style={{ background: 'rgba(0,0,0,0.3)', padding: '0.85rem', borderRadius: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <Calendar size={13} /> Signal Evaluation Date
            </div>
            <div style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fff', marginTop: '0.2rem' }}>
              {pos?.signalDate || 'N/A'}
            </div>
          </div>

          <div style={{ background: 'rgba(0,0,0,0.3)', padding: '0.85rem', borderRadius: '10px', border: '1px solid rgba(56,189,248,0.25)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--accent-cyan)', display: 'flex', alignItems: 'center', gap: '0.3rem', fontWeight: 700 }}>
              <Clock size={13} /> Valid NSE Deploy Date (Skips Holidays)
            </div>
            <div style={{ fontSize: '0.92rem', fontWeight: 700, color: '#38bdf8', marginTop: '0.2rem' }}>
              {pos?.deploymentDate || 'N/A'}
            </div>
          </div>

          <div style={{ background: 'rgba(0,0,0,0.3)', padding: '0.85rem', borderRadius: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <Calendar size={13} /> Weekly Expiry (Tuesday)
            </div>
            <div style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fbbf24', marginTop: '0.2rem' }}>
              {pos?.expiryDate || 'N/A'}
            </div>
          </div>

          <div style={{ background: 'rgba(0,0,0,0.3)', padding: '0.85rem', borderRadius: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
            <div style={{ fontSize: '0.72rem', color: '#34d399', fontWeight: 700 }}>
              Est. NRML Margin ({pos?.totalLots || ((pos?.lots || 2) * 3)} Lots: {pos?.buyLots || pos?.lots || 2}B + {pos?.sellLots || ((pos?.lots || 2) * 2)}S)
            </div>
            <div className="mono" style={{ fontSize: '0.95rem', fontWeight: 700, color: '#34d399', marginTop: '0.2rem' }}>
              ₹{(pos?.marginRequired || 285000).toLocaleString('en-IN')} ({pos?.totalTradedQty || 390} Total Qty)
            </div>
          </div>
        </div>
      </div>

      {/* Exact Deploy Rate vs Current Live Rate Table */}
      <div className="glass-panel" style={{ padding: '1.75rem' }}>
        <h3 style={{ fontSize: '1.15rem', fontWeight: 700, color: '#fff', marginBottom: '0.4rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <DollarSign size={18} style={{ color: '#38bdf8' }} /> Option Legs: Rate When Deployed vs Current Live Rate
        </h3>
        <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
          {isDeployed
            ? `Entry rates locked at deployment (${pos?.deployedAtIst} @ NIFTY ₹${pos?.entrySpotPrice}). P&L uses exact deployed entry vs live current LTP.`
            : 'Market is currently outside live NSE deployment window (weekend/holiday/after-hours). Entry rates lock ONLY when deployed live — zero previous-day fake profits.'}
        </p>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem', textAlign: 'left' }}>
            <thead>
              <tr style={{ background: 'rgba(255,255,255,0.03)', borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                <th style={{ padding: '0.75rem 1rem' }}>Action</th>
                <th style={{ padding: '0.75rem 1rem' }}>Contract</th>
                <th style={{ padding: '0.75rem 1rem' }}>Qty</th>
                <th style={{ padding: '0.75rem 1rem' }}>Deployed Entry Rate</th>
                <th style={{ padding: '0.75rem 1rem' }}>Current Live LTP</th>
                <th style={{ padding: '0.75rem 1rem' }}>Price Δ</th>
                <th style={{ padding: '0.75rem 1rem' }}>Leg Gross P&amp;L</th>
              </tr>
            </thead>
            <tbody>
              {(pos?.legs || []).map((leg, idx) => {
                const action = leg.action || (leg.type?.startsWith('SELL') ? 'SELL' : 'BUY');
                const hasEntry = leg.entryLtp != null;
                const diff = hasEntry ? (leg.currentLtp - leg.entryLtp) : 0;
                const legPnl = Number(leg.legM2m || 0);
                return (
                  <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                    <td style={{ padding: '0.85rem 1rem' }}>
                      <span className={`badge ${action === 'BUY' ? 'badge-bullish' : 'badge-bearish'}`}>
                        {action}
                      </span>
                    </td>
                    <td className="mono" style={{ padding: '0.85rem 1rem', fontWeight: 600, color: '#cbd5e1' }}>
                      {leg.symbol ? formatSpacedContract(leg.symbol) : (
                        <span>Nifty <strong style={{ color: '#fff' }}>{leg.strike}</strong> {leg.optionType}</span>
                      )}
                    </td>
                    <td className="mono" style={{ padding: '0.85rem 1rem', color: 'var(--text-secondary)' }}>
                      {Math.abs(leg.qty)} Qty
                    </td>
                    <td className="mono" style={{ padding: '0.85rem 1rem', fontWeight: 700, color: hasEntry ? '#fbbf24' : 'var(--text-muted)' }}>
                      {hasEntry ? `₹${Number(leg.entryLtp).toFixed(2)}` : 'Locks at Deploy'}
                    </td>
                    <td className="mono" style={{ padding: '0.85rem 1rem', fontWeight: 700, color: '#38bdf8' }}>
                      ₹{Number(leg.currentLtp || 0).toFixed(2)}
                    </td>
                    <td className="mono" style={{ padding: '0.85rem 1rem', fontWeight: 700, color: !hasEntry ? 'var(--text-muted)' : (legPnl >= 0 ? '#34d399' : '#f87171') }}>
                      {hasEntry ? `${diff >= 0 ? '+' : '-'}₹${Math.abs(diff).toFixed(2)}` : '—'}
                    </td>
                    <td className="mono" style={{ padding: '0.85rem 1rem', fontWeight: 700, color: !hasEntry ? 'var(--text-muted)' : (legPnl >= 0 ? '#34d399' : '#f87171') }}>
                      {hasEntry ? formatInr(legPnl) : '₹0 (Pending)'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Exact M2M & Charges Scorecard */}
      <div className="glass-panel" style={{ padding: '1.75rem', display: 'grid', gridTemplateColumns: '1.3fr 1fr', gap: '1.5rem' }}>
        <div>
          <h3 style={{ fontSize: '1.1rem', fontWeight: 700, color: '#fff', marginBottom: '0.85rem' }}>
            Exact Profit &amp; Loss Ledger (Deployed vs Current Live Rate)
          </h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(145px, 1fr))', gap: '0.75rem' }}>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '0.75rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Open Gross MTM</div>
              <div className="mono" style={{ fontSize: '1rem', fontWeight: 700, color: (pnl.openGrossPnl || 0) >= 0 ? '#34d399' : '#f87171', marginTop: '0.2rem' }}>
                {formatInr(pnl.openGrossPnl)}
              </div>
            </div>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '0.75rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Est. 2026 Charges</div>
              <div className="mono" style={{ fontSize: '1rem', fontWeight: 700, color: '#fbbf24', marginTop: '0.2rem' }}>
                ₹{Number(pnl.openEstimatedCharges || 0).toLocaleString('en-IN')}
              </div>
            </div>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '0.75rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Open Net P&amp;L</div>
              <div className="mono" style={{ fontSize: '1rem', fontWeight: 700, color: (pnl.openNetPnl || 0) >= 0 ? '#34d399' : '#f87171', marginTop: '0.2rem' }}>
                {formatInr(pnl.openNetPnl)}
              </div>
            </div>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '0.75rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Total Net (Realized+Open)</div>
              <div className="mono" style={{ fontSize: '1.05rem', fontWeight: 800, color: (pnl.totalNetPnl || 0) >= 0 ? '#34d399' : '#f87171', marginTop: '0.2rem' }}>
                {formatInr(pnl.totalNetPnl)} ({pnl.roiOnMarginPct ?? 0}%)
              </div>
            </div>
          </div>
        </div>

        <div style={{ background: 'rgba(0,0,0,0.3)', padding: '1rem', borderRadius: '10px', border: '1px solid var(--border-color)' }}>
          <div style={{ fontSize: '0.8rem', fontWeight: 700, color: '#fff', marginBottom: '0.35rem' }}>
            Exit &amp; Risk Rules (Target: +₹{Number(pos?.targetPnl || 0).toLocaleString('en-IN')})
          </div>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', lineHeight: '1.45' }}>
            {pos?.squareOffNotes}
          </p>
        </div>
      </div>
    </div>
  );
}
