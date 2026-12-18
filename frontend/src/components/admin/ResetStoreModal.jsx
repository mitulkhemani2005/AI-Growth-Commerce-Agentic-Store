import React, { useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
import Modal from '../shared/Modal';

export default function ResetStoreModal() {
  const { isResetConfirmModalOpen, setIsResetConfirmModalOpen, loadAllAdminData, runtime } = useAdmin();
  const { refreshCatalog, refreshCart, refreshOrders, showToast } = useStore();
  const [isResetting, setIsResetting] = useState(false);
  const [error, setError] = useState('');
  const close = () => {
    if (isResetting) return;
    setError('');
    setIsResetConfirmModalOpen(false);
  };

  const handleConfirmReset = async () => {
    setError('');
    setIsResetting(true);
    try {
      const res = await api.resetStoreComplete();
      if (res.success) {
        Object.keys(sessionStorage)
          .filter(key => key.startsWith('novaCheckout:') || key.startsWith('novaAP2:'))
          .forEach(key => sessionStorage.removeItem(key));
        showToast(res.message || 'Store reset to zero stock.', 'success');
        await Promise.all([
          loadAllAdminData(),
          refreshCatalog(),
          refreshCart(),
          refreshOrders()
        ]);
        setIsResetConfirmModalOpen(false);
      } else {
        setError(res.error || 'Reset failed.');
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setIsResetting(false);
    }
  };

  return (
    <Modal
      isOpen={isResetConfirmModalOpen}
      onClose={close}
      title={runtime?.razorpay_test ? 'Reset Razorpay test store?' : 'Reset demo store?'}
      icon={AlertTriangle}
      maxWidth="480px"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', color: 'var(--text-primary)', fontSize: '0.86rem' }}>
        <p>This clears data from the current local store.</p>
        <ul style={{ marginLeft: '1.25rem', display: 'flex', flexDirection: 'column', gap: '0.35rem', color: '#526854' }}>
          <li>Set all catalog products to <strong>0 STOCK</strong> (Wholesale restock required).</li>
          <li>Reset Treasury Bank Balance to <strong>₹10,000.00</strong>.</li>
          <li>Clear all Orders, Reviews, and active Shopping Carts.</li>
          <li>Restore the default agent salaries.</li>
          <li>Clear chat history and reset buyer activity.</li>
        </ul>
        {runtime?.razorpay_test && <p>Reset closes local test checkouts. Test payments remain in the Razorpay Dashboard.</p>}
        {runtime?.background_agents_enabled && <p>Enabled agents resume on schedule and may restock the catalog.</p>}
        {error && <p role="alert" className="inline-error">{error}</p>}

        <div style={{ display: 'flex', gap: '0.75rem', justifyContent: 'flex-end', marginTop: '0.5rem' }}>
          <button
            className="action-btn"
            onClick={close}
            disabled={isResetting}
          >
            Cancel
          </button>
          <button
            className="action-btn"
            style={{ background: '#f43f5e', borderColor: '#f43f5e', color: 'var(--text-primary)' }}
            onClick={handleConfirmReset}
            disabled={isResetting}
          >
            <span>{isResetting ? 'Resetting Store...' : 'Confirm Reset to 0 Stock'}</span>
          </button>
        </div>
      </div>
    </Modal>
  );
}
