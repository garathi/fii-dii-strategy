import React from 'react';

export function formatInr(val) {
  const num = Number(val || 0);
  const sign = num > 0 ? '+' : (num < 0 ? '-' : '');
  return `${sign}₹${Math.abs(num).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

export function formatSpacedContract(raw) {
  const s = String(raw || '').trim();
  const compact = s.match(/\bNIFTY(\d{2})([A-Z]{3})\d{2}(\d{4,5})(CE|PE)\b/i);
  if (compact) {
    const mCap = compact[2].charAt(0).toUpperCase() + compact[2].slice(1).toLowerCase();
    return (
      <span>
        Nifty <strong style={{ color: '#fff', fontSize: '1.05em' }}>{compact[3]}</strong> {compact[4].toUpperCase()} ({compact[1]} {mCap})
      </span>
    );
  }
  const spaced = s.match(/^Nifty\s+(\d{4,5})\s+(CE|PE)(.*)$/i);
  if (spaced) {
    return (
      <span>
        Nifty <strong style={{ color: '#fff', fontSize: '1.05em' }}>{spaced[1]}</strong> {spaced[2].toUpperCase()}{spaced[3]}
      </span>
    );
  }
  return <span>{s}</span>;
}

/**
 * Ticket-style Option Leg Card:
 * 1) BUY / SELL badge on top
 * 2) Instrument name on line 2
 * 3) Contract value & Qty on line 3
 * 4) Buy/Sell Rate in front + Current Rate
 * 5) Profit / Loss on the last line
 */
export default function OptionLegCard({
  action,
  instrument,
  qty,
  entryRate,
  currentRate,
  explicitPnl = null,
}) {
  const act = String(action || 'BUY').toUpperCase();
  const isSell = act === 'SELL';
  const absQty = Math.abs(Number(qty || 0));
  const hasEntry = entryRate !== null && entryRate !== undefined && !Number.isNaN(Number(entryRate));
  const entryNum = hasEntry ? Number(entryRate) : null;
  const currNum = currentRate !== null && currentRate !== undefined && !Number.isNaN(Number(currentRate))
    ? Number(currentRate)
    : entryNum;
  const refPrice = hasEntry ? entryNum : (currNum || 0);
  const contractValue = Math.round(refPrice * absQty);

  const pnlVal = explicitPnl !== null && explicitPnl !== undefined
    ? Number(explicitPnl)
    : (hasEntry && currNum !== null
      ? (isSell ? (entryNum - currNum) * absQty : (currNum - entryNum) * absQty)
      : 0);

  return (
    <div
      style={{
        padding: '0.85rem 1rem',
        borderRadius: '10px',
        background: 'rgba(15, 23, 42, 0.72)',
        border: `1px solid ${isSell ? 'rgba(244,114,182,0.35)' : 'rgba(52,211,153,0.35)'}`,
        display: 'flex',
        flexDirection: 'column',
        gap: '0.42rem',
      }}
    >
      {/* 1. BUY / SELL on top */}
      <div>
        <span
          style={{
            display: 'inline-block',
            padding: '0.16rem 0.6rem',
            borderRadius: '6px',
            fontSize: '0.72rem',
            fontWeight: 800,
            letterSpacing: '0.04em',
            background: isSell ? 'rgba(244,114,182,0.2)' : 'rgba(16,185,129,0.22)',
            color: isSell ? '#f472b6' : '#34d399',
            border: `1px solid ${isSell ? 'rgba(244,114,182,0.45)' : 'rgba(52,211,153,0.45)'}`,
          }}
        >
          {act}
        </span>
      </div>

      {/* 2. Instrument on second line */}
      <div style={{ fontSize: '0.96rem', fontWeight: 700, color: '#e2e8f0' }}>
        {formatSpacedContract(instrument)}
      </div>

      {/* 3. Contract value on third line */}
      <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
        Contract Value: <strong style={{ color: '#cbd5e1' }}>₹{contractValue.toLocaleString('en-IN')}</strong> ({absQty} Qty)
      </div>

      {/* 4. Sell or Buy Rate in front + Current Rate */}
      <div
        className="mono"
        style={{
          marginTop: '0.15rem',
          paddingTop: '0.45rem',
          borderTop: '1px solid rgba(255,255,255,0.08)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '0.5rem',
          fontSize: '0.82rem',
        }}
      >
        <span style={{ color: 'var(--text-muted)' }}>
          {isSell ? 'Sell Rate:' : 'Buy Rate:'}{' '}
          <strong style={{ color: '#fbbf24', fontSize: '0.92rem' }}>
            {hasEntry ? `₹${entryNum.toFixed(2)}` : 'Pending'}
          </strong>
        </span>
        <span style={{ color: 'var(--text-muted)' }}>
          Current:{' '}
          <strong style={{ color: '#38bdf8', fontSize: '0.92rem' }}>
            {currNum !== null ? `₹${currNum.toFixed(2)}` : '—'}
          </strong>
        </span>
      </div>

      {/* 5. Profit or Loss on last line */}
      <div
        className="mono"
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontSize: '0.85rem',
          paddingTop: '0.15rem',
        }}
      >
        <span style={{ color: 'var(--text-muted)' }}>Profit / Loss:</span>
        <strong
          style={{
            fontSize: '0.98rem',
            color: !hasEntry ? 'var(--text-muted)' : (pnlVal >= 0 ? '#34d399' : '#f87171'),
          }}
        >
          {hasEntry ? formatInr(pnlVal) : '₹0 (Pending)'}
        </strong>
      </div>
    </div>
  );
}
