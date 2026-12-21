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

      {/* Earnings + Entry/SL/Target */}
      <div
        className="mono"
        style={{
          marginTop: '0.75rem', padding: '0.7rem 0.85rem', borderRadius: '8px',
          background: 'rgba(0,0,0,0.28)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.5rem', fontSize: '0.78rem',
        }}
      >
        <div><span style={{ color: 'var(--text-muted)' }}>Earnings:</span> <strong style={{ color: '#34d399' }}>EPS ₹{item.trailingEps ?? 'Pos'}</strong>{item.profitMarginPct != null ? ` (${item.profitMarginPct}% Mgn)` : ''}</div>
        <div><span style={{ color: 'var(--text-muted)' }}>Entry Trigger:</span> <strong style={{ color: '#fff' }}>₹{item.entryTrigger}</strong></div>
        <div><span style={{ color: 'var(--text-muted)' }}>1H Stop-Loss:</span> <strong style={{ color: '#f87171' }}>₹{item.stopLoss}</strong></div>
        <div><span style={{ color: 'var(--text-muted)' }}>+3.5% Target:</span> <strong style={{ color: '#34d399' }}>₹{item.targetPrice}</strong></div>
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
          ? `Sent Telegram alert for ${res.alertResult.count} Goldmine F&O stock(s)!`
          : (res.alertResult?.reason || 'No RSI < 15 Goldmine stocks right now to send.'),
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
    return <Loader message="Scanning 218 NSE F&O stocks for Hourly RSI < 15, positive earnings & clean news..." minHeight="420px" />;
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

      {/* Exact 1H RSI < 15 Goldmine Matches */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
        <h3 style={{ fontSize: '1rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.45rem', margin: 0 }}>
          <Activity size={17} style={{ color: '#34d399' }} /> Exact 1H RSI &lt; 15 + Positive Earnings + Clean News ({goldmine.length})
        </h3>
        {goldmine.length === 0 ? (
          <div className="glass-panel" style={{ padding: '1.15rem', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
            No NSE F&amp;O stock currently has <strong>1H RSI &lt; 15</strong> with positive earnings and clean news (extreme washouts are rare and typically appear during sharp market pullbacks).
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
