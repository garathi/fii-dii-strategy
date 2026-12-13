import React, { useState, useEffect } from 'react';
import { Activity, RefreshCw, BarChart2, Sliders, Layers, ShieldCheck, CheckCircle, Sparkles, AlertTriangle, Award } from 'lucide-react';
import SentimentGauge from './components/SentimentGauge';
import FiiDiiChart from './components/FiiDiiChart';
import StrategyCards from './components/StrategyCards';
import AutomationConfig from './components/AutomationConfig';
import InstitutionalRatioStrategy from './components/InstitutionalRatioStrategy';
import DualEngineStrategy from './components/DualEngineStrategy';
import IndiaProPicksTab from './components/IndiaProPicksTab';
import FiveStrategyPortfolioTab from './components/FiveStrategyPortfolioTab';
import Loader from './components/Loader';

export default function App() {
  const [todayData, setTodayData] = useState(null);
  const [historyData, setHistoryData] = useState([]);
  const [tradeLogs, setTradeLogs] = useState([]);
  const [settings, setSettings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);
  const [isTriggering, setIsTriggering] = useState(false);
  const [activeTab, setActiveTab] = useState('dashboard');
  const [refreshKey, setRefreshKey] = useState(0);
  const [showRefreshBanner, setShowRefreshBanner] = useState(false);

  const fetchData = async (runRefresh = false) => {
    setLoading(true);
    setFetchError(null);
    try {
      if (runRefresh) {
        await fetch('/api/refresh-all-rates', { method: 'POST' }).catch(() => {});
      }

      const [todayRes, historyRes, logsRes, settingsRes] = await Promise.all([
        fetch('/api/fii-dii/today').then(res => res.json()),
        fetch('/api/fii-dii/history?days=30').then(res => res.json()),
        fetch('/api/trade-log').then(res => res.json()),
        fetch('/api/settings').then(res => res.json())
      ]);

      if (todayRes.success) setTodayData(todayRes);
      else setFetchError(todayRes.error || 'Failed to load landing dashboard data.');
      if (historyRes.success) setHistoryData(historyRes.history);
      if (logsRes.success) setTradeLogs(logsRes.trades);
      if (settingsRes.success) setSettings(settingsRes.settings);

      if (runRefresh) {
        setRefreshKey(prev => prev + 1);
        setShowRefreshBanner(true);
        setTimeout(() => setShowRefreshBanner(false), 4000);
      }
    } catch (err) {
      console.error('Error fetching FII/DII data:', err);
      setFetchError(err.message || 'Backend connection error.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData(false);

    const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsHost = import.meta.env.DEV ? '127.0.0.1:5000' : window.location.host;
    const ws = new WebSocket(`${wsProtocol}//${wsHost}`);

    ws.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (payload.type === 'TICKER_UPDATE') {
          setTodayData(prev => prev ? { ...prev, analysis: payload.data } : prev);
        }
      } catch (e) {}
    };

    return () => ws.close();
  }, []);

  const handleTriggerSignal = async () => {
    setIsTriggering(true);
    try {
      const res = await fetch('/api/trigger-signal', { method: 'POST' });
      const data = await res.json();
      if (data.success) {
        const logsRes = await fetch('/api/trade-log').then(r => r.json());
        if (logsRes.success) setTradeLogs(logsRes.trades);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setIsTriggering(false);
    }
  };

  const handleSaveSettings = async (newSettings) => {
    try {
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newSettings)
      });
      const data = await res.json();
      if (data.success) setSettings(data.settings);
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <div style={{ maxWidth: '1400px', margin: '0 auto', padding: '1.5rem 1rem 3rem' }}>
      {/* Top Header Bar */}
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', paddingBottom: '1.25rem', borderBottom: '1px solid var(--border-color)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
          <div style={{ background: 'linear-gradient(135deg, #2563eb, #8b5cf6)', padding: '0.65rem', borderRadius: '12px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff', boxShadow: '0 4px 14px rgba(37,99,235,0.4)' }}>
            <Activity size={24} />
          </div>
          <div>
            <h1 style={{ fontSize: '1.45rem', fontWeight: 800, color: '#fff', letterSpacing: '-0.02em' }}>
              FII & DII Strategy Automation
            </h1>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              Triple Confirmation (20/100 DMA + RSI) & Real-Time Price Engine
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', color: 'var(--text-muted)', background: 'rgba(255,255,255,0.03)', padding: '0.4rem 0.75rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
            <span className="live-pulse"></span>
            NSE Market Feed: <strong style={{ color: '#34d399' }}>Active</strong>
          </div>
          <button className="btn-secondary" onClick={() => fetchData(true)} disabled={loading} style={{ background: 'var(--accent-cyan)', color: '#000', fontWeight: 800 }}>
            <RefreshCw size={16} className={loading ? 'spin' : ''} /> Refresh All Rates
          </button>
        </div>
      </header>

      {/* Refresh Confirmation Toast Banner */}
      {showRefreshBanner && (
        <div style={{ marginBottom: '1.5rem', padding: '0.75rem 1.25rem', background: 'rgba(52,211,153,0.15)', border: '1px solid #34d399', borderRadius: '10px', color: '#34d399', fontSize: '0.85rem', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '0.6rem', boxShadow: '0 4px 14px rgba(52,211,153,0.2)' }}>
          <CheckCircle size={18} />
          <span>✓ Live market prices, option chain LTPs, and strategy signals refreshed across all tabs!</span>
        </div>
      )}

      {/* Navigation Tabs */}
      <nav style={{ display: 'flex', gap: '0.75rem', marginBottom: '1.5rem', flexWrap: 'wrap' }}>
        <button
          className={`btn-secondary ${activeTab === 'dashboard' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('dashboard')}
          style={{ background: activeTab === 'dashboard' ? 'linear-gradient(135deg, #2563eb, #3b82f6)' : '' }}
        >
          <BarChart2 size={16} /> Live Dashboard (FII/DII Strategy)
        </button>
        <button
          className={`btn-secondary ${activeTab === 'portfolio5' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('portfolio5')}
          style={{ background: activeTab === 'portfolio5' ? 'linear-gradient(135deg, #059669, #2563eb)' : '' }}
        >
          <Award size={16} /> 5-Strategy Portfolio &amp; Monthly P&amp;L
        </button>
        <button
          className={`btn-secondary ${activeTab === 'dual' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('dual')}
          style={{ background: activeTab === 'dual' ? 'linear-gradient(135deg, #10b981, #059669)' : '' }}
        >
          <Layers size={16} /> Dual-Engine Nifty (VRP + ORB)
        </button>
        <button
          className={`btn-secondary ${activeTab === 'propicks' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('propicks')}
          style={{ background: activeTab === 'propicks' ? 'linear-gradient(135deg, #f59e0b, #d97706)' : '' }}
        >
          <Sparkles size={16} /> India AI Baskets (ProPicks)
        </button>
        <button
          className={`btn-secondary ${activeTab === 'ratio' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('ratio')}
          style={{ background: activeTab === 'ratio' ? 'linear-gradient(135deg, #0284c7, #38bdf8)' : '' }}
        >
          <ShieldCheck size={16} /> 1:2 Institutional Ratio
        </button>
        <button
          className={`btn-secondary ${activeTab === 'settings' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('settings')}
          style={{ background: activeTab === 'settings' ? 'linear-gradient(135deg, #2563eb, #3b82f6)' : '' }}
        >
          <Sliders size={16} /> Automation Settings
        </button>
      </nav>

      {/* Live Dashboard Tab: Pure FII/DII Strategy Recommendation */}
      {activeTab === 'dashboard' && (
        loading && !todayData ? (
          <Loader message="Loading Live Market Overview and FII/DII Data..." minHeight="500px" />
        ) : !todayData ? (
          <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', border: '1px solid rgba(248,113,113,0.4)' }}>
            <AlertTriangle size={28} style={{ color: '#f87171', marginBottom: '0.75rem' }} />
            <h3 style={{ color: '#fff', fontWeight: 700, marginBottom: '0.4rem' }}>Unable to Load Dashboard Data</h3>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1rem' }}>
              {fetchError || 'No response received from backend API.'}
            </p>
            <button className="btn-primary" onClick={() => fetchData(false)}>
              <RefreshCw size={15} /> Retry Now
            </button>
          </div>
        ) : (
          <>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.3fr', gap: '1.5rem', marginBottom: '1.5rem' }}>
              <SentimentGauge
                analysis={todayData?.analysis}
                rawData={todayData?.raw}
                onTriggerSignal={handleTriggerSignal}
                isTriggering={isTriggering}
              />
              <FiiDiiChart history={historyData} />
            </div>

            <StrategyCards
              strategy={todayData?.analysis?.recommendedStrategy}
              tradeLogs={tradeLogs}
              onTriggerSignal={handleTriggerSignal}
              isTriggering={isTriggering}
            />
          </>
        )
      )}

      {/* 5-Strategy Paper Portfolio & Monthly P&L Tab */}
      {activeTab === 'portfolio5' && (
        <FiveStrategyPortfolioTab key={`port5-${refreshKey}`} />
      )}

      {/* Dual-Engine Nifty Tab */}
      {activeTab === 'dual' && (
        <DualEngineStrategy key={`dual-${refreshKey}`} />
      )}

      {/* India ProPicks AI Monitor Tab */}
      {activeTab === 'propicks' && (
        <IndiaProPicksTab key={`propicks-${refreshKey}`} />
      )}

      {/* Dedicated 1:2 Ratio Strategy Tab */}
      {activeTab === 'ratio' && (
        <InstitutionalRatioStrategy key={`ratio-${refreshKey}`} />
      )}

      {/* Automation Settings Tab */}
      {activeTab === 'settings' && settings && (
        <AutomationConfig settings={settings} onSaveSettings={handleSaveSettings} />
      )}
    </div>
  );
}
