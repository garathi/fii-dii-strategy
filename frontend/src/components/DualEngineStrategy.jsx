import React, { useState, useEffect } from 'react';
import { Layers, Bell, RefreshCw, ShieldCheck, Zap, Radio, CheckCircle, AlertTriangle } from 'lucide-react';
import Loader from './Loader';

export default function DualEngineStrategy() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notifying, setNotifying] = useState(false);
  const [notifyToast, setNotifyToast] = useState(null);

  const loadStatus = async (runFresh = false) => {
    setLoading(true);
    try {
      const url = runFresh ? '/api/dual-engine/run-now' : '/api/dual-engine/status';
      const opts = runFresh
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

  const handleNotifyNow = async () => {
    setNotifying(true);
    setNotifyToast(null);
    try {
      const res = await fetch('/api/dual-engine/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.success) {
        if (res.data) setData(res.data);
        const tg = res.alertResult?.telegramSent;
        const dc = res.alertResult?.discordSent;
        setNotifyToast({
          ok: tg || dc,
          text: (tg || dc)
            ? `Trade notification sent (${[tg && 'Telegram', dc && 'Discord'].filter(Boolean).join(' + ')})!`
            : 'Snapshot logged locally (no webhook responded).'
        });
      } else {
        setNotifyToast({ ok: false, text: res.error || 'Failed to send notification.' });
      }
    } catch (e) {
      setNotifyToast({ ok: false, text: e.message });
    } finally {
      setNotifying(false);
    }
  };

  useEffect(() => {
    loadStatus(false);
  }, []);

  if (loading && !data) {
    return <Loader message="Evaluating Dual-Engine Nifty Strategy..." minHeight="420px" />;
  }

  const mkt = data?.market || {};
  const core = data?.corePortfolio || {};
  const wk = data?.engineAWeeklyVrp || {};
  const orb = data?.engineBOrb || {};
  const bench = data?.backtestBenchmark || {};
  const isAngel = data?.feedSource === 'ANGELONE_SMARTAPI';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem', marginBottom: '2rem' }}>
      {/* Header */}
      <div className="glass-panel" style={{ padding: '1.5rem', background: 'linear-gradient(135deg, rgba(16,185,129,0.14), rgba(59,130,246,0.14))', border: '1px solid rgba(16,185,129,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.4rem' }}>
              <Layers size={22} style={{ color: '#34d399' }} />
              <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff' }}>
                Unified Core + Dual-Engine Nifty Options Strategy
              </h2>
            </div>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              Engine A (Weekly VRP Hedged Strangle) + Engine B (Intraday 15m ORB Option Buying) • Benchmark: 30.99% CAGR, Sharpe 2.38, MaxDD 15.58%
            </p>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginTop: '0.75rem', flexWrap: 'wrap' }}>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.75rem', fontWeight: 700,
                background: isAngel ? 'rgba(52,211,153,0.18)' : 'rgba(251,191,36,0.18)',
                color: isAngel ? '#34d399' : '#fbbf24',
                border: `1px solid ${isAngel ? 'rgba(52,211,153,0.4)' : 'rgba(251,191,36,0.4)'}`
              }}>
                <Radio size={13} />
                Feed: {isAngel ? 'Angel One SmartAPI Live' : 'Yahoo 1m Intraday Live'} ({data?.optionPriceSource})
              </span>
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                Session: {data?.sessionDate} • Spot Time: {data?.spotTimestamp || data?.updatedAt}
              </span>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadStatus(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> Re-Evaluate Now
            </button>
            <button className="btn-primary" onClick={handleNotifyNow} disabled={notifying} style={{ background: 'linear-gradient(135deg, #10b981, #059669)' }}>
              <Bell size={15} /> {notifying ? 'Sending...' : 'Send Trade Notification Now'}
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
      </div>

      {/* Market & Core Snapshot Strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '1rem' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>NIFTY 50 Spot</div>
          <div style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff' }}>₹{mkt.niftySpot?.toLocaleString('en-IN')}</div>
        </div>
        <div className="glass-panel" style={{ padding: '1rem' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>India VIX / RV20 / VRP</div>
          <div style={{ fontSize: '1.15rem', fontWeight: 800, color: mkt.vrp >= 1 ? '#34d399' : '#fbbf24' }}>
            {mkt.indiaVix}% / {mkt.rv20}% / {mkt.vrp >= 0 ? `+${mkt.vrp}%` : `${mkt.vrp}%`}
          </div>
        </div>
        <div className="glass-panel" style={{ padding: '1rem' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Next Tuesday Expiry</div>
          <div style={{ fontSize: '1.15rem', fontWeight: 800, color: '#38bdf8' }}>
            {mkt.nextExpiry} {mkt.isExpiryDay ? '(TODAY)' : ''}
          </div>
        </div>
        <div className="glass-panel" style={{ padding: '1rem' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Core (80% Liq / 20% Cash)</div>
          <div style={{ fontSize: '1.1rem', fontWeight: 700, color: '#fff' }}>
            ₹{(core.liquidCollateral / 100000).toFixed(1)}L / ₹{(core.freeCashBuffer / 100000).toFixed(1)}L
          </div>
        </div>
      </div>

      {/* Engine A & Engine B Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '1.5rem' }}>
        {/* Engine A */}
        <div className="glass-panel" style={{ padding: '1.5rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <ShieldCheck size={18} style={{ color: '#38bdf8' }} /> Engine A: Weekly VRP Hedged Strangle
            </h3>
            <span style={{
              fontSize: '0.75rem', fontWeight: 700, padding: '0.2rem 0.6rem', borderRadius: '6px',
              background: wk.vrpQualified ? 'rgba(52,211,153,0.18)' : 'rgba(251,191,36,0.18)',
              color: wk.vrpQualified ? '#34d399' : '#fbbf24'
            }}>
              {wk.status}
            </span>
          </div>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
            Lots: <strong>{wk.lots}</strong> ({core.lotSize} qty/lot) • Est. Net Credit: <strong>{wk.netCreditPts} pts</strong> • Leg SL: <strong>{wk.legStopLossPct}%</strong> • Weekly Max Loss Cap: <strong>₹{wk.maxWeeklyLossCap?.toLocaleString('en-IN')}</strong>
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {(wk.legs || []).map(leg => (
              <div key={leg.order} style={{
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                padding: '0.6rem 0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)',
                border: '1px solid var(--border-color)', fontSize: '0.82rem'
              }}>
                <div>
                  <span style={{ fontWeight: 800, color: leg.action === 'BUY' ? '#38bdf8' : '#f472b6', marginRight: '0.5rem' }}>
                    {leg.order}. {leg.action} ({leg.product})
                  </span>
                  <span style={{ color: '#fff', fontFamily: 'monospace' }}>{leg.symbol}</span>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <span style={{ color: '#fff', fontWeight: 700 }}>qty {leg.qty} @ ₹{leg.ltp}</span>
                  {leg.slPrice && <span style={{ color: '#fbbf24', marginLeft: '0.5rem' }}>(SL ₹{leg.slPrice})</span>}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Engine B */}
        <div className="glass-panel" style={{ padding: '1.5rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Zap size={18} style={{ color: '#fbbf24' }} /> Engine B: Intraday 15m ORB Option Buying
            </h3>
            <span style={{
              fontSize: '0.75rem', fontWeight: 700, padding: '0.2rem 0.6rem', borderRadius: '6px',
              background: orb.direction ? 'rgba(52,211,153,0.18)' : 'rgba(148,163,184,0.18)',
              color: orb.direction ? '#34d399' : '#cbd5e1'
            }}>
              {orb.direction ? `ACTIVE ${orb.direction}` : 'WATCHING'}
            </span>
          </div>
          <p style={{ fontSize: '0.85rem', color: '#fff', fontWeight: 600, marginBottom: '1rem' }}>
            {orb.status}
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem', fontSize: '0.82rem' }}>
            <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ color: 'var(--text-muted)' }}>15m Opening Range (09:15–09:30)</div>
              <div style={{ color: '#fff', fontWeight: 700, marginTop: '0.2rem' }}>
                {orb.orLow ?? 'N/A'} – {orb.orHigh ?? 'N/A'} ({orb.orRange ?? 0} pts)
              </div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ color: 'var(--text-muted)' }}>Option Contract (MIS)</div>
              <div style={{ color: '#38bdf8', fontWeight: 700, marginTop: '0.2rem', fontFamily: 'monospace' }}>
                {orb.symbol || 'Waiting'}
              </div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ color: 'var(--text-muted)' }}>Entry / SL / 1R Trail Spot</div>
              <div style={{ color: '#fff', fontWeight: 700, marginTop: '0.2rem' }}>
                {orb.entrySpot ? `${orb.entrySpot} / ${orb.slSpot} / ${orb.trailTriggerSpot}` : 'Triggered on Breakout'}
              </div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ color: 'var(--text-muted)' }}>Position Size & Option LTP</div>
              <div style={{ color: '#34d399', fontWeight: 700, marginTop: '0.2rem' }}>
                {orb.lots ? `${orb.lots} lots (${orb.qty} qty) @ ₹${orb.ltp}` : '1.5% risk cap'}
              </div>
            </div>
          </div>
          <div style={{ marginTop: '1rem', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            Backtest Benchmark ({bench.period}): {bench.cagrPct}% CAGR | OOS 2024–26: {bench.oos2024_2026CagrPct}% | Cost Model: {bench.costModel}
          </div>
        </div>
      </div>
    </div>
  );
}
