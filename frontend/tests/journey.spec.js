import { test, expect } from '@playwright/test';

const API = process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api';
const user = {
  email: `browser-${Date.now()}@example.com`,
  password: process.env.PLAYWRIGHT_TEST_PASSWORD,
  firstName: 'Browser',
  lastName: 'Customer',
};

async function openStorefront(page) {
  // The storefront keeps analytics and image requests alive after the document
  // is usable, so networkidle is not a meaningful readiness signal here.
  const commerceState = page.waitForResponse(response => response.url().endsWith('/api/commerce/state/') && response.ok());
  // The product endpoint returns one detail response per catalog item. The
  // disposable Playwright fixture intentionally contains one product, so wait
  // for the catalog-driven UI rather than a hard-coded response count.
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('button', { name: 'Shop', exact: true })).toBeVisible();
  await commerceState;
  await expect(page.locator('.product-card').first()).toBeVisible();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}

async function openShop(page) {
  await page.getByRole('button', { name: 'Shop', exact: true }).click();
  await expect(page.getByRole('heading', { name: /Pieces for/ })).toBeVisible();
  await expect(page.locator('.product-card').first()).toBeVisible();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}

async function waitForStableLayout(locator) {
  let previous = '';
  let consecutiveMatches = 0;
  await expect.poll(async () => {
    const box = await locator.boundingBox();
    if (!box) return 0;
    const current = [box.x, box.y, box.width, box.height].map(value => Math.round(value * 100) / 100).join(':');
    consecutiveMatches = current === previous ? consecutiveMatches + 1 : 0;
    previous = current;
    return consecutiveMatches;
  }, { timeout: 5_000 }).toBeGreaterThanOrEqual(2);
}

async function openFirstProduct(page) {
  const card = page.locator('.product-card').first();
  const name = await card.locator('h3').innerText();
  const image = card.locator('.product-image-wrap');
  await expect(image).toBeVisible();
  await waitForStableLayout(card);
  await image.click();
  await expect(page.getByRole('heading', { name })).toBeVisible();
  return name;
}

async function registerThroughUi(page, details = user) {
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill(details.firstName);
  await page.getByPlaceholder('Last name').fill(details.lastName);
  await page.getByPlaceholder('Email address', { exact: true }).fill(details.email);
  await page.getByPlaceholder('Password').fill(details.password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
}

async function closeCart(page) {
  await page.locator('.cart-drawer .drawer-head button').click();
  await expect(page.locator('.cart-drawer')).toBeHidden();
}

async function addFirstItem(page) {
  await openShop(page);
  await openFirstProduct(page);
  const available = page.locator('.size-selector button:not([disabled])').first();
  await expect(available).toBeVisible();
  await available.click();
  const addButton = page.getByRole('button', { name: 'Add to bag' });
  await expect(addButton).toBeVisible();
  await expect(addButton).toBeEnabled();
  await waitForStableLayout(addButton);
  await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/api/commerce/cart/items/') && response.request().method() === 'POST' && response.ok()),
    addButton.click(),
  ]);
  await expect(page.locator('.cart-drawer')).toBeVisible();
  await expect(page.locator('.cart-drawer').getByText('1 item')).toBeVisible();
}

async function fillCheckout(page, details = user) {
  await page.getByRole('button', { name: 'Proceed to checkout' }).click();
  await expect(page.getByRole('heading', { name: /Make it/ })).toBeVisible();
  await page.getByPlaceholder('Your name').fill('Browser Customer');
  await page.getByPlaceholder('you@example.com').fill(details.email);
  await page.getByPlaceholder('+91 98765 43210').fill('+919876543210');
  await page.getByPlaceholder('House / flat, street, locality').fill('12 Test Road');
  await page.getByPlaceholder('Apartment, landmark (optional)').fill('Suite 4B');
  await page.getByPlaceholder('City').fill('Chandigarh');
  await page.getByPlaceholder('State').fill('Punjab');
  await page.getByPlaceholder('000000').fill('160001');
}

async function installPaymentMock(page, outcome = 'success') {
  await page.addInitScript(({ outcome }) => {
    window.__PAYMENT_OUTCOME__ = outcome;
    window.Razorpay = function Razorpay(options) {
      this.options = options;
      this.handlers = {};
      this.on = (event, callback) => { this.handlers[event] = callback; };
      this.open = () => {
        window.__RAZORPAY_OPENED__ = true;
        if (window.__PAYMENT_OUTCOME__ === 'success') {
          this.options.handler({
            razorpay_order_id: this.options.order_id,
            razorpay_payment_id: 'pay_browser_mock_001',
            razorpay_signature: 'signature_browser_mock',
          });
        } else if (window.__PAYMENT_OUTCOME__ === 'failed') {
          this.handlers['payment.failed']?.({ error: { description: 'Mock payment failed.' } });
        } else {
          this.options.modal?.ondismiss?.();
        }
      };
    };
  }, { outcome });
}

async function mockPaymentRoutes(page) {
  await page.route('**/api/payments/create/', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        key_id: 'rzp_test_browser_mock',
        gateway_order_id: 'order_browser_mock_001',
        amount: 109900,
        currency: 'INR',
        order_number: 'SH-BROWSER-MOCK',
        name: 'Browser Customer',
        email: user.email,
        phone: '+919876543210',
      }),
    });
  });
  await page.route('**/api/payments/verify/', async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        order_number: 'SH-BROWSER-MOCK',
        total: '1099.00',
        shipping_method: 'standard',
        status: 'placed',
        payment_status: 'paid',
        items: [{ product_name: 'Browser product', quantity: 1 }],
      }),
    });
  });
}

test.describe('customer storefront journey', () => {
  test('opens a product, selects a variant, adds exactly one, updates and removes it', async ({ page }) => {
    await openStorefront(page);
    await openShop(page);
    await openFirstProduct(page);

    const available = page.locator('.size-selector button:not([disabled])').first();
    await expect(available).toBeVisible();
    await available.click();
    const increase = page.getByRole('button', { name: 'Increase quantity' });
    if (await increase.isEnabled()) {
      await increase.click();
      await expect(page.locator('.detail-quantity').getByText('2')).toBeVisible();
      await page.getByRole('button', { name: 'Decrease quantity' }).click();
      await expect(page.locator('.detail-quantity').getByText('1')).toBeVisible();
    }

    const add = page.getByRole('button', { name: 'Add to bag' });
    await add.click();
    const drawer = page.locator('.cart-drawer');
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText('1 item')).toBeVisible();
    await expect(drawer.locator('.qty-control b')).toHaveText('1');

    await drawer.getByRole('button', { name: /Increase .* quantity/ }).click();
    await expect(drawer.locator('.qty-control b')).toHaveText('2');
    await drawer.getByRole('button', { name: /Decrease .* quantity/ }).click();
    await expect(drawer.locator('.qty-control b')).toHaveText('1');
    await drawer.getByRole('button', { name: 'Remove' }).click();
    await expect(drawer.getByText('Your bag is waiting.')).toBeVisible();
  });

  test('persists guest bag across refresh and merges it during registration', async ({ page }) => {
    await openStorefront(page);
    await addFirstItem(page);
    await closeCart(page);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('button', { name: 'Open cart' })).toBeVisible();
    await page.getByRole('button', { name: 'Open cart' }).click();
    await expect(page.locator('.cart-drawer').getByText('1 item')).toBeVisible();
    await closeCart(page);
    await registerThroughUi(page);
    await page.getByRole('button', { name: 'Open cart' }).click();
    await expect(page.locator('.cart-drawer').getByText('1 item')).toBeVisible();
  });

  test('requires an account before checkout', async ({ page }) => {
    await openStorefront(page);
    await addFirstItem(page);
    await page.getByRole('button', { name: 'Proceed to checkout' }).click();
    await expect(page.getByRole('heading', { name: /Create your account|Welcome back/ })).toBeVisible();
  });

  test('registers, checks out with address line 2 and shows mocked success', async ({ page }) => {
    await installPaymentMock(page, 'success');
    await mockPaymentRoutes(page);
    const checkoutUser = { ...user, email: `success-${Date.now()}@example.com` };
    await openStorefront(page);
    await addFirstItem(page);
    await closeCart(page);
    await registerThroughUi(page, checkoutUser);
    await page.getByRole('button', { name: 'Open cart' }).click();
    await fillCheckout(page, checkoutUser);

    const createRequests = [];
    page.on('request', request => {
      if (request.url().endsWith('/api/orders/create/')) createRequests.push(request);
    });
    const payButton = page.getByRole('button', { name: /Pay securely|Place demonstration order/ });
    await payButton.click();
    await expect(page.getByText(process.env.PLAYWRIGHT_DEMO_MODE === 'False' ? 'Order confirmed' : 'Demonstration order created')).toBeVisible();
    expect(createRequests).toHaveLength(1);
    if (process.env.PLAYWRIGHT_DEMO_MODE === 'False') {
      expect(await page.evaluate(() => window.__RAZORPAY_OPENED__)).toBe(true);
    }
  });

  for (const outcome of ['failed', 'dismissed']) {
    test(`keeps the order recoverable after mocked payment ${outcome}`, async ({ page }) => {
      await installPaymentMock(page, outcome === 'failed' ? 'failed' : 'dismissed');
      await mockPaymentRoutes(page);
      await openStorefront(page);
      await addFirstItem(page);
      await closeCart(page);
      const outcomeUser = { ...user, email: `${outcome}-${Date.now()}@example.com` };
      await registerThroughUi(page, outcomeUser);
      await page.getByRole('button', { name: 'Open cart' }).click();
      await fillCheckout(page, outcomeUser);
      await page.getByRole('button', { name: /Pay securely|Place demonstration order/ }).click();
      await expect(page.getByText(outcome === 'failed' ? 'Mock payment failed.' : 'Payment was cancelled.')).toBeVisible();
      await expect(page.getByRole('button', { name: /Pay securely|Place demonstration order/ })).toBeVisible();
    });
  }
});
