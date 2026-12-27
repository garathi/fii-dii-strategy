import React, { useState, useEffect } from 'react';
import {
  Activity,
  AlertTriangle,
  Bell,
  CheckCircle,
  GitCompare,
  Info,
  RefreshCw,
  ShieldCheck,
  Target,
} from 'lucide-react';
import Loader from './Loader';

function BtstTradeRow({ t }) {
  const isOpen = t.status === 'OPEN';
  const net = Number(t.netPnl || 0);
  const netColor = net >= 0 ? '#34d399' : '#f87171';
  const badge = isOpen
    ? { bg: 'rgba(56,189,248,0.16)', color: '#7dd3fc', label: 'OPEN OVERNIGHT' }
    : t.status === 'TARGET_HIT'
      ? { bg: 'rgba(16,185,129,0.2)', color: '#34d399', label: 'TARGET HIT (+45%)' }
      : t.status === 'SL_HIT'
        ? { bg: 'rgba(248,113,113,0.2)', color: '#f87171', label: 'SL HIT (-25%)' }
        : { bg: 'rgba(251,191,36,0.18)', color: '#fbbf24', label: '10:00 AM EXIT' };

  return (
    <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
      <td style={{ padding: '0.65rem 0.6rem', fontWeight: 700, color: '#fff' }}>
        <div>{t.symbol}</div>
        <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', fontWeight: 500 }}>{t.entryTime}</div>
      </td>
      <td style={{ padding: '0.65rem 0.6rem' }}>
        <span style={{ padding: '0.16rem 0.5rem', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 800, background: badge.bg, color: badge.color }}>
          {badge.label}
        </span>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div>₹{t.entryPrice}</div>
        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Qty {t.qty} • ₹{t.capitalDeployed}</div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div style={{ color: '#f87171' }}>SL ₹{t.stopLoss}</div>
        <div style={{ color: '#34d399' }}>TP ₹{t.targetPrice}</div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div>{isOpen ? `CMP ₹${t.currentPrice}` : `Exit ₹${t.exitPrice}`}</div>
        {!isOpen && t.exitReason && <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>{t.exitReason}</div>}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', textAlign: 'right', fontWeight: 800, color: netColor }}>
        <div>{net >= 0 ? '+' : ''}₹{net.toFixed(0)}</div>
        <div style={{ fontSize: '0.7rem', fontWeight: 600 }}>({net >= 0 ? '+' : ''}{t.returnPct}% • Chg ₹{t.charges})</div>
      </td>
    </tr>
  );
}

export default function BtstBuyingCompareTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  const [toast, setToast] = useState(null);

  const loadData = async (runFresh = false) => {
    setLoading(true);
    setError(null);
    try {
      const url = runFresh ? '/api/btst-buying/run-now' : '/api/btst-buying/status';
      const opts = runFresh
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: true }) }
        : {};
      const httpRes = await fetch(url, opts);
      if (!httpRes.ok) throw new Error(`HTTP ${httpRes.status}`);
      const res = await httpRes.json();
      if (!res.success || !res.data) throw new Error(res.error || 'No NIFTY Quiet BTST state available');
      setData(res.data);
      if (runFresh) {
        setToast({ ok: true, text: `Evaluated live NIFTY Quiet BTST (${res.data.signal?.status || 'Done'}).` });
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const handleNotify = async () => {
    setSending(true);
    setToast(null);
    try {
      const res = await fetch('/api/btst-buying/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.data) setData(res.data);
      setToast({
        ok: Boolean(res.alertResult?.sent),
        text: res.alertResult?.sent
          ? 'Sent Telegram notification for NIFTY Quiet BTST!'
          : (res.alertResult?.reason || 'No alert sent.'),
      });
    } catch (e) {
      setToast({ ok: false, text: e.message });
    } finally {
      setSending(false);
    }
  };

  useEffect(() => {
    loadData(false);
  }, []);

  if (loading && !data) {
    return <Loader message="Evaluating NIFTY Quiet Breakout BTST & Mohit Goyal 23K Benchmark..." minHeight="420px" />;
  }

  if (!data) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', border: '1px solid rgba(248,113,113,0.4)' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', margin: '0 auto 0.6rem' }} />
        <h3 style={{ color: '#fff', fontWeight: 700, marginBottom: '0.4rem' }}>NIFTY Quiet BTST Unavailable</h3>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1rem' }}>{error}</p>
        <button className="btn-primary" onClick={() => loadData(true)}>
          <RefreshCw size={15} /> Run BTST Engine Now
        </button>
      </div>
    );
  }

  const sig = data.signal || {};
  const meta = data.strategyMeta || {};
  const s = data.summary || {};
  const trades = data.trades || [];
  const prev = data.previewContracts || {};
  const bench = data.comparisonBenchmark || {};
  const mohit = bench.mohitAlgoTest || {};
  const mBt = mohit.backtest1Y || {};
  const mLive = mohit.liveForwardLog || {};
  const ourBt = bench.ourBacktestsRealistic?.niftyBtstOnly10K || {};
  const ourBoth = bench.ourBacktestsRealistic?.niftyBtstPlusSensexOrb17K || {};

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', marginBottom: '2rem' }}>
      {/* Hero Header */}
      <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(168,85,247,0.38)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', color: '#c084fc', fontSize: '0.76rem', fontWeight: 800, textTransform: 'uppercase' }}>
              <ShieldCheck size={15} /> ~₹10K Margin • 12+ DTE Overnight • Mon/Wed/Thu/Fri Only
            </div>
            <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff', marginTop: '0.25rem' }}>
              {meta.name || 'NIFTY Quiet Breakout BTST'} &amp; Mohit 23K Comparison
            </h2>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.2rem' }}>
              Spot: <strong style={{ color: '#38bdf8' }}>₹{data.spot}</strong> • VIX: {data.vix}% • Feed: {data.feedSource} • Updated {data.updatedAt}
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadData(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> {loading ? 'Checking...' : 'Check Live Setup'}
            </button>
            <button className="btn-primary" onClick={handleNotify} disabled={sending} style={{ background: 'linear-gradient(135deg, #7c3aed, #2563eb)' }}>
              <Bell size={15} /> {sending ? 'Sending...' : 'Send Telegram Update'}
            </button>
          </div>
        </div>

        {/* Live Signal & Rule Strip */}
        <div style={{
          marginTop: '1rem', padding: '0.85rem 1rem', borderRadius: '10px',
          background: sig.isTuesdayBlocked ? 'rgba(248,113,113,0.1)' : 'rgba(56,189,248,0.08)',
          border: `1px solid ${sig.isTuesdayBlocked ? 'rgba(248,113,113,0.35)' : 'rgba(56,189,248,0.28)'}`,
          display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))', gap: '0.65rem', fontSize: '0.8rem',
        }}>
          <div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Live Status (14:30–15:25 Entry)</div>
            <strong style={{ color: sig.signal ? '#34d399' : (sig.isTuesdayBlocked ? '#f87171' : '#fbbf24') }}>{sig.status}</strong>
          </div>
          <div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Today Move / Prev Day Range</div>
            <div className="mono" style={{ color: '#fff', fontWeight: 700 }}>
              {sig.moveFromOpenPct >= 0 ? '+' : ''}{sig.moveFromOpenPct}% | PDH ₹{sig.prevDayHigh} / PDL ₹{sig.prevDayLow}
            </div>
          </div>
          <div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>EMA (9 / 21) &amp; RSI(14)</div>
            <div className="mono" style={{ color: '#fff', fontWeight: 700 }}>
              {sig.ema9} / {sig.ema21} • RSI {sig.rsi14}
            </div>
          </div>
          <div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Next {prev.dteDays}+ DTE (~₹150 Prem)</div>
            <div className="mono" style={{ color: '#7dd3fc', fontSize: '0.76rem' }}>
              {prev.ce?.symbol} ₹{prev.ce?.ltp} | {prev.pe?.symbol} ₹{prev.pe?.ltp}
            </div>
          </div>
        </div>

        {/* Exit & Entry Rule Summary */}
        <div style={{ marginTop: '0.75rem', fontSize: '0.76rem', color: 'var(--text-secondary)', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
          <div><strong style={{ color: '#34d399' }}>BUY CE:</strong> {meta.rules?.ce}</div>
          <div><strong style={{ color: '#f87171' }}>BUY PE:</strong> {meta.rules?.pe}</div>
          <div><strong style={{ color: '#fbbf24' }}>EXITS:</strong> {meta.rules?.exit}</div>
        </div>

        {toast && (
          <div style={{
            marginTop: '0.85rem', padding: '0.6rem 0.9rem', borderRadius: '8px', fontSize: '0.82rem', fontWeight: 600,
            display: 'flex', alignItems: 'center', gap: '0.45rem',
            background: toast.ok ? 'rgba(52,211,153,0.15)' : 'rgba(251,191,36,0.15)',
            color: toast.ok ? '#34d399' : '#fbbf24',
          }}>
            {toast.ok ? <CheckCircle size={15} /> : <AlertTriangle size={15} />}
            <span>{toast.text}</span>
          </div>
        )}
      </div>

      {/* Why Return Differs + Side-by-Side Benchmark vs Mohit Goyal */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(251,191,36,0.3)' }}>
        <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: '0 0 0.85rem' }}>
          <GitCompare size={17} style={{ color: '#fbbf24' }} /> Side-by-Side Comparison: Our Open-Source vs. Mohit Goyal (AlgoTest 23K)
        </h3>

        <div style={{ overflowX: 'auto', marginBottom: '1rem' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', textAlign: 'left' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.14)', color: 'var(--text-muted)', fontSize: '0.72rem' }}>
                <th style={{ padding: '0.5rem 0.6rem' }}>Strategy / Benchmark</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Margin / Ideal Cap</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>6 Months</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>1 Year</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>2 Years</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Live Forward (From Dec 26)</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)', background: 'rgba(16,185,129,0.06)' }}>
                <td style={{ padding: '0.6rem', fontWeight: 800, color: '#34d399' }}>NIFTY Quiet BTST Only (Active Here)</td>
                <td className="mono" style={{ padding: '0.6rem' }}>₹10K / ₹30K</td>
                <td className="mono" style={{ padding: '0.6rem', color: '#34d399' }}>+₹{ourBt['6M']?.netPnl} ({ourBt['6M']?.wrPct}% WR)</td>
                <td className="mono" style={{ padding: '0.6rem', color: '#34d399' }}>+₹{ourBt['1Y']?.netPnl} (PF {ourBt['1Y']?.pf})</td>
                <td className="mono" style={{ padding: '0.6rem', color: '#34d399' }}>+₹{ourBt['2Y']?.netPnl} ({ourBt['2Y']?.wrPct}% WR)</td>
                <td className="mono" style={{ padding: '0.6rem', color: '#38bdf8' }}>
                  {(s.totalNetPnl ?? 0) >= 0 ? '+' : ''}₹{s.totalNetPnl ?? 0} ({s.totalTrades ?? 0}T)
                </td>
              </tr>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
                <td style={{ padding: '0.6rem', fontWeight: 700, color: '#fff' }}>NIFTY BTST + SENSEX ORB (Ref Backtest)</td>
                <td className="mono" style={{ padding: '0.6rem' }}>₹17K / ₹50K</td>
                <td className="mono" style={{ padding: '0.6rem' }}>+₹{ourBoth['6M']?.netPnl} (PF {ourBoth['6M']?.pf})</td>
                <td className="mono" style={{ padding: '0.6rem' }}>+₹{ourBoth['1Y']?.netPnl} (PF {ourBoth['1Y']?.pf})</td>
                <td className="mono" style={{ padding: '0.6rem' }}>+₹{ourBoth['2Y']?.netPnl} ({ourBoth['2Y']?.wrPct}% WR)</td>
                <td className="mono" style={{ padding: '0.6rem', color: 'var(--text-muted)' }}>60d 15m: +₹45,985</td>
              </tr>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)', background: 'rgba(251,191,36,0.05)' }}>
                <td style={{ padding: '0.6rem', fontWeight: 800, color: '#fbbf24' }}>Mohit Goyal Buying 23K (Closed RA)</td>
                <td className="mono" style={{ padding: '0.6rem' }}>₹23K / ₹75K</td>
                <td className="mono" style={{ padding: '0.6rem', color: 'var(--text-muted)' }}>Not shared</td>
                <td className="mono" style={{ padding: '0.6rem', color: '#fbbf24' }}>
                  +₹{mBt.netPnl0Slip?.toLocaleString('en-IN')} (0% slip) / ~₹1.88L (1% slip)
                </td>
                <td className="mono" style={{ padding: '0.6rem', color: 'var(--text-muted)' }}>Only Dec 25–26 shown (2025: +₹15K)</td>
                <td className="mono" style={{ padding: '0.6rem', color: '#fbbf24' }}>
                  +₹{mLive.netPnl} (DD -₹7,348 • R:R {mLive.rewardRisk})
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* Why is Mohit 1Y Backtest 2L+ Explanation */}
        <div style={{ padding: '0.85rem 1rem', borderRadius: '8px', background: 'rgba(0,0,0,0.28)', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 800, color: '#fbbf24', marginBottom: '0.4rem' }}>
            <Info size={14} /> Why Mohit&apos;s 1Y AlgoTest Backtest Showed ₹2.27L vs Ours:
          </div>
          <ul style={{ margin: 0, paddingLeft: '1.1rem', display: 'flex', flexDirection: 'column', gap: '0.3rem' }}>
            {(bench.whyReturnDiffers || []).map((reason, idx) => <li key={idx}>{reason}</li>)}
          </ul>
        </div>
      </div>

      {/* Live Forward Paper Ledger */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(56,189,248,0.28)' }}>
        <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: '0 0 0.85rem' }}>
          <Target size={17} style={{ color: '#38bdf8' }} /> Forward Live Paper Trade Ledger (Compare Real-Time vs Mohit&apos;s Live Log)
        </h3>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '0.65rem', marginBottom: '1rem' }}>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Total Calls</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#fff' }}>{s.totalTrades ?? 0}</div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Open / Closed</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#38bdf8' }}>{s.openTrades ?? 0} / {s.closedTrades ?? 0}</div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Win Rate</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#fbbf24' }}>{s.winRatePct ?? 0}%</div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Total Net P&amp;L</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: (s.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {(s.totalNetPnl ?? 0) >= 0 ? '+' : ''}₹{s.totalNetPnl ?? 0}
            </div>
          </div>
        </div>

        {trades.length === 0 ? (
          <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
            <Activity size={15} style={{ color: '#38bdf8' }} />
            <span>No forward trades opened yet — automatically logs and notifies on Telegram whenever 14:30–15:25 calm NIFTY breakout triggers (Mon/Wed/Thu/Fri).</span>
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', textAlign: 'left' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.12)', color: 'var(--text-muted)', fontSize: '0.72rem' }}>
                  <th style={{ padding: '0.5rem 0.6rem' }}>Contract &amp; Time</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>Status</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>Buy &amp; Qty</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>SL / Target</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>CMP / Exit</th>
                  <th style={{ padding: '0.5rem 0.6rem', textAlign: 'right' }}>Net P&amp;L</th>
                </tr>
              </thead>
              <tbody>
                {trades.map(t => <BtstTradeRow key={t.tradeId} t={t} />)}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
