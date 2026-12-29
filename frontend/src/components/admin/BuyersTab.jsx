import React, { useState } from 'react';
import { ShoppingBag, Power, Play, Clock } from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
import OrderPaymentRefs from '../shared/OrderPaymentRefs';

export default function BuyersTab() {
  const { buyers, buyerMode, agentsStatus, loadAllAdminData } = useAdmin();
  const { refreshCatalog, refreshOrders, showToast } = useStore();

  const shopperAgent = agentsStatus?.agents?.buyer_agents;
  const isSimActive = Boolean(agentsStatus?.is_running_24_7 && shopperAgent?.enabled);
  const gateway = buyerMode === 'razorpay_test';
  const working = shopperAgent?.status === 'EXECUTING';
  const [triggeringId, setTriggeringId] = useState(null);
  const [fleetInterval, setFleetInterval] = useState(60);
  const [buyerIntervals, setBuyerIntervals] = useState({});
  const [savingIntervalId, setSavingIntervalId] = useState(null);

  // Toggle master simulation
  const handleToggleSimulation = async () => {
    try {
      const res = await api.toggleAIBuyers();
      showToast(res.message || 'Simulation state updated', 'info');
      await loadAllAdminData();
    } catch (e) {
      showToast(e.message, 'error');
    }
  };

  // Trigger individual or all buyers
  const handleTriggerBuyer = async (buyerId = 'all') => {
    setTriggeringId(buyerId);
    try {
      const res = await api.triggerAIBuyer(buyerId);
      showToast(res.message || 'Shopper cycle queued. Results appear on the shopper cards.', 'info');
      await Promise.all([loadAllAdminData(), refreshCatalog(), refreshOrders()]);
    } catch (e) {
      showToast(e.message, 'error');
    } finally {
      setTriggeringId(null);
    }
  };

  // Update interval
  const handleUpdateInterval = async (buyerId = 'all', explicitVal = null) => {
    const rawVal = explicitVal !== null ? explicitVal : (buyerId === 'all' ? fleetInterval : buyerIntervals[buyerId]);
    const val = parseInt(rawVal);
    if (!val || val < 5) {
      showToast('Interval must be at least 5 seconds', 'error');
      return;
    }

    setSavingIntervalId(buyerId);
    try {
      const res = await api.updateBuyerInterval(buyerId, val);
      if (buyerId === 'all') setFleetInterval(val);
      showToast(res.message || `Shopper interval set to ${val}s!`, 'success');
      await loadAllAdminData();
    } catch (e) {
      showToast(e.message, 'error');
    } finally {
      setSavingIntervalId(null);
    }
  };

  if (buyerMode === 'unavailable') return <p className="glass-panel">Enable shopper simulation in the server configuration to run AI shoppers.</p>;
  if (!buyerMode) return <p role="status">Connecting to the shopper fleet…</p>;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.75rem' }}>
      {/* Intro & Master Controls */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.4rem', fontWeight: 800, color: 'var(--text-primary)' }}>
            AI shoppers
          </h2>
          <p style={{ fontSize: '0.82rem', color: '#94a3b8' }}>
            {gateway ? 'Shopper cycles sign AP2 approvals and complete Razorpay’s hosted test payment. The verified orders appear in Orders & delivery.' : 'Five shopper personas exercise purchases and returns using simulated payments. Orders appear in Orders & delivery.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
          <button
            className="action-btn"
            style={{
              background: isSimActive ? 'rgba(16, 185, 129, 0.15)' : 'rgba(244, 63, 94, 0.15)',
              borderColor: isSimActive ? 'rgba(16, 185, 129, 0.4)' : 'rgba(244, 63, 94, 0.4)',
              color: isSimActive ? '#4a7042' : '#fb7185'
            }}
            onClick={handleToggleSimulation}
          >
            <Power size={15} />
            <span>{isSimActive ? 'Schedule active' : shopperAgent?.enabled ? 'Scheduler offline' : 'Schedule paused'}</span>
          </button>

          <button
            className="action-btn primary"
            onClick={() => handleTriggerBuyer('all')}
            disabled={working || triggeringId !== null}
          >
            <ShoppingBag size={15} />
            <span>{triggeringId === 'all' ? 'Triggering Fleet...' : 'Trigger All 5 Shoppers Now'}</span>
          </button>
        </div>
      </div>

      {/* Fleet Browsing Interval Control Panel */}
      <div className="glass-panel" style={{ padding: '1rem 1.25rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
          <Clock size={18} style={{ color: '#7a6f50' }} />
          <div>
            <strong style={{ fontSize: '0.9rem', color: 'var(--text-primary)' }}>Autonomous Fleet Browsing Schedule</strong>
            <div style={{ fontSize: '0.74rem', color: '#94a3b8' }}>Control how frequently AI personas make autonomous purchase and evaluation runs.</div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <span style={{ fontSize: '0.75rem', color: '#94a3b8' }}>Presets:</span>
          {[30, 60, 120, 300].map(sec => (
            <button
              key={sec}
              type="button"
              className="action-btn"
              style={{
                padding: '0.2rem 0.55rem',
                fontSize: '0.72rem',
                background: fleetInterval === sec ? 'rgba(192, 132, 252, 0.25)' : 'rgba(255, 255, 255, 0.05)',
                borderColor: fleetInterval === sec ? 'rgba(192, 132, 252, 0.5)' : 'rgba(255, 255, 255, 0.1)',
                color: fleetInterval === sec ? '#7a6f50' : '#94a3b8'
              }}
              onClick={() => handleUpdateInterval('all', sec)}
            >
              {sec}s
            </button>
          ))}

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', marginLeft: '0.5rem' }}>
            <input
              type="number"
              min="5"
              max="3600"
              className="form-input"
              style={{ width: '80px', padding: '0.35rem 0.5rem', fontSize: '0.8rem' }}
              value={fleetInterval}
              onChange={(e) => setFleetInterval(e.target.value)}
            />
            <button
              className="action-btn"
              style={{ padding: '0.35rem 0.75rem', fontSize: '0.75rem' }}
              onClick={() => handleUpdateInterval('all')}
              disabled={savingIntervalId === 'all'}
            >
              {savingIntervalId === 'all' ? 'Saving...' : 'Set Fleet Interval'}
            </button>
          </div>
        </div>
      </div>

      {/* 5 AI Buyer Persona Cards Grid */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
        gap: '1.25rem'
      }}>
        {buyers.map((buyer) => {
          const buyerInterval = buyerIntervals[buyer.id] !== undefined
            ? buyerIntervals[buyer.id]
            : (buyer.interval_seconds || 60);

          return (
            <div
              key={buyer.id}
              className="product-card"
              style={{ padding: '1.25rem', gap: '0.85rem', display: 'flex', flexDirection: 'column' }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                  <span style={{ fontSize: '2rem' }}>{buyer.avatar || '🤖'}</span>
                  <div>
                    <h4 style={{ fontSize: '1rem', fontWeight: 800, color: 'var(--text-primary)' }}>{buyer.name}</h4>
                    <span style={{ fontSize: '0.72rem', color: '#7a6f50', fontWeight: 600 }}>
                      {buyer.persona_title}
                    </span>
                  </div>
                </div>

                <span style={{
                  fontSize: '0.68rem',
                  fontWeight: 700,
                  background: 'rgba(6, 182, 212, 0.15)',
                  color: '#4a7042',
                  padding: '0.15rem 0.5rem',
                  borderRadius: '9999px'
                }}>
                  {gateway ? 'AP2 · Razorpay test' : 'Simulated checkout'}
                </span>
              </div>

              <p style={{ fontSize: '0.78rem', color: '#94a3b8', lineHeight: 1.4 }}>
                {buyer.description}
              </p>

              <div style={{
                background: 'var(--bg-surface)',
                borderRadius: '8px',
                padding: '0.75rem',
                display: 'flex',
                flexDirection: 'column',
                gap: '0.35rem',
                fontSize: '0.76rem',
                border: '1px solid rgba(255, 255, 255, 0.05)'
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}>Preferred:</span>
                  <strong style={{ color: 'var(--text-primary)' }}>{(buyer.preferred_categories || []).join(', ')}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}> {gateway ? 'Captured test spend' : 'Simulated spend'}</span>
                  <strong style={{ color: '#4a7042', fontFamily: 'monospace' }}>
                    ₹{Number(buyer.total_spent || 0).toFixed(2)}
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}>Orders / Returns:</span>
                  <strong style={{ color: 'var(--text-primary)' }}>
                    {buyer.orders_count || 0} orders • {buyer.returns_count || 0} returns
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}>Cycle Interval:</span>
                  <strong style={{ color: '#7a6f50' }}>
                    Every {buyer.interval_seconds || 60}s
                  </strong>
                </div>
              </div>

              {/* Individual Shopper Interval Row */}
              <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                <input
                  type="number"
                  min="5"
                  max="3600"
                  className="form-input"
                  style={{ width: '75px', padding: '0.3rem 0.5rem', fontSize: '0.75rem' }}
                  value={buyerInterval}
                  onChange={(e) => setBuyerIntervals({ ...buyerIntervals, [buyer.id]: e.target.value })}
                />
                <button
                  className="action-btn"
                  style={{ padding: '0.3rem 0.6rem', fontSize: '0.72rem' }}
                  onClick={() => handleUpdateInterval(buyer.id)}
                  disabled={savingIntervalId === buyer.id}
                >
                  {savingIntervalId === buyer.id ? 'Saving...' : 'Set Interval'}
                </button>
              </div>

              <div style={{ fontSize: '0.74rem', color: '#4a7042', display: 'flex', alignItems: 'center', gap: '4px' }}>
                <Clock size={12} />
                <span>{buyer.status || 'Browsing catalog'}{buyer.next_purchase_ts && isSimActive ? ' · Next cycle ' + new Date(buyer.next_purchase_ts * 1000).toLocaleTimeString() : ''}</span>
              </div>

              {buyer.last_gateway_order && <div style={{fontSize:'0.74rem', color:'#526854'}}>
                <strong>{buyer.last_gateway_order.order_id}</strong>
                <div>Payment captured · ₹{Number(buyer.last_gateway_order.amount).toFixed(2)} · {buyer.last_gateway_order.status}</div>
                <ul className="order-line-items">
                  {(buyer.last_gateway_order.items || []).map(item => (
                    <li key={item.id}>{item.quantity} × {item.PRODUCT_NAME || item.name || item.id}</li>
                  ))}
                </ul>
                <OrderPaymentRefs order={buyer.last_gateway_order} />
              </div>}
              <button
                className="action-btn"
                style={{ width: '100%', justifyContent: 'center', marginTop: 'auto' }}
                onClick={() => handleTriggerBuyer(buyer.id)}
                disabled={working || triggeringId !== null}
              >
                <Play size={13} />
                <span>{triggeringId === buyer.id ? 'Executing Step...' : 'Trigger Shopper Step'}</span>
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}

