import React, { useState, useEffect, useRef } from 'react';
import { X, Trash2, CreditCard } from 'lucide-react';
import Modal from '../shared/Modal';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
import { loadPaymentSdk } from '../../api/paymentSdk';
import { approveMandates } from '../../api/ap2';

export default function CartDrawer() {
  const {
    currentUser,
    serviceStatus,
    cart,
    isCartOpen,
    setIsCartOpen,
    addToCart,
    removeFromCart,
    refreshCart,
    refreshOrders,
    refreshCatalog,
    showToast
  } = useStore();

  const [isCheckingOut, setIsCheckingOut] = useState(false);
  const [simModalData, setSimModalData] = useState(null);
  const [crossSells, setCrossSells] = useState([]);

  const [address, setAddress] = useState(currentUser.address || '');
  useEffect(() => {
    if (serviceStatus?.access_mode === 'public-demo') setAddress('Demo delivery address');
  }, [serviceStatus?.access_mode]);
  const ap2Key = 'novaAP2:' + currentUser.id;
  const [review,setReview] = useState(false);
  const refKey = 'novaCheckout:' + currentUser.id + ':' + (serviceStatus?.razorpay_test ? 'test' : serviceStatus?.payment_mode);
  const [pending, setPending] = useState(() => sessionStorage.getItem(refKey));
  const [quote, setQuote] = useState(null);
  const [recoveredKey, setRecoveredKey] = useState(null);
  const recovering = serviceStatus?.payment_mode === 'razorpay' && recoveredKey !== refKey;
  useEffect(() => {
    setReview(false);
    setQuote(null);
    setRecoveredKey(null);
    if (!isCartOpen || !serviceStatus?.payment_mode) return;
    const stored = sessionStorage.getItem(refKey);
    setPending(stored);
    let active = true;
    async function recover() {
      if (serviceStatus.payment_mode === 'razorpay') {
        const saved = await api.pendingCheckout(currentUser.id);
        if (!active) return;
        if (saved.ref) {
          sessionStorage.setItem(refKey, saved.ref);
          setPending(saved.ref);
          setQuote(saved);
          return;
        }
      }
      if (!stored) return;
      try {
        await api.checkoutStatus(stored, currentUser.id);
      } catch (error) {
        if (error.status !== 404) throw error;
        if (active && sessionStorage.getItem(refKey) === stored) {
          sessionStorage.removeItem(refKey);
          setPending(null);
        }
      }
    }
    recover().catch(error => {
      if (active) showToast(error.message, 'error');
    }).finally(() => { if (active) setRecoveredKey(refKey); });
    return () => { active = false; };
  }, [isCartOpen, refKey, serviceStatus?.payment_mode, currentUser.id, showToast]);

  useEffect(() => {
    if (!isCartOpen || !serviceStatus?.payment_mode || recovering || !sessionStorage.getItem(ap2Key)) return;
    sessionStorage.removeItem(ap2Key);
    if (!sessionStorage.getItem(refKey) && cart?.item_count && cart.total_paise <= 2500000 && address.trim().length >= 8) {
      setReview(true);
    }
  }, [isCartOpen, serviceStatus?.payment_mode, recovering, refKey, ap2Key, cart?.item_count, cart?.total_paise, address]);
  const bag = useRef(null);
  const busy = useRef(false);
  const attempt = useRef(null);

  useEffect(() => {
    if (!isCartOpen) return;
    let active = true;
    api.getCartCrossSells(currentUser.id).then(result => {
      if (active) setCrossSells(result?.recommendations || []);
    }).catch(() => { if (active) setCrossSells([]); });
    return () => { active = false; };
  }, [isCartOpen, cart?.items?.length, currentUser.id]);

  useEffect(() => {
    if (!isCartOpen) return;
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    bag.current?.focus();
    return () => { document.body.style.overflow = overflow; previous?.focus(); };
  }, [isCartOpen]);

  if (!isCartOpen) return null;

  const items = cart?.items || [];
  const subtotal = Number(cart?.subtotal || 0);
  const total = Number(cart?.estimated_total || subtotal);
  const demo = serviceStatus?.payment_mode === 'demo';
  const publicDemo = serviceStatus?.access_mode === 'public-demo';
  const lock = (value) => { busy.current = value; setIsCheckingOut(value); };
  const closeBag = () => { if (!busy.current && !simModalData && !review) setIsCartOpen(false); };
  const remember = (ref) => {
    if (ref) sessionStorage.setItem(refKey, ref);
    else { sessionStorage.removeItem(refKey); setQuote(null); }
    setPending(ref);
  };
  const confirmed = async (id) => {
    remember(null);
    setSimModalData(null);
    setIsCartOpen(false);
    showToast('Order confirmed · ' + id, 'success');
    await Promise.all([refreshCart(), refreshOrders(), refreshCatalog()]);
  };
  const checkStatus = async (release = false, resume = false) => {
    if (busy.current || !pending) return;
    lock(true);
    try {
      if (release && demo) await api.releaseCheckout(pending, currentUser.id);
      const result = demo ? await api.checkoutStatus(pending, currentUser.id) : await api.reconcilePayment(pending, currentUser.id);
      if (resume && result.checkout) {
        await loadPaymentSdk();
        openGateway(result.checkout);
        return;
      }
      if (result.state === 'confirmed') await confirmed(result.order_id);
      else if (result.state === 'expired') {
        remember(null);
        setSimModalData(null);
        showToast(demo ? 'Demo hold released.' : 'Hold expired. Check your payment history before retrying.');
      } else if (result.state === 'authorized') showToast('Payment authorized. Waiting for capture. Do not pay again.');
      else showToast('Awaiting confirmation. Check again before paying.');
    } catch (error) { showToast(error.message, 'error'); }
    finally { lock(false); }
  };
  const finalizePayment = async (payload) => {
    if (busy.current) return;
    lock(true);
    try {
      const result = await api.verifyRazorpayPayment({user_id: currentUser.id, ...payload});
      if (!result.success) throw new Error('Payment could not be confirmed.');
      await confirmed(result.order.order_id);
    } catch (error) {
      setSimModalData(null);
      showToast(error.message + ' Check payment status before retrying.', 'error');
    } finally { lock(false); }
  };
  const beginCheckout = async (ap2 = false) => {
    if (!items.length || busy.current || pending) return;
    lock(true);
    try {
      if (!demo) await loadPaymentSdk();
      const fingerprint = JSON.stringify([items, address, ap2]);
      if (attempt.current?.fingerprint !== fingerprint) attempt.current = {fingerprint, key:crypto.randomUUID()};
      const approval = ap2 ? {
        ap2:true, reviewed_total_paise:cart.total_paise,
        reviewed_items: items.map(item => ({id:item.id,quantity:item.quantity,unit_paise:Math.round(item.PRICE*100)}))
      } : {};
      if (ap2 && !demo) {
        approval.mandates = await approveMandates(currentUser.id, address.trim(), items, cart.total_paise);
      }
      const order = await api.createRazorpayOrder(currentUser.id, 'INR', attempt.current.key, address.trim(), approval);
      if (!order.success) throw new Error('Unable to start checkout.');
      attempt.current = null;
      setReview(false);
      remember(order.razorpay_order_id);
      if (!order.is_sandbox) setQuote({ref:order.razorpay_order_id, amount:order.amount, ap2, address,
        items:items.map(item => ({name:item.PRODUCT_NAME, quantity:item.quantity}))});
      if (order.is_sandbox) { setSimModalData(order); return; }
      openGateway(order);
    } catch (error) { showToast(error.message, 'error'); }
    finally { lock(false); }
  };
  const openGateway = (order) => {
      const gateway = new window.Razorpay({
        key: order.key_id, amount: order.amount, currency: order.currency, name:'Nova',
        description:order.ap2 ? 'AP2 · One approved checkout' : 'Order checkout', order_id:order.razorpay_order_id,
        prefill:serviceStatus?.razorpay_test ? {name:'Nova Test', email:'buyer@example.com', contact:'+919000090000'} : {name:currentUser.name, email:currentUser.email},
        modal:{ondismiss: () => showToast('Checkout closed. Check status or resume from your bag.')},
        handler: response => finalizePayment({
          razorpay_order_id: order.razorpay_order_id,
          razorpay_payment_id: response.razorpay_payment_id,
          razorpay_signature: response.razorpay_signature
        })
      });
      gateway.on('payment.failed', () => showToast('Payment failed. Check status before retrying.', 'error'));
      gateway.open();
  };
  const handleKeys = (event) => {
    if (simModalData || review) return;
    if (event.key === 'Escape') closeBag();
    if (event.key !== 'Tab') return;
    const buttons = bag.current.querySelectorAll('button:not(:disabled), input:not(:disabled), a[href]');
    const first = buttons[0], last = buttons[buttons.length - 1];
    if (event.shiftKey && [first, bag.current].includes(event.target)) { event.preventDefault(); last?.focus(); }
    if (!event.shiftKey && event.target === last) { event.preventDefault(); first?.focus(); }
  };

  return (
    <>
      <div className="nike-bag-backdrop" onClick={closeBag}>
        <div ref={bag} className="nike-bag-panel" role="dialog" aria-label="Shopping bag" aria-modal="true" tabIndex={-1} onKeyDown={handleKeys} aria-hidden={!!simModalData || review} onClick={(e) => e.stopPropagation()}>
          {/* Header */}
          <div className="bag-header-row">
            <h3 className="bag-header-title">BAG ({cart?.item_count || 0})</h3>
            <button
              className="nike-icon-btn"
              onClick={closeBag}
              title="Close Bag"
            >
              <X size={20} />
            </button>
          </div>

          {/* Free Shipping Indicator */}
          <div className="free-shipping-meter">
            <span style={{ color: '#2e7d32' }}>⚡ Free Delivery on All Orders</span>
            <span style={{ color: '#707072' }}>• 0% Tax Storewide</span>
          </div>

          {/* Items */}
          <div className="bag-items-list">
            {items.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '4rem 1rem', color: 'var(--text-muted)' }}>
                <h4 style={{ fontFamily: 'var(--font-display)', fontSize: '1.6rem', color: 'var(--text-bright)', textTransform: 'uppercase' }}>
                  Your Bag is Empty
                </h4>
                <p style={{ fontSize: '0.85rem', marginTop: '0.35rem', color: 'var(--text-secondary)' }}>
                  Explore trending drops or ask Nova Copilot to discover hardware for you.
                </p>
              </div>
            ) : (
              items.map((item) => {

                return (
                  <div key={item.id} className="bag-item-card">
                    <div className="bag-item-thumb">
                      <img src={item.IMAGE} alt={item.PRODUCT_NAME} />
                    </div>

                    <div className="bag-item-details">
                      <h5 className="bag-item-title">{item.PRODUCT_NAME}</h5>
                      <span className="bag-item-cat">{item.PRODUCT_TYPE} • {item.PRODUCT_SIZE || 'Standard'}</span>
                      <div className="bag-item-price">MRP : ₹{Number(item.PRICE).toFixed(2)}</div>

                      <div className="bag-stepper-row">
                        <button
                          className="bag-qty-btn"
                          onClick={() => removeFromCart(item.id, 1).catch(() => {})}
                        >
                          -
                        </button>
                        <span style={{ fontSize: '0.88rem', fontWeight: 800, minWidth: '20px', textAlign: 'center' }}>
                          {item.quantity}
                        </span>
                        <button
                          className="bag-qty-btn"
                          onClick={() => addToCart(item.id, item.PRODUCT_SIZE).catch(() => {})}
                        >
                          +
                        </button>

                        <button
                          onClick={() => removeFromCart(item.id, item.quantity).catch(() => {})}
                          style={{ marginLeft: 'auto', background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
                          title="Remove item"
                        >
                          <Trash2 size={15} />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}

            {/* Cross-Sell Recommendations */}
            {items.length > 0 && crossSells.length > 0 && (
              <div style={{ marginTop: '1rem', paddingTop: '1rem', borderTop: '1px solid var(--border-subtle)' }}>
                <span style={{ fontSize: '0.74rem', fontWeight: 800, color: 'var(--cyber-cyan)', letterSpacing: '0.06em', textTransform: 'uppercase' }}>
                  Recommended accessories
                </span>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginTop: '0.65rem' }}>
                  {crossSells.map((rec) => (
                    <div
                      key={rec.product_id}
                      style={{
                        background: 'rgba(255, 255, 255, 0.03)',
                        border: '1px solid var(--border-glass)',
                        borderRadius: '8px',
                        padding: '0.75rem',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: '0.75rem'
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
                        <img
                          src={rec.image || '/static/images/phone_flagship.svg'}
                          alt={rec.product_name}
                          style={{ width: '40px', height: '40px', objectFit: 'contain' }}
                        />
                        <div>
                          <strong style={{ fontSize: '0.84rem', color: 'var(--text-bright)', display: 'block' }}>{rec.product_name}</strong>
                          <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{rec.rationale}</span>
                          <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--neon-emerald)' }}>
                            ₹{Number(rec.original_price).toFixed(2)}
                          </div>
                        </div>
                      </div>

                      <button
                        className="nike-pill-btn secondary-white"
                        style={{ padding: '0.35rem 0.85rem', fontSize: '0.75rem' }}
                        onClick={() => addToCart(rec.product_id).catch(() => {})}
                      >
                        + Add
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>


          {/* Footer & Checkout */}
          <div className="bag-footer-checkout">
            {items.length > 0 && publicDemo && <p>Demo delivery address · No personal details required.</p>}
            {items.length > 0 && !publicDemo && <label className="checkout-address">Delivery address
              <input autoComplete="street-address" maxLength={500} value={address} disabled={!!pending || isCheckingOut}
                placeholder="Street, city and postal code" onChange={e => setAddress(e.target.value)} />
            </label>}
            <div className="bag-summary-line">
              <span>Subtotal</span>
              <span style={{ fontFamily: 'monospace', fontWeight: 700 }}>₹{subtotal.toFixed(2)}</span>
            </div>
            <div className="bag-summary-line">
              <span>Estimated Delivery</span>
              <span style={{ color: '#2e7d32', fontWeight: 700 }}>Free</span>
            </div>
            <div className="bag-summary-line">
              <span>Taxes (0% Storewide Policy)</span>
              <span>₹0.00</span>
            </div>

            <div className="bag-summary-line total">
              <span>Total</span>
              <span style={{ fontFamily: 'monospace' }}>₹{total.toFixed(2)}</span>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem', marginTop: '0.5rem' }}>
              {recovering ? <div role="status">Checking for an existing checkout…</div> : pending ? <>
                {quote?.ref === pending && <div>
                  <strong>{quote.ap2 ? 'Approved AP2 bag' : 'Original checkout'} · ₹{(quote.amount / 100).toFixed(2)}</strong>
                  <div>{quote.items.map(i => i.quantity + ' × ' + i.name).join(', ')}</div>
                  <div>Deliver to {quote.address}</div>
                </div>}
                <div role="status">Checkout awaiting confirmation. Your items are held for up to 15 minutes.</div>
                <button className="nike-pill-btn primary-black" disabled={isCheckingOut} onClick={() => checkStatus()}>Check payment status</button>
                {!demo && <button className="nike-pill-btn secondary-white" disabled={isCheckingOut} onClick={() => checkStatus(false,true)}>Resume Razorpay checkout</button>}
                {demo && <button className="nike-pill-btn secondary-white" disabled={isCheckingOut} onClick={() => checkStatus(true)}>Cancel demo checkout</button>}
              </> : <>
              {items.length > 0 && <button className="nike-pill-btn secondary-white"
                disabled={!serviceStatus || isCheckingOut || address.trim().length < 8 || total>25000}
                onClick={() => setReview(true)}>{total>25000 ? 'AP2 limit ₹25,000 · Use standard checkout' : 'Review AP2 checkout'}</button>}
              <button className="nike-pill-btn primary-black" style={{ width:'100%', justifyContent:'center' }}
                onClick={() => beginCheckout(false)} disabled={!serviceStatus || !items.length || isCheckingOut || address.trim().length < 8}>
                <CreditCard size={17} />
                <span>{isCheckingOut ? 'Opening checkout…' : (demo ? 'Demo checkout' : serviceStatus?.razorpay_test ? 'Razorpay test checkout' : 'Pay with Razorpay')}</span>
              </button></>}
            </div>
          </div>
        </div>
      </div>

      {review && <Modal isOpen title="Review AP2 checkout" maxWidth="450px" onClose={() => { if (!busy.current) setReview(false); }}>
        <div className="demo-review">
          <strong>₹{total.toFixed(2)}</strong>
          {items.map(item => <span key={item.id}>{item.quantity} × {item.PRODUCT_NAME} · ₹{item.item_total.toFixed(2)}</span>)}
          <span>Deliver to {address}</span>
          <p>Approve this exact bag and one payment to Nova. No recurring payments. {demo ? 'Demo only.' : serviceStatus?.razorpay_test ? 'Razorpay test mode. No real money is charged.' : 'Complete payment in Razorpay.'}</p>
          <button className="nike-pill-btn primary-black" disabled={isCheckingOut || !items.length || total>25000}
            onClick={() => beginCheckout(true)}>{demo ? 'Approve demo checkout' : 'Approve and open Razorpay'}</button>
        </div>
      </Modal>}
      {simModalData && <Modal isOpen title="Nova demo checkout" maxWidth="420px" onClose={() => checkStatus(true)}>
        <div className="demo-review">
          <strong>₹{(simModalData.amount / 100).toFixed(2)}</strong>
          <span>{simModalData.cart.item_count} item(s) for {currentUser.name}</span>
          <span>{address}</span>
          <span>Demo only • No money is charged</span>
          <button className="nike-pill-btn primary-black" disabled={isCheckingOut} onClick={() => finalizePayment({
            razorpay_order_id:simModalData.razorpay_order_id,
            razorpay_payment_id:'pay_demo_' + crypto.randomUUID(),
            razorpay_signature:'sandbox_verified'
          })}>Complete Payment</button>
        </div>
      </Modal>}
    </>
  );
}
