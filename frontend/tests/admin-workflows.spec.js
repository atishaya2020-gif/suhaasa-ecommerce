import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const stamp = Date.now();

async function staffPage(page, route) {
  await loginStaff(page, route);
  await expect(page).not.toHaveURL(/\/admin\/login/);
}

test('Products workspace creates, uploads, edits and persists a product', async ({ page }) => {
  const name = `Browser Product ${stamp}`;
  const sku = `PW-${stamp}`;
  await staffPage(page, '/admin/products/product/workspace/add/');
  await page.locator('#id_name').fill(name);
  await page.locator('#id_sku').fill(sku);
  await page.getByLabel('Slug').fill(`browser-product-${stamp}`);
  await page.getByLabel('Category').selectOption({ label: 'Playwright Category' });
  await page.getByLabel('Description').fill('Created by the disposable browser workflow.');
  await page.locator('#id_price').fill('249.00');
  await page.locator('input[name="variants-0-name"]').fill('Standard');
  await page.locator('input[name="variants-0-sku"]').fill(`${sku}-STD`);
  await page.locator('input[name="variants-0-stock_quantity"]').fill('12');
  await page.locator('input[name="variants-0-low_stock_threshold"]').fill('3');
  await page.locator('input[name="images-0-image"]').setInputFiles({ name: 'browser-product.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64') });
  await page.getByRole('button', { name: 'Save product' }).click();
  await expect(page.getByText('Product saved successfully.')).toBeVisible();
  await expect(page.locator('#id_name')).toHaveValue(name);
  await expect(page.locator('#id_price')).toHaveValue('249.00');
  await expect(page.locator('input[name="variants-0-name"]')).toHaveValue('Standard');
  await expect(page.locator('input[name="images-0-image"]')).toHaveCount(1);
  await page.reload();
  await expect(page.locator('#id_name')).toHaveValue(name);
  await expect(page.locator('input[name="variants-0-sku"]')).toHaveValue(`${sku}-STD`);
  await expect(page.locator('.svaasa-product-preview')).toHaveCount(1);
  await expect(page.locator('.svaasa-product-preview')).toHaveJSProperty('complete', true);
});

test('Categories workspace creates and persists supported fields', async ({ page }) => {
  const name = `Browser Category ${stamp}`;
  await staffPage(page, '/admin/products/category/workspace/add/');
  await page.getByLabel('Name').fill(name);
  await page.getByLabel('Slug').fill(`browser-category-${stamp}`);
  await page.getByLabel('Description').fill('Browser category description');
  await page.getByLabel('Image URL').fill('https://example.invalid/category.png');
  await page.getByLabel('Sort order').fill('7');
  await page.getByRole('button', { name: 'Save category' }).click();
  await expect(page.getByText('Category saved successfully.')).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Name')).toHaveValue(name);
  await expect(page.getByLabel('Description')).toHaveValue('Browser category description');
  await expect(page.getByLabel('Image URL')).toHaveValue('https://example.invalid/category.png');
});

test('Orders workspace finds a demo checkout and persists a valid transition', async ({ page }) => {
  const email = `admin-demo-${stamp}@example.com`;
  await page.goto('/');
  await page.getByRole('button', { name: 'Shop', exact: true }).click();
  const card = page.locator('.product-card').first();
  await card.locator('.product-image-wrap').click();
  await page.locator('.size-selector button:not([disabled])').first().click();
  await page.getByRole('button', { name: 'Add to bag' }).click();
  await page.locator('.cart-drawer .drawer-head button').click();
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill('Admin');
  await page.getByPlaceholder('Last name').fill('Demo');
  await page.getByPlaceholder('Email address', { exact: true }).fill(email);
  await page.getByPlaceholder('Password').fill(process.env.PLAYWRIGHT_TEST_PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
  await page.getByRole('button', { name: 'Open cart' }).click();
  await page.getByRole('button', { name: 'Proceed to checkout' }).click();
  await page.getByPlaceholder('Your name').fill('Admin Demo');
  await page.getByPlaceholder('you@example.com').fill(email);
  await page.getByPlaceholder('+91 98765 43210').fill('+919876543210');
  await page.getByPlaceholder('House / flat, street, locality').fill('1 Demo Road');
  await page.getByPlaceholder('City').fill('Chandigarh');
  await page.getByPlaceholder('State').fill('Punjab');
  await page.getByPlaceholder('000000').fill('160001');
  await expect(page.getByText('Demonstration checkout')).toBeVisible();
  await page.getByRole('button', { name: 'Place demonstration order' }).click();
  await expect(page.getByText('Demonstration order created')).toBeVisible();
  await page.getByRole('button', { name: 'Continue shopping' }).click();
  await loginStaff(page, '/admin/orders/order/workspace/');
  await page.locator('input[name="q"]').fill(email);
  await page.getByRole('button', { name: 'Apply filters' }).click();
  const orderLink = page.locator('.svaasa-workspace-table tbody tr a').first();
  await expect(orderLink).toBeVisible();
  await orderLink.click();
  await expect(page.locator('.svaasa-demo-notice')).toContainText('DEMO — NO PAYMENT');
  await expect(page.getByRole('heading', { name: 'Items' })).toBeVisible();
  const detailUrl = page.url();
  const action = page.getByRole('link', { name: 'Mark processing' });
  if (await action.count()) {
    await action.click();
    await expect(page.getByText('Confirm status change')).toBeVisible();
    await page.locator('.svaasa-status-confirm__actions button[type="submit"]').click();
    await expect(page).toHaveURL(/\/admin\/orders\/order\/$/);
    const orderId = detailUrl.match(/workspace\/(\d+)\/$/)?.[1];
    await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/orders/order/workspace/${orderId}/`);
    await page.reload();
    await expect(page.getByText('Processing')).toBeVisible();
  }
});

test('Inventory workspace adjusts stock and shows audit history', async ({ page }) => {
  await staffPage(page, '/admin/products/inventoryadjustment/workspace/');
  const row = page.locator('.svaasa-workspace-table tbody tr').filter({ hasText: 'PW-BASE-001-STD' }).first();
  await expect(row).toBeVisible();
  const current = Number(await row.locator('td').nth(3).innerText());
  await page.getByRole('link', { name: 'Adjust stock' }).click();
  const baseVariant = page.getByLabel('Product variant').locator('option').filter({ hasText: 'PW-BASE-001-STD' }).first();
  await page.getByLabel('Product variant').selectOption(await baseVariant.getAttribute('value'));
  await page.getByLabel('Stock change').fill('2');
  await page.getByLabel('Reason').selectOption('restock');
  await page.getByLabel('Note').fill('Browser increase');
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Apply stock adjustment' }).click();
  await expect(page.getByText('Stock adjusted and recorded in the audit history.')).toBeVisible();
  await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/products/inventoryadjustment/workspace/`);
  await expect(page.getByText('Browser increase').first()).toBeVisible();
  const adjusted = page.locator('.svaasa-workspace-table tbody tr').filter({ hasText: 'PW-BASE-001-STD' }).first();
  await expect(adjusted.locator('td').nth(3)).toHaveText(String(current + 2));
});
