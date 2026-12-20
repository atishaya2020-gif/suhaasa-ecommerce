import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const API = process.env.PLAYWRIGHT_API_BASE_URL;
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');

async function csrf(request) {
  const response = await request.get(`${API}/admin/csrf/`);
  expect(response.ok()).toBeTruthy();
  return (await response.json()).csrfToken;
}

test('admin category changes propagate to the real storefront and preserve product/order relationships', async ({ page }) => {
  await loginStaff(page);
  await page.goto('/admin-app/categories');
  await page.getByRole('button', { name: 'Add category' }).click();

  const suffix = Date.now();
  const originalName = `Integration Category ${suffix}`;
  const renamed = `${originalName} Renamed`;
  await page.getByLabel('Name').fill(originalName);
  await page.getByLabel('Slug').fill(`integration-category-${suffix}`);
  await page.getByLabel('Description').fill('Disposable storefront integration category.');
  await page.getByLabel('Replace image').setInputFiles({ name: 'category-original.png', mimeType: 'image/png', buffer: png });
  await page.getByRole('button', { name: 'Save category' }).click();
  await expect(page.getByText(originalName, { exact: true })).toBeVisible();

  const categoryResponse = await page.request.get(`${API}/admin/categories/?page_size=100`);
  expect(categoryResponse.ok()).toBeTruthy();
  const category = (await categoryResponse.json()).results.find(item => item.name === originalName);
  expect(category).toBeTruthy();
  const originalImage = category.image_src;
  expect(originalImage).toContain('/media/categories/');

  const token = await csrf(page.request);
  const productResponse = await page.request.post(`${API}/admin/products/create/`, {
    multipart: {
      name: `Integration Product ${suffix}`,
      sku: `INT-${suffix}`,
      description: 'Disposable product for category storefront integration.',
      category: String(category.id),
      price: '35.00',
      is_active: 'true',
      variants: JSON.stringify([{ name: 'Standard', sku: `INT-V-${suffix}`, stock_quantity: 3, low_stock_threshold: 1 }]),
      images: { name: 'product.png', mimeType: 'image/png', buffer: png },
    },
    headers: { 'X-CSRFToken': token },
  });
  expect(productResponse.status(), await productResponse.text()).toBe(201);
  const product = await productResponse.json();
  const productDetailResponse = await page.request.get(`${API}/products/${product.slug}/`);
  expect(productDetailResponse.ok()).toBeTruthy();
  const productDetail = await productDetailResponse.json();
  const variant = productDetail.variants.find(item => item.is_active !== false && item.stock_quantity > 0);
  expect(variant).toBeTruthy();

  const customerCsrfResponse = await page.request.get(`${API}/analytics/csrf/`);
  const customerCsrf = (await customerCsrfResponse.json()).csrfToken;
  const customerEmail = `category-integration-${suffix}@example.com`;
  const customer = await page.request.post(`${API}/auth/register/`, {
    data: { email: customerEmail, password: process.env.PLAYWRIGHT_TEST_PASSWORD, first_name: 'Integration', last_name: 'Customer' },
    headers: { 'X-CSRFToken': customerCsrf, 'X-SUHAASA-GUEST-TOKEN': crypto.randomUUID() },
  });
  expect(customer.status()).toBe(201);
  const customerBody = await customer.json();
  const authHeaders = { Authorization: `Bearer ${customerBody.access}`, 'Content-Type': 'application/json' };
  const cart = await page.request.post(`${API}/commerce/cart/items/`, { headers: authHeaders, data: { variant_id: variant.id, quantity: 1 } });
  expect(cart.ok()).toBeTruthy();
  const order = await page.request.post(`${API}/orders/create/`, {
    headers: { ...authHeaders, 'Idempotency-Key': `category-integration-${suffix}` },
    data: { name: 'Integration Customer', email: customerEmail, phone: '9999999999', address: 'Disposable Test Road', city: 'Chandigarh', state: 'Punjab', pincode: '160001', shipping_method: 'standard' },
  });
  expect(order.status()).toBe(201);
  const orderBody = await order.json();
  const originalOrderImage = orderBody.items[0].image_url;

  const categoryRow = page.locator('tbody tr').filter({ hasText: originalName }).first();
  await categoryRow.getByRole('button', { name: 'Edit' }).click();
  await page.getByLabel('Name').fill(renamed);
  await page.getByLabel('Replace image').setInputFiles({ name: 'category-replacement.png', mimeType: 'image/png', buffer: png });
  await page.getByRole('button', { name: 'Save category' }).click();
  await expect(page.getByText(renamed, { exact: true })).toBeVisible();

  const storefrontCategories = await page.request.get(`${API}/products/categories/`);
  expect(storefrontCategories.ok()).toBeTruthy();
  const storefrontCategory = (await storefrontCategories.json()).find(item => item.id === category.id);
  expect(storefrontCategory.name).toBe(renamed);
  expect(storefrontCategory.image_src).toContain('/media/categories/');
  expect(storefrontCategory.image_src).not.toBe(originalImage);

  const storefrontProducts = await page.request.get(`${API}/products/${product.slug}/`);
  expect(storefrontProducts.ok()).toBeTruthy();
  const storefrontProduct = await storefrontProducts.json();
  expect(storefrontProduct.category.name).toBe(renamed);
  expect(storefrontProduct.slug).toBe(product.slug);
  expect(storefrontProduct.category.id).toBe(category.id);

  await page.reload();
  await expect(page.getByText(renamed, { exact: true })).toBeVisible();
  const persisted = await page.request.get(`${API}/products/${product.slug}/`);
  expect((await persisted.json()).category.name).toBe(renamed);
  const orderDetail = await page.request.get(`${API}/orders/${orderBody.order_number}/`, { headers: authHeaders });
  expect(orderDetail.ok()).toBeTruthy();
  expect((await orderDetail.json()).items[0].image_url).toBe(originalOrderImage);
});
