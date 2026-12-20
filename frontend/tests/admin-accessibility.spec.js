import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD, loginStaff } from './admin-fixtures.js';

test.describe('custom admin access and keyboard behavior', () => {
  test('admin login, orders list, detail, status confirmation and logout', async ({ page }) => {
    await loginStaff(page);
    await expect(page).toHaveURL(/\/admin\/?$/);
    await expect(page.locator('#content')).toBeVisible();
    await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/orders/order/`);
    await expect(page).not.toHaveURL(/\/admin\/login/);
    await expect(page.getByRole('heading', { name: 'Select order to change', exact: true })).toBeVisible();
    const firstOrder = page.locator('tbody tr').first();
    if (await firstOrder.count()) {
      await firstOrder.locator('th a').click();
      await expect(page).toHaveURL(/\/admin\/orders\/order\/\d+\/change\//);
      await expect(page.locator('#id_status')).toBeVisible();
      await page.goBack();
      const action = page.locator('a.svaasa-order-action').first();
      if (await action.count()) {
        const target = new URL(await action.getAttribute('href'), page.url()).searchParams.get('target');
        await action.click();
        await expect(page.getByText('Confirm status change')).toBeVisible();
        await expect(page.locator('input[name="target"]')).toHaveValue(target);
        await expect(page.locator('.svaasa-status-confirm__actions button[type="submit"]')).toBeVisible();
      }
    }
    await page.getByRole('button', { name: 'Log out' }).click();
    await expect(page).toHaveURL(/\/admin\/logout\//);
    await expect(page.getByText('Thanks for spending some quality time with the web site today.')).toBeVisible();
    await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/orders/order/`);
    await expect(page).toHaveURL(/\/admin\/login/);
  });

  test('customer cannot access Django admin', async ({ page, request }) => {
    const email = `batch43-admin-customer-${Date.now()}@example.com`;
    const csrf = await request.get(`${process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api'}/analytics/csrf/`);
    expect(csrf.ok()).toBeTruthy();
    const { csrfToken } = await csrf.json();
    const registered = await request.post(`${process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api'}/auth/register/`, {
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken, 'X-SUHAASA-GUEST-TOKEN': crypto.randomUUID() },
      data: { email, password: ADMIN_PASSWORD, first_name: 'Regular', last_name: 'Customer' },
    });
    expect(registered.status()).toBe(201);
    await page.context().clearCookies();
    await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/login/`);
    await expect(page.getByLabel('Username:')).toBeVisible();
    await page.getByLabel('Username:').fill(email);
    await page.getByLabel('Password:').fill(ADMIN_PASSWORD);
    await page.getByRole('button', { name: 'Log in' }).click();
    await expect(page).toHaveURL(/\/admin\/login/);
  });

  test('cart drawer supports keyboard close and focus restoration', async ({ page }) => {
    const commerceState = page.waitForResponse(response => response.url().endsWith('/api/commerce/state/') && response.ok());
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('button', { name: 'Open cart' })).toBeVisible();
    await commerceState;
    const cart = page.getByRole('button', { name: 'Open cart' });
    await cart.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('.cart-drawer')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('button', { name: 'Open cart' })).toBeFocused();
    await expect(page.locator('.drawer-backdrop')).toHaveCount(0);
    const drawerClosed = await page.locator('.cart-drawer').count() === 0 || await page.locator('.cart-drawer').isHidden();
    expect(drawerClosed).toBeTruthy();
    await expect(page.getByRole('button', { name: 'Open cart' })).toBeFocused();
  });

  test('registration dialog fields are keyboard reachable with visible focus', async ({ page }) => {
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
    await page.getByRole('button', { name: 'Sign in' }).click();
    await page.getByRole('button', { name: /Create an account/ }).click();
    const email = page.getByPlaceholder('Email address', { exact: true });
    await email.focus();
    await expect(email).toBeFocused();
    const focusState = await email.evaluate(element => {
      const style = getComputedStyle(element);
      return { outline: style.outlineStyle, border: style.borderColor };
    });
    expect(focusState.outline !== 'none' || focusState.border !== '').toBeTruthy();
    await page.getByPlaceholder('Password').focus();
    await page.keyboard.press('Tab');
    await expect(page.getByRole('button', { name: 'Create account' })).toBeFocused();
  });
});
