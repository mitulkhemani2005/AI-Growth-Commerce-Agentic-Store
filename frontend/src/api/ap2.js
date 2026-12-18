import { api } from './client';

const utf8 = new TextEncoder();
const b64 = value => btoa(String.fromCharCode(...new Uint8Array(value)))
  .replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
const hash = async value => b64(await crypto.subtle.digest('SHA-256', utf8.encode(value)));
function claims(jwt) {
  const part = jwt.split('.')[1].replaceAll('-', '+').replaceAll('_', '/');
  return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(part), c => c.charCodeAt(0))));
}

// User-present local wallet. Each approval has its own non-exportable signing key.
export async function approveMandates(user, address, items, total) {
  if (!crypto.subtle) throw new Error('Open the store on localhost or HTTPS to approve AP2 checkout.');
  const pair = await crypto.subtle.generateKey({name:'ECDSA', namedCurve:'P-256'}, false, ['sign','verify']);
  const {kty, crv, x, y} = await crypto.subtle.exportKey('jwk', pair.publicKey);
  const {checkout_jwt, checkout, payment} = await api.ap2Quote(user, address, {kty,crv,x,y});
  const quote = claims(checkout_jwt);
  const order = claims(checkout);
  const charge = claims(payment);
  const transaction = await hash(checkout_jwt);
  if (quote.customer !== await hash(user) || quote.shipping !== await hash(address)
      || quote.cnf.jwk.x !== x || quote.cnf.jwk.y !== y || quote.exp <= Date.now()/1000
      || quote.total.amount !== total || quote.total.currency !== 'INR'
      || quote.items.length !== items.length || items.some((item,i) => {
        const line = quote.items[i];
        return item.id !== line.id || item.quantity !== line.quantity || item.PRODUCT_SIZE !== line.size
          || Math.round(item.PRICE*100) !== line.unit_paise;
      })
      || order.vct !== 'mandate.checkout.1' || order.checkout_jwt !== checkout_jwt || order.checkout_hash !== transaction
      || charge.vct !== 'mandate.payment.1' || charge.transaction_id !== transaction
      || charge.payment_amount.amount !== total || charge.payment_amount.currency !== 'INR'
      || charge.payee.id !== 'nova' || charge.payment_instrument.id !== 'razorpay_checkout') {
    throw new Error('The checkout changed. Refresh your bag and review it again.');
  }
  const sign = async value => b64(await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},pair.privateKey,utf8.encode(value)));
  const [checkout_signature, payment_signature] = await Promise.all([sign(checkout), sign(payment)]);
  return {checkout_jwt, checkout_signature, payment_signature};
}
