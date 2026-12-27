import React, { useState, useEffect } from 'react';
import {
  Activity,
  AlertTriangle,
  Bell,
  CheckCircle,
  Clock,
  Radio,
  RefreshCw,
  ShieldCheck,
  Target,
  TrendingUp,
  Zap,
} from 'lucide-react';
import Loader from './Loader';
import OptionLegCard, { formatInr, formatSpacedContract } from './OptionLegCard';

function SignalCandidateCard({ side, contract, matched, blocked }) {
  const isCe = side === 'CE';
  const accent = matched ? '#34d399' : (isCe ? '#38bdf8' : '#f87171');
  const ltp = Number(contract?.ltp || 0);
  const qty = 65;
  const buyVal = Math.round(ltp * qty);
  const sl = ltp * 0.75;
  const tp = ltp * 1.45;
  const maxSlLoss = Math.round((ltp - sl) * qty);
  const targetGain = Math.round((tp - ltp) * qty);
  const badge = blocked
    ? { bg: 'rgba(248,113,113,0.16)', color: '#f87171', label: 'TUESDAY BLOCKED' }
    : matched
      ? { bg: 'rgba(16,185,129,0.22)', color: '#34d399', label: `ACTIVE BUY ${side} SIGNAL` }
      : { bg: 'rgba(148,163,184,0.14)', color: '#cbd5e1', label: `STANDBY BUY ${side}` };

  return (
    <div
      className="glass-panel"
      style={{
        padding: '1.15rem 1.25rem',
        border: `1px solid ${matched ? 'rgba(52,211,153,0.55)' : 'var(--border-color)'}`,
        background: matched ? 'linear-gradient(135deg, rgba(16,185,129,0.1), rgba(14,116,144,0.08))' : undefined,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
        <span style={{
          padding: '0.18rem 0.58rem', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 800,
          background: badge.bg, color: badge.color, border: `1px solid ${accent}44`,
        }}>
          {badge.label}
        </span>
        <span className="mono" style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
          {qty} Qty • Value ₹{buyVal.toLocaleString('en-IN')}
        </span>
      </div>

      <div style={{ fontSize: '1.08rem', fontWeight: 800, color: '#fff', marginTop: '0.55rem' }}>
        {formatSpacedContract(contract?.symbol)}
      </div>

      <div className="mono" style={{
        marginTop: '0.7rem', padding: '0.65rem 0.8rem', borderRadius: '8px',
        background: 'rgba(0,0,0,0.28)', display: 'grid', gridTemplateColumns: 'repeat(3, minmax(90px, 1fr))', gap: '0.5rem', fontSize: '0.78rem',
      }}>
        <div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Buy Price (LTP)</div>
          <strong style={{ color: '#38bdf8' }}>₹{ltp.toFixed(2)}</strong>
        </div>
        <div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Stop-Loss (-25%)</div>
          <strong style={{ color: '#f87171' }}>₹{sl.toFixed(2)}</strong>
          <div style={{ fontSize: '0.68rem', color: '#fca5a5' }}>-₹{maxSlLoss.toLocaleString('en-IN')}</div>
        </div>
        <div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Target (+45%)</div>
          <strong style={{ color: '#34d399' }}>₹{tp.toFixed(2)}</strong>
          <div style={{ fontSize: '0.68rem', color: '#6ee7b7' }}>+₹{targetGain.toLocaleString('en-IN')}</div>
        </div>
      </div>
    </div>
  );
}

function TradeLedgerRow({ t }) {
  const isOpen = t.status === 'OPEN';
  const net = Number(t.netPnl || 0);
  const gross = Number(t.grossPnl || 0);
  const buyPx = Number(t.buyPrice ?? t.entryPrice ?? 0);
  const buyVal = Number(t.buyValue ?? t.capitalDeployed ?? (buyPx * Number(t.qty || 0)));
  const curOrExitPx = isOpen ? Number(t.currentPrice ?? buyPx) : Number(t.exitPrice ?? t.currentPrice ?? buyPx);
  const curOrExitVal = Math.round(curOrExitPx * Number(t.qty || 0));
  const badge = isOpen
    ? { bg: 'rgba(56,189,248,0.16)', color: '#7dd3fc', label: 'OPEN' }
    : t.status === 'TARGET_HIT'
      ? { bg: 'rgba(16,185,129,0.2)', color: '#34d399', label: 'TARGET HIT' }
      : t.status === 'SL_HIT'
        ? { bg: 'rgba(248,113,113,0.2)', color: '#f87171', label: 'SL HIT' }
        : { bg: 'rgba(251,191,36,0.18)', color: '#fbbf24', label: '10:00 AM EXIT' };

  return (
    <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
      <td style={{ padding: '0.65rem 0.6rem', color: 'var(--text-secondary)', fontSize: '0.76rem' }}>
        <div style={{ color: '#34d399', fontWeight: 800, fontSize: '0.72rem' }}>{t.side || 'BUY'} {t.optType || ''}</div>
        <div>{t.entryTime}</div>
        {t.exitTime && <div style={{ color: 'var(--text-muted)' }}>Exit: {t.exitTime}</div>}
      </td>
      <td style={{ padding: '0.65rem 0.6rem', fontWeight: 700, color: '#fff' }}>
        <div>{formatSpacedContract(t.symbol)}</div>
        {t.reason && <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', fontWeight: 500 }}>{t.reason}</div>}
      </td>
      <td style={{ padding: '0.65rem 0.6rem' }}>
        <span style={{ padding: '0.16rem 0.5rem', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 800, background: badge.bg, color: badge.color }}>
          {badge.label}
        </span>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>{t.qty}</td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div style={{ color: '#fff', fontWeight: 700 }}>₹{buyPx.toFixed(2)}</div>
        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Val ₹{Math.round(buyVal).toLocaleString('en-IN')}</div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div style={{ color: '#38bdf8', fontWeight: 700 }}>₹{curOrExitPx.toFixed(2)}</div>
        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>
          {isOpen ? 'CMP' : 'Exit'} Val ₹{curOrExitVal.toLocaleString('en-IN')}
        </div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', fontSize: '0.75rem' }}>
        <div style={{ color: '#f87171' }}>SL ₹{t.stopLoss}</div>
        <div style={{ color: '#34d399' }}>TP ₹{t.targetPrice}</div>
      </td>
      <td style={{ padding: '0.65rem 0.6rem', color: '#fbbf24', fontSize: '0.76rem' }}>
        {isOpen ? 'Overnight Hold' : (t.exitReason || t.status)}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', color: gross >= 0 ? '#34d399' : '#f87171' }}>
        {formatInr(gross)}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', color: 'var(--text-muted)' }}>
        ₹{t.charges}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', textAlign: 'right', fontWeight: 800, color: net >= 0 ? '#34d399' : '#f87171' }}>
        <div>{formatInr(net)}</div>
        <div style={{ fontSize: '0.7rem', fontWeight: 600 }}>({net >= 0 ? '+' : ''}{t.returnPct}%)</div>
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
          ? 'Sent Telegram signal & P&L update!'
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
    const id = setInterval(() => loadData(false), 30000);
    return () => clearInterval(id);
  }, []);

  if (loading && !data) {
    return <Loader message="Loading NIFTY Quiet Breakout BTST signals & trade register..." minHeight="420px" />;
  }

  if (!data) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', border: '1px solid rgba(248,113,113,0.4)' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', margin: '0 auto 0.6rem' }} />
        <h3 style={{ color: '#fff', fontWeight: 700, marginBottom: '0.4rem' }}>NIFTY Quiet BTST Unavailable</h3>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1rem' }}>{error}</p>
        <button className="btn-primary" onClick={() => loadData(true)}>
          <RefreshCw size={15} /> Run Signal Check Now
        </button>
      </div>
    );
  }

  const sig = data.signal || {};
  const meta = data.strategyMeta || {};
  const s = data.summary || {};
  const trades = data.trades || [];
  const openTrades = trades.filter(t => t.status === 'OPEN');
  const closedTrades = trades.filter(t => t.status !== 'OPEN');
  const prev = data.previewContracts || {};
  const movePct = Number(sig.moveFromOpenPct || 0);
  const emaBull = Number(sig.ema9 || 0) > Number(sig.ema21 || 0);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', marginBottom: '2rem' }}>
      {/* Hero Header */}
      <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(52,211,153,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', color: '#34d399', fontSize: '0.76rem', fontWeight: 800, textTransform: 'uppercase' }}>
              <Zap size={15} /> ~₹10K Margin • 12+ DTE Overnight Buying • Mon/Wed/Thu/Fri Only
            </div>
            <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff', marginTop: '0.25rem' }}>
              {meta.name || 'NIFTY Quiet Breakout BTST (12+ DTE)'}
            </h2>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', marginTop: '0.45rem', flexWrap: 'wrap', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
                padding: '0.2rem 0.6rem', borderRadius: '999px', fontSize: '0.74rem', fontWeight: 700,
                background: 'rgba(52,211,153,0.16)', color: '#34d399', border: '1px solid rgba(52,211,153,0.35)',
              }}>
                <Radio size={12} /> Feed: {data.feedSource}
              </span>
              <span>Spot: <strong style={{ color: '#38bdf8' }}>₹{data.spot}</strong></span>
              <span>VIX: <strong>{data.vix}%</strong></span>
              <span>Updated: {data.updatedAt}</span>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadData(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> {loading ? 'Checking...' : 'Check Live Signal'}
            </button>
            <button className="btn-primary" onClick={handleNotify} disabled={sending} style={{ background: 'linear-gradient(135deg, #059669, #2563eb)' }}>
              <Bell size={15} /> {sending ? 'Sending...' : 'Send Telegram Alert'}
            </button>
          </div>
        </div>

        {/* Exit & Entry Rule Summary Bar */}
        <div style={{
          marginTop: '0.9rem', padding: '0.75rem 0.95rem', borderRadius: '8px',
          background: 'rgba(15,23,42,0.55)', border: '1px solid rgba(148,163,184,0.2)',
          fontSize: '0.78rem', color: 'var(--text-secondary)', display: 'flex', flexWrap: 'wrap', gap: '1.1rem',
        }}>
          <div><strong style={{ color: '#34d399' }}>Entry Window:</strong> 14:30 – 15:25 IST (No Tuesdays)</div>
          <div><strong style={{ color: '#f87171' }}>Stop-Loss:</strong> -25% Option Premium</div>
          <div><strong style={{ color: '#34d399' }}>Target:</strong> +45% Option Premium</div>
          <div><strong style={{ color: '#fbbf24' }}>Time Exit:</strong> Next Morning 10:00 IST</div>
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

      {/* Profit & Loss Scorecard */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(56,189,248,0.28)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.85rem' }}>
          <TrendingUp size={18} style={{ color: '#34d399' }} />
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', margin: 0 }}>Live Profit &amp; Loss Scorecard</h3>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.85rem' }}>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Total Net P&amp;L (After Charges)</div>
            <div className="mono" style={{ fontSize: '1.2rem', fontWeight: 800, color: (s.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(s.totalNetPnl)}
            </div>
          </div>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Realized Closed P&amp;L</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: (s.realizedNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(s.realizedNetPnl)}
            </div>
          </div>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Open MTM P&amp;L</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: (s.unrealizedNetPnl ?? 0) >= 0 ? '#38bdf8' : '#fbbf24' }}>
              {formatInr(s.unrealizedNetPnl)}
            </div>
          </div>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Open / Closed Trades</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: '#fff' }}>
              {s.openTrades ?? 0} open / {s.closedTrades ?? 0} closed
            </div>
          </div>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Wins / Win Rate</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: '#fbbf24' }}>
              {s.wins ?? 0}W - {s.losses ?? 0}L ({s.winRatePct ?? 0}%)
            </div>
          </div>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>2026 Charges Deducted</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: '#fbbf24' }}>
              ₹{Number(s.totalCharges ?? 0).toLocaleString('en-IN')}
            </div>
          </div>
        </div>
      </div>

      {/* Live Signal Evaluation & Ready Option Contracts */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(52,211,153,0.28)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.9rem' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
            <Activity size={17} style={{ color: '#34d399' }} /> Live Signal Scanner &amp; Next {prev.dteDays ?? 12}+ DTE Option Setups
          </h3>
          <span style={{
            padding: '0.24rem 0.7rem', borderRadius: '999px', fontSize: '0.76rem', fontWeight: 800,
            background: sig.signal ? 'rgba(16,185,129,0.22)' : (sig.isTuesdayBlocked ? 'rgba(248,113,113,0.18)' : 'rgba(251,191,36,0.16)'),
            color: sig.signal ? '#34d399' : (sig.isTuesdayBlocked ? '#f87171' : '#fbbf24'),
          }}>
            {sig.status || 'MONITORING'}
          </span>
        </div>

        {/* Live Technical Filter Readings */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.75rem', marginBottom: '1rem' }}>
          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Move From Open (Calm: 0.15%–0.60%)</div>
            <div className="mono" style={{ fontSize: '1rem', fontWeight: 800, color: movePct >= 0 ? '#34d399' : '#f87171', marginTop: '0.15rem' }}>
              {movePct >= 0 ? '+' : ''}{movePct}% (Open ₹{sig.dayOpen})
            </div>
          </div>
          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Prev Day Range (PDL / PDH)</div>
            <div className="mono" style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', marginTop: '0.15rem' }}>
              ₹{sig.prevDayLow} – ₹{sig.prevDayHigh}
            </div>
          </div>
          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Trend (9 EMA vs 21 EMA)</div>
            <div className="mono" style={{ fontSize: '1rem', fontWeight: 800, color: emaBull ? '#34d399' : '#f87171', marginTop: '0.15rem' }}>
              {sig.ema9} {emaBull ? '>' : '<'} {sig.ema21}
            </div>
          </div>
          <div style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>RSI(14) (CE 52–68 / PE 32–48)</div>
            <div className="mono" style={{ fontSize: '1rem', fontWeight: 800, color: '#38bdf8', marginTop: '0.15rem' }}>
              {sig.rsi14}
            </div>
          </div>
        </div>

        {/* Ready Signal Cards */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '1rem' }}>
          <SignalCandidateCard
            side="CE"
            contract={prev.ce}
            matched={sig.technicalMatch === 'CE'}
            blocked={sig.isTuesdayBlocked}
          />
          <SignalCandidateCard
            side="PE"
            contract={prev.pe}
            matched={sig.technicalMatch === 'PE'}
            blocked={sig.isTuesdayBlocked}
          />
        </div>
      </div>

      {/* Active Open Overnight Positions */}
      {openTrades.length > 0 && (
        <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(56,189,248,0.4)' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: '0 0 0.85rem' }}>
            <Clock size={17} style={{ color: '#38bdf8' }} /> Active Open Overnight BTST Position ({openTrades.length})
          </h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '0.85rem' }}>
            {openTrades.map(t => (
              <div key={t.tradeId} style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                <OptionLegCard
                  action="BUY"
                  instrument={t.symbol}
                  qty={t.qty}
                  entryRate={t.entryPrice}
                  currentRate={t.currentPrice}
                  explicitPnl={t.netPnl}
                />
                <div className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-secondary)', padding: '0 0.25rem', display: 'flex', justifyContent: 'space-between' }}>
                  <span>SL: <strong style={{ color: '#f87171' }}>₹{t.stopLoss}</strong> • Target: <strong style={{ color: '#34d399' }}>₹{t.targetPrice}</strong></span>
                  <span>Entry: {t.entryTime}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Closed Trades & Complete Signal History */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid var(--border-color)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.85rem' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
            <Target size={17} style={{ color: '#fbbf24' }} /> Closed Trades &amp; Signal History ({closedTrades.length} Closed / {trades.length} Total)
          </h3>
          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            Auto-tracked to persistent snapshot &amp; alerts fired on Entry, Target, SL &amp; 10:00 AM Exit
          </span>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', textAlign: 'left' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.12)', color: 'var(--text-muted)', fontSize: '0.72rem' }}>
                <th style={{ padding: '0.5rem 0.6rem' }}>Side &amp; Time</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Contract</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Status</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Qty</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Buy Price</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Current / Exit Price</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>SL / Target</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Exit Reason</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Gross P&amp;L</th>
                <th style={{ padding: '0.5rem 0.6rem' }}>Charges</th>
                <th style={{ padding: '0.5rem 0.6rem', textAlign: 'right' }}>Net Profit / Loss</th>
              </tr>
            </thead>
            <tbody>
              {trades.length === 0 ? (
                <tr>
                  <td colSpan={11} style={{ padding: '0.9rem 0.6rem', fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                      <ShieldCheck size={16} style={{ color: '#34d399', flexShrink: 0 }} />
                      <span>No BTST trades triggered yet — every entry automatically locks Buy Price, updates Current Price &amp; Gross/Net P&amp;L on each tick, and records Exit Price &amp; Final Profit/Loss on SL/Target/10:00 AM exit.</span>
                    </div>
                  </td>
                </tr>
              ) : (
                trades.map(t => <TradeLedgerRow key={t.tradeId} t={t} />)
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
