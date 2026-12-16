import { test, expect } from '@playwright/test';

const API = 'http://127.0.0.1:8001/api';
const password = process.env.PLAYWRIGHT_TEST_PASSWORD;

async function createCustomer(request, label) {
  const email = `batch43-${label}-${Date.now()}@example.com`;
  const guestToken = crypto.randomUUID();
  const response = await request.post(`${API}/auth/register/`, {
    headers: { 'Content-Type': 'application/json', 'X-SUHAASA-GUEST-TOKEN': guestToken },
    data: { email, password, first_name: label, last_name: 'Customer' },
  });
  expect(response.status()).toBe(201);
  const body = await response.json();
  return { email, guestToken, access: body.access };
}

async function createPendingOrder(request, customer) {
  const headers = {
    Accept: 'application/json',
    'Content-Type': 'application/json',
    Authorization: `Bearer ${customer.access}`,
    'X-SUHAASA-GUEST-TOKEN': customer.guestToken,
  };
  const products = await request.get(`${API}/products/`);
  expect(products.ok()).toBeTruthy();
  const productList = await products.json();
  const detail = await request.get(`${API}/products/${productList[0].slug}/`);
  expect(detail.ok()).toBeTruthy();
  const product = await detail.json();
  const variant = product.variants.find(item => item.stock_quantity > 0 && item.is_active !== false) || product.variants[0];
  const cart = await request.post(`${API}/commerce/cart/items/`, {
    headers,
    data: { variant_id: variant.id, quantity: 1 },
  });
  expect(cart.ok()).toBeTruthy();
  const create = await request.post(`${API}/orders/create/`, {
    headers: { ...headers, 'Idempotency-Key': `batch43-${Date.now()}-${Math.random()}` },
    data: {
      name: `${customer.email.split('@')[0]} Customer`, email: customer.email, phone: '9999999999',
      address: '43 Verification Road', address_line2: 'Suite B', city: 'Chandigarh', state: 'Punjab',
      pincode: '160001', shipping_method: 'standard',
    },
  });
  expect(create.status()).toBe(201);
  return await create.json();
}

test.describe('authenticated order history and ownership', () => {
  test('Customer A sees only their order and Customer B cannot read it', async ({ page, request }) => {
    const customerA = await createCustomer(request, 'CustomerA');
    const customerB = await createCustomer(request, 'CustomerB');
    const orderA = await createPendingOrder(request, customerA);
    const orderB = await createPendingOrder(request, customerB);

    const listA = await request.get(`${API}/orders/`, { headers: { Authorization: `Bearer ${customerA.access}` } });
    expect(listA.status()).toBe(200);
    const ordersA = await listA.json();
    expect(ordersA.map(order => order.order_number)).toContain(orderA.order_number);
    expect(ordersA.map(order => order.order_number)).not.toContain(orderB.order_number);

    const listB = await request.get(`${API}/orders/`, { headers: { Authorization: `Bearer ${customerB.access}` } });
    expect(listB.status()).toBe(200);
    const ordersB = await listB.json();
    expect(ordersB.map(order => order.order_number)).toContain(orderB.order_number);
    expect(ordersB.map(order => order.order_number)).not.toContain(orderA.order_number);

    const foreignDetail = await request.get(`${API}/orders/${encodeURIComponent(orderA.order_number)}/`, {
      headers: { Authorization: `Bearer ${customerB.access}` },
    });
    expect(foreignDetail.status()).toBe(404);

    const anonymousList = await request.get(`${API}/orders/`);
    expect([401, 403]).toContain(anonymousList.status());
    const anonymousDetail = await request.get(`${API}/orders/${encodeURIComponent(orderA.order_number)}/`);
    expect([401, 403]).toContain(anonymousDetail.status());

    await page.goto('/');
    await page.getByLabel('Sign in').click();
    await page.getByPlaceholder('Email address', { exact: true }).fill(customerA.email);
    await page.getByPlaceholder('Password').fill(password);
    await page.locator('.account-modal form').press('Enter');
    await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
    await page.getByRole('button', { name: 'Open account' }).click();
    await page.getByRole('button', { name: 'Orders', exact: true }).click();
    await expect(page.getByText(orderA.order_number)).toBeVisible();
    await expect(page.getByText(orderB.order_number)).toHaveCount(0);
    await page.getByRole('button', { name: new RegExp(orderA.order_number) }).click();
    await expect(page.getByText('Order details.')).toBeVisible();
    await expect(page.getByText(orderA.order_number)).toBeVisible();
  });
});
