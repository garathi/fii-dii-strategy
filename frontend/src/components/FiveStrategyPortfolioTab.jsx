import React, { useState, useEffect, useRef } from 'react';
import { Award, Bell, RefreshCw, Shield, Layers, TrendingUp, AlertTriangle, CheckCircle, Activity } from 'lucide-react';
import Loader from './Loader';

function formatInr(val) {
  const num = Number(val || 0);
  const sign = num > 0 ? '+' : (num < 0 ? '-' : '');
  return `${sign}₹${Math.abs(num).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

export default function FiveStrategyPortfolioTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);
  const [selectedSid, setSelectedSid] = useState(1);
  const userSelectedRef = useRef(false);
  const [sending, setSending] = useState(false);
  const [toast, setToast] = useState(null);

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
      if (!userSelectedRef.current) {
        const reps = res.data.strategyReports || [];
        const activeRep = reps.find(r => (r.paperMetrics?.openPositionsCount || 0) > 0)
          || reps.find(r => (r.tradeRegister || []).length > 0);
        if (activeRep) setSelectedSid(activeRep.strategyId);
      }
      if (runFresh && res.tradeAlerts) {
        setToast({
          ok: true,
          text: `Synced all 5 independent strategies. Individual trade alerts sent: ${res.tradeAlerts.count || 0}.`,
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
      const res = await fetch('/api/portfolio-5/notify-monthly', { method: 'POST' }).then(r => r.json());
      if (res.success) {
        if (res.data) setData(res.data);
        setToast({
          ok: Boolean(res.alertResult?.sent),
          text: res.alertResult?.sent
            ? 'Consolidated Monthly P&L & Ranking report sent to Telegram!'
            : 'Report updated locally (webhook did not confirm delivery).',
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
    return <Loader message="Building 5-Strategy Trade Register & Monthly P&L Dashboard..." minHeight="420px" />;
  }

  if (!data) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', border: '1px solid rgba(248, 113, 113, 0.35)', textAlign: 'center', marginBottom: '2rem' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', margin: '0 auto 0.75rem' }} />
        <h3 style={{ fontSize: '1.1rem', fontWeight: 700, color: '#fff', marginBottom: '0.5rem' }}>
          5-Strategy Portfolio Unavailable
        </h3>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '1.25rem' }}>
          {fetchError || 'Render backend may still be restarting. Please retry in a few seconds.'}
        </p>
        <button className="btn-primary" onClick={() => loadPortfolio(false)} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem' }}>
          <RefreshCw size={15} /> Retry Loading 5 Strategies
        </button>
      </div>
    );
  }

  const p = data?.periodPnl || {};
  const matrix = data?.monthlyMatrix || [];
  const tot = data?.monthlyTotals || {};
  const reports = data?.strategyReports || [];
  const openTradesNow = (data?.allTrades || []).filter(t => t.status === 'OPEN');
  const ranking = data?.rankingAndDiagnostics || [];
  const rejected = data?.rejectedCandidates || {};
  const disc = data?.disclosures || {};
  const activeReport = reports.find(r => r.strategyId === selectedSid) || reports[0];
  const pm = activeReport?.paperMetrics || {};

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem', marginBottom: '2rem' }}>
      {/* Header & Execution Guardrails */}
      <div className="glass-panel" style={{ padding: '1.5rem', background: 'linear-gradient(135deg, rgba(16,185,129,0.12), rgba(59,130,246,0.12))', border: '1px solid rgba(52,211,153,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#34d399', fontSize: '0.78rem', fontWeight: 800, textTransform: 'uppercase' }}>
              <Shield size={16} /> Paper Trading First • Independent Capital Sleeves • 2026 Indian Brokerage &amp; Taxes
            </div>
            <h2 style={{ fontSize: '1.35rem', fontWeight: 800, color: '#fff', marginTop: '0.35rem' }}>
              @jabalpursharebazarclass Top 5 Strategies &amp; Monthly P&amp;L
            </h2>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>
              Total Allocated Paper Capital: <strong>₹{Number(data?.totalAllocatedCapital || 1700000).toLocaleString('en-IN')}</strong> across 5 independent JSB strategies • Closed trades only count toward realized P&amp;L • Source: <a href={data?.sourceChannel || 'https://www.youtube.com/@jabalpursharebazarclass'} target="_blank" rel="noreferrer" style={{ color: '#38bdf8' }}>@jabalpursharebazarclass</a>
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadPortfolio(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> Sync All 5 &amp; Send Trade Alerts
            </button>
            <button className="btn-primary" onClick={handleSendMonthly} disabled={sending} style={{ background: 'linear-gradient(135deg, #2563eb, #4f46e5)' }}>
              <Bell size={15} /> {sending ? 'Sending...' : 'Send Monthly P&L Report'}
            </button>
          </div>
        </div>

        {toast && (
          <div style={{
            marginTop: '1rem', padding: '0.65rem 1rem', borderRadius: '8px', fontSize: '0.85rem', fontWeight: 600,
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

      {/* Period P&L Strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.9rem' }}>
        {[
          { label: 'Daily Realized P&L', obj: p.daily },
          { label: 'Weekly Realized P&L', obj: p.weekly },
          { label: 'Monthly Realized P&L', obj: p.monthly },
          { label: 'YTD Realized P&L', obj: p.ytd },
          { label: 'Overall Realized P&L', obj: p.overallRealized },
        ].map((card, i) => (
          <div key={i} className="glass-panel" style={{ padding: '1rem' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{card.label}</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: (card.obj?.netPnl || 0) >= 0 ? '#34d399' : '#f87171', marginTop: '0.2rem' }}>
              {formatInr(card.obj?.netPnl)}
            </div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: '0.15rem' }}>
              {card.obj?.trades || 0} closed • Chg ₹{Number(card.obj?.charges || 0).toLocaleString('en-IN')}
            </div>
          </div>
        ))}
        <div className="glass-panel" style={{ padding: '1rem', border: '1px solid rgba(56,189,248,0.35)' }}>
          <div style={{ fontSize: '0.72rem', color: '#38bdf8', fontWeight: 700 }}>Open Unrealized MTM (Not Realized)</div>
          <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: (p.openUnrealizedMtm || 0) >= 0 ? '#38bdf8' : '#fbbf24', marginTop: '0.2rem' }}>
            {formatInr(p.openUnrealizedMtm)}
          </div>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: '0.15rem' }}>
            {p.openPositionsCount || 0} open positions across 5 sleeves
          </div>
        </div>
      </div>

      {/* Live Active Open Trades Across All 5 Strategies */}
      {openTradesNow.length > 0 && (
        <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(56,189,248,0.45)', background: 'rgba(14,116,144,0.12)' }}>
          <h3 style={{ fontSize: '1.02rem', fontWeight: 800, color: '#38bdf8', marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Activity size={18} /> Active Live Positions Right Now ({openTradesNow.length})
          </h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.8rem' }}>
            {openTradesNow.map(t => (
              <div key={t.tradeId} style={{ padding: '1rem', borderRadius: '10px', background: 'rgba(0,0,0,0.28)', border: '1px solid rgba(56,189,248,0.25)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.6rem' }}>
                  <div>
                    <span className="badge badge-bullish" style={{ marginRight: '0.5rem' }}>S{t.strategyId} OPEN</span>
                    <strong style={{ color: '#fff', fontSize: '0.95rem' }}>{t.strategyName}</strong>
                    <span style={{ marginLeft: '0.6rem', fontSize: '0.75rem', color: 'var(--text-muted)' }}>Entered {t.entryTime}</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <span className="mono" style={{ fontWeight: 800, color: Number(t.unrealizedNetPnl) >= 0 ? '#34d399' : '#fbbf24' }}>
                      Net MTM: {formatInr(t.unrealizedNetPnl)}
                    </span>
                    <button
                      className="btn-secondary"
                      onClick={() => { userSelectedRef.current = true; setSelectedSid(t.strategyId); }}
                      style={{ padding: '0.28rem 0.65rem', fontSize: '0.74rem' }}
                    >
                      View S{t.strategyId} Register
                    </button>
                  </div>
                </div>
                {Array.isArray(t.legDetails) && t.legDetails.length > 0 && (
                  <div style={{ marginTop: '0.55rem', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '0.35rem', fontSize: '0.78rem', color: '#e2e8f0' }}>
                    {t.legDetails.map((ld, i) => (
                      <div key={i}>
                        <strong style={{ color: ld.action === 'SELL' ? '#f472b6' : '#38bdf8' }}>{ld.action}</strong> {ld.instrument} × {ld.qty} @ ₹{ld.entryPrice} → Live ₹{ld.currentPrice}
                      </div>
                    ))}
                  </div>
                )}
                <div style={{ marginTop: '0.45rem', fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                  Net Entry ₹{t.entryPrice} → Current ₹{t.currentPrice} • SL: {String(t.stopLoss)} • Target: {String(t.target)} • Charges: ₹{t.charges}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Consolidated Monthly Comparison Matrix */}
      <div className="glass-panel" style={{ padding: '1.5rem' }}>
        <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', marginBottom: '0.9rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Layers size={18} style={{ color: '#38bdf8' }} /> Consolidated Monthly P&amp;L Comparison ({disc.monthLabel || 'Current Month'} — Closed Trades Only)
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)', textAlign: 'left' }}>
                <th style={{ padding: '0.6rem' }}>Metric</th>
                {matrix.map(m => (
                  <th key={m.strategyId} style={{ padding: '0.6rem' }}>S{m.strategyId}: {m.name}</th>
                ))}
                <th style={{ padding: '0.6rem', color: '#34d399' }}>Total</th>
              </tr>
            </thead>
            <tbody>
              {[
                { label: 'Total Trades', fn: m => m.totalTrades, tot: tot.totalTrades },
                { label: 'Winning Trades', fn: m => m.winningTrades, tot: tot.winningTrades },
                { label: 'Losing Trades', fn: m => m.losingTrades, tot: tot.losingTrades },
                { label: 'Gross Profit', fn: m => formatInr(m.grossProfit), tot: formatInr(tot.grossProfit) },
                { label: 'Gross Loss', fn: m => `₹${Number(m.grossLoss || 0).toLocaleString('en-IN')}`, tot: `₹${Number(tot.grossLoss || 0).toLocaleString('en-IN')}` },
                { label: 'Charges', fn: m => `₹${Number(m.charges || 0).toLocaleString('en-IN')}`, tot: `₹${Number(tot.charges || 0).toLocaleString('en-IN')}` },
                { label: 'Net P&L', fn: m => formatInr(m.netPnl), tot: formatInr(tot.netPnl), bold: true },
                { label: 'Win Rate', fn: m => `${m.winRatePct}%`, tot: `${tot.winRatePct || 0}%` },
              ].map((row, idx) => (
                <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)', fontWeight: row.bold ? 800 : 500 }}>
                  <td style={{ padding: '0.55rem', color: 'var(--text-secondary)' }}>{row.label}</td>
                  {matrix.map(m => (
                    <td key={m.strategyId} className="mono" style={{ padding: '0.55rem', color: '#fff' }}>{row.fn(m)}</td>
                  ))}
                  <td className="mono" style={{ padding: '0.55rem', color: '#34d399', fontWeight: 800 }}>{row.tot}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Ranking & Backtest Comparison */}
      <div className="glass-panel" style={{ padding: '1.5rem' }}>
        <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', marginBottom: '0.9rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Award size={18} style={{ color: '#fbbf24' }} /> Risk-Adjusted Strategy Ranking, Backtests (IS vs OOS) &amp; Diagnostics
        </h3>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
          {ranking.map((r, idx) => {
            const rep = reports.find(x => x.strategyId === r.strategyId);
            const btFull = rep?.backtestPerformance?.full;
            const btOos = rep?.backtestPerformance?.oos;
            return (
              <div key={r.strategyId} style={{ padding: '0.85rem', borderRadius: '10px', background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <div>
                    <strong style={{ color: '#fff' }}>#{idx + 1} Strategy {r.strategyId}: {r.name}</strong>
                    <span style={{ marginLeft: '0.6rem', fontSize: '0.72rem', padding: '0.15rem 0.5rem', borderRadius: '999px', background: 'rgba(56,189,248,0.15)', color: '#38bdf8' }}>
                      {r.rankingBasis} • Score {r.riskAdjustedScore}
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: '0.8rem', color: '#cbd5e1' }}>
                    {btFull
                      ? `Full: CAGR ${btFull.cagrPct}% | Sh ${btFull.sharpe} | PF ${btFull.profitFactor} | WR ${btFull.winRatePct}% | DD ${btFull.maxDrawdownPct}%` + (btOos ? ` || OOS: CAGR ${btOos.cagrPct}% | PF ${btOos.profitFactor}` : ` (${rep?.backtestPerformance?.dataset})`)
                      : 'Paper Forward Only'}
                  </div>
                </div>
                <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', marginTop: '0.35rem' }}>
                  <strong>Diagnosis:</strong> {r.diagnosis}
                </div>
              </div>
            );
          })}
        </div>

        {Object.keys(rejected).length > 0 && (
          <div style={{ marginTop: '1rem', padding: '0.85rem', borderRadius: '8px', background: 'rgba(248,113,113,0.07)', border: '1px solid rgba(248,113,113,0.25)' }}>
            <div style={{ fontSize: '0.78rem', fontWeight: 800, color: '#f87171', marginBottom: '0.4rem' }}>
              Rejected Candidates (Failed Historical OOS Profitability After 2026 Indian Charges)
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: '0.45rem', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
              {Object.entries(rejected).map(([name, val]) => (
                <div key={name}>
                  <strong>{name}:</strong> CAGR {val.full?.cagrPct}% | WR {val.full?.winRatePct}% | PF {val.full?.profitFactor} | DD {val.full?.maxDrawdownPct}%
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Individual Strategy Report & Trade Register */}
      <div className="glass-panel" style={{ padding: '1.5rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.75rem' }}>
          <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <TrendingUp size={18} style={{ color: '#34d399' }} /> Individual Strategy Report &amp; Live Trade Register
          </h3>
          <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
            {reports.map(r => {
              const openCnt = r.paperMetrics?.openPositionsCount || 0;
              const totCnt = (r.tradeRegister || []).length;
              return (
                <button
                  key={r.strategyId}
                  className={`btn-secondary ${selectedSid === r.strategyId ? 'btn-primary' : ''}`}
                  onClick={() => { userSelectedRef.current = true; setSelectedSid(r.strategyId); }}
                  style={{ padding: '0.35rem 0.7rem', fontSize: '0.76rem', display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}
                >
                  <span>S{r.strategyId}: {r.name.split(' ')[0]} {r.name.split(' ')[1]}</span>
                  {openCnt > 0 && (
                    <span style={{ padding: '0.08rem 0.4rem', borderRadius: '999px', fontSize: '0.68rem', fontWeight: 800, background: 'rgba(16,185,129,0.28)', color: '#6ee7b7' }}>
                      {openCnt} OPEN
                    </span>
                  )}
                  {openCnt === 0 && totCnt > 0 && (
                    <span style={{ padding: '0.08rem 0.38rem', borderRadius: '999px', fontSize: '0.68rem', background: 'rgba(148,163,184,0.22)', color: '#cbd5e1' }}>
                      {totCnt}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {activeReport && (
          <>
            <div style={{ padding: '0.85rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)', marginBottom: '1rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              <div>
                <strong style={{ color: '#fff' }}>{activeReport.name}</strong> ({activeReport.market} • {activeReport.timeframe} • Cap ₹{Number(activeReport.allocatedCapital).toLocaleString('en-IN')})
                {activeReport.sourceVideo && (
                  <a href={activeReport.sourceVideo} target="_blank" rel="noreferrer" style={{ marginLeft: '0.6rem', color: '#38bdf8' }}>[Source Video]</a>
                )}
              </div>
              <div style={{ marginTop: '0.25rem' }}><strong>Entry:</strong> {activeReport.entryRule}</div>
              <div><strong>Exit:</strong> {activeReport.exitRule}</div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '0.6rem', marginBottom: '1rem' }}>
              {[
                ['Closed Trades', pm.totalTrades],
                ['Wins / Losses', `${pm.winningTrades} / ${pm.losingTrades}`],
                ['Win %', `${pm.winRatePct}%`],
                ['Gross Profit', formatInr(pm.grossProfit)],
                ['Gross Loss', `₹${pm.grossLoss}`],
                ['Charges', `₹${pm.charges}`],
                ['Net P&L', formatInr(pm.netPnl)],
                ['Avg Win', formatInr(pm.avgProfitPerTrade)],
                ['Avg Loss', `₹${pm.avgLossPerTrade}`],
                ['Profit Factor', pm.profitFactor],
                ['Max Drawdown', `${pm.maxDrawdownPct}%`],
                ['Avg R:R', pm.avgRiskRewardRatio],
                ['Max Win/Loss Streak', `${pm.maxConsecutiveWins}W / ${pm.maxConsecutiveLosses}L`],
                ['Open (Unrealized)', `${pm.openPositionsCount} (${formatInr(pm.openUnrealizedNetPnl)})`],
              ].map(([k, v], i) => (
                <div key={i} style={{ padding: '0.6rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)', border: '1px solid var(--border-color)' }}>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>{k}</div>
                  <div className="mono" style={{ fontSize: '0.88rem', fontWeight: 700, color: '#fff', marginTop: '0.15rem' }}>{v}</div>
                </div>
              ))}
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)', textAlign: 'left' }}>
                    <th style={{ padding: '0.5rem' }}>Status</th>
                    <th style={{ padding: '0.5rem' }}>Instrument</th>
                    <th style={{ padding: '0.5rem' }}>Side / Qty</th>
                    <th style={{ padding: '0.5rem' }}>Entry → Exit/Current</th>
                    <th style={{ padding: '0.5rem' }}>SL / Target (Mods)</th>
                    <th style={{ padding: '0.5rem' }}>Charges</th>
                    <th style={{ padding: '0.5rem' }}>Net P&amp;L</th>
                  </tr>
                </thead>
                <tbody>
                  {(activeReport.tradeRegister || []).length === 0 ? (
                    <tr>
                      <td colSpan={7} style={{ padding: '0.9rem', color: 'var(--text-muted)', textAlign: 'center' }}>
                        No trades recorded yet for Strategy {activeReport.strategyId} in paper ledger.
                      </td>
                    </tr>
                  ) : activeReport.tradeRegister.map(t => {
                    const isOpen = t.status === 'OPEN';
                    const netVal = isOpen ? t.unrealizedNetPnl : t.netPnl;
                    return (
                      <tr key={t.tradeId} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                        <td style={{ padding: '0.5rem' }}>
                          <span className={`badge ${isOpen ? 'badge-sideways' : (Number(netVal) >= 0 ? 'badge-bullish' : 'badge-bearish')}`}>
                            {t.status}
                          </span>
                        </td>
                        <td style={{ padding: '0.5rem' }}>
                          <div style={{ fontWeight: 700, color: '#fff' }}>{t.instrument}</div>
                          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{t.entryTime}</div>
                          {Array.isArray(t.legDetails) && t.legDetails.length > 0 && (
                            <div style={{ marginTop: '0.25rem', display: 'flex', flexDirection: 'column', gap: '0.15rem', fontSize: '0.7rem', color: '#cbd5e1' }}>
                              {t.legDetails.map((ld, idx) => (
                                <div key={idx}>
                                  <strong style={{ color: ld.action === 'SELL' ? '#f472b6' : '#38bdf8' }}>{ld.action}</strong> {ld.instrument} × {ld.qty} @ ₹{ld.entryPrice} (Live ₹{ld.currentPrice})
                                </div>
                              ))}
                            </div>
                          )}
                        </td>
                        <td className="mono" style={{ padding: '0.5rem' }}>{t.side} {t.qty}</td>
                        <td className="mono" style={{ padding: '0.5rem' }}>
                          ₹{t.entryPrice} → ₹{isOpen ? t.currentPrice : t.exitPrice}
                        </td>
                        <td style={{ padding: '0.5rem', fontSize: '0.73rem', color: 'var(--text-secondary)' }}>
                          SL: {String(t.stopLoss)} | Tgt: {String(t.target)} ({(t.slModifications || []).length} edits)
                        </td>
                        <td className="mono" style={{ padding: '0.5rem', color: '#fbbf24' }}>₹{t.charges || 0}</td>
                        <td className="mono" style={{ padding: '0.5rem', fontWeight: 800, color: Number(netVal) >= 0 ? '#34d399' : '#f87171' }}>
                          {formatInr(netVal)} {isOpen ? '(UNREALIZED)' : ''}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
