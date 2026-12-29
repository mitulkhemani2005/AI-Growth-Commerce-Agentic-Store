import { test, expect } from '@playwright/test';

test('deployed storefront, operations, shoppers and office are reachable', async ({ page, request }) => {
  test.skip(process.env.NOVA_BROWSER_DEPLOYMENT !== '1', 'Requires the isolated deployment configuration');
  await page.goto('/');
  await expect(page.locator('.product-add').first()).toBeVisible();
  await page.getByRole('button', { name: 'Operations' }).click();
  await page.getByRole('button', { name: 'AI shoppers' }).click();
  await expect(page.getByText('Simulated checkout', { exact: true })).toHaveCount(5);
  const cycle = await request.post('/api/admin/buyers/trigger', { data: { buyer_id: 'buyer_alex' } });
  expect(cycle.ok()).toBeTruthy();
  await expect.poll(async () => {
    const response = await request.get('/api/admin/orders');
    return (await response.json()).orders.some(order => order.payment_details?.is_synthetic);
  }, { timeout: 30000 }).toBe(true);
  await page.goto('/system');
  await expect(page.locator('.sys-facts')).toContainText('qwen3:0.6b');
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/office/');
  await expect(page).toHaveTitle(/AgentsOffice/i);
  await expect(page.locator('canvas').first()).toBeVisible();
  expect(errors).toEqual([]);
  const office = await request.get('/api/v1/office/models');
  expect(office.ok()).toBeTruthy();
});
