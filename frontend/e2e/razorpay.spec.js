import {test, expect} from '@playwright/test';

function expectLoopback(baseURL) {
  const url = new URL(baseURL);
  expect(url.protocol).toBe('http:');
  expect(['127.0.0.1', 'localhost', '[::1]']).toContain(url.hostname);
}

// This creates one real test-mode transaction. Never run it as part of the default demo suite.
test.use({trace:'off', video:'off', screenshot:'off'});
test('Nova product order through Razorpay hosted test bank', async ({page, baseURL}) => {
  test.skip(process.env.NOVA_RAZORPAY_E2E !== '1', 'Opt in with a disposable local Razorpay test store');
  test.setTimeout(120000);
  expectLoopback(baseURL);
  const read = async path => {
    const response = await page.request.get('/api/' + path);
    expect(response.ok()).toBeTruthy();
    return response.json();
  };
  const [config, health, bag, hold, before, treasury] = await Promise.all([
    read('payment/config'),read('health'),read('cart?user_id=user_sarah'),
    read('payment/pending?user_id=user_sarah'),read('inventory/prod_008'),read('admin/treasury')
  ]);
  expect(health.razorpay_test).toBe(true);
  expect(config.test_mode).toBe(true);
  expect(config.key_id.startsWith('rzp_test_')).toBe(true);
  expect(bag.item_count).toBe(0);
  expect(hold.ref).toBeNull();
  expect(before.STOCK_REMAINING).toBeGreaterThan(0);

  await page.goto('/');
  await expect(page.locator('.announcement')).toContainText('Razorpay test mode');
  await page.getByLabel('Switch customer profile').click();
  await page.getByText('Sarah Chen',{exact:true}).click();
  await expect(page.getByLabel('Switch customer profile')).toContainText('Sarah');
  await page.locator('.floating-nova-capsule').click();
  const input = page.getByPlaceholder(/Ask about a product/);
  await input.fill('order NOVA AeroPods Pro ANC Wireless Earbuds');
  await input.press('Enter');
  const approve = page.getByText('Approve and open Razorpay',{exact:true});
  await expect(approve).toBeVisible();
  const quote = await read('cart?user_id=user_sarah');
  expect(quote.items.map(p => [p.id,p.quantity])).toEqual([['prod_008',1]]);
  expect(quote.total_paise).toBeGreaterThan(0);
  expect(quote.total_paise).toBeLessThanOrEqual(2500000);
  const created = page.waitForResponse(r => r.url().endsWith('/api/payment/create-order'));
  await approve.click();
  const order = await (await created).json();
  expect(order.ap2).toBe(true);
  expect(order.key_id.startsWith('rzp_test_')).toBe(true);
  expect(order.amount).toEqual(quote.total_paise);
  const frame = page.frameLocator('iframe.razorpay-checkout-frame');
  const netbanking = frame.getByText('Netbanking',{exact:true}).first();
  await expect(netbanking).toBeVisible();
  await expect(page.getByText('Test Mode',{exact:true})).toBeVisible();
  const contact = frame.getByPlaceholder('Mobile number');
  // Some test accounts require the contact screen even when checkout has a prefill.
  const continueContact = async () => {
    await contact.fill('9000090000');
    await frame.getByText('Continue',{exact:true}).last().click();
    await expect(contact).not.toBeVisible();
  };
  await netbanking.click({timeout:4500}).catch(async error => {
    if (!await contact.isVisible()) throw error;
    await continueContact();
    await netbanking.click();
  });
  const popup = page.context().waitForEvent('page');
  await frame.getByText(/HDFC Bank|ICICI Bank|State Bank of India/).first().click();
  const bank = await popup;
  await bank.waitForURL(/^https:\/\/api\.razorpay\.com\/v1\/gateway\/mocksharp\//);
  await expect(bank.getByText(/just a demo bank page/)).toBeVisible();
  await expect(bank.getByText('Failure',{exact:true})).toBeVisible();
  const verified = page.waitForResponse(r => r.url().endsWith('/api/payment/verify'),{timeout:60000});
  await bank.getByText('Success',{exact:true}).click();
  const response = await verified;
  expect(response.status()).toBe(200);
  const receipt = (await response.json()).order;
  console.log('Razorpay test receipt',receipt.order_id,receipt.total_paise,'paise');
  expect(receipt.ap2_verified).toBe(true);
  expect(receipt.total_paise).toBe(quote.total_paise);
  await page.getByLabel('View orders').click();
  await expect(page.getByRole('definition').filter({hasText:receipt.order_id})).toBeVisible();
  const [stock, cash, orders, cart, pending] = await Promise.all([
    read('inventory/prod_008'), read('admin/treasury'), read('orders?user_id=user_sarah'),
    read('cart?user_id=user_sarah'), read('payment/pending?user_id=user_sarah')
  ]);
  expect(stock.STOCK_REMAINING).toBe(before.STOCK_REMAINING-1);
  expect(cart.item_count).toBe(0);
  expect(pending.ref).toBeNull();
  const other = await read('orders?user_id=user_alex');
  expect(other.orders.some(o => o.order_id === receipt.order_id)).toBe(false);
  expect(orders.orders.filter(o => o.order_id === receipt.order_id)).toHaveLength(1);
  expect(cash.transactions.filter(t => t.type === 'SALES_REVENUE' && t.order_id === receipt.order_id)).toHaveLength(1);
  expect(Math.round((cash.total_sales_revenue-treasury.total_sales_revenue)*100)).toBe(quote.total_paise);
});

test('Buyer worker captures a Razorpay test order without an operator entering checkout', async ({page, baseURL}) => {
  test.skip(process.env.NOVA_RAZORPAY_E2E !== '1', 'Opt in with a disposable local Razorpay test store');
  test.setTimeout(120000);
  expectLoopback(baseURL);
  const read = async path => {
    const response = await page.request.get('/api/' + path);
    expect(response.ok()).toBeTruthy();
    return response.json();
  };
  const config = await read('payment/config');
  expect(config.test_mode).toBe(true);
  expect(config.key_id.startsWith('rzp_test_')).toBe(true);
  const fleet = await read('admin/buyers');
  expect(fleet.mode).toBe('razorpay_test');
  const buyer = fleet.buyers.find(b => b.id === 'buyer_sophia');
  expect((await read('payment/pending?user_id=' + buyer.id)).ref).toBeNull();

  await page.goto('/admin#buyers');
  const card = page.locator('.product-card').filter({has:page.getByRole('heading',{name:buyer.name,exact:true})});
  await expect(card).toContainText('AP2 · Razorpay test');
  const queued = page.waitForResponse(r => r.url().endsWith('/api/admin/buyers/trigger'));
  await card.getByRole('button',{name:'Trigger Shopper Step',exact:true}).click();
  expect((await (await queued).json()).status).toBe('QUEUED');

  let latest;
  await expect.poll(async () => {
    latest = (await read('admin/buyers')).buyers.find(b => b.id === buyer.id);
    return latest.orders_count;
  }, {timeout:100000}).toBe(buyer.orders_count + 1);
  const id = latest.last_gateway_order.order_id;
  await expect(card).toContainText(id);
  const book = await read('admin/treasury');
  const order = (await read('orders?user_id=' + buyer.id)).orders.find(o => o.order_id === id);
  expect(order.ap2_verified).toBe(true);
  expect(order.payment_method).toBe('AP2 · Razorpay test');
  expect(book.transactions.filter(t => t.order_id === id && t.type === 'SALES_REVENUE')).toHaveLength(1);
  expect((await read('payment/pending?user_id=' + buyer.id)).ref).toBeNull();
  expect((await read('cart?user_id=' + buyer.id)).item_count).toBe(0);
});
