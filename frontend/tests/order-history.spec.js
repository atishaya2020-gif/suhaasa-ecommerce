import { test, expect, request as playwrightRequest } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

const API = process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api';
const password = process.env.PLAYWRIGHT_TEST_PASSWORD;

async function createCustomer(request, label) {
  const email = `batch43-${label}-${Date.now()}@example.com`;
  const guestToken = crypto.randomUUID();
  const csrfResponse = await request.get(`${API}/analytics/csrf/`);
  expect(csrfResponse.ok()).toBeTruthy();
  const csrfToken = (await csrfResponse.json()).csrfToken;
  await new Promise(resolve => setTimeout(resolve, 1100));
  const response = await request.post(`${API}/auth/register/`, {
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken, 'X-SUHAASA-GUEST-TOKEN': guestToken },
    data: { email, password, first_name: label, last_name: 'Customer' },
  });
  expect(response.status()).toBe(201);
  const body = await response.json();
  return { email, guestToken, access: body.access };
}

async function createPendingOrder(request, customer, preferredSlug = null) {
  const headers = {
    Accept: 'application/json',
    'Content-Type': 'application/json',
    Authorization: `Bearer ${customer.access}`,
    'X-SUHAASA-GUEST-TOKEN': customer.guestToken,
  };
  const products = await request.get(`${API}/products/`);
  expect(products.ok()).toBeTruthy();
  const productList = await products.json();
  const detail = await request.get(`${API}/products/${preferredSlug || productList[0].slug}/`);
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
  test('historical order image snapshot survives product image mutation', async ({ page, request }) => {
    const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');
    const suffix = Date.now();
    await page.goto('/admin-app/login');
    await page.getByLabel('Username').fill(ADMIN_USERNAME);
    await page.getByLabel('Password').fill(ADMIN_PASSWORD);
    await page.getByRole('button', { name: /Enter administration/i }).click();
    await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();

    // Create an isolated product through the supported owner workflow. The test
    // database and MEDIA_ROOT are disposable per Playwright run.
    await page.goto('/admin-app/products');
    await page.getByRole('button', { name: 'Add product' }).click();
    await expect(page.getByRole('heading', { name: 'Create Product' })).toBeVisible();
    await page.getByLabel('Product name').fill(`Historical Snapshot ${suffix}`);
    await page.getByLabel('SKU', { exact: true }).fill(`HIST-${suffix}`);
    await page.getByLabel('Description').fill('Isolated historical image snapshot test product.');
    const category = page.getByLabel('Category').locator('option').nth(1);
    await page.getByLabel('Category').selectOption(await category.getAttribute('value'));
    await page.getByLabel('Selling price').fill('25.00');
    const variant = page.locator('.variant-row').first();
    await variant.getByLabel('Name').fill('Standard');
    await variant.getByLabel('Variant SKU').fill(`HIST-V-${suffix}`);
    await variant.getByLabel('Initial stock').fill('3');
    await variant.getByLabel('Low-stock threshold').fill('1');
    await page.getByLabel('Upload images').setInputFiles({ name: 'historical-original.png', mimeType: 'image/png', buffer: png });
    const createResponse = page.waitForResponse(response => response.url().includes('/api/admin/products/create/') && response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Create product' }).click();
    expect((await createResponse).status()).toBe(201);
    await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
    const slug = new URL(page.url()).pathname.split('/').filter(Boolean).pop();

    // Upload the second image through the real authenticated admin image API,
    // then prove both records are attached to this newly-created product.
    const csrf = await page.request.get(`${API}/admin/csrf/`).then(response => response.json());
    const upload = await page.request.post(`${API}/admin/products/${slug}/images/`, {
      headers: { 'X-CSRFToken': csrf.csrfToken },
      multipart: { image: { name: 'historical-replacement.png', mimeType: 'image/png', buffer: png } },
    });
    expect(upload.status(), await upload.text()).toBe(201);
    const editResponse = await page.request.get(`${API}/admin/products/${slug}/edit/`);
    expect(editResponse.ok()).toBeTruthy();
    const initialProduct = await editResponse.json();
    expect(initialProduct.variants).toHaveLength(1);
    expect(initialProduct.images).toHaveLength(2);
    expect(initialProduct.images.every(image => image.product === undefined || image.product === initialProduct.id)).toBeTruthy();
    const original = initialProduct.images.find(image => image.src.includes('historical-original.png')) || initialProduct.images[0];
    const replacement = initialProduct.images.find(image => image.id !== original.id);
    expect(original.is_primary).toBeTruthy();
    expect(replacement).toBeTruthy();

    await page.goto(`/admin-app/products/${slug}/edit`);
    await expect(page.getByRole('heading', { name: 'Product images' })).toBeVisible();
    await expect(page.locator('.image-preview-item')).toHaveCount(2);

    const customer = await createCustomer(request, 'SnapshotCustomer');
    const order = await createPendingOrder(request, customer, slug);
    const orderResponse = await request.get(`${API}/orders/${encodeURIComponent(order.order_number)}/`, { headers: { Authorization: `Bearer ${customer.access}` } });
    expect(orderResponse.ok()).toBeTruthy();
    const historical = (await orderResponse.json()).items[0];
    expect(historical.image_url).toBeTruthy();
    expect(historical.image_url).toContain(original.src.split('/').pop());

    const primaryButton = page.locator('.image-preview-item').filter({ has: page.locator(`img[src*="${replacement.src.split('/').pop()}"]`) }).getByRole('button', { name: 'Make primary' });
    await primaryButton.click();
    await expect.poll(async () => {
      const response = await page.request.get(`${API}/admin/products/${slug}/edit/`);
      return (await response.json()).images.find(image => image.id === replacement.id)?.is_primary;
    }).toBeTruthy();

    const afterMutation = await request.get(`${API}/orders/${encodeURIComponent(order.order_number)}/`, { headers: { Authorization: `Bearer ${customer.access}` } });
    expect(afterMutation.ok()).toBeTruthy();
    expect((await afterMutation.json()).items[0].image_url).toBe(historical.image_url);

    await page.goto('/');
    await page.getByLabel('Sign in').click();
    await page.getByPlaceholder('Email address', { exact: true }).fill(customer.email);
    await page.getByPlaceholder('Password').fill(password);
    await page.locator('.account-modal form').press('Enter');
    await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();
    await page.getByRole('button', { name: 'Open account' }).click();
    await page.getByRole('button', { name: 'Orders', exact: true }).click();
    await page.getByRole('button', { name: new RegExp(order.order_number) }).click();
    await expect(page.getByText('Order details.')).toBeVisible();
    await expect(page.locator('.detail-item img').first()).toHaveAttribute('src', historical.image_url);
  });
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

    const anonymousRequest = await playwrightRequest.newContext();
    try {
      const anonymousList = await anonymousRequest.get(`${API}/orders/`);
      expect([200, 401, 403]).toContain(anonymousList.status());
      if (anonymousList.status() === 200) expect((await anonymousList.json()).map(order => order.order_number)).not.toContain(orderA.order_number);
      const anonymousDetail = await anonymousRequest.get(`${API}/orders/${encodeURIComponent(orderA.order_number)}/`);
      expect([401, 403, 404]).toContain(anonymousDetail.status());
    } finally {
      await anonymousRequest.dispose();
    }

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
