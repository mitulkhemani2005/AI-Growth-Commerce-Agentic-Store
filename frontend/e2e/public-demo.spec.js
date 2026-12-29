import { test, expect } from '@playwright/test';
import vercelProxy from '../api/backend.js';

test('public portfolio works without sign-in through the Vercel proxy', async ({ page, browser }) => {
  test.skip(process.env.NOVA_BROWSER_PUBLIC_DEMO !== '1', 'Requires the isolated public demo server');
  test.setTimeout(180000);
  process.env.NOVA_BACKEND_URL = 'http://127.0.0.1:18282';
  async function useVercelProxy(context) {
    await context.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(type, ...args) {
        return type.startsWith('webgl') ? null : original.call(this, type, ...args);
      };
    });
    await context.route(url => url.pathname.startsWith('/api/'), async route => {
      const request = route.request();
      const result = {
        code: 200, headers: {},
        setHeader(key, value) { this.headers[key] = value; },
        status(code) { this.code = code; return this; },
        send(body) { this.body = body; return this; },
        json(body) { this.body = JSON.stringify(body); this.headers['Content-Type'] = 'application/json'; return this; },
      };
      await vercelProxy({ url: request.url(), method: request.method(), headers: await request.allHeaders(),
        body: request.postData() }, result);
      await route.fulfill({ status: result.code, headers: result.headers, body: result.body });
    });
  }
  await useVercelProxy(page.context());
  await page.goto('/');
  await expect(page.locator('.product-card').first()).toBeVisible();
  await expect(page.getByLabel('Customer access token')).toHaveCount(0);
  await page.getByTitle('Open Nova AI Copilot').click();
  const message = page.getByLabel('Message Nova');
  await message.fill('Show laptops');
  await message.press('Enter');
  await expect(page.locator('.nova-flyout-window')).toContainText('search inventory');
  await page.getByLabel('Close Nova').click();
  await page.locator('.product-add:enabled').first().click();
  await page.getByLabel('Open shopping bag').click();
  await page.getByText('Demo checkout', { exact: true }).click();
  await page.getByText('Complete Payment', { exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: /confirmed/i })).toBeVisible();
  await page.getByLabel('Switch customer profile').click();
  await page.getByRole('button', { name: /Sarah Chen/ }).click();
  await page.getByLabel('View orders').click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Operations', exact: true }).click();
  await expect(page.getByText('Demo sales')).toBeVisible();
  await page.getByRole('button', { name: 'Agent fleet' }).click();
  await expect(page.locator('.agent-card')).toHaveCount(7);
  await page.getByRole('button', { name: 'Talk to the CEO' }).click();
  await expect(page.getByText('Owner briefing')).toBeVisible();
  await page.getByRole('button', { name: /Store briefing/ }).click();
  await expect(page.locator('.chat-bubble').last()).toContainText(/revenue|orders|products/i);
  await page.getByRole('button', { name: 'How it works' }).click();
  await expect(page.getByRole('heading', { name: /How Nova works/ })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const other = await browser.newContext({ baseURL: new URL(page.url()).origin });
  try {
    await useVercelProxy(other);
    const fresh = await other.newPage();
    await fresh.goto('/admin#orders');
    await expect(fresh.getByText('No orders matching selected status filter.')).toBeVisible();
  } finally {
    await other.close();
  }
});
