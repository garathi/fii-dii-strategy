import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Layers, Bell, RefreshCw, ShieldCheck, Zap, Radio, CheckCircle, AlertTriangle, TrendingUp, Clock, Lock, XCircle } from 'lucide-react';
import Loader from './Loader';
import OptionLegCard, { formatInr } from './OptionLegCard';

const AUTO_REFRESH_MS = 5000;

export default function DualEngineStrategy() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notifying, setNotifying] = useState(false);
  const [closingOrb, setClosingOrb] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [lastRefreshedAt, setLastRefreshedAt] = useState(null);
  const [outboundIp, setOutboundIp] = useState(null);
  const [checkingIp, setCheckingIp] = useState(false);
  const [notifyToast, setNotifyToast] = useState(null);
  const isFetchingRef = useRef(false);

  const loadStatus = useCallback(async (runFresh = false, silent = false) => {
    if (silent && isFetchingRef.current) return;
    isFetchingRef.current = true;
    if (!silent) setLoading(true);
    try {
      const url = runFresh ? '/api/dual-engine/run-now' : '/api/dual-engine/status';
      const opts = runFresh
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: false }) }
        : {};
      const res = await fetch(url, opts).then(r => r.json());
      if (res.success && res.data) {
        setData(res.data);
        setLastRefreshedAt(new Date().toLocaleTimeString('en-IN', { hour12: false }));
      }
      if (res.outboundIp) setOutboundIp(res.outboundIp);
    } catch (e) {
      if (!silent) console.error(e);
    } finally {
      isFetchingRef.current = false;
      if (!silent) setLoading(false);
    }
  }, []);

  const handleCheckOutboundIp = async () => {
    setCheckingIp(true);
    try {
      const res = await fetch('/api/system/outbound-ip').then(r => r.json());
      if (res.outboundIpv4) {
        setOutboundIp({
          outboundIpv4: res.outboundIpv4,
          source: res.source,
          checkedAt: res.checkedAt,
          seenIpsThisBoot: res.seenIpsThisBoot || [],
          distinctCount: res.distinctCount || 1,
          isStaticWarning: res.isStaticWarning,
        });
        setNotifyToast({
          ok: (res.distinctCount || 1) === 1,
          text: `Outbound IPv4: ${res.outboundIpv4} | Distinct IPs seen this boot: ${res.distinctCount || 1} (${(res.seenIpsThisBoot || []).join(', ')})`,
        });
      } else {
        setNotifyToast({ ok: false, text: res.error || 'Could not detect outbound IPv4.' });
      }
    } catch (e) {
      setNotifyToast({ ok: false, text: e.message });
    } finally {
      setCheckingIp(false);
    }
  };

  const handleCloseOrbByHuman = async () => {
    const active = data?.activeOrbPosition;
    const isOpen = active?.status === 'OPEN';
    const confirmMsg = isOpen
      ? `Close ${active.symbol} (${active.qty} qty) NOW and LOCK Engine B for the rest of today so it will NOT buy again?`
      : 'No open Engine B position right now. Lock Engine B for the rest of today so it will NOT buy?';
    if (!window.confirm(confirmMsg)) return;

    setClosingOrb(true);
    setNotifyToast(null);
    try {
      const res = await fetch('/api/dual-engine/orb/close', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: 'DASHBOARD' }),
      }).then(r => r.json());
      if (res.data) setData(res.data);
      setLastRefreshedAt(new Date().toLocaleTimeString('en-IN', { hour12: false }));
      if (res.success) {
        setNotifyToast({
          ok: true,
          text: res.message || 'Engine B closed and locked for today (no re-entry).',
        });
      } else {
        setNotifyToast({
          ok: false,
          text: res.error || 'Failed to close Engine B position.',
        });
      }
    } catch (e) {
      setNotifyToast({ ok: false, text: e.message });
    } finally {
      setClosingOrb(false);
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
            ? `Trade & P&L notification sent (${[tg && 'Telegram', dc && 'Discord'].filter(Boolean).join(' + ')})!`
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
    loadStatus(false, false);
  }, [loadStatus]);

  // Auto-refresh every 5 seconds
  useEffect(() => {
    if (!autoRefresh) return undefined;
    const timer = setInterval(() => {
      loadStatus(false, true);
    }, AUTO_REFRESH_MS);
    return () => clearInterval(timer);
  }, [autoRefresh, loadStatus]);

  if (loading && !data) {
    return <Loader message="Evaluating Dual-Engine Nifty Strategy..." minHeight="420px" />;
  }

  const mkt = data?.market || {};
  const core = data?.corePortfolio || {};
  const wk = data?.engineAWeeklyVrp || {};
  const orb = data?.engineBOrb || {};
  const orbCfg = data?.engineBConfig || {};
  const pnl = data?.pnlSummary || {};
  const activeWk = data?.activeWeeklyPosition;
  const activeOrb = data?.activeOrbPosition;
  const closedTrades = data?.closedTradesHistory || [];
  const bench = data?.backtestBenchmark || {};
  const engineADisabled = orbCfg.enableEngineA === false;
  const orbLockedToday = Boolean(orbCfg.lockedForDay || activeOrb?.lockedForDay);
  const isUpstox = data?.feedSource === 'UPSTOX_API_V2_LIVE';
  const isNse = data?.feedSource === 'NSE_LIVE_OPTION_CHAIN';
  const isAngel = data?.feedSource === 'ANGELONE_SMARTAPI';
  const feedLabel = isUpstox
    ? 'Upstox Analytics Live (Read-Only Rates)'
    : isAngel
      ? 'Angel One SmartAPI Live'
      : isNse
        ? 'NSE Live Option Chain'
        : 'Yahoo 1m Intraday Live';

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
                background: (isUpstox || isAngel || isNse) ? 'rgba(52,211,153,0.18)' : 'rgba(56,189,248,0.18)',
                color: (isUpstox || isAngel || isNse) ? '#34d399' : '#38bdf8',
                border: `1px solid ${(isUpstox || isAngel || isNse) ? 'rgba(52,211,153,0.4)' : 'rgba(56,189,248,0.4)'}`
              }}>
                <Radio size={13} />
                Feed: {feedLabel} ({data?.optionPriceSource})
              </span>
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                Session: {data?.sessionDate} • Spot Time: {data?.spotTimestamp || data?.updatedAt}
                {lastRefreshedAt ? ` • UI Refreshed: ${lastRefreshedAt}` : ''}
              </span>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.72rem', fontWeight: 700,
                background: orbCfg.executionMode === 'LIVE' ? 'rgba(248,113,113,0.18)' : 'rgba(251,191,36,0.18)',
                color: orbCfg.executionMode === 'LIVE' ? '#f87171' : '#fbbf24',
                border: `1px solid ${orbCfg.executionMode === 'LIVE' ? 'rgba(248,113,113,0.4)' : 'rgba(251,191,36,0.4)'}`
              }}>
                Engine B: {orbCfg.executionMode || 'PAPER'} • Max ₹{Number(orbCfg.maxCapitalPerTrade || 18000).toLocaleString('en-IN')}
              </span>
              <button
                onClick={handleCheckOutboundIp}
                disabled={checkingIp}
                title="Click to check live server outbound IPv4 right now"
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                  padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.72rem', fontWeight: 700,
                  cursor: checkingIp ? 'wait' : 'pointer',
                  background: (outboundIp?.distinctCount || 0) > 1 ? 'rgba(248,113,113,0.2)' : 'rgba(56,189,248,0.16)',
                  color: (outboundIp?.distinctCount || 0) > 1 ? '#f87171' : '#7dd3fc',
                  border: `1px solid ${(outboundIp?.distinctCount || 0) > 1 ? 'rgba(248,113,113,0.5)' : 'rgba(56,189,248,0.4)'}`
                }}
              >
                <Radio size={12} />
                {checkingIp
                  ? 'Checking IP...'
                  : `Outbound IP: ${outboundIp?.outboundIpv4 || 'Check Now'}${outboundIp?.distinctCount ? ` (${outboundIp.distinctCount} seen)` : ''}`}
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <button
              className="btn-secondary"
              onClick={() => setAutoRefresh(v => !v)}
              style={{
                borderColor: autoRefresh ? 'rgba(52,211,153,0.5)' : 'rgba(148,163,184,0.35)',
                color: autoRefresh ? '#34d399' : '#cbd5e1',
              }}
            >
              <Radio size={14} /> {autoRefresh ? '5s Live Refresh: ON' : '5s Live Refresh: PAUSED'}
            </button>
            <button className="btn-secondary" onClick={() => loadStatus(true, false)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> Re-Evaluate Now
            </button>
            <button className="btn-primary" onClick={handleNotifyNow} disabled={notifying} style={{ background: 'linear-gradient(135deg, #10b981, #059669)' }}>
              <Bell size={15} /> {notifying ? 'Sending...' : 'Send Trade & P&L Alert'}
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

      {/* Profit & Loss Scorecard */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(56,189,248,0.28)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.9rem' }}>
          <TrendingUp size={18} style={{ color: '#34d399' }} />
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff' }}>Live Profit & Loss Scorecard</h3>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.9rem' }}>
          <div style={{ padding: '0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>Total Net P&amp;L (Realized + Open)</div>
            <div style={{ fontSize: '1.25rem', fontWeight: 800, color: (pnl.totalNetPnl || 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(pnl.totalNetPnl)} ({pnl.roiPct ?? 0}%)
            </div>
          </div>
          <div style={{ padding: '0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>Realized Net P&amp;L</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700, color: (pnl.netRealizedPnl || 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(pnl.netRealizedPnl)}
            </div>
          </div>
          <div style={{ padding: '0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>Live Open MTM P&amp;L</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700, color: (pnl.openUnrealizedPnl || 0) >= 0 ? '#38bdf8' : '#fbbf24' }}>
              {formatInr(pnl.openUnrealizedPnl)}
            </div>
          </div>
          <div style={{ padding: '0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>Closed Trades / Win Rate</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700, color: '#fff' }}>
              {pnl.totalClosedTrades ?? 0} trades ({pnl.winRatePct ?? 0}%)
            </div>
          </div>
          <div style={{ padding: '0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>Est. 2026 Charges Deducted</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700, color: '#fbbf24' }}>
              ₹{Number(pnl.totalEstimatedCharges || 0).toLocaleString('en-IN')}
            </div>
          </div>
        </div>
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
              background: engineADisabled ? 'rgba(148,163,184,0.18)' : (activeWk ? 'rgba(52,211,153,0.18)' : (wk.vrpQualified ? 'rgba(52,211,153,0.18)' : 'rgba(251,191,36,0.18)')),
              color: engineADisabled ? '#cbd5e1' : ((activeWk || wk.vrpQualified) ? '#34d399' : '#fbbf24')
            }}>
              {engineADisabled ? 'DISABLED (ENGINE B ONLY)' : (activeWk ? `LIVE POSITION (${formatInr(activeWk.totalPnl)})` : wk.status)}
            </span>
          </div>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '0.75rem' }}>
            Lots: <strong>{wk.lots}</strong> ({core.lotSize} qty/lot) • Est. Net Credit: <strong>{wk.netCreditPts} pts</strong> • Leg SL: <strong>{wk.legStopLossPct}%</strong> • Weekly Max Loss Cap: <strong>₹{wk.maxWeeklyLossCap?.toLocaleString('en-IN')}</strong>
          </p>
          <div style={{ padding: '0.65rem 0.85rem', borderRadius: '8px', background: 'rgba(251,191,36,0.1)', border: '1px solid rgba(251,191,36,0.3)', color: '#fde68a', fontSize: '0.78rem', marginBottom: '1rem', display: 'flex', gap: '0.45rem', alignItems: 'flex-start' }}>
            <Clock size={15} style={{ flexShrink: 0, marginTop: '2px' }} />
            <div><strong>When to Exit:</strong> {wk.exitGuidance}</div>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '0.65rem' }}>
            {(activeWk?.legs || wk.legs || []).map(leg => (
              <OptionLegCard
                key={leg.order}
                action={leg.action}
                instrument={leg.symbol}
                qty={leg.qty}
                entryRate={activeWk ? (leg.entryLtp ?? leg.ltp) : leg.ltp}
                currentRate={leg.currentLtp ?? leg.ltp}
              />
            ))}
          </div>
        </div>

        {/* Engine B */}
        <div className="glass-panel" style={{ padding: '1.5rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.5rem' }}>
            <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Zap size={18} style={{ color: '#fbbf24' }} /> Engine B: Intraday 15m ORB Option Buying
            </h3>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
              <span style={{
                fontSize: '0.75rem', fontWeight: 700, padding: '0.2rem 0.6rem', borderRadius: '6px',
                display: 'inline-flex', alignItems: 'center', gap: '0.3rem',
                background: activeOrb?.status === 'OPEN'
                  ? 'rgba(52,211,153,0.18)'
                  : (orbLockedToday ? 'rgba(248,113,113,0.18)' : (orb.direction ? 'rgba(56,189,248,0.18)' : 'rgba(148,163,184,0.18)')),
                color: activeOrb?.status === 'OPEN'
                  ? '#34d399'
                  : (orbLockedToday ? '#f87171' : (orb.direction ? '#38bdf8' : '#cbd5e1'))
              }}>
                {orbLockedToday && activeOrb?.status !== 'OPEN' && <Lock size={12} />}
                {activeOrb?.status === 'OPEN'
                  ? `OPEN (${formatInr(activeOrb.unrealizedPnl)})`
                  : (orbLockedToday
                    ? `LOCKED TODAY (${orbCfg.closeSource || activeOrb?.closeSource || 'CLOSED'})`
                    : (orb.direction ? `TRIGGERED ${orb.direction}` : 'WATCHING'))}
              </span>
              {(!orbLockedToday || activeOrb?.status === 'OPEN') && (
                <button
                  onClick={handleCloseOrbByHuman}
                  disabled={closingOrb}
                  style={{
                    display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                    padding: '0.35rem 0.75rem', borderRadius: '7px', fontSize: '0.75rem', fontWeight: 700,
                    cursor: closingOrb ? 'not-allowed' : 'pointer',
                    background: activeOrb?.status === 'OPEN' ? 'rgba(239,68,68,0.9)' : 'rgba(248,113,113,0.18)',
                    border: '1px solid rgba(248,113,113,0.65)',
                    color: activeOrb?.status === 'OPEN' ? '#fff' : '#fca5a5',
                  }}
                >
                  {activeOrb?.status === 'OPEN' ? <XCircle size={14} /> : <Lock size={13} />}
                  {closingOrb
                    ? 'Closing...'
                    : (activeOrb?.status === 'OPEN' ? 'Close & Lock Today' : 'Lock Today (No Buy)')}
                </button>
              )}
            </div>
          </div>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '0.6rem' }}>
            Budget: <strong>₹{Number(orbCfg.maxCapitalPerTrade || 18000).toLocaleString('en-IN')}</strong> (amount-based) •
            Lot Size: <strong>{orbCfg.lotSize || core.lotSize || 65}</strong> •
            Lots: <strong>{activeOrb?.lots ?? orb.lots ?? 0}</strong> ({activeOrb?.qty ?? orb.qty ?? 0} qty) •
            Deployed: <strong>₹{Number(activeOrb?.capitalDeployed ?? orb.capitalDeployed ?? 0).toLocaleString('en-IN')}</strong> •
            Tag: <code style={{ color: '#93c5fd' }}>{orbCfg.orderTag || 'DE_ORB_B'}</code>
          </p>
          {orbCfg.sizingNote && (
            <p style={{ fontSize: '0.76rem', color: '#94a3b8', marginBottom: '0.65rem' }}>
              Sizing: {orbCfg.sizingNote}
            </p>
          )}
          <p style={{ fontSize: '0.85rem', color: '#fff', fontWeight: 600, marginBottom: '0.75rem' }}>
            {orb.status}
          </p>
          <div style={{ padding: '0.65rem 0.85rem', borderRadius: '8px', background: 'rgba(56,189,248,0.1)', border: '1px solid rgba(56,189,248,0.3)', color: '#bae6fd', fontSize: '0.78rem', marginBottom: '1rem', display: 'flex', gap: '0.45rem', alignItems: 'flex-start' }}>
            <Clock size={15} style={{ flexShrink: 0, marginTop: '2px' }} />
            <div><strong>When to Exit:</strong> {orb.exitGuidance}</div>
          </div>
          {(activeOrb?.symbol || orb.direction) && (
            <div style={{ marginBottom: '0.85rem' }}>
              <OptionLegCard
                action="BUY"
                instrument={activeOrb?.symbol || orb.symbol}
                qty={activeOrb?.qty || orb.qty || 0}
                entryRate={activeOrb?.entryLtp ?? activeOrb?.entryPrice ?? orb.ltp}
                currentRate={activeOrb?.currentLtp ?? orb.ltp}
                explicitPnl={activeOrb?.unrealizedPnl}
              />
            </div>
          )}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem', fontSize: '0.82rem' }}>
            <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ color: 'var(--text-muted)' }}>15m Opening Range (09:15–09:30)</div>
              <div style={{ color: '#fff', fontWeight: 700, marginTop: '0.2rem' }}>
                {orb.orLow ?? 'N/A'} – {orb.orHigh ?? 'N/A'} ({orb.orRange ?? 0} pts)
              </div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ color: 'var(--text-muted)' }}>Entry / SL / 1R Trail Spot</div>
              <div style={{ color: '#fff', fontWeight: 700, marginTop: '0.2rem' }}>
                {(activeOrb?.entrySpot || orb.entrySpot)
                  ? `${activeOrb?.entrySpot ?? orb.entrySpot} / ${activeOrb?.slSpot ?? orb.slSpot} / ${activeOrb?.trailTriggerSpot ?? orb.trailTriggerSpot}`
                  : 'Triggered on Breakout'}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Closed Trades & P&L Ledger */}
      <div className="glass-panel" style={{ padding: '1.5rem' }}>
        <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', marginBottom: '1rem' }}>
          Closed Trades &amp; P&amp;L History ({closedTrades.length})
        </h3>
        {closedTrades.length === 0 ? (
          <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
            No closed Dual-Engine trades recorded yet. As Weekly Strangle legs or 15m ORB trades hit SL, trailing targets, or 15:15 IST exits, every trade&apos;s entry, exit, charges, and net P&amp;L will appear here automatically.
          </p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)', textAlign: 'left' }}>
                  <th style={{ padding: '0.6rem' }}>Exit Time</th>
                  <th style={{ padding: '0.6rem' }}>Engine</th>
                  <th style={{ padding: '0.6rem' }}>Contract</th>
                  <th style={{ padding: '0.6rem' }}>Qty</th>
                  <th style={{ padding: '0.6rem' }}>Entry → Exit</th>
                  <th style={{ padding: '0.6rem' }}>Exit Reason</th>
                  <th style={{ padding: '0.6rem' }}>Gross</th>
                  <th style={{ padding: '0.6rem' }}>Charges</th>
                  <th style={{ padding: '0.6rem' }}>Net P&amp;L</th>
                </tr>
              </thead>
              <tbody>
                {closedTrades.map((tr) => (
                  <tr key={tr.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                    <td style={{ padding: '0.6rem', color: 'var(--text-secondary)' }}>{tr.exitDate}</td>
                    <td style={{ padding: '0.6rem', color: '#fff', fontWeight: 600 }}>{tr.engine}</td>
                    <td style={{ padding: '0.6rem', fontFamily: 'monospace', color: '#38bdf8' }}>{tr.symbol}</td>
                    <td style={{ padding: '0.6rem', color: '#fff' }}>{tr.qty}</td>
                    <td style={{ padding: '0.6rem', color: '#fff' }}>₹{tr.entryPrice} → ₹{tr.exitPrice}</td>
                    <td style={{ padding: '0.6rem', color: '#fbbf24' }}>{tr.exitReason}</td>
                    <td style={{ padding: '0.6rem', color: tr.grossPnl >= 0 ? '#34d399' : '#f87171' }}>{formatInr(tr.grossPnl)}</td>
                    <td style={{ padding: '0.6rem', color: 'var(--text-muted)' }}>₹{tr.charges}</td>
                    <td style={{ padding: '0.6rem', fontWeight: 800, color: tr.netPnl >= 0 ? '#34d399' : '#f87171' }}>{formatInr(tr.netPnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
