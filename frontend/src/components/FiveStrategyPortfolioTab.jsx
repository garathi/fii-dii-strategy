import React, { useState, useEffect } from 'react';
import {
  Activity,
  AlertTriangle,
  Award,
  Bell,
  CheckCircle,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  Layers,
  RefreshCw,
} from 'lucide-react';
import Loader from './Loader';
import OptionLegCard, { formatInr } from './OptionLegCard';

const PLAIN_WAIT_HINT = {
  1: 'Triggers between 12th–18th of the month after 11:55 AM IST.',
  2: 'Waits for VRP ≥ 0% & VIX ≤ 25% on non-expiry days (9:25 AM–3:15 PM IST).',
  3: 'Enters automatically after 10:00 AM IST on trading days; squares off by 3:15 PM IST.',
  4: 'Waits for a breakout above/below the last 2 days’ final 30-min High/Low (9:20 AM–2:45 PM IST).',
  5: 'Waits for 20 & 50 DMA trend alignment with VRP ≥ -1.0% & VIX ≤ 24%.',
};

export default function FiveStrategyPortfolioTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);
  const [sending, setSending] = useState(false);
  const [toast, setToast] = useState(null);
  const [expandedHistory, setExpandedHistory] = useState({});
  const [showAdvanced, setShowAdvanced] = useState(false);

  const loadPortfolio = async (runFresh = false) => {
    setLoading(true);
    setFetchError(null);
    try {
      const url = runFresh ? '/api/portfolio-5/run-now' : '/api/portfolio-5/status';
      const opts = runFresh
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: true }) }
        : {};
      const httpRes = await fetch(url, opts);
      if (!httpRes.ok) {
        throw new Error(`Server returned HTTP ${httpRes.status} (Render may still be waking up)`);
      }
      const res = await httpRes.json();
      if (!res.success || !res.data) {
        throw new Error(res.error || 'No 5-strategy portfolio data returned yet.');
      }
      setData(res.data);
      if (runFresh && res.tradeAlerts) {
        setToast({
          ok: true,
          text: `Synced all 5 strategies. New Telegram alerts sent: ${res.tradeAlerts.count || 0}.`,
        });
      }
    } catch (e) {
      setFetchError(e.message || 'Unable to load 5-strategy portfolio right now.');
    } finally {
      setLoading(false);
    }
  };

  const handleSendMonthly = async () => {
    setSending(true);
    setToast(null);
    try {
      const httpRes = await fetch('/api/portfolio-5/notify-monthly', { method: 'POST' });
      const res = await httpRes.json();
      if (res.success) {
        if (res.data) setData(res.data);
        setToast({
          ok: Boolean(res.alertResult?.sent),
          text: res.alertResult?.sent
            ? 'Monthly P&L summary sent to Telegram!'
            : 'Updated locally (Telegram webhook did not confirm delivery).',
        });
      }
    } catch (e) {
      setToast({ ok: false, text: e.message });
    } finally {
      setSending(false);
    }
  };

  useEffect(() => {
    loadPortfolio(false);
    const id = setInterval(() => loadPortfolio(false), 60000);
    return () => clearInterval(id);
  }, []);

  if (loading && !data) {
    return <Loader message="Loading Top 5 Strategies..." minHeight="420px" />;
  }

  if (!data) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', border: '1px solid rgba(248, 113, 113, 0.35)', textAlign: 'center', marginBottom: '2rem' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', margin: '0 auto 0.75rem' }} />
        <h3 style={{ fontSize: '1.1rem', fontWeight: 700, color: '#fff', marginBottom: '0.5rem' }}>
          Top 5 Strategies Temporarily Unavailable
        </h3>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '1.25rem' }}>
          {fetchError || 'Render backend may still be restarting. Please retry in a few seconds.'}
        </p>
        <button className="btn-primary" onClick={() => loadPortfolio(false)} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem' }}>
          <RefreshCw size={15} /> Retry Now
        </button>
      </div>
    );
  }

  const p = data?.periodPnl || {};
  const matrix = data?.monthlyMatrix || [];
  const tot = data?.monthlyTotals || {};
  const reports = [...(data?.strategyReports || [])].sort((a, b) => {
    const aOpen = (a.paperMetrics?.openPositionsCount || 0) > 0 ? 1 : 0;
    const bOpen = (b.paperMetrics?.openPositionsCount || 0) > 0 ? 1 : 0;
    if (bOpen !== aOpen) return bOpen - aOpen;
    return a.strategyId - b.strategyId;
  });
  const ranking = data?.rankingAndDiagnostics || [];
  const rejected = data?.rejectedCandidates || {};
  const disc = data?.disclosures || {};

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', marginBottom: '2rem' }}>
      {/* Clean Header + 3 Simple Totals */}
      <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(56,189,248,0.3)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff', margin: 0 }}>
              Top 5 Nifty Strategies (Paper Trading)
            </h2>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: '0.3rem' }}>
              Source: <a href={data?.sourceChannel || 'https://www.youtube.com/@jabalpursharebazarclass'} target="_blank" rel="noreferrer" style={{ color: '#38bdf8' }}>@jabalpursharebazarclass</a> • Updated {data?.updatedAt || 'just now'}
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadPortfolio(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> {loading ? 'Refreshing...' : 'Refresh & Check Trades'}
            </button>
            <button className="btn-primary" onClick={handleSendMonthly} disabled={sending} style={{ background: 'linear-gradient(135deg, #2563eb, #4f46e5)' }}>
              <Bell size={15} /> {sending ? 'Sending...' : 'Send Summary to Telegram'}
            </button>
          </div>
        </div>

        {/* 3 Clear Numbers */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '0.85rem', marginTop: '1.1rem' }}>
          <div style={{ padding: '0.85rem 1rem', borderRadius: '10px', background: 'rgba(16,185,129,0.08)', border: '1px solid rgba(52,211,153,0.28)' }}>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Active Open Trades Now</div>
            <div className="mono" style={{ fontSize: '1.35rem', fontWeight: 800, color: '#fff', marginTop: '0.15rem' }}>
              {p.openPositionsCount || 0} of 5
            </div>
          </div>
          <div style={{ padding: '0.85rem 1rem', borderRadius: '10px', background: 'rgba(56,189,248,0.08)', border: '1px solid rgba(56,189,248,0.28)' }}>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Live Open Net P&amp;L (After Charges)</div>
            <div className="mono" style={{ fontSize: '1.35rem', fontWeight: 800, color: (p.openUnrealizedMtm || 0) >= 0 ? '#34d399' : '#fbbf24', marginTop: '0.15rem' }}>
              {formatInr(p.openUnrealizedMtm)}
            </div>
          </div>
          <div style={{ padding: '0.85rem 1rem', borderRadius: '10px', background: 'rgba(255,255,255,0.04)', border: '1px solid var(--border-color)' }}>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Closed Realized P&amp;L ({disc.monthLabel || 'Month'})</div>
            <div className="mono" style={{ fontSize: '1.35rem', fontWeight: 800, color: (p.monthly?.netPnl || 0) >= 0 ? '#34d399' : '#f87171', marginTop: '0.15rem' }}>
              {formatInr(p.monthly?.netPnl)} <span style={{ fontSize: '0.78rem', fontWeight: 500, color: 'var(--text-muted)' }}>({p.monthly?.trades || 0} closed)</span>
            </div>
          </div>
        </div>

        {toast && (
          <div style={{
            marginTop: '0.9rem', padding: '0.65rem 1rem', borderRadius: '8px', fontSize: '0.84rem', fontWeight: 600,
            display: 'flex', alignItems: 'center', gap: '0.5rem',
            background: toast.ok ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.15)',
            border: `1px solid ${toast.ok ? '#34d399' : '#f87171'}`,
            color: toast.ok ? '#34d399' : '#f87171',
          }}>
            {toast.ok ? <CheckCircle size={16} /> : <AlertTriangle size={16} />}
            <span>{toast.text}</span>
          </div>
        )}
      </div>

      {/* All 5 Strategies Clearly Listed (Live Open First) */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
        {reports.map(r => {
          const pm = r.paperMetrics || {};
          const openTrade = (r.openPositions || [])[0] || null;
          const isOpen = Boolean(openTrade);
          const bt = r.backtestPerformance?.oos || r.backtestPerformance?.full || null;
          const historyOpen = Boolean(expandedHistory[r.strategyId]);
          const trades = r.tradeRegister || [];

          return (
            <div
              key={r.strategyId}
              className="glass-panel"
              style={{
                padding: '1.2rem 1.35rem',
                border: isOpen ? '1px solid rgba(52,211,153,0.5)' : '1px solid var(--border-color)',
                background: isOpen ? 'linear-gradient(135deg, rgba(16,185,129,0.10), rgba(14,116,144,0.10))' : undefined,
              }}
            >
              {/* Card Title & Clear Status */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '0.75rem' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.55rem', flexWrap: 'wrap' }}>
                    <span
                      style={{
                        display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                        padding: '0.2rem 0.6rem', borderRadius: '999px', fontSize: '0.72rem', fontWeight: 800,
                        background: isOpen ? 'rgba(16,185,129,0.22)' : 'rgba(251,191,36,0.14)',
                        color: isOpen ? '#34d399' : '#fbbf24',
                        border: `1px solid ${isOpen ? 'rgba(52,211,153,0.45)' : 'rgba(251,191,36,0.3)'}`,
                      }}
                    >
                      {isOpen ? <Activity size={13} /> : <Clock size={13} />}
                      {isOpen ? 'LIVE OPEN TRADE' : 'WAITING FOR SIGNAL'}
                    </span>
                    <strong style={{ fontSize: '1.05rem', color: '#fff' }}>
                      Strategy #{r.strategyId}: {r.name}
                    </strong>
                    <span
                      style={{
                        padding: '0.14rem 0.5rem',
                        borderRadius: '6px',
                        fontSize: '0.68rem',
                        fontWeight: 700,
                        background: r.backtestPerformance?.oos ? 'rgba(56,189,248,0.16)' : 'rgba(148,163,184,0.16)',
                        color: r.backtestPerformance?.oos ? '#7dd3fc' : '#cbd5e1',
                      }}
                    >
                      {r.backtestPerformance?.oos ? '✓ 6-Yr Verified (2021–26)' : '3-Mo Paper Watch'}
                    </span>
                    {r.sourceVideo && (
                      <a href={r.sourceVideo} target="_blank" rel="noreferrer" style={{ fontSize: '0.75rem', color: '#38bdf8', display: 'inline-flex', alignItems: 'center', gap: '0.2rem' }}>
                        Video <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                  <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: '0.35rem' }}>
                    {isOpen ? `Entered ${openTrade.entryTime}` : (PLAIN_WAIT_HINT[r.strategyId] || r.entryRule)}
                  </div>
                </div>

                {/* Right-side Quick Stats */}
                <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
                  {isOpen ? (
                    <div style={{ textAlign: 'right' }}>
                      <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Live Net P&amp;L</div>
                      <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: Number(openTrade.unrealizedNetPnl) >= 0 ? '#34d399' : '#fbbf24' }}>
                        {formatInr(openTrade.unrealizedNetPnl)}
                      </div>
                    </div>
                  ) : (
                    <div style={{ textAlign: 'right' }}>
                      <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Closed P&amp;L ({pm.totalTrades || 0} trades)</div>
                      <div className="mono" style={{ fontSize: '0.98rem', fontWeight: 700, color: pm.netPnl >= 0 ? '#cbd5e1' : '#f87171' }}>
                        {formatInr(pm.netPnl)}
                      </div>
                    </div>
                  )}
                  {bt && (
                    <div style={{ padding: '0.3rem 0.65rem', borderRadius: '8px', background: 'rgba(255,255,255,0.04)', fontSize: '0.74rem', color: '#cbd5e1' }}>
                      Backtest: <strong>{bt.winRatePct}%</strong> Win • <strong>{bt.cagrPct}%</strong>/yr
                    </div>
                  )}
                </div>
              </div>

              {/* Active Trade Legs Visible Immediately */}
              {isOpen && (
                <div style={{ marginTop: '0.95rem', padding: '0.95rem', borderRadius: '10px', background: 'rgba(0,0,0,0.25)', border: '1px solid rgba(52,211,153,0.25)' }}>
                  <div style={{ fontSize: '0.78rem', fontWeight: 700, color: '#cbd5e1', marginBottom: '0.65rem' }}>
                    Active Option Legs ({openTrade.qty} Qty/leg):
                  </div>
                  {Array.isArray(openTrade.legDetails) && openTrade.legDetails.length > 0 ? (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(235px, 1fr))', gap: '0.75rem' }}>
                      {openTrade.legDetails.map((ld, idx) => (
                        <OptionLegCard
                          key={idx}
                          action={ld.action}
                          instrument={ld.instrument}
                          qty={ld.qty}
                          entryRate={ld.entryPrice}
                          currentRate={ld.currentPrice}
                        />
                      ))}
                    </div>
                  ) : (
                    <div style={{ maxWidth: '340px' }}>
                      <OptionLegCard
                        action={openTrade.side}
                        instrument={openTrade.instrument}
                        qty={openTrade.qty}
                        entryRate={openTrade.entryPrice}
                        currentRate={openTrade.currentPrice}
                        explicitPnl={openTrade.unrealizedNetPnl}
                      />
                    </div>
                  )}

                  <div style={{ marginTop: '0.8rem', display: 'flex', flexWrap: 'wrap', gap: '1rem', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                    <span><strong>Net Price:</strong> ₹{openTrade.entryPrice} → ₹{openTrade.currentPrice}</span>
                    <span><strong>Target:</strong> {String(openTrade.target)}</span>
                    <span><strong>Stop-Loss:</strong> {String(openTrade.stopLoss)}</span>
                    <span><strong>Est. Charges:</strong> ₹{openTrade.charges || 0}</span>
                  </div>
                </div>
              )}

              {/* Simple Footer with Rules & Optional Trade History Toggle */}
              <div style={{ marginTop: '0.8rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.6rem', fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                <span><strong>Exit Rule:</strong> {r.exitRule}</span>
                {trades.length > 0 && (
                  <button
                    className="btn-secondary"
                    onClick={() => setExpandedHistory(prev => ({ ...prev, [r.strategyId]: !prev[r.strategyId] }))}
                    style={{ padding: '0.25rem 0.6rem', fontSize: '0.74rem', display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}
                  >
                    {historyOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    {historyOpen ? 'Hide' : 'Show'} Trade History ({trades.length})
                  </button>
                )}
              </div>

              {historyOpen && trades.length > 0 && (
                <div style={{ marginTop: '0.85rem', overflowX: 'auto', borderTop: '1px solid rgba(255,255,255,0.08)', paddingTop: '0.75rem' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
                    <thead>
                      <tr style={{ color: 'var(--text-muted)', textAlign: 'left', borderBottom: '1px solid var(--border-color)' }}>
                        <th style={{ padding: '0.4rem' }}>Status</th>
                        <th style={{ padding: '0.4rem' }}>Trade</th>
                        <th style={{ padding: '0.4rem' }}>Entry → Current/Exit</th>
                        <th style={{ padding: '0.4rem' }}>Charges</th>
                        <th style={{ padding: '0.4rem' }}>Net P&amp;L</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trades.map(t => {
                        const open = t.status === 'OPEN';
                        const pnl = open ? t.unrealizedNetPnl : t.netPnl;
                        return (
                          <tr key={t.tradeId} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                            <td style={{ padding: '0.45rem' }}>{t.status}</td>
                            <td style={{ padding: '0.45rem', color: '#fff' }}>
                              {t.instrument} <span style={{ color: 'var(--text-muted)' }}>({t.entryTime})</span>
                            </td>
                            <td className="mono" style={{ padding: '0.45rem' }}>₹{t.entryPrice} → ₹{open ? t.currentPrice : t.exitPrice}</td>
                            <td className="mono" style={{ padding: '0.45rem' }}>₹{t.charges || 0}</td>
                            <td className="mono" style={{ padding: '0.45rem', fontWeight: 700, color: Number(pnl) >= 0 ? '#34d399' : '#f87171' }}>
                              {formatInr(pnl)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Collapsible Monthly Matrix & Backtest Details */}
      <div className="glass-panel" style={{ padding: '1rem 1.35rem' }}>
        <button
          className="btn-secondary"
          onClick={() => setShowAdvanced(prev => !prev)}
          style={{ width: '100%', justifyContent: 'space-between', display: 'flex', alignItems: 'center', padding: '0.55rem 0.9rem' }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem', fontWeight: 700 }}>
            <Layers size={16} style={{ color: '#38bdf8' }} />
            Monthly P&amp;L Table, Period Totals &amp; Backtest Ranking (Advanced Details)
          </span>
          {showAdvanced ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>

        {showAdvanced && (
          <div style={{ marginTop: '1.15rem', display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
            {/* Period Realized P&L */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '0.75rem' }}>
              {[
                { label: 'Daily Realized', obj: p.daily },
                { label: 'Weekly Realized', obj: p.weekly },
                { label: 'Monthly Realized', obj: p.monthly },
                { label: 'YTD Realized', obj: p.ytd },
                { label: 'Overall Realized', obj: p.overallRealized },
              ].map((card, i) => (
                <div key={i} style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)' }}>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{card.label}</div>
                  <div className="mono" style={{ fontSize: '1rem', fontWeight: 800, color: (card.obj?.netPnl || 0) >= 0 ? '#34d399' : '#f87171' }}>
                    {formatInr(card.obj?.netPnl)}
                  </div>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
                    {card.obj?.trades || 0} closed • Chg ₹{Number(card.obj?.charges || 0).toLocaleString('en-IN')}
                  </div>
                </div>
              ))}
            </div>

            {/* Consolidated Monthly Table */}
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)', textAlign: 'left' }}>
                    <th style={{ padding: '0.5rem' }}>Metric ({disc.monthLabel || 'Month'})</th>
                    {matrix.map(m => (
                      <th key={m.strategyId} style={{ padding: '0.5rem' }}>S{m.strategyId}</th>
                    ))}
                    <th style={{ padding: '0.5rem', color: '#34d399' }}>Total</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    { label: 'Closed Trades', fn: m => m.totalTrades, tot: tot.totalTrades },
                    { label: 'Wins / Losses', fn: m => `${m.winningTrades}/${m.losingTrades}`, tot: `${tot.winningTrades || 0}/${tot.losingTrades || 0}` },
                    { label: 'Win Rate', fn: m => `${m.winRatePct}%`, tot: `${tot.winRatePct || 0}%` },
                    { label: 'Charges', fn: m => `₹${Number(m.charges || 0).toLocaleString('en-IN')}`, tot: `₹${Number(tot.charges || 0).toLocaleString('en-IN')}` },
                    { label: 'Net P&L', fn: m => formatInr(m.netPnl), tot: formatInr(tot.netPnl), bold: true },
                  ].map((row, idx) => (
                    <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)', fontWeight: row.bold ? 800 : 500 }}>
                      <td style={{ padding: '0.5rem', color: 'var(--text-secondary)' }}>{row.label}</td>
                      {matrix.map(m => (
                        <td key={m.strategyId} className="mono" style={{ padding: '0.5rem', color: '#fff' }}>{row.fn(m)}</td>
                      ))}
                      <td className="mono" style={{ padding: '0.5rem', color: '#34d399', fontWeight: 800 }}>{row.tot}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Ranking & Backtests */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem' }}>
              <div style={{ fontSize: '0.88rem', fontWeight: 700, color: '#fbbf24', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <Award size={16} /> Backtest &amp; Risk-Adjusted Ranking
              </div>
              {ranking.map((r, idx) => {
                const rep = reports.find(x => x.strategyId === r.strategyId);
                const btFull = rep?.backtestPerformance?.full;
                const btOos = rep?.backtestPerformance?.oos;
                return (
                  <div key={r.strategyId} style={{ padding: '0.65rem 0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)', fontSize: '0.78rem', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                    <strong style={{ color: '#fff' }}>#{idx + 1} S{r.strategyId}: {r.name}</strong>
                    <span className="mono" style={{ color: '#cbd5e1' }}>
                      {btFull
                        ? `Full CAGR ${btFull.cagrPct}% | WR ${btFull.winRatePct}% | PF ${btFull.profitFactor}` + (btOos ? ` || OOS CAGR ${btOos.cagrPct}%` : '')
                        : 'Paper Forward Only'}
                    </span>
                  </div>
                );
              })}
              {Object.keys(rejected).length > 0 && (
                <div style={{ fontSize: '0.74rem', color: '#fca5a5', padding: '0.65rem', borderRadius: '8px', background: 'rgba(248,113,113,0.07)' }}>
                  <strong>Rejected Candidates:</strong> {Object.keys(rejected).join(', ')}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
