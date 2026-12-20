import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const FRONTEND_BASE = process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:5174';

async function openOwnerApp(page, route) {
  await loginStaff(page, '/admin/');
  await page.goto(`${FRONTEND_BASE}/admin-app${route}`);
}

const paymentPayload = {
  count: 1,
  next: null,
  previous: null,
  results: [{
    id: 1,
    amount: '2499.00',
    currency: 'INR',
    status: 'captured',
    gateway: 'razorpay',
    gateway_payment_id: 'pay_fixture_001',
    gateway_order_id: 'order_fixture_001',
    created_at: '2026-01-15T10:30:00Z',
    order: {
      order_number: 'SVAASA-FIXTURE-001',
      full_name: 'Fixture Customer',
      email: 'fixture@example.test',
      status: 'processing',
      payment_status: 'paid',
      is_demo_order: true,
    },
  }],
};

test.describe('owner commerce workspaces', () => {
  test('payments renders read-only records and applies the status filter', async ({ page }) => {
    await page.route('**/api/payments/owner/payments/**', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(paymentPayload),
    }));
    await page.route('**/api/payments/owner/refunds/**', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ count: 0, results: [], next: null, previous: null }),
    }));

    await openOwnerApp(page, '/payments');
    await expect(page.getByRole('heading', { name: 'Payments', exact: true })).toBeVisible();
    await expect(page.getByText('Read only')).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Payment state' })).toBeVisible();
    await expect(page.getByText('SVAASA-FIXTURE-001')).toBeVisible();
    await expect(page.getByRole('table').getByText('Captured', { exact: true })).toBeVisible();
    await expect(page.getByText('No refund records found.')).toBeVisible();

    await page.getByLabel('Payment status').selectOption('failed');
    await expect(page.getByLabel('Payment status')).toHaveValue('failed');
  });

  test('analytics renders owner reporting data and changes the period', async ({ page }) => {
    await page.route('**/api/admin/dashboard/**', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        sales: { revenue: 2499, paid_order_count: 1, average_order_value: 2499, refunded: 0 },
        sales_series: [{ date: '2026-01-15', revenue: 2499, order_count: 1 }],
        category_revenue: [{ name: 'Textiles', revenue: 2499, percentage: 100 }],
      }),
    }));

    await openOwnerApp(page, '/analytics');
    await expect(page.getByRole('heading', { name: 'Analytics', exact: true })).toBeVisible();
    await expect(page.locator('[aria-label="Analytics summary"]')).toBeVisible();
    await expect(page.getByText('₹2,499')).toHaveCount(4);
    await expect(page.getByRole('heading', { name: 'Daily sales' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Revenue by category' })).toBeVisible();

    const response = page.waitForResponse(response => response.url().includes('/api/admin/dashboard/?period=7'));
    await page.getByLabel('Analytics reporting period').selectOption('7');
    await response;
    await expect(page.getByLabel('Analytics reporting period')).toHaveValue('7');
  });

  test('media library previews fixture metadata without inventing an asset API', async ({ page }) => {
    await page.route('**/api/admin/products/?*', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ count: 1, results: [{ id: 1, slug: 'fixture-kurta', name: 'Fixture Kurta', sku: 'FIX-001' }] }),
    }));
    await page.route('**/api/admin/products/fixture-kurta/edit/', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        name: 'Fixture Kurta',
        sku: 'FIX-001',
        images: [{ id: 7, src: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg"/>', alt_text: 'Handwoven fixture kurta', is_primary: true, sort_order: 0 }],
      }),
    }));

    await openOwnerApp(page, '/media');
    await expect(page.getByRole('heading', { name: 'Media Library', exact: true })).toBeVisible();
    await expect(page.getByText('Fixture Kurta', { exact: true }).first()).toBeVisible();
    await expect(page.getByRole('button', { name: /Preview/ })).toBeVisible();
    await page.getByRole('button', { name: /Preview/ }).click();
    await expect(page.getByRole('dialog', { name: 'Fixture Kurta' })).toBeVisible();
    await expect(page.getByRole('dialog', { name: 'Fixture Kurta' }).getByText('Handwoven fixture kurta')).toBeVisible();
    await page.getByRole('button', { name: 'Close media preview' }).click();
    await expect(page.getByRole('dialog', { name: 'Fixture Kurta' })).toHaveCount(0);
  });

  test('marketing exposes supported and deferred contract boundaries', async ({ page }) => {
    await openOwnerApp(page, '/marketing');
    await expect(page.getByRole('heading', { name: 'Marketing', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Supported today' })).toBeVisible();
    await expect(page.getByText('Featured, new and bestseller product flags')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Not available in this contract' })).toBeVisible();
    await expect(page.getByText('Coupons and promotion rules are not modeled')).toBeVisible();
  });

  test('settings communicates read-only configuration boundaries', async ({ page }) => {
    await openOwnerApp(page, '/settings');
    await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
    await expect(page.getByText('Runtime and payment configuration remains deployment-managed')).toBeVisible();
    await expect(page.getByText('Read only')).toBeVisible();
    await expect(page.getByText('Secrets, database credentials and Razorpay configuration are never exposed')).toBeVisible();
    await expect(page.getByRole('note')).toContainText('No controls are shown');
  });
});
