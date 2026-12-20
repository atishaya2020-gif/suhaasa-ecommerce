import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

function pngFixture() {
  return Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');
}

async function openCreate(page, viewport) {
  await page.setViewportSize(viewport);
  await page.goto('/admin-app/login');
  await page.getByLabel('Username').fill(ADMIN_USERNAME);
  await page.getByLabel('Password').fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: /Enter administration/i }).click();
  await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  await page.goto('/admin-app/products');
  await page.getByRole('button', { name: 'Add product' }).click();
  await expect(page.getByRole('heading', { name: 'Create Product' })).toBeVisible();
}

test.describe('M4.0.4.2 product creation acceptance', () => {
  test('creates a real product with a persisted image, variant stock and listing visibility', async ({ page }) => {
    await openCreate(page, { width: 1440, height: 900 });
    const category = page.getByLabel('Category').locator('option').nth(1);
    await page.getByLabel('Product name').fill('Acceptance Product');
    await page.getByLabel('SKU', { exact: true }).fill(`ACCEPT-${Date.now()}`);
    await page.getByLabel('Description').fill('Acceptance product created through the owner workflow.');
    await page.getByLabel('Category').selectOption(await category.getAttribute('value'));
    await page.getByLabel('Selling price').fill('149.00');
    const variantRow = page.locator('.variant-row').first();
    await variantRow.getByLabel('Name').fill('Standard');
    await variantRow.getByLabel('Variant SKU').fill(`ACCEPT-V-${Date.now()}`);
    await variantRow.getByLabel('Initial stock').fill('7');
    await variantRow.getByLabel('Low-stock threshold').fill('2');
    await page.getByLabel('Upload images').setInputFiles({ name: 'acceptance.png', mimeType: 'image/png', buffer: pngFixture() });
    await expect(page.locator('.image-preview-grid img')).toHaveCount(1);
    const post = page.waitForResponse(response => response.url().includes('/api/admin/products/create/') && response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Create product' }).click();
    const response = await post;
    expect(response.status(), await response.text()).toBe(201);
    await expect(page).toHaveURL(/\/admin-app\/products\/.+/);
    await expect(page.getByRole('heading', { name: 'Acceptance Product' })).toBeVisible();
    const persistedImage = page.locator('.product-detail-image img');
    await expect(persistedImage).toHaveAttribute('src', /\/media\//);
    await expect(persistedImage).toHaveJSProperty('naturalWidth', 1);
    await expect(page.getByText('7 units')).toBeVisible();
    await page.getByRole('button', { name: 'Back to products' }).click();
    await expect(page.getByText('Acceptance Product')).toBeVisible();
  });

  test('sends exactly one create request during rapid repeated submission', async ({ page }) => {
    await openCreate(page, { width: 1024, height: 900 });
    const category = page.getByLabel('Category').locator('option').nth(1);
    await page.getByLabel('Product name').fill('Single Submit Product');
    await page.getByLabel('SKU', { exact: true }).fill(`SINGLE-${Date.now()}`);
    await page.getByLabel('Description').fill('Single submission test product.');
    await page.getByLabel('Category').selectOption(await category.getAttribute('value'));
    await page.getByLabel('Selling price').fill('10');
    const variantRow = page.locator('.variant-row').first();
    await variantRow.getByLabel('Name').fill('Standard');
    await variantRow.getByLabel('Variant SKU').fill(`SINGLE-V-${Date.now()}`);
    await variantRow.getByLabel('Initial stock').fill('1');
    const requests = [];
    page.on('request', request => { if (request.url().includes('/api/admin/products/create/') && request.method() === 'POST') requests.push(request); });
    await Promise.all([
      page.getByRole('button', { name: 'Create product' }).click(),
      page.getByRole('button', { name: 'Create product' }).click(),
    ]);
    await expect.poll(() => requests.length, { timeout: 10000 }).toBe(1);
    await expect(page).toHaveURL(/\/admin-app\/products\/.+/, { timeout: 10000 });
    expect(requests).toHaveLength(1);
  });


  test('keeps creation controls legible in both admin themes', async ({ page }) => {
    await openCreate(page, { width: 1024, height: 900 });
    for (const theme of ['dark', 'light']) {
      const currentTheme = await page.locator('html').getAttribute('data-admin-theme');
      if (currentTheme !== theme) await page.getByRole('button', { name: new RegExp(`Switch to ${theme}`, 'i') }).click();
      await expect(page.locator('html')).toHaveAttribute('data-admin-theme', theme);
      await expect(page.getByRole('heading', { name: 'Create Product' })).toBeVisible();
      await expect(page.getByLabel('Product name')).toBeVisible();
      await expect(page.getByLabel('Category')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Add variant' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Create product' })).toBeVisible();
    }
  });

  test('renders without overflow at required viewports', async ({ page }) => {
    for (const viewport of [{ width: 375, height: 812 }, { width: 768, height: 900 }, { width: 1024, height: 900 }, { width: 1440, height: 900 }]) {
      await openCreate(page, viewport);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
      await expect(page.getByRole('button', { name: 'Create product' })).toBeVisible();
    }
  });

  test('previews images, prevents duplicate submit, and handles cancel confirmation', async ({ page }) => {
    await openCreate(page, { width: 1024, height: 900 });
    await page.getByLabel('Product name').fill('Verification Product');
    await page.getByRole('button', { name: 'Cancel' }).first().click();
    page.once('dialog', dialog => dialog.dismiss());
    await expect(page.getByRole('heading', { name: 'Create Product' })).toBeVisible();
    await page.getByLabel('Upload images').setInputFiles({ name: 'product.png', mimeType: 'image/png', buffer: Buffer.from('not-a-real-image') });
    await expect(page.locator('.image-preview-grid img')).toHaveCount(1);
    await page.getByRole('button', { name: 'Create product' }).click();
    await expect(page.getByRole('button', { name: 'Creating product…' })).toBeDisabled();
  });

  test('shows backend validation errors without navigating', async ({ page }) => {
    await openCreate(page, { width: 1440, height: 900 });
    await page.getByLabel('Product name').fill('Invalid Verification Product');
    await page.getByLabel('SKU', { exact: true }).fill('PW-BASE-001');
    await page.getByLabel('Description').fill('Invalid duplicate SKU attempt');
    await page.getByLabel('Selling price').fill('10');
    await page.getByRole('button', { name: 'Create product' }).click();
    await expect(page.locator('.form-error, .field-error').filter({ hasText: /already exists|already in use/i })).toBeVisible();
    await expect(page).toHaveURL(/\/admin-app\/products\/new/);
  });
});
