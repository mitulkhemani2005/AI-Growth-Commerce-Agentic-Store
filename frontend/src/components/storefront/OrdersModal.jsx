import React from 'react';
import { ClipboardList, Truck, RotateCcw, Package } from 'lucide-react';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
import Modal from '../shared/Modal';
import OrderPaymentRefs from '../shared/OrderPaymentRefs';

export default function OrdersModal() {
  const {
    orders, currentUser,
    isOrdersOpen,
    setIsOrdersOpen,
    refreshOrders,
    refreshCart,
    refreshCatalog,
    showToast
  } = useStore();

  const handleRefund = async (orderId) => {
    if (!window.confirm(`Request a refund for order ${orderId}? Stock will be restored after confirmation.`)) {
      return;
    }
    try {
      const res = await api.refundOrder(orderId, 'Customer Request (24h Policy)', currentUser.id);
      if (res.success) {
        showToast(res.pending ? "Refund submitted. Awaiting confirmation." : `Refund processed successfully for ${orderId}!`, 'success');
        await Promise.all([refreshOrders(), refreshCart(), refreshCatalog()]);
      } else {
        showToast(`Refund failed: ${res.error || 'Policy restriction'}`, 'error');
      }
    } catch (e) {
      showToast(e.message, 'error');
    }
  };

  return (
    <Modal
      isOpen={isOrdersOpen}
      onClose={() => setIsOrdersOpen(false)}
      title={`Order History & Real-Time Tracking (${orders.length})`}
      icon={ClipboardList}
      maxWidth="780px"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        {/* Notice Banner */}
        <div style={{
          background: 'rgba(59, 130, 246, 0.1)',
          border: '1px solid rgba(59, 130, 246, 0.25)',
          borderRadius: '10px',
          padding: '0.75rem 1rem',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontSize: '0.82rem'
        }}>
          <div>
            <strong style={{ color: 'var(--text-primary)' }}>Nova Orders & Delivery</strong>
            <p style={{ color: '#64784e', fontSize: '0.74rem' }}>
              You can request a refund within 24 hours of purchase, before dispatch.
            </p>
          </div>
          <span style={{ background: 'rgba(59, 130, 246, 0.25)', color: '#64784e', padding: '0.2rem 0.6rem', borderRadius: '4px', fontWeight: 700, fontSize: '0.72rem' }}>
            INR
          </span>
        </div>

        {/* Orders List */}
        {orders.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '3.5rem 1rem', color: '#526554' }}>
            <Package size={44} style={{ opacity: 0.35, margin: '0 auto 0.75rem' }} />
            <h4 style={{ color: 'var(--text-primary)', fontSize: '1rem' }}>No orders found</h4>
            <p style={{ fontSize: '0.8rem', marginTop: '4px' }}>Items ordered via Razorpay or AP2 will appear here in real time.</p>
          </div>
        ) : (
          orders.map((ord) => {
            const dateStr = new Date(ord.created_at || Date.now()).toLocaleString();
            const status = (ord.status || 'Confirmed').toLowerCase();
            const isRefunded = status === 'refunded' || status === 'cancelled';
            const tracking = ord.tracking_number || 'Awaiting dispatch';

            // Stages
            const stages = ['Pending', 'Confirmed', 'Dispatched', 'Shipped', 'Delivered'];
            const currentIdx = stages.findIndex(s => s.toLowerCase() === status);

            return (
              <div
                key={ord.order_id}
                style={{
                  background: '#f6f9f2',
                  border: '1px solid #dce6d6',
                  borderRadius: '12px',
                  padding: '1.25rem',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.85rem'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <div>
                    <span style={{ fontFamily: 'monospace', fontWeight: 800, fontSize: '0.95rem', color: 'var(--text-primary)' }}>
                      {ord.order_id}
                    </span>
                    <div style={{ fontSize: '0.74rem', color: '#526554', marginTop: '2px' }}>
                      {dateStr}
                    </div>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '0.6rem' }}>
                    <span style={{
                      fontSize: '0.74rem',
                      fontWeight: 700,
                      padding: '0.2rem 0.6rem',
                      borderRadius: '9999px',
                      background: isRefunded ? 'rgba(244, 63, 94, 0.15)' : 'rgba(16, 185, 129, 0.15)',
                      color: isRefunded ? '#fb7185' : '#4a7042',
                      border: `1px solid ${isRefunded ? 'rgba(244, 63, 94, 0.3)' : 'rgba(16, 185, 129, 0.3)'}`
                    }}>
                      ● {ord.status || 'Confirmed'}
                    </span>

                    <span style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '4px',
                      fontSize: '0.72rem',
                      fontFamily: 'monospace',
                      background: 'rgba(255, 255, 255, 0.05)',
                      color: '#526554',
                      padding: '0.2rem 0.5rem',
                      borderRadius: '4px'
                    }}>
                      <Truck size={12} />
                      <span>{tracking}</span>
                    </span>

                    {ord.refund_status === 'pending' && <span>Refund awaiting confirmation</span>}
                    {ord.refund_status === 'review' && <span>Refund under review</span>}
                    {!isRefunded && !['pending', 'review'].includes(ord.refund_status) && !['dispatched','shipped','delivered'].includes(status) && (
                      <button
                        onClick={() => handleRefund(ord.order_id)}
                        className="action-btn"
                        style={{ padding: '0.25rem 0.6rem', fontSize: '0.74rem', color: '#fb7185' }}
                        title="Evaluate 24-Hour Cancellation & Refund Rule"
                      >
                        <RotateCcw size={12} />
                        <span>Refund</span>
                      </button>
                    )}
                  </div>
                </div>

                {/* Progress Pipeline */}
                {!isRefunded && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px', margin: '0.35rem 0' }}>
                    {stages.map((stage, sIdx) => {
                      const isReached = currentIdx >= sIdx;
                      return (
                        <React.Fragment key={stage}>
                          <div style={{
                            flex: 1,
                            height: '4px',
                            background: isReached ? '#10b981' : '#dbe4d5',
                            borderRadius: '2px',
                            transition: 'all 0.3s'
                          }} />
                          <span style={{
                            fontSize: '0.66rem',
                            fontWeight: 700,
                            color: isReached ? '#4a7042' : '#64748b'
                          }}>
                            {stage}
                          </span>
                        </React.Fragment>
                      );
                    })}
                  </div>
                )}

                <OrderPaymentRefs order={ord} />

                {/* Items */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                  {(ord.items || []).map((it, idx) => (
                    <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem', color: 'var(--text-primary)' }}>
                      <span>{it.quantity || 1}x {it.PRODUCT_NAME || it.name || 'Device'} ({it.PRODUCT_SIZE || 'Standard'})</span>
                      <span style={{ fontFamily: 'monospace' }}>₹{(Number(it.price || it.PRICE || 0) * Number(it.quantity || 1)).toFixed(2)}</span>
                    </div>
                  ))}
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderTop: '1px solid #dce6d6', paddingTop: '0.65rem' }}>
                  <span style={{ fontSize: '0.74rem', color: '#526554' }}>
                    {ord.is_demo ? 'Nova Demo (no money charged)' : (ord.payment_method || 'Razorpay')}
                    {ord.ap2_verified && <strong style={{display:'block',color:'#35633b'}}>Approval verified</strong>}
                  </span>
                  <div style={{ fontSize: '1rem', fontWeight: 800, fontFamily: 'monospace', color: 'var(--text-primary)' }}>
                    Total: ₹{Number(ord.total || 0).toFixed(2)}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </Modal>
  );
}
