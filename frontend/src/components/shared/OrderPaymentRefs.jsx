import React from 'react';

export default function OrderPaymentRefs({ order }) {
  const id = order.razorpay_order_id;
  const payment = order.razorpay_payment_id;
  const receipt = order.razorpay_receipt || order.payment_details?.razorpay_receipt;
  if (order.is_demo || !id || id.startsWith('order_sandbox_')) return null;

  return (
    <dl className="order-payment-refs">
      {receipt && <div><dt>Razorpay receipt</dt><dd>{receipt}</dd></div>}
      <div><dt>Razorpay order ID</dt><dd>{id}</dd></div>
      {payment && <div><dt>Payment ID</dt><dd>{payment}</dd></div>}
    </dl>
  );
}
