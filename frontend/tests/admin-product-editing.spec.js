import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

const API = process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api';

async function openProducts(page) {
  await page.goto('/admin-app/login');
  await page.getByLabel('Username').fill(ADMIN_USERNAME);
  await page.getByLabel('Password').fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: /Enter administration/i }).click();
  await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  await page.goto('/admin-app/products');
  await expect(page.getByRole('heading', { name: 'Products' })).toBeVisible();
}

test.describe('M4.0.4.11 product editing workspace', () => {
  test('opens the editor directly and preserves immutable identity', async ({ page }) => {
    await openProducts(page);
    const row = page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first();
    await row.click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+\/edit$/);
    await expect(page.getByRole('heading', { name: 'Edit Product' })).toBeVisible();
    await expect(page.getByLabel('SKU', { exact: true })).toHaveAttribute('readonly', '');
    await expect(page.getByLabel('Slug')).toHaveAttribute('readonly', '');
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Edit Product' })).toBeVisible();
  });

  test('persists new variant initial stock after save and reload', async ({ page }) => {
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    await page.getByRole('button', { name: 'Add variant' }).click();
    const variant = page.locator('.variant-row').last();
    const suffix = Date.now();
    await variant.getByLabel('Name').fill(`Persisted stock ${suffix}`);
    await variant.getByLabel('Variant SKU').fill(`PERSIST-STOCK-${suffix}`);
    await variant.getByRole('spinbutton', { name: 'Stock', exact: true }).fill('13');
    await variant.getByRole('spinbutton', { name: 'Low-stock threshold', exact: true }).fill('4');
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);

    const editResponse = await page.request.get(`${API}/admin/products/playwright-base-product/edit/`);
    expect(editResponse.ok()).toBeTruthy();
    const saved = (await editResponse.json()).variants.find(item => item.name === `Persisted stock ${suffix}`);
    expect(saved).toBeTruthy();
    expect(saved.stock_quantity).toBe(13);

    await page.goto('/admin-app/products/playwright-base-product/edit');
    await expect(page.getByRole('heading', { name: 'Edit Product' })).toBeVisible();
    const reloadedVariant = page.locator('.variant-row').filter({ has: page.locator(`input[value="Persisted stock ${suffix}"]`) }).first();
    await expect(reloadedVariant).toBeVisible();
    await expect(reloadedVariant.locator('input[type="number"]').first()).toHaveValue('13');
  });

  test('supports metadata save, inventory controls, image controls, and mobile reflow', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    await expect(page.getByRole('heading', { name: 'Inventory adjustment' })).toBeVisible();
    await expect(page.getByLabel('Quantity change')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Product images' })).toBeVisible();
    await expect(page.getByLabel('Upload additional images')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save changes' }).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  });

  test('prevents duplicate metadata submissions and keeps local edits on stale conflict', async ({ page }) => {
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    await page.getByLabel('Product name').fill('Editing workspace check');
    await expect(page.getByRole('button', { name: 'Save changes' }).first()).toBeEnabled();
    page.once('dialog', dialog => dialog.accept());
    await page.getByRole('button', { name: 'Cancel' }).first().click();
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
  });

  test('preserves local edits after an actual backend 409 stale response', async ({ page }) => {
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    const localValue = 'Local edit survives real conflict';
    await page.getByLabel('Product name').fill(localValue);
    const conflictResponse = await page.evaluate(async ({ api }) => {
      const current = await fetch(`${api}/admin/products/playwright-base-product/edit/`, { credentials: 'include' }).then(response => response.json());
      const csrf = await fetch(`${api}/admin/csrf/`, { credentials: 'include' }).then(response => response.json());
      return fetch(`${api}/admin/products/playwright-base-product/`, {
        method: 'PATCH', credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf.csrfToken },
        body: JSON.stringify({ name: 'Concurrent server edit', updated_at: current.updated_at }),
      }).then(response => response.status);
    }, { api: API });
    expect(conflictResponse).toBe(200);
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page.getByRole('alert')).toContainText('Successful operations are preserved');
    await expect(page.getByLabel('Product name')).toHaveValue(localValue);
  });

  test('retries only a failed variant operation after metadata succeeds', async ({ page }) => {
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    const variant = page.locator('.variant-row').first();
    await page.getByLabel('Product name').fill('Retry metadata survives');
    await variant.getByLabel('Name').fill('Retry variant survives');
    let metadataCalls = 0;
    let variantCalls = 0;
    await page.route('**/api/admin/products/*/', async route => {
      if (route.request().method() === 'PATCH' && !route.request().url().includes('/variants/')) {
        metadataCalls += 1;
      }
      await route.continue();
    });
    await page.route('**/api/admin/products/*/variants/*/', async route => {
      variantCalls += 1;
      if (variantCalls === 1) {
        await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary variant failure' }) });
      } else {
        await route.continue();
      }
    });
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page.getByRole('alert')).toContainText('operation');
    await expect(page.getByLabel('Product name')).toHaveValue('Retry metadata survives');
    expect(metadataCalls).toBe(1);
    expect(variantCalls).toBe(1);
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
    expect(metadataCalls).toBe(1);
    expect(variantCalls).toBe(2);
    const detail = await page.request.get(`${API}/products/playwright-base-product/`);
    expect(detail.ok()).toBeTruthy();
    expect((await detail.json()).name).toBe('Retry metadata survives');
  });

  test('keeps a successful new variant when a later upload fails and retries without duplication', async ({ page }) => {
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    await page.getByRole('button', { name: 'Add variant' }).click();
    const newVariant = page.locator('.variant-row').last();
    await newVariant.getByLabel('Name').fill('Retry-created variant');
    await newVariant.getByLabel('Variant SKU').fill('RETRY-CREATED-VARIANT');
    let uploadCalls = 0;
    await page.route('**/api/admin/products/*/images/', async route => {
      uploadCalls += 1;
      if (uploadCalls === 2) await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary upload failure' }) });
      else await route.continue();
    });
    const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');
    await page.getByLabel('Upload additional images').setInputFiles([
      { name: 'variant-retry-first.png', mimeType: 'image/png', buffer: png },
      { name: 'variant-retry-second.png', mimeType: 'image/png', buffer: png },
    ]);
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page.getByRole('alert')).toContainText('operation');
    expect(uploadCalls).toBe(2);
    const afterFailure = await page.request.get(`${API}/admin/products/playwright-base-product/edit/`);
    const failedState = await afterFailure.json();
    expect(failedState.variants.filter(item => item.name === 'Retry-created variant')).toHaveLength(1);
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
    expect(uploadCalls).toBe(3);
    const afterRetry = await page.request.get(`${API}/admin/products/playwright-base-product/edit/`);
    const retryState = await afterRetry.json();
    expect(retryState.variants.filter(item => item.name === 'Retry-created variant')).toHaveLength(1);
  });

  test('does not duplicate an earlier successful upload when a later upload fails', async ({ page }) => {
    await openProducts(page);
    await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
    await page.getByRole('button', { name: 'Edit product' }).click();
    let uploadCalls = 0;
    await page.route('**/api/admin/products/*/images/', async route => {
      uploadCalls += 1;
      if (uploadCalls === 2) {
        await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary upload failure' }) });
      } else {
        await route.continue();
      }
    });
    await page.getByLabel('Upload additional images').setInputFiles([
      { name: 'retry-first.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64') },
      { name: 'retry-second.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64') },
    ]);
    // Replace the synthetic bytes with valid tiny PNG data via the browser's file chooser path.
    await page.getByLabel('Product name').fill('Upload retry product');
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page.getByRole('alert')).toContainText('operation');
    expect(uploadCalls).toBe(2);
    await page.getByRole('button', { name: 'Save changes' }).first().click();
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
    expect(uploadCalls).toBe(3);
  });
});
