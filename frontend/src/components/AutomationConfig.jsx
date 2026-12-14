import React, { useState, useEffect } from 'react';
import { Save, Bell, Sliders, Radio, Download, Upload, Database, CheckCircle, AlertTriangle } from 'lucide-react';

export default function AutomationConfig({ settings, onSaveSettings }) {
  const [formData, setFormData] = useState(settings || {
    telegramWebhookUrl: '',
    discordWebhookUrl: '',
  });
  const [isSaved, setIsSaved] = useState(false);
  const [upstoxStatus, setUpstoxStatus] = useState(null);
  const [snapInfo, setSnapInfo] = useState(null);
  const [snapToast, setSnapToast] = useState(null);

  const loadSnapshotInfo = () => {
    fetch('/api/ledger/snapshot')
      .then(r => r.json())
      .then(d => { if (d.success) setSnapInfo(d); })
      .catch(() => {});
  };

  useEffect(() => {
    fetch('/api/upstox/status')
      .then(r => r.json())
      .then(d => { if (d.success) setUpstoxStatus(d); })
      .catch(() => {});
    loadSnapshotInfo();
  }, []);

  const handleSubmit = (e) => {
    e.preventDefault();
    onSaveSettings(formData);
    setIsSaved(true);
    setTimeout(() => setIsSaved(false), 3000);
  };

  const handleRestoreFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setSnapToast(null);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const res = await fetch('/api/ledger/restore', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(parsed),
      }).then(r => r.json());
      if (res.success) {
        setSnapToast({ ok: true, text: `Restored locked entry rates across ${res.restoredCount} file(s)!` });
        loadSnapshotInfo();
      } else {
        setSnapToast({ ok: false, text: res.error || 'Restore failed' });
      }
    } catch (err) {
      setSnapToast({ ok: false, text: err.message || 'Invalid JSON snapshot file' });
    }
    e.target.value = '';
  };

  const fileCount = Object.keys(snapInfo?.files || {}).length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem', marginBottom: '2rem' }}>
      {/* File-Based Locked Trade Persistence (No DB Required) */}
      <div className="glass-panel" style={{ padding: '1.5rem', border: '1px solid rgba(56,189,248,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <h3 style={{ fontSize: '1.05rem', fontWeight: 800, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Database size={18} style={{ color: '#38bdf8' }} /> Saved Trade Rates Snapshot (File Persistence)
            </h3>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.3rem' }}>
              Render restarts wipe runtime memory unless saved in <code>backend/live_ledger_snapshot.json</code> ({fileCount} state file(s) backed up • Updated {snapInfo?.updatedAt || 'now'}). Download before pushing code or restore anytime without a database.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            <a
              href="/api/ledger/snapshot?download=1"
              className="btn-primary"
              style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '0.45rem' }}
            >
              <Download size={15} /> Download Snapshot JSON
            </a>
            <label className="btn-secondary" style={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: '0.45rem' }}>
              <Upload size={15} /> Restore Snapshot File
              <input type="file" accept=".json,application/json" onChange={handleRestoreFile} style={{ display: 'none' }} />
            </label>
          </div>
        </div>
        {snapToast && (
          <div style={{
            marginTop: '0.85rem', padding: '0.6rem 0.9rem', borderRadius: '8px', fontSize: '0.82rem', fontWeight: 600,
            display: 'flex', alignItems: 'center', gap: '0.45rem',
            background: snapToast.ok ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.15)',
            color: snapToast.ok ? '#34d399' : '#f87171',
          }}>
            {snapToast.ok ? <CheckCircle size={15} /> : <AlertTriangle size={15} />}
            <span>{snapToast.text}</span>
          </div>
        )}
      </div>

      {/* Telegram Webhooks + Upstox Feed Status */}
      <div className="glass-panel" style={{ padding: '1.5rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1.15rem' }}>
          <Sliders size={18} style={{ color: 'var(--accent-purple)' }} />
          <h2 style={{ fontSize: '1.15rem', fontWeight: 700, color: '#fff' }}>Alerts &amp; Market Feed Settings</h2>
        </div>

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
          <div>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '0.35rem', marginBottom: '0.35rem' }}>
              <Bell size={14} style={{ color: '#fbbf24' }} /> Telegram Bot Webhook URL
            </label>
            <input
              type="text"
              placeholder="https://api.telegram.org/bot<token>/sendMessage?chat_id=<id>"
              value={formData.telegramWebhookUrl || ''}
              onChange={(e) => setFormData({ ...formData, telegramWebhookUrl: e.target.value })}
              style={{ width: '100%', background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: '#fff', padding: '0.55rem 0.75rem', borderRadius: '8px', fontSize: '0.85rem' }}
            />
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <button className="btn-primary" type="submit">
              <Save size={15} /> Save Webhook
            </button>
            {isSaved && <span style={{ color: '#34d399', fontSize: '0.85rem', fontWeight: 600 }}>✓ Saved!</span>}
          </div>
        </form>

        <div style={{ background: 'rgba(16,185,129,0.06)', padding: '1.1rem', borderRadius: '10px', border: '1px solid rgba(52,211,153,0.3)' }}>
          <h3 style={{ fontSize: '0.92rem', fontWeight: 700, color: '#fff', marginBottom: '0.45rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <Radio size={15} style={{ color: upstoxStatus?.configured ? '#34d399' : '#fbbf24' }} />
            Upstox Read-Only Rates Feed: {upstoxStatus?.configured ? `Configured (${upstoxStatus.tokenSource})` : 'Not Set (Using NSE / Yahoo Fallback)'}
          </h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '0.6rem' }}>
            Used only to fetch live Spot, VIX &amp; Option Chain LTPs. Set once in Render Dashboard → Environment so it persists across every deploy.
          </p>
          <span style={{
            display: 'inline-block', padding: '0.28rem 0.65rem', borderRadius: '6px', fontSize: '0.76rem', fontFamily: 'monospace',
            background: upstoxStatus?.configured ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.12)',
            color: upstoxStatus?.configured ? '#34d399' : '#fca5a5',
            border: `1px solid ${upstoxStatus?.configured ? 'rgba(52,211,153,0.35)' : 'rgba(248,113,113,0.3)'}`
          }}>
            {upstoxStatus?.configured ? '✓' : '✗'} UPSTOX_ANALYTICS_TOKEN (Read-Only)
          </span>
        </div>
      </div>
    </div>
  );
}
