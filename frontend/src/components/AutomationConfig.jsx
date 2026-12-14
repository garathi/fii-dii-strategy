import React, { useState, useEffect } from 'react';
import { Settings, Save, Bell, Shield, Sliders, Radio } from 'lucide-react';

export default function AutomationConfig({ settings, onSaveSettings }) {
  const [formData, setFormData] = useState(settings || {
    minFiiThreshold: 500,
    minDiiThreshold: 300,
    riskPerTradePct: 2,
    telegramWebhookUrl: '',
    discordWebhookUrl: '',
    autoTradingEnabled: false
  });
  const [isSaved, setIsSaved] = useState(false);
  const [angelStatus, setAngelStatus] = useState(null);
  const [upstoxStatus, setUpstoxStatus] = useState(null);

  useEffect(() => {
    fetch('/api/angelone/status')
      .then(r => r.json())
      .then(d => { if (d.success) setAngelStatus(d); })
      .catch(() => {});
    fetch('/api/upstox/status')
      .then(r => r.json())
      .then(d => { if (d.success) setUpstoxStatus(d); })
      .catch(() => {});
  }, []);

  const handleSubmit = (e) => {
    e.preventDefault();
    onSaveSettings(formData);
    setIsSaved(true);
    setTimeout(() => setIsSaved(false), 3000);
  };

  return (
    <div className="glass-panel" style={{ padding: '1.75rem', marginBottom: '1.5rem' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1.25rem' }}>
        <Sliders size={20} style={{ color: 'var(--accent-purple)' }} />
        <h2 style={{ fontSize: '1.25rem', fontWeight: 700, color: '#fff' }}>Automation & Webhook Settings</h2>
      </div>

      <form onSubmit={handleSubmit} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem' }}>
        {/* Strategy Parameters */}
        <div style={{ background: 'rgba(255,255,255,0.02)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-color)' }}>
          <h3 style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fff', marginBottom: '1rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <Shield size={16} style={{ color: '#38bdf8' }} /> Risk & Threshold Triggers
          </h3>
          
          <div style={{ marginBottom: '1rem' }}>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: '0.35rem' }}>
              Minimum FII Net Buy/Sell Threshold (₹ Crores)
            </label>
            <input
              type="number"
              value={formData.minFiiThreshold}
              onChange={(e) => setFormData({ ...formData, minFiiThreshold: Number(e.target.value) })}
              style={{ width: '100%', background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: '#fff', padding: '0.5rem 0.75rem', borderRadius: '8px', fontSize: '0.85rem' }}
            />
          </div>

          <div style={{ marginBottom: '1rem' }}>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: '0.35rem' }}>
              Minimum DII Net Buy/Sell Threshold (₹ Crores)
            </label>
            <input
              type="number"
              value={formData.minDiiThreshold}
              onChange={(e) => setFormData({ ...formData, minDiiThreshold: Number(e.target.value) })}
              style={{ width: '100%', background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: '#fff', padding: '0.5rem 0.75rem', borderRadius: '8px', fontSize: '0.85rem' }}
            />
          </div>

          <div>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: '0.35rem' }}>
              Max Risk Per Trade (% of Account Equity)
            </label>
            <input
              type="number"
              value={formData.riskPerTradePct}
              onChange={(e) => setFormData({ ...formData, riskPerTradePct: Number(e.target.value) })}
              style={{ width: '100%', background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: '#fff', padding: '0.5rem 0.75rem', borderRadius: '8px', fontSize: '0.85rem' }}
            />
          </div>
        </div>

        {/* Notifications & Webhooks */}
        <div style={{ background: 'rgba(255,255,255,0.02)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-color)' }}>
          <h3 style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fff', marginBottom: '1rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <Bell size={16} style={{ color: '#fbbf24' }} /> Notification Webhooks
          </h3>

          <div style={{ marginBottom: '1rem' }}>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: '0.35rem' }}>
              Telegram Bot / Webhook URL
            </label>
            <input
              type="text"
              placeholder="https://api.telegram.org/bot<token>/sendMessage?chat_id=<id>"
              value={formData.telegramWebhookUrl}
              onChange={(e) => setFormData({ ...formData, telegramWebhookUrl: e.target.value })}
              style={{ width: '100%', background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: '#fff', padding: '0.5rem 0.75rem', borderRadius: '8px', fontSize: '0.85rem' }}
            />
          </div>

          <div style={{ marginBottom: '1rem' }}>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: '0.35rem' }}>
              Discord Webhook URL
            </label>
            <input
              type="text"
              placeholder="https://discord.com/api/webhooks/..."
              value={formData.discordWebhookUrl}
              onChange={(e) => setFormData({ ...formData, discordWebhookUrl: e.target.value })}
              style={{ width: '100%', background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: '#fff', padding: '0.5rem 0.75rem', borderRadius: '8px', fontSize: '0.85rem' }}
            />
          </div>

          <div style={{ marginTop: '1rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <button className="btn-primary" type="submit">
              <Save size={16} /> Save Configuration
            </button>
            {isSaved && <span style={{ color: '#34d399', fontSize: '0.85rem', fontWeight: 600 }}>✓ Saved!</span>}
          </div>
        </div>
      </form>

      {/* Upstox Read-Only Analytics Feed Status */}
      <div style={{ marginTop: '1.5rem', background: 'rgba(16,185,129,0.06)', padding: '1.25rem', borderRadius: '12px', border: '1px solid rgba(52,211,153,0.3)' }}>
        <h3 style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fff', marginBottom: '0.6rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <Radio size={16} style={{ color: upstoxStatus?.configured ? '#34d399' : '#fbbf24' }} />
          Upstox Read-Only Rates Feed: {upstoxStatus?.configured ? `Configured (${upstoxStatus.tokenSource})` : 'Not Set (Using NSE v3 / Yahoo Fallback)'}
        </h3>
        <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '0.7rem' }}>
          Used <strong>only</strong> to fetch live Spot, VIX &amp; Option Chain rates (zero order placement). Set your 1-year read-only <strong>Analytics Token</strong> in Render Dashboard → Environment (never enter an algo trading token):
        </p>
        <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', fontSize: '0.78rem', fontFamily: 'monospace' }}>
          <span style={{
            padding: '0.3rem 0.65rem', borderRadius: '6px',
            background: upstoxStatus?.configured ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.12)',
            color: upstoxStatus?.configured ? '#34d399' : '#fca5a5',
            border: `1px solid ${upstoxStatus?.configured ? 'rgba(52,211,153,0.35)' : 'rgba(248,113,113,0.3)'}`
          }}>
            {upstoxStatus?.configured ? '✓' : '✗'} UPSTOX_ANALYTICS_TOKEN (Read-Only)
          </span>
        </div>
      </div>

      {/* Angel One SmartAPI Environment Status */}
      <div style={{ marginTop: '1.5rem', background: 'rgba(255,255,255,0.02)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-color)' }}>
        <h3 style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fff', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <Radio size={16} style={{ color: angelStatus?.configured ? '#34d399' : '#fbbf24' }} />
          Angel One SmartAPI Live Feed Status: {angelStatus?.configured ? 'Configured' : 'Using Yahoo Fallback (Set Env Vars on Render / Local)'}
        </h3>
        <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '0.75rem' }}>
          For security, never paste credentials in code or UI. Add these 4 environment variables in Render Dashboard → Environment (or local <code>.env</code>):
        </p>
        <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', fontSize: '0.78rem', fontFamily: 'monospace' }}>
          {['ANGELONE_API_KEY', 'ANGELONE_CLIENT_CODE', 'ANGELONE_MPIN', 'ANGELONE_TOTP_SECRET'].map(key => {
            const ok = angelStatus?.envVarsPresent?.[key];
            return (
              <span key={key} style={{
                padding: '0.3rem 0.65rem', borderRadius: '6px',
                background: ok ? 'rgba(52,211,153,0.15)' : 'rgba(248,113,113,0.12)',
                color: ok ? '#34d399' : '#fca5a5',
                border: `1px solid ${ok ? 'rgba(52,211,153,0.35)' : 'rgba(248,113,113,0.3)'}`
              }}>
                {ok ? '✓' : '✗'} {key}
              </span>
            );
          })}
        </div>
      </div>
    </div>
  );
}
