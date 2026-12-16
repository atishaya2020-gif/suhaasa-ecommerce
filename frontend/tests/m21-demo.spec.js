import { test, expect } from '@playwright/test';

async function openStorefront(page) {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('button', { name: 'Shop', exact: true })).toBeVisible();
  await expect(page.locator('.product-card').first()).toBeVisible({ timeout: 10000 });
}

async function addOneItem(page) {
  await page.getByRole('button', { name: 'Shop', exact: true }).click();
  await expect(page.getByRole('heading', { name: /Pieces for/ })).toBeVisible();
  const card = page.locator('.product-card').first();
  await card.locator('.product-image-wrap').click();
  await expect(page.locator('.size-selector button:not([disabled])').first()).toBeVisible();
  await page.locator('.size-selector button:not([disabled])').first().click();
  await page.getByRole('button', { name: 'Add to bag' }).click();
  await expect(page.locator('.cart-drawer')).toBeVisible();
  await expect(page.locator('.cart-drawer').getByText('1 item')).toBeVisible();
  await page.locator('.cart-drawer .drawer-head button').click();
  await expect(page.locator('.cart-drawer')).toBeHidden();
}

async function register(page) {
  const email = `m21-${Date.now()}@example.com`;
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill('M21');
  await page.getByPlaceholder('Last name').fill('Demo');
  await page.getByPlaceholder('Email address', { exact: true }).fill(email);
  await page.getByPlaceholder('Password').fill(process.env.PLAYWRIGHT_TEST_PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
  return email;
}

async function fillCheckout(page, email) {
  await page.getByRole('button', { name: 'Open cart' }).click();
  await page.getByRole('button', { name: 'Proceed to checkout' }).click();
  await expect(page.getByRole('heading', { name: /Make it/ })).toBeVisible();
  await page.getByPlaceholder('Your name').fill('M21 Demo');
  await page.getByPlaceholder('you@example.com').fill(email);
  await page.getByPlaceholder('+91 98765 43210').fill('+919876543210');
  await page.getByPlaceholder('House / flat, street, locality').fill('21 Demo Road');
  await page.getByPlaceholder('Apartment, landmark (optional)').fill('Demo Suite');
  await page.getByPlaceholder('City').fill('Chandigarh');
  await page.getByPlaceholder('State').fill('Punjab');
  await page.getByPlaceholder('000000').fill('160001');
}

test('M2.1 demo checkout never enters Razorpay and is created once', async ({ page }) => {
  const paymentRequests = [];
  const razorpayRequests = [];
  const orderRequests = [];
  const orderResponses = [];
  page.on('request', request => {
    if (request.url().includes('/api/payments/')) paymentRequests.push(request.url());
    if (request.url().includes('razorpay')) razorpayRequests.push(request.url());
    if (request.url().endsWith('/api/orders/create/')) orderRequests.push(request);
  });
  page.on('response', response => {
    if (response.url().endsWith('/api/orders/create/')) orderResponses.push(response);
  });
  await openStorefront(page);
  await addOneItem(page);
  const email = await register(page);
  await fillCheckout(page, email);
  await expect(page.getByText('Demonstration checkout')).toBeVisible();
  await expect(page.getByText('No payment will be collected')).toHaveCount(3);
  await expect(page.getByRole('button', { name: 'Place demonstration order' })).toBeEnabled();
  await page.getByRole('button', { name: 'Place demonstration order' }).click();
  await expect(page.getByText('Demonstration order created')).toBeVisible();
  await expect(page.getByText('No payment collected')).toBeVisible();
  expect(orderRequests).toHaveLength(1);
  expect(orderResponses).toHaveLength(1);
  expect(await orderResponses[0].status()).toBe(201);
  expect(paymentRequests).toEqual([]);
  expect(razorpayRequests).toEqual([]);
  await page.getByRole('button', { name: 'Continue shopping' }).click();
  await page.getByRole('button', { name: 'Open account' }).click();
  await page.getByRole('button', { name: 'Orders', exact: true }).click();
  await expect(page.getByText('Demo · no payment')).toBeVisible();
});

test('M2.1 API failure is visibly browse-only', async ({ page }) => {
  await page.route('**/api/commerce/state/', route => route.abort());
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.getByText(/browse-only mode; cart, account and orders are not being persisted/)).toBeVisible();
});
