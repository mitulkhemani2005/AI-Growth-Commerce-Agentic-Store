import { test, expect } from '@playwright/test';

test('the 3D walkthrough, metrics, and tab navigation work on both layouts', async ({page}) => {
  await page.goto('/system');
  await expect(page.locator('.sys-facts')).toContainText('qwen3:0.6b');
  await expect(page.locator('.sys-canvas canvas')).toBeVisible();
  await page.getByRole('button',{name:'Inspect Qwen 3'}).click();
  await expect(page.locator('.sys-detail h2')).toHaveText('Qwen 3');
  await page.getByRole('button',{name:'Zoom in'}).click();
  await page.getByRole('button',{name:'Reset view'}).click();
  await page.getByRole('button',{name:'30 days'}).click();
  await expect(page.locator('.sys-charts')).toContainText('in 30 days');
  await expect(page.locator('.sys-roster article')).toHaveCount(7);
  await expect(page.locator('.sys-states')).toContainText('Order status');
  await page.locator('.sys-flow').getByRole('button',{name:'Refund',exact:true}).click();
  await page.getByRole('button',{name:'Next step'}).click();
  await expect(page.locator('.flow-info')).toContainText('24-hour window');
  await expect(page.locator('.sys-detail h2')).toHaveText('FastAPI');
  await page.setViewportSize({width:390,height:844});
  await page.locator('.map-label').last().click();
  await expect(page.locator('.sys-detail h2')).toHaveText('Agent fleet');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.locator('.main-nav').getByText('Operations').click();
  await page.locator('.admin-sidebar').getByText('Agent fleet').click();
  await expect(page).toHaveURL(/admin#agents/);
  await expect(page.locator('.agent-card')).toHaveCount(7);
});

test('Copilot hands off checkout and the customer confirms a demo order', async ({page}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1','Writes only to explicitly disposable demo stores');
  await page.goto('/');
  await expect(page.locator('.announcement')).toContainText('Simulated payments');
  await page.locator('.product-add:enabled').first().click();
  await expect(page.getByRole('status').filter({hasText:'added to cart'})).toBeVisible();
  await page.locator('.floating-nova-capsule').click();
  await page.getByText('Review checkout',{exact:true}).click();
  await expect(page.locator('.nike-bag-panel')).toBeVisible();
  await page.getByText('Demo checkout',{exact:true}).click();
  await expect(page.getByText('Demo only • No money is charged')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByText('Complete Payment',{exact:true})).not.toBeVisible();
  await page.getByText('Demo checkout',{exact:true}).click();
  await page.getByText('Complete Payment',{exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:/confirmed/i})).toBeVisible();
  await page.getByLabel('View orders').click();
  await expect(page.getByRole('dialog')).toContainText('Confirmed');
});

test('the architecture stays navigable without WebGL', async ({page}) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type,...args) {
      return type.startsWith('webgl') ? null : original.call(this,type,...args);
    };
  });
  await page.goto('/system');
  await expect(page.locator('.sys-map')).toContainText('List view');
  await page.locator('.map-label').last().click();
  await expect(page.locator('.sys-detail h2')).toHaveText('Agent fleet');
});

test('ordering a named product goes to review and history stays read-only', async ({page}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1', 'Uses a disposable demo store');
  await page.goto('/');
  await page.locator('.floating-nova-capsule').click();
  const input = page.getByPlaceholder(/Ask about a product/);
  await input.fill('order NOVA AeroPods Pro ANC Wireless Earbuds');
  await input.press('Enter');
  const review = page.getByRole('dialog').filter({hasText:'Approve demo checkout'});
  await expect(review).toContainText('1 × NOVA AeroPods Pro ANC Wireless Earbuds');
  await review.getByText('Approve demo checkout').click();
  await page.getByText('Complete Payment',{exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:/confirmed/i})).toBeVisible();
  await page.locator('.floating-nova-capsule').click();
  await input.fill('Show my order history');
  await input.press('Enter');
  await expect(page.locator('.nova-flyout-window')).toContainText('view order history');
  await expect(page.locator('.nike-bag-panel')).not.toBeVisible();
});

test('Nova remembers the displayed products across reload and updates the correct bag', async ({page}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1', 'Uses a disposable chat and cart');
  await page.goto('/');
  const open = page.locator('.floating-nova-capsule');
  const chat = page.locator('.nova-flyout-window');
  const input = page.getByPlaceholder(/Ask about a product/);
  await open.click();
  await input.fill('Show laptops');
  await input.press('Enter');
  await expect(chat).toContainText('search inventory');
  await expect(chat).toContainText('BladeForge');
  await page.reload();
  await open.click();
  await expect(chat).toContainText('Show laptops');
  await input.fill('Add the second one to my bag');
  await input.press('Enter');
  await expect(chat).toContainText('Added 1 × NOVA BladeForge');
  await expect(chat).toContainText('add to cart');
  await page.getByLabel('Clear Nova conversation').click();
  await expect(chat).not.toContainText('Show laptops');
  await input.fill('AP2 checkout');
  await input.press('Enter');
  await expect(page.getByRole('dialog').filter({hasText:'Approve demo checkout'})).toBeVisible();
});

test('Nova answers only store questions and clears chat when closed', async ({page, browser}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1', 'Uses a disposable chat');
  await page.goto('/');
  const open = page.getByTitle('Open Nova AI Copilot');
  const chat = page.locator('.nova-flyout-window');
  const input = page.getByPlaceholder(/Ask about a product/);
  await open.click();
  await input.fill('Tell me a joke about laptops');
  await input.press('Enter');
  await expect(chat).toContainText('I can only help with the Nova store');
  await expect(chat).not.toContainText('search inventory');
  await input.fill('Show me laptops');
  await input.press('Enter');
  await expect(chat).toContainText('BladeForge');
  await page.getByLabel('Close Nova').click();
  await open.click();
  await expect(chat).not.toContainText('BladeForge');
  await input.fill('Show me laptops');
  await input.press('Enter');
  await expect(chat).toContainText('BladeForge');
  const baseURL = page.url();
  const previousStorage = await page.evaluate(() => Object.entries(sessionStorage)
    .filter(([key]) => key.startsWith('novaChatSession:')));
  await page.context().close();

  const freshContext = await browser.newContext({baseURL});
  try {
    await freshContext.addInitScript(entries => {
      for (const [key, value] of entries) sessionStorage.setItem(key, value);
    }, previousStorage);
    const freshTab = await freshContext.newPage();
    await freshTab.goto('/');
    await freshTab.getByTitle('Open Nova AI Copilot').click();
    const freshInput = freshTab.getByPlaceholder(/Ask about a product/);
    await freshInput.fill('What did I just ask?');
    await freshInput.press('Enter');
    await expect(freshTab.locator('.nova-flyout-window')).toContainText('There is no earlier question');
  } finally {
    await freshContext.close();
  }
});

test('CEO chat follows the inventory topic, switches reports and clears history', async ({page}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1', 'Uses a disposable owner chat');
  await page.goto('/admin#chat');
  const input = page.getByPlaceholder(/Ask about sales/);
  await input.fill('How many products are low on stock?');
  await input.press('Enter');
  await expect(page.getByText(/get_inventory_report/)).toHaveCount(1);
  await input.fill('List their names');
  await input.press('Enter');
  await expect(page.getByText(/get_inventory_report/)).toHaveCount(2);
  await page.reload();
  await expect(page.getByText('List their names')).toBeVisible();
  await input.fill('What is my treasury balance?');
  await input.press('Enter');
  await expect(page.getByText(/get_treasury_summary/)).toBeVisible();
  await page.getByTitle('Reset conversation').click();
  await expect(page.getByText(/get_treasury_summary/)).toHaveCount(0);
});


test('owner can save stock limits, set CEO pay and confirm a specialist counteroffer', async ({page}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1' || process.env.NOVA_ISOLATED_BROWSER !== '1',
    'Writes only to the disposable owner store');
  await page.goto('/admin#inventory');
  await expect(page.getByLabel('Minimum available units per SKU')).toHaveValue('2');
  await expect(page.getByLabel('Maximum stocked units per SKU')).toHaveValue('10');
  await page.getByLabel('Minimum available units per SKU').fill('3');
  await page.getByLabel('Maximum stocked units per SKU').fill('8');
  await page.getByRole('button', {name: 'Save restock limits'}).click();
  await expect(page.getByText('Restock limits saved.')).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Minimum available units per SKU')).toHaveValue('3');
  await expect(page.getByLabel('Maximum stocked units per SKU')).toHaveValue('8');

  await page.goto('/admin#treasury');
  await page.getByRole('button', {name: 'Set CEO Salary', exact: true}).click();
  const modal = page.getByRole('dialog');
  await modal.getByLabel('CEO rate (₹ per 100 cycles)').fill('625.25');
  await modal.getByRole('button', {name: 'Save CEO salary'}).click();
  await expect(page.getByRole('row').filter({hasText: 'Set CEO Salary'})).toContainText('₹625.25');

  const row = page.getByRole('row').filter({hasText: 'Price Manager'}).filter({has: page.getByRole('button', {name: 'Negotiate Salary'})});
  await row.getByRole('button', {name: 'Negotiate Salary'}).click();
  await modal.getByLabel('Proposed rate (₹ per 100 cycles)').fill('100');
  await modal.getByRole('button', {name: 'Send salary proposal'}).click();
  await modal.getByRole('button', {name: /Confirm agreed rate ₹100/}).click();
  await expect(row).toContainText('₹100.00');
  await row.getByRole('button', {name: 'Negotiate Salary'}).click();
  await modal.getByLabel('Proposed rate (₹ per 100 cycles)').fill('50');
  await modal.getByRole('button', {name: 'Send salary proposal'}).click();
  await modal.getByRole('button', {name: /Accept counteroffer ₹90/}).click();
  await expect(row).toContainText('₹90.00');
});

test('store reset clears catalog quantities and the active bag', async ({page}) => {
  test.skip(process.env.NOVA_DISPOSABLE !== '1' || process.env.NOVA_ISOLATED_BROWSER !== '1',
    'Reset requires the disposable browser database');
  const read = async path => (await page.request.get('/api/' + path)).json();
  const runtime = await read('health');
  expect(runtime.store_reset_available).toBe(true);
  if (process.env.NOVA_BROWSER_RESET_TEST === '1') expect(runtime.razorpay_test).toBe(true);
  const seeded = await read('inventory');
  expect(seeded.products.some(item => item.STOCK_REMAINING > 0)).toBe(true);
  const added = await page.request.post('/api/cart/add', {data:{
    user_id:'user_alex', product_id:seeded.products[0].id, quantity:1
  }});
  expect(added.ok()).toBeTruthy();
  await page.addInitScript(() => {
    sessionStorage.setItem('novaCheckout:user_alex:test', 'order_disposable_before_reset');
  });
  await page.setViewportSize({width:400,height:840});
  await page.goto('/admin');
  await page.getByRole('button',{name:'Reset store data'}).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('₹10,000.00');
  if (runtime.razorpay_test) await expect(dialog).toContainText('Test payments remain in the Razorpay Dashboard');
  const done = page.waitForResponse(res => res.url().endsWith('/api/admin/reset-store'));
  await dialog.getByRole('button',{name:'Confirm Reset to 0 Stock'}).click();
  expect((await done).ok()).toBeTruthy();
  await expect(dialog).not.toBeVisible();
  expect((await read('inventory')).products.every(item => item.STOCK_REMAINING === 0)).toBe(true);
  expect((await read('cart?user_id=user_alex')).item_count).toBe(0);
  expect((await read('admin/treasury')).bank_balance).toBe(10000);
  expect(await page.evaluate(() => sessionStorage.getItem('novaCheckout:user_alex:test'))).toBeNull();
});
