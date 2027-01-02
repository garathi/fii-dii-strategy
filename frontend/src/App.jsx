import React, { useState, useEffect } from 'react';
import { Activity, RefreshCw, Sliders, Layers, CheckCircle, Sparkles, Award, Filter, Zap, TrendingUp, Rocket } from 'lucide-react';
import AutomationConfig from './components/AutomationConfig';
import DualEngineStrategy from './components/DualEngineStrategy';
import IndiaProPicksTab from './components/IndiaProPicksTab';
import FiveStrategyPortfolioTab from './components/FiveStrategyPortfolioTab';
import FnoGoldmineTab from './components/FnoGoldmineTab';
import BtstBuyingCompareTab from './components/BtstBuyingCompareTab';
import SahiVwapEmaTab from './components/SahiVwapEmaTab';
import MultibaggerTab from './components/MultibaggerTab';

export default function App() {
  const [settings, setSettings] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [activeTab, setActiveTab] = useState('portfolio5');
  const [refreshKey, setRefreshKey] = useState(0);
  const [showRefreshBanner, setShowRefreshBanner] = useState(false);

  const loadSettings = async () => {
    try {
      const settingsRes = await fetch('/api/settings').then(res => res.json());
      if (settingsRes.success) setSettings(settingsRes.settings);
    } catch (err) {
      console.error('Error loading settings:', err);
    }
  };

  const refreshAllRates = async () => {
    setRefreshing(true);
    try {
      await fetch('/api/refresh-all-rates', { method: 'POST' }).catch(() => {});
      setRefreshKey(prev => prev + 1);
      setShowRefreshBanner(true);
      setTimeout(() => setShowRefreshBanner(false), 4000);
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const handleSaveSettings = async (newSettings) => {
    try {
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newSettings),
      });
      const data = await res.json();
      if (data.success) setSettings(data.settings);
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <div style={{ maxWidth: '1400px', margin: '0 auto', padding: '1.5rem 1rem 3rem' }}>
      {/* Clean Top Header Bar */}
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', paddingBottom: '1.25rem', borderBottom: '1px solid var(--border-color)', flexWrap: 'wrap', gap: '1rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
          <div style={{ background: 'linear-gradient(135deg, #2563eb, #8b5cf6)', padding: '0.65rem', borderRadius: '12px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff', boxShadow: '0 4px 14px rgba(37,99,235,0.4)' }}>
            <Activity size={24} />
          </div>
          <div>
            <h1 style={{ fontSize: '1.4rem', fontWeight: 800, color: '#fff', letterSpacing: '-0.02em' }}>
              Nifty &amp; ProPicks Trading Desk
            </h1>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              Live Upstox / NSE Rates • Locked Trade Persistence • Telegram Alerts
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', color: 'var(--text-muted)', background: 'rgba(255,255,255,0.03)', padding: '0.4rem 0.75rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
            <span className="live-pulse"></span>
            NSE Feed: <strong style={{ color: '#34d399' }}>Active</strong>
          </div>
          <button className="btn-secondary" onClick={refreshAllRates} disabled={refreshing} style={{ background: 'var(--accent-cyan)', color: '#000', fontWeight: 800 }}>
            <RefreshCw size={16} className={refreshing ? 'spin' : ''} /> {refreshing ? 'Refreshing...' : 'Refresh All Rates'}
          </button>
        </div>
      </header>

      {showRefreshBanner && (
        <div style={{ marginBottom: '1.5rem', padding: '0.75rem 1.25rem', background: 'rgba(52,211,153,0.15)', border: '1px solid #34d399', borderRadius: '10px', color: '#34d399', fontSize: '0.85rem', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
          <CheckCircle size={18} />
          <span>Live market prices, option chain LTPs, and active positions refreshed.</span>
        </div>
      )}

      {/* Daily Active Tabs Only */}
      <nav style={{ display: 'flex', gap: '0.75rem', marginBottom: '1.5rem', flexWrap: 'wrap' }}>
        <button
          className={`btn-secondary ${activeTab === 'portfolio5' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('portfolio5')}
          style={{ background: activeTab === 'portfolio5' ? 'linear-gradient(135deg, #059669, #2563eb)' : '' }}
        >
          <Award size={16} /> Top 5 Strategies
        </button>
        <button
          className={`btn-secondary ${activeTab === 'dual' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('dual')}
          style={{ background: activeTab === 'dual' ? 'linear-gradient(135deg, #10b981, #059669)' : '' }}
        >
          <Layers size={16} /> Nifty 15m ORB (Engine B)
        </button>
        <button
          className={`btn-secondary ${activeTab === 'propicks' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('propicks')}
          style={{ background: activeTab === 'propicks' ? 'linear-gradient(135deg, #f59e0b, #d97706)' : '' }}
        >
          <Sparkles size={16} /> India AI Baskets
        </button>
        <button
          className={`btn-secondary ${activeTab === 'fnorsi15' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('fnorsi15')}
          style={{ background: activeTab === 'fnorsi15' ? 'linear-gradient(135deg, #0d9488, #0284c7)' : '' }}
        >
          <Filter size={16} /> F&amp;O RSI &lt; 15
        </button>
        <button
          className={`btn-secondary ${activeTab === 'btst' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('btst')}
          style={{ background: activeTab === 'btst' ? 'linear-gradient(135deg, #7c3aed, #2563eb)' : '' }}
        >
          <Zap size={16} /> NIFTY Quiet BTST
        </button>
        <button
          className={`btn-secondary ${activeTab === 'sahi' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('sahi')}
          style={{ background: activeTab === 'sahi' ? 'linear-gradient(135deg, #0284c7, #059669)' : '' }}
        >
          <TrendingUp size={16} /> Sahi VWAP+EMA (D &amp; E)
        </button>
        <button
          className={`btn-secondary ${activeTab === 'multibagger' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('multibagger')}
          style={{ background: activeTab === 'multibagger' ? 'linear-gradient(135deg, #f59e0b, #ea580c)' : '' }}
        >
          <Rocket size={16} /> 5x Multibagger VCP
        </button>
        <button
          className={`btn-secondary ${activeTab === 'settings' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('settings')}
          style={{ background: activeTab === 'settings' ? 'linear-gradient(135deg, #2563eb, #3b82f6)' : '' }}
        >
          <Sliders size={16} /> Settings
        </button>
      </nav>

      {activeTab === 'portfolio5' && <FiveStrategyPortfolioTab key={`port5-${refreshKey}`} />}
      {activeTab === 'dual' && <DualEngineStrategy key={`dual-${refreshKey}`} />}
      {activeTab === 'propicks' && <IndiaProPicksTab key={`propicks-${refreshKey}`} />}
      {activeTab === 'fnorsi15' && <FnoGoldmineTab key={`fnorsi15-${refreshKey}`} />}
      {activeTab === 'btst' && <BtstBuyingCompareTab key={`btst-${refreshKey}`} />}
      {activeTab === 'sahi' && <SahiVwapEmaTab key={`sahi-${refreshKey}`} />}
      {activeTab === 'multibagger' && <MultibaggerTab key={`multibagger-${refreshKey}`} />}
      {activeTab === 'settings' && <AutomationConfig settings={settings} onSaveSettings={handleSaveSettings} />}
    </div>
  );
}
