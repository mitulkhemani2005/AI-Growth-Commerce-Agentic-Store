import {readFileSync} from 'node:fs';
import {chromium} from 'playwright';

function validInput({key, order, amount, base}) {
  const url = new URL(base);
  return /^rzp_test_[A-Za-z0-9]+$/.test(key) && /^order_[A-Za-z0-9]+$/.test(order)
    && Number.isInteger(amount) && amount >= 100 && amount <= 2500000
    && url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
    && !url.username && !url.password && url.pathname === '/';
}

async function selectMockBank(page) {
  const checkout = page.frameLocator('iframe.razorpay-checkout-frame');
  const netbanking = checkout.getByText('Netbanking', {exact:true}).first();
  const contact = checkout.getByPlaceholder('Mobile number');

  await page.getByText('Test Mode', {exact:true}).waitFor({timeout:15000});
  await netbanking.waitFor({timeout:16000});
  try {
    await netbanking.click({timeout:2500});
  } catch (error) {
    if (!await contact.isVisible()) throw error;
    await contact.fill('9000090000');
    await checkout.getByText('Continue', {exact:true}).last().click();
    await netbanking.click();
  }
  const popup = page.waitForEvent('popup', {timeout:16000});
  // Catch immediately so a failed click does not leave a rejected waiter.
  popup.catch(() => {});
  await checkout.getByText(/HDFC Bank|ICICI Bank|State Bank of India/).first().click();
  const bank = await popup;
  await bank.waitForURL(/^https:\/\/api\.razorpay\.com\/v1\/gateway\/mocksharp\//);
  await bank.getByText(/just a demo bank page/i).waitFor();
  await bank.getByText('Failure', {exact:true}).waitFor();
  await bank.getByText('Success', {exact:true}).click();
}

async function main() {
  const order = JSON.parse(readFileSync(0, 'utf8'));
  if (!validInput(order)) throw new Error('Razorpay buyer runner requires a local URL and strictly test-only checkout.');
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1400,height:900}});
    page.setDefaultTimeout(12000);
    const base = new URL(order.base).origin;
    const health = await page.request.get(base + '/api/live', {timeout:10000});
    if (!health.ok() || !(await health.json()).razorpay_test) throw new Error('Local Razorpay test profile is offline.');
    await page.goto(base + '/api/live');
    await page.setContent('<!doctype html><title>Nova test buyer</title><button id="start">Open test checkout</button>');
    await page.evaluate(() => new Promise((resolve, reject) => {
      const script = document.createElement('script');
      const timer = setTimeout(() => reject(new Error('Razorpay Checkout script took too long to load.')), 10000);
      script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      script.onload = () => { clearTimeout(timer); resolve(); };
      script.onerror = () => { clearTimeout(timer); reject(new Error('Razorpay Checkout script could not load.')); };
      document.head.appendChild(script);
    }));
    let respond;
    const receipt = new Promise(resolve => {respond = resolve});
    await page.exposeFunction('novaTestReceipt', respond);
    await page.evaluate(({key,order:order_id,amount}) => {
      document.querySelector('#start').addEventListener('click', () => {
        const checkout = new window.Razorpay({
          key, order_id, amount, currency:'INR', name:'Nova', description:'AP2 test buyer',
          prefill:{name:'Nova Test Buyer',email:'buyer@example.com',contact:'+919000090000'},
          handler: result => window.novaTestReceipt({
            razorpay_payment_id:result.razorpay_payment_id,
            razorpay_order_id:result.razorpay_order_id,
            razorpay_signature:result.razorpay_signature,
          }),
        });
        checkout.open();
      });
    }, order);
    await page.locator('#start').click();
    await selectMockBank(page);
    let timeout;
    try {
      const result = await Promise.race([receipt, new Promise((_, reject) => {
        timeout = setTimeout(() => reject(new Error('No test-bank callback. Nova will check for a captured payment.')), 40000);
      })]);
      process.stdout.write(JSON.stringify(result));
    } finally {
      clearTimeout(timeout);
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  const message = String(error.message).split('\n')[0];
  process.stderr.write(message + '\n');
  process.exitCode = 1;
});
