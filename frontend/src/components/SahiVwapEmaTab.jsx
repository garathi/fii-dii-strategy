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
} from 'lucide-react';
import Loader from './Loader';
import OptionLegCard, { formatInr, formatSpacedContract } from './OptionLegCard';

function VariantSignalCard({ title, subtitle, modData, contractCe, contractPe, isOverlap }) {
  const sig = modData?.signal || modData?.technicalMatch;
  const activeContract = sig === 'CE' ? contractCe : (sig === 'PE' ? contractPe : null);
  const triggered = Boolean(modData?.signal);
  const skippedExp = String(modData?.status || '').includes('SKIPPED_EXPIRY');
  const badge = triggered
    ? { bg: 'rgba(16,185,129,0.22)', color: '#34d399', label: `SIGNAL: BUY ${sig}${isOverlap ? ' (A+ OVERLAP)' : ''}` }
    : skippedExp
      ? { bg: 'rgba(248,113,113,0.16)', color: '#f87171', label: 'EXPIRY DAY SKIPPED' }
      : { bg: 'rgba(251,191,36,0.16)', color: '#fbbf24', label: 'WATCHING 5m CROSS' };

  return (
    <div
      className="glass-panel"
      style={{
        padding: '1.15rem 1.25rem',
        border: `1px solid ${triggered ? 'rgba(52,211,153,0.55)' : 'var(--border-color)'}`,
        background: triggered ? 'linear-gradient(135deg, rgba(16,185,129,0.1), rgba(14,116,144,0.08))' : undefined,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
        <span style={{ padding: '0.18rem 0.58rem', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 800, background: badge.bg, color: badge.color }}>
          {badge.label}
        </span>
        {activeContract && (
          <span className="mono" style={{ fontSize: '0.76rem', color: '#7dd3fc' }}>
            {formatSpacedContract(activeContract.symbol)} @ ₹{activeContract.ltp}
          </span>
        )}
      </div>
      <div style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', marginTop: '0.5rem' }}>{title}</div>
      <div style={{ fontSize: '0.77rem', color: 'var(--text-secondary)', marginTop: '0.2rem' }}>{subtitle}</div>
      <div className="mono" style={{ marginTop: '0.65rem', padding: '0.55rem 0.75rem', borderRadius: '8px', background: 'rgba(0,0,0,0.28)', fontSize: '0.76rem', color: triggered ? '#34d399' : '#cbd5e1' }}>
        {modData?.status || 'WATCHING'}
      </div>
    </div>
  );
}

function SahiTradeRow({ t }) {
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
      ? { bg: 'rgba(16,185,129,0.2)', color: '#34d399', label: 'TARGET HIT (+60%)' }
      : t.status === 'BE_STOP'
        ? { bg: 'rgba(52,211,153,0.18)', color: '#6ee7b7', label: 'BE LOCK EXIT' }
        : t.status === 'SL_HIT'
          ? { bg: 'rgba(248,113,113,0.2)', color: '#f87171', label: 'SL HIT (-20%)' }
          : { bg: 'rgba(251,191,36,0.18)', color: '#fbbf24', label: '15:15 EOD EXIT' };

  return (
    <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
      <td style={{ padding: '0.65rem 0.6rem', fontSize: '0.75rem' }}>
        <div style={{ display: 'flex', gap: '0.35rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{
            padding: '0.14rem 0.45rem', borderRadius: '6px', fontWeight: 800, fontSize: '0.68rem',
            background: t.strategyCode === 'MOD_D' ? 'rgba(168,85,247,0.2)' : 'rgba(56,189,248,0.2)',
            color: t.strategyCode === 'MOD_D' ? '#d8b4fe' : '#7dd3fc',
          }}>
            {t.strategyCode}
          </span>
          {t.isOverlapConsensus && (
            <span style={{ padding: '0.12rem 0.4rem', borderRadius: '6px', fontWeight: 800, fontSize: '0.65rem', background: 'rgba(251,191,36,0.2)', color: '#fbbf24' }}>
              A+ OVERLAP
            </span>
          )}
        </div>
        <div style={{ color: 'var(--text-secondary)', marginTop: '0.2rem' }}>{t.entryTime}</div>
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
        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Val ₹{curOrExitVal.toLocaleString('en-IN')}</div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', fontSize: '0.75rem' }}>
        <div style={{ color: t.breakevenLocked ? '#6ee7b7' : '#f87171' }}>
          {t.breakevenLocked ? 'BE SL' : 'SL'} ₹{t.stopLoss}
        </div>
        <div style={{ color: '#34d399' }}>TP ₹{t.targetPrice}</div>
      </td>
      <td style={{ padding: '0.65rem 0.6rem', color: '#fbbf24', fontSize: '0.75rem' }}>
        {isOpen ? (t.breakevenLocked ? 'BE Locked (+2%)' : 'Active Intraday') : (t.exitReason || t.status)}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', color: gross >= 0 ? '#34d399' : '#f87171' }}>
        {formatInr(gross)}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', color: 'var(--text-muted)' }}>₹{t.charges}</td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', textAlign: 'right', fontWeight: 800, color: net >= 0 ? '#34d399' : '#f87171' }}>
        <div>{formatInr(net)}</div>
        <div style={{ fontSize: '0.7rem', fontWeight: 600 }}>({net >= 0 ? '+' : ''}{t.returnPct}%)</div>
      </td>
    </tr>
  );
}

export default function SahiVwapEmaTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  const [toast, setToast] = useState(null);
  const [filterCode, setFilterCode] = useState('ALL');

  const loadData = async (runFresh = false) => {
    setLoading(true);
    setError(null);
    try {
      const url = runFresh ? '/api/sahi-vwap-ema/run-now' : '/api/sahi-vwap-ema/status';
      const opts = runFresh
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: true }) }
        : {};
      const httpRes = await fetch(url, opts);
      if (!httpRes.ok) throw new Error(`HTTP ${httpRes.status}`);
      const res = await httpRes.json();
      if (!res.success || !res.data) throw new Error(res.error || 'No Sahi VWAP+EMA state available yet');
      setData(res.data);
      if (runFresh) {
        setToast({ ok: true, text: 'Evaluated live Mod D & Mod E signals.' });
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
      const res = await fetch('/api/sahi-vwap-ema/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.data) setData(res.data);
      setToast({
        ok: Boolean(res.alertResult?.sent),
        text: res.alertResult?.sent ? 'Sent Telegram signal & P&L update!' : (res.alertResult?.reason || 'No alert sent.'),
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
    return <Loader message="Evaluating @Sahi_HQ VWAP + 9/21 EMA (Mod D & Mod E)..." minHeight="420px" />;
  }

  if (!data) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', border: '1px solid rgba(248,113,113,0.4)' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', margin: '0 auto 0.6rem' }} />
        <h3 style={{ color: '#fff', fontWeight: 700, marginBottom: '0.4rem' }}>Sahi VWAP+EMA Unavailable</h3>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1rem' }}>{error}</p>
        <button className="btn-primary" onClick={() => loadData(true)}>
          <RefreshCw size={15} /> Run Sahi VWAP+EMA Now
        </button>
      </div>
    );
  }

  const sig = data.signals || {};
  const sc = data.summary?.combined || {};
  const sd = data.summary?.modD || {};
  const se = data.summary?.modE || {};
  const trades = data.trades || [];
  const filteredTrades = filterCode === 'ALL' ? trades : trades.filter(t => t.strategyCode === filterCode);
  const openTrades = trades.filter(t => t.status === 'OPEN');
  const prev = data.previewContracts || {};

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', marginBottom: '2rem' }}>
      {/* Header */}
      <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(56,189,248,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', color: '#38bdf8', fontSize: '0.76rem', fontWeight: 800, textTransform: 'uppercase' }}>
              <Activity size={15} /> @Sahi_HQ 5m VWAP + Fresh 9/21 EMA • ~₹10K/Lot • 2+ DTE
            </div>
            <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff', marginTop: '0.25rem' }}>
              Sahi VWAP + 9/21 EMA (Mod D &amp; Mod E Dual-Tracker)
            </h2>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', marginTop: '0.45rem', flexWrap: 'wrap', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '0.35rem', padding: '0.2rem 0.6rem', borderRadius: '999px', fontSize: '0.74rem', fontWeight: 700,
                background: 'rgba(52,211,153,0.16)', color: '#34d399', border: '1px solid rgba(52,211,153,0.35)',
              }}>
                <Radio size={12} /> {data.feedSource} ({data.vwapSource})
              </span>
              <span>Spot: <strong style={{ color: '#38bdf8' }}>₹{data.spot}</strong></span>
              <span>VWAP: <strong style={{ color: '#fbbf24' }}>₹{sig.vwap}</strong> ({sig.vwapDistPct}%)</span>
              <span>Daily 20EMA: <strong>₹{sig.dailyEma20 ?? 'N/A'}</strong></span>
              <span>Updated: {data.updatedAt}</span>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadData(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> {loading ? 'Checking...' : 'Check Live Signals'}
            </button>
            <button className="btn-primary" onClick={handleNotify} disabled={sending} style={{ background: 'linear-gradient(135deg, #0284c7, #059669)' }}>
              <Bell size={15} /> {sending ? 'Sending...' : 'Send Telegram Update'}
            </button>
          </div>
        </div>

        <div style={{
          marginTop: '0.9rem', padding: '0.75rem 0.95rem', borderRadius: '8px',
          background: 'rgba(15,23,42,0.55)', border: '1px solid rgba(148,163,184,0.2)',
          fontSize: '0.78rem', color: 'var(--text-secondary)', display: 'flex', flexWrap: 'wrap', gap: '1.1rem',
        }}>
          <div><strong style={{ color: '#f87171' }}>Stop-Loss:</strong> -20%</div>
          <div><strong style={{ color: '#6ee7b7' }}>Breakeven Lock:</strong> Move SL to Cost (+2%) at +30%</div>
          <div><strong style={{ color: '#34d399' }}>Target:</strong> +60% Option Gain</div>
          <div><strong style={{ color: '#fbbf24' }}>EOD Exit:</strong> 15:15 IST (Intraday)</div>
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

      {/* Profit & Loss Scorecard (Combined + Mod D + Mod E) */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(52,211,153,0.3)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.85rem' }}>
          <TrendingUp size={18} style={{ color: '#34d399' }} />
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', margin: 0 }}>Profit &amp; Loss Scorecard (Independent Mod D, Mod E &amp; Combined)</h3>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(165px, 1fr))', gap: '0.85rem' }}>
          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(16,185,129,0.08)', border: '1px solid rgba(52,211,153,0.28)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Combined Net P&amp;L ({sc.totalTrades ?? 0}T)</div>
            <div className="mono" style={{ fontSize: '1.2rem', fontWeight: 800, color: (sc.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(sc.totalNetPnl)}
            </div>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>WR {sc.winRatePct ?? 0}% • Open {sc.openTrades ?? 0} / Closed {sc.closedTrades ?? 0}</div>
          </div>

          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(168,85,247,0.08)', border: '1px solid rgba(168,85,247,0.28)' }}>
            <div style={{ fontSize: '0.72rem', color: '#d8b4fe' }}>Mod D (Daily 20EMA + Non-Exp)</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: (sd.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(sd.totalNetPnl)}
            </div>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{sd.totalTrades ?? 0}T • {sd.wins ?? 0}W-{sd.losses ?? 0}L ({sd.winRatePct ?? 0}%)</div>
          </div>

          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(56,189,248,0.08)', border: '1px solid rgba(56,189,248,0.28)' }}>
            <div style={{ fontSize: '0.72rem', color: '#7dd3fc' }}>Mod E (VWAP ≤ 0.35% All-Days)</div>
            <div className="mono" style={{ fontSize: '1.15rem', fontWeight: 800, color: (se.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {formatInr(se.totalNetPnl)}
            </div>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{se.totalTrades ?? 0}T • {se.wins ?? 0}W-{se.losses ?? 0}L ({se.winRatePct ?? 0}%)</div>
          </div>

          <div style={{ padding: '0.8rem', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Realized / Open MTM</div>
            <div className="mono" style={{ fontSize: '1rem', fontWeight: 800, color: '#fff' }}>
              {formatInr(sc.realizedNetPnl)} / <span style={{ color: '#38bdf8' }}>{formatInr(sc.unrealizedNetPnl)}</span>
            </div>
            <div style={{ fontSize: '0.7rem', color: '#fbbf24' }}>Charges ₹{Number(sc.totalCharges ?? 0).toLocaleString('en-IN')}</div>
          </div>
        </div>
      </div>

      {/* Live Dual Signals Side-by-Side + Candidate Contracts */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(330px, 1fr))', gap: '1rem' }}>
        <VariantSignalCard
          title="Strategy D: Daily 20 EMA + Skip Expiry"
          subtitle="High-conviction trend filter (53.2% 2Y WR, PF 2.89, -₹4,966 1Y DD). Overlap with E marks A+ setups."
          modData={sig.modD}
          contractCe={prev.ce}
          contractPe={prev.pe}
          isOverlap={sig.overlapConsensus}
        />
        <VariantSignalCard
          title="Strategy E: Tight-VWAP (<= 0.35%) All-Days"
          subtitle="Active all trading days when 9/21 cross occurs near Session VWAP (no extended breakout chasing)."
          modData={sig.modE}
          contractCe={prev.ce}
          contractPe={prev.pe}
          isOverlap={sig.overlapConsensus}
        />
      </div>

      {/* Standby 2+ DTE Candidate Contracts */}
      <div className="glass-panel" style={{ padding: '1rem 1.25rem' }}>
        <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-secondary)', marginBottom: '0.55rem' }}>
          Next {prev.dteDays ?? 2}+ DTE Target (~₹150) Option Strikes ({prev.expiry} • 65 Qty/Lot • {prev.source})
        </div>
        <div className="mono" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '0.75rem', fontSize: '0.82rem' }}>
          <div style={{ padding: '0.65rem 0.85rem', borderRadius: '8px', background: 'rgba(16,185,129,0.08)', border: '1px solid rgba(52,211,153,0.25)' }}>
            <strong style={{ color: '#34d399' }}>CALL:</strong> {formatSpacedContract(prev.ce?.symbol)} @ <strong>₹{prev.ce?.ltp}</strong> (Val ₹{Number(prev.ce?.costPerLot || 0).toLocaleString('en-IN')})
          </div>
          <div style={{ padding: '0.65rem 0.85rem', borderRadius: '8px', background: 'rgba(248,113,113,0.08)', border: '1px solid rgba(248,113,113,0.25)' }}>
            <strong style={{ color: '#f87171' }}>PUT:</strong> {formatSpacedContract(prev.pe?.symbol)} @ <strong>₹{prev.pe?.ltp}</strong> (Val ₹{Number(prev.pe?.costPerLot || 0).toLocaleString('en-IN')})
          </div>
        </div>
      </div>

      {/* Active Open Positions */}
      {openTrades.length > 0 && (
        <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(56,189,248,0.4)' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: '0 0 0.85rem' }}>
            <Clock size={17} style={{ color: '#38bdf8' }} /> Active Open Intraday Positions ({openTrades.length})
          </h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: '0.85rem' }}>
            {openTrades.map(t => (
              <div key={t.tradeId} style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                <div style={{ fontSize: '0.72rem', fontWeight: 800, color: t.strategyCode === 'MOD_D' ? '#d8b4fe' : '#7dd3fc' }}>
                  {t.strategyCode} {t.isOverlapConsensus ? '• A+ OVERLAP' : ''}
                </div>
                <OptionLegCard
                  action="BUY"
                  instrument={t.symbol}
                  qty={t.qty}
                  entryRate={t.buyPrice ?? t.entryPrice}
                  currentRate={t.currentPrice}
                  explicitPnl={t.netPnl}
                />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Full Trade Register */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid var(--border-color)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.6rem', marginBottom: '0.85rem' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
            <Target size={17} style={{ color: '#fbbf24' }} /> Closed Trades &amp; Signal Register ({filteredTrades.length})
          </h3>
          <div style={{ display: 'flex', gap: '0.45rem' }}>
            {['ALL', 'MOD_D', 'MOD_E'].map(code => (
              <button
                key={code}
                className={`btn-secondary ${filterCode === code ? 'btn-primary' : ''}`}
                onClick={() => setFilterCode(code)}
                style={{ padding: '0.25rem 0.65rem', fontSize: '0.74rem' }}
              >
                {code === 'ALL' ? 'All Trades' : code}
              </button>
            ))}
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', textAlign: 'left' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.12)', color: 'var(--text-muted)', fontSize: '0.72rem' }}>
                <th style={{ padding: '0.5rem 0.6rem' }}>Strategy &amp; Time</th>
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
              {filteredTrades.length === 0 ? (
                <tr>
                  <td colSpan={11} style={{ padding: '0.9rem 0.6rem', fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                      <ShieldCheck size={16} style={{ color: '#34d399', flexShrink: 0 }} />
                      <span>No Mod D or Mod E trades logged yet — every live signal automatically locks Buy Price, updates Current Price &amp; BE Lock (+30% → Cost+2%), and tracks Net Profit/Loss here and on Telegram.</span>
                    </div>
                  </td>
                </tr>
              ) : (
                filteredTrades.map(t => <SahiTradeRow key={t.tradeId} t={t} />)
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
