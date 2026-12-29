import React, { useState } from 'react';
import { PlusCircle, Percent, Check, Edit2 } from 'lucide-react';
import { useStore } from '../../context/StoreContext';
import { useAdmin } from '../../context/AdminContext';
import { api } from '../../api/client';

export default function InventoryTab() {
  const { refreshCatalog, showToast } = useStore();
  const { ownerCatalog: catalog, restockPolicy, setRestockPolicy, loadAllAdminData,
    setIsAddProductModalOpen, setIsBulkPriceModalOpen, publicDemo } = useAdmin();

  const [editingId, setEditingId] = useState(null);
  const [editStock, setEditStock] = useState('');
  const [editPrice, setEditPrice] = useState('');
  const [editBasePrice, setEditBasePrice] = useState('');
  const [stockLimits, setStockLimits] = useState(null);
  const [savingLimits, setSavingLimits] = useState(false);
  const limits = stockLimits ?? restockPolicy;

  const saveLimits = async event => {
    event.preventDefault();
    const { minimum, maximum } = limits;
    if (Number(minimum) > Number(maximum)) {
      showToast('Minimum stock cannot exceed maximum stock.', 'error');
      return;
    }
    setSavingLimits(true);
    try {
      setRestockPolicy(await api.updateRestockPolicy(Number(minimum), Number(maximum)));
      setStockLimits(null);
      showToast('Restock limits saved.', 'success');
    } catch (error) {
      showToast(error.message, 'error');
    } finally {
      setSavingLimits(false);
    }
  };

  const startEdit = (p) => {
    setEditingId(p.id);
    setEditStock(p.STOCK_REMAINING);
    setEditPrice(p.PRICE);
    setEditBasePrice(p.BASE_PRICE || p.PRICE);
  };

  const saveEdit = async (p) => {
    try {
      await api.adminUpdateInventory({
        product_id: p.id,
        stock: parseInt(editStock),
        price: parseFloat(editPrice),
        base_price: parseFloat(editBasePrice)
      });
      showToast(`Updated ${p.PRODUCT_NAME}!`, 'success');
      setEditingId(null);
      await Promise.all([refreshCatalog(), loadAllAdminData()]);
    } catch (e) {
      showToast(`Update error: ${e.message}`, 'error');
    }
  };

  if (publicDemo) return <section>
    <div className="ops-heading"><div><span className="eyebrow">DEMO CATALOG</span>
      <h1>Inventory<span>.</span></h1><p>Live product prices and available stock.</p></div></div>
    <div className="admin-table-wrap"><table className="data-table">
      <thead><tr><th>Product</th><th>Category</th><th>Stock</th><th>Price</th></tr></thead>
      <tbody>{catalog.map(p => <tr key={p.id}><td>{p.PRODUCT_NAME}</td><td>{p.PRODUCT_TYPE}</td>
        <td>{p.STOCK_REMAINING}</td><td>₹{Number(p.PRICE).toFixed(2)}</td></tr>)}</tbody>
    </table></div>
  </section>;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.4rem', fontWeight: 800, color: 'var(--text-primary)' }}>
            Inventory & Dual-Pricing Studio (INR ₹, 0% Tax)
          </h2>
          <p style={{ fontSize: '0.82rem', color: '#94a3b8' }}>
            <strong>Two-Tier Pricing Engine:</strong> 1) <strong>Base Price 🔒</strong> is set strictly by Store Owner as an immutable floor. 2) <strong>Selling Price 📈</strong> is autonomously optimized by AI without breaching the floor.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button
            className="action-btn"
            onClick={() => setIsBulkPriceModalOpen(true)}
          >
            <Percent size={15} />
            <span>Bulk % Adjust Prices</span>
          </button>
          <button
            className="action-btn primary"
            onClick={() => setIsAddProductModalOpen(true)}
          >
            <PlusCircle size={15} />
            <span>Add New Product</span>
          </button>
        </div>
      </div>

      {limits && <section className="glass-panel" aria-labelledby="restock-policy-heading">
        <div className="panel-header-bar"><h4 id="restock-policy-heading">Restock limits</h4></div>
        <form onSubmit={saveLimits} style={{display: 'flex', flexWrap: 'wrap', gap: '0.85rem', alignItems: 'end', padding: '1rem'}}>
          <label>
            Minimum available units per SKU
            <input className="form-input" type="number" min="0" max="10000" value={limits.minimum} required
              disabled={savingLimits} onChange={event => setStockLimits({...limits, minimum: event.target.value})} />
          </label>
          <label>
            Maximum stocked units per SKU
            <input className="form-input" type="number" min="1" max="10000" value={limits.maximum} required
              disabled={savingLimits} onChange={event => setStockLimits({...limits, maximum: event.target.value})} />
          </label>
          <button className="action-btn primary" disabled={savingLimits || !stockLimits}>Save restock limits</button>
          <p style={{flexBasis: '100%', margin: 0}}>
            The Inventory Manager prioritizes products below the minimum when the treasury has funds.
          </p>
        </form>
      </section>}

      <div className="glass-panel">
        <div className="admin-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Product & SKU</th>
                <th>Category</th>
                <th>Stock Units</th>
                <th>Base Price Floor (🔒 Owner Set)</th>
                <th>Selling Price (📈 Dynamic AI)</th>
                <th>Gross Margin</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {catalog.map((p) => {
                const isEditing = editingId === p.id;
                const baseP = parseFloat(p.BASE_PRICE || p.PRICE || 0);
                const sellP = parseFloat(p.PRICE || baseP);
                const margin = sellP - baseP;

                return (
                  <tr key={p.id}>
                    <td>
                      <strong style={{ color: 'var(--text-primary)' }}>{p.PRODUCT_NAME}</strong>
                      <div style={{ fontSize: '0.72rem', color: '#94a3b8', fontFamily: 'monospace' }}>{p.id}</div>
                    </td>
                    <td>
                      <span className="prod-badge-cat" style={{ position: 'static' }}>{p.PRODUCT_TYPE}</span>
                    </td>
                    <td>
                      {isEditing ? (
                        <input
                          type="number"
                          className="form-input"
                          style={{ width: '80px', padding: '0.3rem 0.5rem', fontSize: '0.8rem' }}
                          value={editStock}
                          onChange={(e) => setEditStock(e.target.value)}
                        />
                      ) : (
                        <strong style={{ color: (p.STOCK_REMAINING || 0) <= 0 ? '#fb7185' : '#4a7042' }}>
                          {p.STOCK_REMAINING ?? 0}
                        </strong>
                      )}
                    </td>
                    <td>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          className="form-input"
                          style={{ width: '90px', padding: '0.3rem 0.5rem', fontSize: '0.8rem' }}
                          value={editBasePrice}
                          onChange={(e) => setEditBasePrice(e.target.value)}
                        />
                      ) : (
                        <span style={{ fontFamily: 'monospace', color: 'var(--text-primary)' }}>
                          ₹{baseP.toFixed(2)}
                        </span>
                      )}
                    </td>
                    <td>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          className="form-input"
                          style={{ width: '90px', padding: '0.3rem 0.5rem', fontSize: '0.8rem' }}
                          value={editPrice}
                          onChange={(e) => setEditPrice(e.target.value)}
                        />
                      ) : (
                        <span style={{ fontFamily: 'monospace', fontWeight: 800, color: '#4a7042' }}>
                          ₹{sellP.toFixed(2)}
                        </span>
                      )}
                    </td>
                    <td>
                      <span style={{
                        fontFamily: 'monospace',
                        color: margin > 0 ? '#4a7042' : '#94a3b8',
                        fontWeight: 700
                      }}>
                        +{((margin / (baseP || 1)) * 100).toFixed(1)}% (+₹{margin.toFixed(2)})
                      </span>
                    </td>
                    <td>
                      {isEditing ? (
                        <button
                          className="action-btn primary"
                          style={{ padding: '0.25rem 0.6rem', fontSize: '0.72rem' }}
                          onClick={() => saveEdit(p)}
                        >
                          <Check size={12} />
                          <span>Save</span>
                        </button>
                      ) : (
                        <button
                          className="action-btn"
                          style={{ padding: '0.25rem 0.6rem', fontSize: '0.72rem' }}
                          onClick={() => startEdit(p)}
                        >
                          <Edit2 size={12} />
                          <span>Edit</span>
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
