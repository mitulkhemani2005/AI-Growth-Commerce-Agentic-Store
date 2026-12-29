import { test, expect } from '@playwright/test';

test('storefront and operations open without sign-in', async ({ page }) => {
  test.skip(process.env.NOVA_BROWSER_OPEN_ACCESS !== '1', 'Requires the isolated open-access server');
  await page.goto('/');
  await expect(page.locator('.announcement')).toContainText('Payments unavailable');
  await expect(page.getByLabel('Customer access token')).toHaveCount(0);
  await expect(page.getByLabel('Switch customer profile')).toBeVisible();
  await page.getByRole('button', { name: 'Operations' }).click();
  await expect(page.getByRole('heading', { name: /Your store, in motion/ })).toBeVisible();
  await expect(page.getByLabel('Owner access token')).toHaveCount(0);
  await page.getByRole('button', { name: 'Products & stock' }).click();
  await expect(page.locator('.admin-sidebar')).toContainText('Products & stock');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Agent fleet' }).click();
  await expect(page.locator('.agent-card').first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
