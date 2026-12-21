import React, { useState, useEffect } from 'react';
import {
  Activity,
  AlertTriangle,
  Bell,
  CheckCircle,
  ExternalLink,
  Newspaper,
  RefreshCw,
  ShieldCheck,
  Target,
  TrendingUp,
} from 'lucide-react';
import Loader from './Loader';

function StockSignalCard({ item, highlight }) {
  const isReady = item.tier === 'GOLDMINE_READY';
  const badgeColor = isReady
    ? { bg: 'rgba(16,185,129,0.22)', text: '#34d399', border: 'rgba(52,211,153,0.45)', label: 'BUY READY (1H GREEN CLOSE)' }
    : highlight
      ? { bg: 'rgba(251,191,36,0.18)', text: '#fbbf24', border: 'rgba(251,191,36,0.45)', label: 'RSI < 15 WATCH (WAIT 1H GREEN)' }
      : { bg: 'rgba(56,189,248,0.14)', text: '#7dd3fc', border: 'rgba(56,189,248,0.35)', label: 'NEAR OVERSOLD WATCH' };

  return (
    <div
      className="glass-panel"
      style={{
        padding: '1.15rem 1.25rem',
        border: `1px solid ${badgeColor.border}`,
        background: highlight ? 'linear-gradient(135deg, rgba(16,185,129,0.08), rgba(14,116,144,0.08))' : undefined,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '0.6rem' }}>
        <div>
          <span
            style={{
              display: 'inline-block', padding: '0.16rem 0.55rem', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 800,
              background: badgeColor.bg, color: badgeColor.text, border: `1px solid ${badgeColor.border}`,
            }}
          >
            {badgeColor.label}
          </span>
          <div style={{ fontSize: '1.1rem', fontWeight: 800, color: '#fff', marginTop: '0.35rem' }}>
            {item.symbol} <span className="mono" style={{ fontSize: '0.95rem', color: '#38bdf8' }}>₹{item.price}</span>{' '}
            <span className="mono" style={{ fontSize: '0.8rem', color: item.dayChangePct >= 0 ? '#34d399' : '#f87171' }}>
              ({item.dayChangePct >= 0 ? '+' : ''}{item.dayChangePct}%)
            </span>
          </div>
        </div>

        <div className="mono" style={{ textAlign: 'right', fontSize: '0.82rem' }}>
          <div style={{ color: '#fbbf24', fontWeight: 800 }}>1H RSI: {item.hourlyRsi}</div>
          <div style={{ color: 'var(--text-secondary)' }}>Daily RSI: {item.dailyRsi}</div>
        </div>
      </div>

      {/* Earnings + Entry/SL/Target + R:R */}
      <div
        className="mono"
        style={{
          marginTop: '0.75rem', padding: '0.7rem 0.85rem', borderRadius: '8px',
          background: 'rgba(0,0,0,0.28)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.5rem', fontSize: '0.78rem',
        }}
      >
        <div><span style={{ color: 'var(--text-muted)' }}>Earnings:</span> <strong style={{ color: '#34d399' }}>EPS ₹{item.trailingEps ?? 'Pos'}</strong>{item.profitMarginPct != null ? ` (${item.profitMarginPct}% Mgn)` : ''}</div>
        <div><span style={{ color: 'var(--text-muted)' }}>Entry Trigger:</span> <strong style={{ color: '#fff' }}>₹{item.entryTrigger}</strong></div>
        <div><span style={{ color: 'var(--text-muted)' }}>Stop-Loss:</span> <strong style={{ color: '#f87171' }}>₹{item.stopLoss}</strong> <span style={{ color: '#fca5a5' }}>(-{item.slPct ?? 1.72}%)</span></div>
        <div><span style={{ color: 'var(--text-muted)' }}>Target:</span> <strong style={{ color: '#34d399' }}>₹{item.targetPrice}</strong> <span style={{ color: '#6ee7b7' }}>(+{item.targetPct ?? 3.5}% • {item.riskReward || '1:2.0'})</span></div>
      </div>

      {/* Clean News Check */}
      <div style={{ marginTop: '0.65rem', fontSize: '0.76rem', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
        <Newspaper size={14} style={{ color: '#34d399', flexShrink: 0 }} />
        <strong style={{ color: '#34d399' }}>Clean News ({item.newsSource === 'GOOGLE_NEWS_RSS' ? 'Google News' : item.newsSource || 'News'}):</strong>
        <span>{item.latestHeadline}</span>
        {item.latestLink && (
          <a href={item.latestLink} target="_blank" rel="noreferrer" style={{ color: '#38bdf8', display: 'inline-flex', alignItems: 'center', gap: '0.2rem' }}>
            Read <ExternalLink size={11} />
          </a>
        )}
      </div>
    </div>
  );
}

function CallRow({ call }) {
  const isOpen = call.status === 'OPEN';
  const isTarget = call.status === 'TARGET_HIT';
  const isSl = call.status === 'SL_HIT';
  const net = Number(call.netPnl || 0);
  const netColor = net >= 0 ? '#34d399' : '#f87171';
  const statusBadge = isOpen
    ? { bg: 'rgba(56,189,248,0.16)', color: '#7dd3fc', label: 'OPEN' }
    : isTarget
      ? { bg: 'rgba(16,185,129,0.2)', color: '#34d399', label: 'TARGET HIT' }
      : isSl
        ? { bg: 'rgba(248,113,113,0.2)', color: '#f87171', label: 'SL HIT' }
        : { bg: 'rgba(251,191,36,0.18)', color: '#fbbf24', label: call.status };

  return (
    <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
      <td style={{ padding: '0.65rem 0.6rem', fontWeight: 700, color: '#fff' }}>
        <div>{call.symbol}</div>
        <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', fontWeight: 500 }}>{call.entryTime}</div>
      </td>
      <td style={{ padding: '0.65rem 0.6rem' }}>
        <span style={{ padding: '0.16rem 0.5rem', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 800, background: statusBadge.bg, color: statusBadge.color }}>
          {statusBadge.label}
        </span>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div>₹{call.entryPrice}</div>
        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Qty {call.qty}</div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div style={{ color: '#f87171' }}>SL ₹{call.stopLoss}</div>
        <div style={{ color: '#34d399' }}>TP ₹{call.targetPrice}</div>
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem' }}>
        <div>{isOpen ? `CMP ₹${call.currentPrice}` : `Exit ₹${call.exitPrice}`}</div>
        {!isOpen && call.exitReason && <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>{call.exitReason}</div>}
      </td>
      <td className="mono" style={{ padding: '0.65rem 0.6rem', textAlign: 'right', fontWeight: 800, color: netColor }}>
        <div>{net >= 0 ? '+' : ''}₹{net.toFixed(0)}</div>
        <div style={{ fontSize: '0.7rem', fontWeight: 600 }}>({net >= 0 ? '+' : ''}{call.returnPct}% • Chg ₹{call.charges})</div>
      </td>
    </tr>
  );
}

export default function FnoGoldmineTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);
  const [sending, setSending] = useState(false);
  const [toast, setToast] = useState(null);

  const loadScreener = async (runFresh = false) => {
    setLoading(true);
    setFetchError(null);
    try {
      const url = runFresh ? '/api/fno-rsi15/scan-now' : '/api/fno-rsi15/status';
      const opts = runFresh
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notify: true }) }
        : {};
      const httpRes = await fetch(url, opts);
      if (!httpRes.ok) throw new Error(`HTTP ${httpRes.status}`);
      const res = await httpRes.json();
      if (!res.success || !res.data) throw new Error(res.error || 'No F&O RSI<15 scan data available yet.');
      setData(res.data);
      if (runFresh) {
        setToast({ ok: true, text: `Scanned ${res.data.scannedCount} NSE F&O stocks cleanly.` });
      }
    } catch (e) {
      setFetchError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const handleNotify = async () => {
    setSending(true);
    setToast(null);
    try {
      const res = await fetch('/api/fno-rsi15/notify-now', { method: 'POST' }).then(r => r.json());
      if (res.data) setData(res.data);
      setToast({
        ok: Boolean(res.alertResult?.sent),
        text: res.alertResult?.sent
          ? `Sent Telegram alert (${res.alertResult.count} item(s))!`
          : (res.alertResult?.reason || 'No open call exits or Goldmine stocks right now to send.'),
      });
    } catch (e) {
      setToast({ ok: false, text: e.message });
    } finally {
      setSending(false);
    }
  };

  useEffect(() => {
    loadScreener(false);
  }, []);

  if (loading && !data) {
    return <Loader message="Scanning 218 NSE F&O stocks for Hourly RSI < 15, positive earnings & Google News..." minHeight="420px" />;
  }

  if (!data) {
    return (
      <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', border: '1px solid rgba(248,113,113,0.4)' }}>
        <AlertTriangle size={28} style={{ color: '#f87171', margin: '0 auto 0.6rem' }} />
        <h3 style={{ color: '#fff', fontWeight: 700, marginBottom: '0.4rem' }}>F&amp;O RSI &lt; 15 Screener Unavailable</h3>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1rem' }}>{fetchError}</p>
        <button className="btn-primary" onClick={() => loadScreener(true)}>
          <RefreshCw size={15} /> Run Live F&amp;O Scan
        </button>
      </div>
    );
  }

  const s = data.summary || {};
  const goldmine = data.goldmineMatches || [];
  const watch = data.oversoldWatch || [];
  const rejected = data.rejectedRisk || [];
  const ledger = data.callLedger || {};
  const cs = ledger.summary || {};
  const allCalls = ledger.allCalls || [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', marginBottom: '2rem' }}>
      {/* Header & Controls */}
      <div className="glass-panel" style={{ padding: '1.35rem', border: '1px solid rgba(52,211,153,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', color: '#34d399', fontSize: '0.76rem', fontWeight: 800, textTransform: 'uppercase' }}>
              <ShieldCheck size={15} /> NSE F&amp;O Screener • Daily &lt; 30 &amp; Hourly RSI &lt; 15 + Earnings + Google News
            </div>
            <h2 style={{ fontSize: '1.3rem', fontWeight: 800, color: '#fff', marginTop: '0.25rem' }}>
              F&amp;O Goldmine Capitulation Scanner
            </h2>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.2rem' }}>
              Scanned {data.scannedCount} / {data.universeCount} active F&amp;O equities • Feeds: {data.feeds?.shortlistQuotes || 'YAHOO'} + {data.feeds?.newsFeed || 'GOOGLE_NEWS_RSS'} • Updated {data.updatedAt}
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <button className="btn-secondary" onClick={() => loadScreener(true)} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'spin' : ''} /> {loading ? 'Scanning...' : 'Scan 218 F&O Now'}
            </button>
            <button className="btn-primary" onClick={handleNotify} disabled={sending} style={{ background: 'linear-gradient(135deg, #059669, #2563eb)' }}>
              <Bell size={15} /> {sending ? 'Sending...' : 'Send Telegram Alert'}
            </button>
          </div>
        </div>

        {/* Standard SL & Target Reference Box */}
        <div style={{
          marginTop: '0.9rem', padding: '0.7rem 0.95rem', borderRadius: '8px',
          background: 'rgba(15,23,42,0.55)', border: '1px solid rgba(148,163,184,0.2)',
          fontSize: '0.78rem', color: 'var(--text-secondary)', display: 'flex', flexWrap: 'wrap', gap: '1.2rem',
        }}>
          <div><strong style={{ color: '#f87171' }}>Normal Stop-Loss:</strong> 1H Red-Candle Low (~1.5%–2.5%, backtest median <strong>1.72%</strong>)</div>
          <div><strong style={{ color: '#34d399' }}>Normal Target:</strong> <strong>+3.50%</strong> swing target (~<strong>1 : 2.0</strong> Risk:Reward) or 5 trading days</div>
          <div><strong style={{ color: '#38bdf8' }}>Auto-Alerts:</strong> Telegram fires on New Buy Call, Target Hit 🎯, and SL Hit 🛑 every 5 mins</div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.85rem', marginTop: '1rem' }}>
          <div style={{ padding: '0.8rem 1rem', borderRadius: '10px', background: 'rgba(16,185,129,0.1)', border: '1px solid rgba(52,211,153,0.3)' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>1H RSI &lt; 15 Goldmine Matches</div>
            <div className="mono" style={{ fontSize: '1.3rem', fontWeight: 800, color: '#34d399' }}>
              {s.goldmineCount || 0} <span style={{ fontSize: '0.75rem', fontWeight: 500 }}>({s.readyBreakoutCount || 0} Buy Ready)</span>
            </div>
          </div>
          <div style={{ padding: '0.8rem 1rem', borderRadius: '10px', background: 'rgba(56,189,248,0.08)', border: '1px solid rgba(56,189,248,0.28)' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>Oversold Watchlist (1H &lt; 22 / D &lt; 30)</div>
            <div className="mono" style={{ fontSize: '1.3rem', fontWeight: 800, color: '#38bdf8' }}>{s.oversoldWatchCount || 0}</div>
          </div>
          <div style={{ padding: '0.8rem 1rem', borderRadius: '10px', background: 'rgba(248,113,113,0.08)', border: '1px solid rgba(248,113,113,0.25)' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>Blocked (Bad Earnings / News)</div>
            <div className="mono" style={{ fontSize: '1.3rem', fontWeight: 800, color: '#f87171' }}>{s.rejectedRiskCount || 0}</div>
          </div>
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

      {/* Calls Register & Profit/Loss Tracker */}
      <div className="glass-panel" style={{ padding: '1.25rem', border: '1px solid rgba(56,189,248,0.28)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.9rem' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
            <Target size={17} style={{ color: '#38bdf8' }} /> Live Call Ledger, SL/Target Status &amp; P&amp;L (₹1,00,000 Paper / Call)
          </h3>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(135px, 1fr))', gap: '0.65rem', marginBottom: '1rem' }}>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Total Calls</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#fff' }}>{cs.totalCalls ?? 0}</div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Open / Closed</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#38bdf8' }}>{cs.openCalls ?? 0} / {cs.closedCalls ?? 0}</div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Target / SL Hits</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#34d399' }}>
              {cs.targetHits ?? 0} 🎯 / <span style={{ color: '#f87171' }}>{cs.slHits ?? 0} 🛑</span>
            </div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Win Rate</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: '#fbbf24' }}>{cs.winRatePct ?? 0}%</div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Realized Net P&amp;L</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: (cs.realizedNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {(cs.realizedNetPnl ?? 0) >= 0 ? '+' : ''}₹{cs.realizedNetPnl ?? 0}
            </div>
          </div>
          <div style={{ padding: '0.65rem 0.8rem', borderRadius: '8px', background: 'rgba(0,0,0,0.25)' }}>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Total Net P&amp;L (incl. Open)</div>
            <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 800, color: (cs.totalNetPnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
              {(cs.totalNetPnl ?? 0) >= 0 ? '+' : ''}₹{cs.totalNetPnl ?? 0}
            </div>
          </div>
        </div>

        {allCalls.length === 0 ? (
          <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', padding: '0.4rem 0' }}>
            No activated buy calls yet — calls automatically log here as soon as a <strong>Daily RSI &lt; 30 + 1H RSI &lt; 15</strong> stock prints a <strong>1H green breakout candle</strong>.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', textAlign: 'left' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.12)', color: 'var(--text-muted)', fontSize: '0.72rem' }}>
                  <th style={{ padding: '0.5rem 0.6rem' }}>Stock &amp; Entry Time</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>Status</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>Buy &amp; Qty</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>SL / Target</th>
                  <th style={{ padding: '0.5rem 0.6rem' }}>CMP / Exit</th>
                  <th style={{ padding: '0.5rem 0.6rem', textAlign: 'right' }}>Net P&amp;L</th>
                </tr>
              </thead>
              <tbody>
                {allCalls.map(c => <CallRow key={c.callId} call={c} />)}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Exact 1H RSI < 15 Goldmine Matches */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
        <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
          <Activity size={17} style={{ color: '#34d399' }} /> Exact Daily &lt; 30 &amp; 1H RSI &lt; 15 + Earnings + Google News ({goldmine.length})
        </h3>
        {goldmine.length === 0 ? (
          <div className="glass-panel" style={{ padding: '1.15rem', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
            No NSE F&amp;O stock currently has <strong>Daily RSI &lt; 30 &amp; 1H RSI &lt; 15</strong> with positive earnings and clean news.
          </div>
        ) : goldmine.map(item => <StockSignalCard key={item.symbol} item={item} highlight />)}
      </div>

      {/* Nearest Watchlist */}
      {watch.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
          <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
            <TrendingUp size={17} style={{ color: '#38bdf8' }} /> Nearest Clean F&amp;O Watchlist (1H RSI &lt; 22 or Daily RSI &lt; 30) ({watch.length})
          </h3>
          {watch.map(item => <StockSignalCard key={item.symbol} item={item} highlight={false} />)}
        </div>
      )}

      {/* Blocked Stocks (Bad Earnings or Negative News) */}
      {rejected.length > 0 && (
        <div className="glass-panel" style={{ padding: '1.15rem', border: '1px solid rgba(248,113,113,0.3)' }}>
          <h3 style={{ fontSize: '0.92rem', fontWeight: 800, color: '#fca5a5', marginBottom: '0.6rem' }}>
            Oversold F&amp;O Stocks Blocked by Earnings / News Filter ({rejected.length})
          </h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
            {rejected.map(r => (
              <div key={r.symbol}>
                <strong style={{ color: '#fff' }}>{r.symbol}</strong> (1H RSI {r.hourlyRsi}, Daily RSI {r.dailyRsi}) —{' '}
                {!r.positiveEarnings ? <span style={{ color: '#f87171' }}>Negative/Unavailable Earnings (EPS: {r.trailingEps ?? 'N/A'})</span> : null}
                {!r.cleanNews ? (
                  <span style={{ color: '#fbbf24' }}>
                    {!r.positiveEarnings ? ' • ' : ''}Negative News ({r.negativeFlags?.[0]?.keyword}): &ldquo;{r.negativeFlags?.[0]?.headline}&rdquo;
                  </span>
                ) : null}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
