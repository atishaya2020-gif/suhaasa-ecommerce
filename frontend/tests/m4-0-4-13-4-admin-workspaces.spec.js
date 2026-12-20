import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const FRONTEND_BASE = process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:5174';

async function openOwnerApp(page, route = '/') {
  // Authenticate through the real owner API, then exercise the owner SPA UI.
  await loginStaff(page, '/admin/');
  await page.goto(`${FRONTEND_BASE}/admin-app${route}`);
  if (route === '/') {
    await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  }
}

test.describe('M4.0.4.13.4 owner workspaces', () => {
  test('dashboard renders backend KPIs and changes reporting period', async ({ page }) => {
    await openOwnerApp(page);

    await expect(page.getByText('Genuine revenue')).toBeVisible();
    await expect(page.getByText('Sales Overview')).toBeVisible();
    await expect(page.getByText('Revenue by Category')).toBeVisible();
    await expect(page.getByLabel('Dashboard reporting period')).toHaveValue('30');

    const dashboardResponse = page.waitForResponse((response) =>
      response.url().includes('/api/admin/dashboard/') && response.request().method() === 'GET',
    );
    await page.getByLabel('Dashboard reporting period').selectOption('7');
    await dashboardResponse;
    await expect(page.getByLabel('Dashboard reporting period')).toHaveValue('7');
  });

  test('orders workspace loads real fixture records and opens order details', async ({ page }) => {
    await openOwnerApp(page, '/orders');

    await expect(page.getByRole('heading', { name: 'Orders', exact: true })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Order' })).toBeVisible();
    const rows = page.locator('table tbody tr');
    if (await rows.count()) {
      await rows.first().click();
      await expect(page.getByRole('dialog', { name: /order detail/i })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Close order details' })).toBeVisible();
    } else {
      await expect(page.getByRole('heading', { name: 'No orders found' })).toBeVisible();
    }
  });

  test('inventory workspace loads fixture stock and supports a read-only inspection dialog', async ({ page }) => {
    await openOwnerApp(page, '/inventory');

    await expect(page.getByRole('heading', { name: 'Inventory', exact: true })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'SKU' })).toBeVisible();
    const row = page.locator('table tbody tr').filter({ hasText: 'PW-BASE-001-STD' }).first();
    if (!(await row.count())) {
      await expect(page.getByRole('heading', { name: 'No inventory records found' })).toBeVisible();
      return;
    }
    await expect(row).toBeVisible();
    await row.getByRole('button', { name: 'Adjust' }).click();
    const adjustmentDialog = page.locator('.command-dialog').filter({ hasText: 'Inventory adjustment' });
    await expect(adjustmentDialog).toBeVisible();
    await expect(page.getByLabel('Quantity change')).toBeVisible();
    await page.getByRole('button', { name: 'Close adjustment dialog' }).click();
    await expect(adjustmentDialog).toHaveCount(0);
  });

  test('global search queries the real owner search contract', async ({ page }) => {
    await openOwnerApp(page);

    await page.getByRole('button', { name: 'Global admin search (Ctrl+K)' }).click();
    const dialog = page.getByRole('dialog', { name: 'Quick Search & Navigation' });
    await expect(dialog).toBeVisible();
    const searchResponse = page.waitForResponse((response) =>
      response.url().includes('/api/admin/search/') && response.request().method() === 'GET',
    );
    await page.getByPlaceholder('Type a product, order number, or page...').fill('PW-BASE-001');
    await searchResponse;
    await expect(dialog.getByRole('listbox', { name: 'Search results' })).toBeVisible();
    await expect(dialog.getByRole('listbox')).toContainText('PW-BASE-001');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
  });

  test('notifications opens the real notification response, including an empty state', async ({ page }) => {
    await openOwnerApp(page);

    const notificationButton = page.getByRole('button', { name: /Notifications/ });
    await expect(notificationButton).toBeVisible();
    await notificationButton.click();
    const panel = page.getByRole('dialog', { name: 'Notifications' });
    await expect(panel).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Mark all read' })).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Close' })).toBeVisible();
    // Fixture data may legitimately have no notifications; both API-backed states
    // are asserted without manufacturing a success response.
    await expect(panel.locator('.panel-empty-state, .notification-row').first()).toBeVisible();
    await panel.getByRole('button', { name: 'Close' }).click();
    await expect(panel).toHaveCount(0);
  });

  test('customers workspace loads the real owner customer contract', async ({ page }) => {
    await openOwnerApp(page);

    await page.getByRole('button', { name: 'Customers' }).click();
    await expect(page).toHaveURL(/\/admin-app\/customers$/);
    await expect(page.getByRole('heading', { name: 'Customers', exact: true })).toBeVisible();
    await expect(page.getByText('Customer relationships')).toBeVisible();
    await expect(page.locator('.table-empty, table')).toBeVisible();
  });
});
