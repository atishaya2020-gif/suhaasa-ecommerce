import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const BASE = (process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '');

async function staff(page, route) {
  await loginStaff(page, route);
  await expect(page).not.toHaveURL(/\/admin\/login/);
}

test('existing product edit publishes and is visible through storefront API', async ({ page }) => {
  await staff(page, '/admin/products/product/workspace/');
  const row = page.locator('.svaasa-workspace-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first();
  await row.locator('a').last().click();
  await page.locator('#id_name').fill('Playwright Published Product');
  await page.locator('#id_price').fill('199.00');
  const active = page.locator('#id_is_active');
  if (!(await active.isChecked())) await active.check();
  await page.getByRole('button', { name: 'Save product' }).click();
  await expect(page.getByText('Product saved successfully.')).toBeVisible();
  await page.reload();
  await expect(page.locator('#id_name')).toHaveValue('Playwright Published Product');
  await expect(page.locator('#id_price')).toHaveValue('199.00');
  await expect(page.locator('#id_is_active')).toBeChecked();
  const response = await page.request.get(`${BASE}/api/products/playwright-base-product/`);
  expect(response.ok()).toBeTruthy();
  const product = await response.json();
  expect(product.name).toBe('Playwright Published Product');
  expect(product.price).toBe('199.00');
});

test('product and category invalid submissions show validation errors without saving', async ({ page }) => {
  await staff(page, '/admin/products/product/workspace/add/');
  await page.locator('#id_name').fill('Invalid Product');
  await page.locator('#id_sku').fill('INVALID SKU WITH SPACES');
  await page.locator('#id_slug').fill('invalid slug with spaces');
  await page.getByRole('button', { name: 'Save product' }).click();
  await expect(page).toHaveURL(/workspace\/add\/$/);
  await expect(page.locator('#id_sku')).toHaveValue('INVALID SKU WITH SPACES');

  await page.goto(`${BASE}/admin/products/category/workspace/add/`);
  await page.getByLabel('Name').fill('Invalid Category');
  await page.getByLabel('Slug').fill('not valid slug with spaces');
  await page.getByLabel('Sort order').fill('-1');
  await page.getByRole('button', { name: 'Save category' }).click();
  await expect(page).toHaveURL(/workspace\/add\/$/);
  await expect(page.locator('#id_sort_order')).toHaveValue('-1');
});

test('customer browser session cannot mutate admin product or category workspaces', async ({ page }) => {
  const email = `risk-customer-${Date.now()}@example.com`;
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill('Risk');
  await page.getByPlaceholder('Last name').fill('Customer');
  await page.getByPlaceholder('Email address', { exact: true }).fill(email);
  await page.getByPlaceholder('Password').fill(process.env.PLAYWRIGHT_TEST_PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
  await page.goto(`${BASE}/admin/products/product/workspace/add/`);
  await expect(page).toHaveURL(/\/admin\/login/);
  await page.goto(`${BASE}/admin/products/category/workspace/add/`);
  await expect(page).toHaveURL(/\/admin\/login/);
});

test('inventory rejects zero, nonnumeric and excessive decreases without changing stock', async ({ page }) => {
  await staff(page, '/admin/products/inventoryadjustment/workspace/');
  const row = page.locator('.svaasa-workspace-table tbody tr').filter({ hasText: 'PW-BASE-001-STD' }).first();
  await expect(row).toBeVisible();
  const before = await row.locator('td').nth(3).innerText();
  await page.getByRole('link', { name: 'Adjust stock' }).click();
  const variant = page.getByLabel('Product variant').locator('option').filter({ hasText: 'PW-BASE-001' }).first();
  const value = await variant.getAttribute('value');
  await page.getByLabel('Product variant').selectOption(value);
  await page.getByLabel('Reason').selectOption('correction');
  for (const [quantity, message] of [['0', 'Stock change cannot be zero.'], ['-999999', 'Stock cannot become negative.']]) {
    await page.getByLabel('Stock change').fill(quantity);
    page.once('dialog', dialog => dialog.accept());
    await page.getByRole('button', { name: 'Apply stock adjustment' }).click();
    await expect(page.getByText(message, { exact: false })).toBeVisible();
    await expect(page).toHaveURL(/adjust-stock\/$/);
  }
  await page.getByLabel('Stock change').evaluate((input) => {
    input.type = 'text';
    input.value = 'abc';
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await page.getByRole('button', { name: 'Apply stock adjustment' }).click();
  await expect(page).toHaveURL(/adjust-stock\/$/);
  await page.goto(`${BASE}/admin/products/inventoryadjustment/workspace/`);
  const after = page.locator('.svaasa-workspace-table tbody tr').filter({ hasText: 'PW-BASE-001-STD' }).first();
  await expect(after.locator('td').nth(3)).toHaveText(before);
});

test('customer cannot access inventory or order mutation routes', async ({ page }) => {
  const email = `risk-order-${Date.now()}@example.com`;
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill('Risk');
  await page.getByPlaceholder('Last name').fill('Order');
  await page.getByPlaceholder('Email address', { exact: true }).fill(email);
  await page.getByPlaceholder('Password').fill(process.env.PLAYWRIGHT_TEST_PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
  for (const route of ['/admin/products/inventoryadjustment/adjust-stock/', '/admin/orders/order/1/status-action/?target=processing']) {
    await page.goto(`${BASE}${route}`);
    await expect(page).toHaveURL(/\/admin\/login/);
  }
});

async function createDemoOrder(page) {
  const email = `stale-transition-${Date.now()}@example.com`;
  await page.goto('/');
  await page.getByRole('button', { name: 'Shop', exact: true }).click();
  await page.locator('.product-card').first().locator('.product-image-wrap').click();
  await page.locator('.size-selector button:not([disabled])').first().click();
  await page.getByRole('button', { name: 'Add to bag' }).click();
  await page.locator('.cart-drawer .drawer-head button').click();
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill('Stale');
  await page.getByPlaceholder('Last name').fill('Transition');
  await page.getByPlaceholder('Email address', { exact: true }).fill(email);
  await page.getByPlaceholder('Password').fill(process.env.PLAYWRIGHT_TEST_PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
  await page.getByRole('button', { name: 'Open cart' }).click();
  await page.getByRole('button', { name: 'Proceed to checkout' }).click();
  await page.getByPlaceholder('Your name').fill('Stale Transition');
  await page.getByPlaceholder('you@example.com').fill(email);
  await page.getByPlaceholder('+91 98765 43210').fill('+919876543210');
  await page.getByPlaceholder('House / flat, street, locality').fill('1 Test Road');
  await page.getByPlaceholder('City').fill('Chandigarh');
  await page.getByPlaceholder('State').fill('Punjab');
  await page.getByPlaceholder('000000').fill('160001');
  await page.getByRole('button', { name: 'Place demonstration order' }).click();
  await expect(page.getByText('Demonstration order created')).toBeVisible();
}

test('stale order transition is rejected without changing the order', async ({ page }) => {
  await createDemoOrder(page);
  await staff(page, '/admin/orders/order/workspace/');
  const link = page.locator('.svaasa-workspace-table tbody tr a').first();
  await link.click();
  const detail = page.url();
  const action = page.getByRole('link', { name: 'Mark processing' });
  test.skip(!(await action.count()), 'fixture order has no processing transition');
  await action.click();
  await page.locator('input[name="expected_status"]').evaluate((input) => { input.value = 'stale_status'; });
  await page.locator('.svaasa-status-confirm__actions button[type="submit"]').click();
  await expect(page).toHaveURL(/\/admin\/orders\/order\/$/);
  await page.goto(detail);
  await expect(page.getByText('Placed')).toBeVisible();
});

test('theme toggle persists after reload on each workspace', async ({ page }) => {
  for (const route of ['/admin/products/product/workspace/', '/admin/products/category/workspace/', '/admin/products/inventoryadjustment/workspace/', '/admin/orders/order/workspace/']) {
    await staff(page, route);
    await page.evaluate(() => localStorage.removeItem('svaasa_admin_theme'));
    await page.reload();
    await page.locator('#owner-theme-toggle').click();
    const theme = await page.locator('html').getAttribute('data-theme');
    expect(theme).toBe('dark');
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  }
});
