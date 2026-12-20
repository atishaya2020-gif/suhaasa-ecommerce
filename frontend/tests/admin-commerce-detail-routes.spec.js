import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const FRONTEND_BASE = process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:5174';

async function openOwnerApp(page, route) {
  await loginStaff(page, '/admin/');
  await page.goto(`${FRONTEND_BASE}/admin-app${route}`);
}

const payment = {
  id: 42,
  amount: '2499.00',
  currency: 'INR',
  status: 'captured',
  gateway: 'razorpay',
  gateway_payment_id: 'pay_detail_fixture',
  gateway_order_id: 'order_detail_fixture',
  created_at: '2026-01-15T10:30:00Z',
  order: {
    order_number: 'SVAASA-DETAIL-042',
    full_name: 'Detail Fixture Customer',
    email: 'detail@example.test',
    status: 'processing',
    payment_status: 'paid',
    is_demo_order: true,
  },
};

function json(body, status = 200) {
  return { status, contentType: 'application/json', body: JSON.stringify(body) };
}

test.describe('owner commerce detail and route contracts', () => {
  test('expands a payment and renders its authoritative detail and refund ledger', async ({ page }) => {
    await page.route('**/api/payments/owner/payments/?*', route => route.fulfill(json({ count: 1, results: [payment], next: null, previous: null })));
    await page.route('**/api/payments/owner/payments/42/', route => route.fulfill(json({
      gateway_order_id: 'order_detail_fixture',
      gateway_payment_id: 'pay_detail_fixture',
      payment_method: 'upi',
      refunds: [{ id: 9, amount: '499.00', currency: 'INR', status: 'processed', reason: 'customer_request' }],
    })));
    await page.route('**/api/payments/owner/refunds/**', route => route.fulfill(json({ count: 0, results: [], next: null, previous: null })));

    await openOwnerApp(page, '/payments');
    await expect(page.getByRole('heading', { name: 'Payments', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'SVAASA-DETAIL-042' }).click();

    const detail = page.locator('#payment-detail-42');
    await expect(detail).toBeVisible();
    await expect(detail).toContainText('order_detail_fixture');
    await expect(detail).toContainText('pay_detail_fixture');
    await expect(detail).toContainText('upi');
    await expect(detail).toContainText('₹499.00 INR');
    await expect(detail).toContainText('Processed');
    await expect(page.getByRole('button', { name: 'SVAASA-DETAIL-042' })).toHaveAttribute('aria-expanded', 'true');
  });

  test('analytics loads reporting data and requests a changed reporting period', async ({ page }) => {
    const periods = [];
    await page.route('**/api/admin/dashboard/**', route => {
      periods.push(new URL(route.request().url()).searchParams.get('period'));
      return route.fulfill(json({
        sales: { revenue: 3210, paid_order_count: 2, average_order_value: 1605, refunded: 0 },
        sales_series: [{ date: '2026-01-15', revenue: 3210, order_count: 2 }],
        category_revenue: [{ name: 'Textiles', revenue: 3210, percentage: 100 }],
      }));
    });

    await openOwnerApp(page, '/analytics');
    await expect(page.getByRole('heading', { name: 'Analytics', exact: true })).toBeVisible();
    await expect(page.locator('[aria-label="Analytics summary"]')).toContainText('₹3,210');
    await expect(page.getByRole('heading', { name: 'Daily sales' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Revenue by category' })).toBeVisible();

    const response = page.waitForResponse(response => response.url().includes('/api/admin/dashboard/?period=7'));
    await page.getByLabel('Analytics reporting period').selectOption('7');
    await response;
    await expect(page.getByLabel('Analytics reporting period')).toHaveValue('7');
    expect(periods).toContain('7');
  });

  test('media lists product assets and deletes only after explicit confirmation', async ({ page }) => {
    let deleteCalls = 0;
    await page.route('**/api/admin/products/?*', route => route.fulfill(json({ count: 1, results: [{ id: 1, slug: 'fixture-kurta', name: 'Fixture Kurta', sku: 'FIX-001' }] })));
    await page.route('**/api/admin/products/fixture-kurta/', route => route.fulfill(json({ name: 'Fixture Kurta', sku: 'FIX-001', images: [{ id: 7, src: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg"/>', alt_text: 'Fixture textile image', is_primary: true, sort_order: 0 }] })));
    await page.route('**/api/admin/products/fixture-kurta/edit/', route => route.fulfill(json({
      name: 'Fixture Kurta', slug: 'fixture-kurta', sku: 'FIX-001', images: [{ id: 7, src: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg"/>', alt_text: 'Fixture textile image', is_primary: true, sort_order: 0 }],
    })));
    await page.route('**/api/admin/products/fixture-kurta/images/7/', route => {
      deleteCalls += 1;
      return route.fulfill(json({}, 204));
    });

    await openOwnerApp(page, '/media');
    await expect(page.getByRole('heading', { name: 'Media Library', exact: true })).toBeVisible();
    const card = page.locator('.media-card').filter({ hasText: 'Fixture Kurta' });
    await expect(card).toBeVisible();

    page.once('dialog', dialog => dialog.dismiss());
    await card.getByRole('button', { name: 'Delete' }).click();
    await expect(card).toBeVisible();
    expect(deleteCalls).toBe(0);

    page.once('dialog', dialog => dialog.accept());
    await card.getByRole('button', { name: 'Delete' }).click();
    await expect(page.getByRole('status')).toContainText('Image deleted');
    await expect(page.locator('.media-card')).toHaveCount(0);
    expect(deleteCalls).toBe(1);
  });

  test('marketing and settings routes expose their intentional read-only boundaries', async ({ page }) => {
    await openOwnerApp(page, '/marketing');
    await expect(page.getByRole('heading', { name: 'Marketing', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Supported today' })).toBeVisible();
    await expect(page.getByText('Coupons and promotion rules are not modeled')).toBeVisible();

    await page.goto(`${FRONTEND_BASE}/admin-app/settings`);
    await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
    await expect(page.getByText('Runtime and payment configuration remains deployment-managed')).toBeVisible();
    await expect(page.getByRole('note')).toContainText('No controls are shown');
    await expect(page.getByText('Secrets, database credentials and Razorpay configuration are never exposed')).toBeVisible();
  });
});
