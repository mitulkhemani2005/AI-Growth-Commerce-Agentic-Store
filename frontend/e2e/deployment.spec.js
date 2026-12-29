import { test, expect } from '@playwright/test';

test('deployed storefront, operations, shoppers and office are reachable', async ({ page, request }) => {
  test.skip(process.env.NOVA_BROWSER_DEPLOYMENT !== '1', 'Requires the isolated deployment configuration');
  await page.goto('/');
  await expect(page.locator('.product-add').first()).toBeVisible();
  await expect(page.locator('.announcement')).toContainText('Razorpay test mode');
  await expect(page.getByLabel('Customer access token')).toHaveCount(0);
  await page.getByRole('button', { name: 'Operations' }).click();
  await page.getByRole('button', { name: 'AI shoppers' }).click();
  await expect(page.getByText('AP2 · Razorpay test', { exact: true })).toHaveCount(5);
  await expect(page.getByRole('button', { name: 'Reset store data' })).toBeVisible();
  await expect(page.getByLabel('Owner access token')).toHaveCount(0);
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
