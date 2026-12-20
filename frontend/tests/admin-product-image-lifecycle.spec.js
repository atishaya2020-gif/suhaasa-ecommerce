import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

const API = process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api';
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');

async function openEditor(page) {
  await page.goto('/admin-app/login');
  await page.getByLabel('Username').fill(ADMIN_USERNAME);
  await page.getByLabel('Password').fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: /Enter administration/i }).click();
  await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  await page.goto('/admin-app/products');
  await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
  await page.getByRole('button', { name: 'Edit product' }).click();
  await expect(page.getByRole('heading', { name: 'Product images' })).toBeVisible();
}

async function state(page) {
  const response = await page.request.get(`${API}/admin/products/playwright-base-product/edit/`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

async function ensureTwoImages(page, prefix) {
  const current = await state(page);
  if (current.images.length >= 2) return current;
  await page.getByLabel('Upload additional images').setInputFiles({ name: `${prefix}.png`, mimeType: 'image/png', buffer: png });
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
  await page.goto('/admin-app/products/playwright-base-product/edit');
  return state(page);
}

test('image upload, metadata, ordering, primary promotion and deletion persist', async ({ page }) => {
  await openEditor(page);
  await page.getByLabel('Upload additional images').setInputFiles([
    { name: 'lifecycle-one.png', mimeType: 'image/png', buffer: png },
    { name: 'lifecycle-two.png', mimeType: 'image/png', buffer: png },
  ]);
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
  await page.goto('/admin-app/products/playwright-base-product/edit');
  await expect(page.getByRole('heading', { name: 'Product images' })).toBeVisible();

  const imageState = await state(page);
  const uploaded = imageState.images.filter(image => ['lifecycle-one.png', 'lifecycle-two.png'].some(name => image.src.includes(name)));
  expect(uploaded).toHaveLength(2);
  const first = page.locator('.image-preview-item').filter({ has: page.getByLabel('Alt text').nth(0) }).first();
  await page.getByLabel('Alt text').first().fill('Lifecycle descriptive alt text');
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
  expect((await state(page)).images.some(image => image.alt_text === 'Lifecycle descriptive alt text')).toBeTruthy();

  await page.goto('/admin-app/products/playwright-base-product/edit');
  const before = await state(page);
  const candidates = before.images.filter(image => image.id);
  expect(candidates.length).toBeGreaterThanOrEqual(2);
  const target = candidates.find(image => !image.is_primary) || candidates[1];
  const targetItem = page.locator('.image-preview-item').filter({ has: page.locator(`img[src*="${target.src.split('/').pop()}"]`) }).first();
  await targetItem.getByRole('button', { name: 'Make primary' }).click();
  await expect.poll(async () => (await state(page)).images.find(image => image.id === target.id)?.is_primary).toBeTruthy();

  await page.goto('/admin-app/products/playwright-base-product/edit');
  const ordered = await state(page);
  const ids = ordered.images.map(image => image.id);
  if (ids.length >= 2) {
    const second = page.locator('.image-preview-item').nth(1);
    await second.getByRole('button', { name: 'Move up' }).click();
    await expect.poll(async () => (await state(page)).images.map(image => image.id)[0]).toBe(ids[1]);
  }

  const current = await state(page);
  const primary = current.images.find(image => image.is_primary);
  const replacement = current.images.find(image => image.id !== primary.id);
  expect(replacement).toBeTruthy();
  const primaryItem = page.locator('.image-preview-item').filter({ has: page.locator(`img[src*="${primary.src.split('/').pop()}"]`) }).first();
  page.once('dialog', dialog => dialog.accept());
  await primaryItem.getByRole('button', { name: 'Delete' }).click();
  await expect.poll(async () => (await state(page)).images.some(image => image.id === primary.id)).toBeFalsy();
  const afterDelete = await state(page);
  expect(afterDelete.images.find(image => image.id === replacement.id)?.is_primary).toBeTruthy();
  await page.reload();
  expect((await state(page)).images.find(image => image.id === replacement.id)?.is_primary).toBeTruthy();
});

test('failed metadata update preserves local alt text and retries once', async ({ page }) => {
  await openEditor(page);
  const alt = page.getByLabel('Alt text').first();
  await alt.fill('Retry alt text');
  let calls = 0;
  await page.route('**/api/admin/products/*/images/*/', async route => {
    if (route.request().method() === 'PATCH') { calls += 1; if (calls === 1) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary metadata failure' }) }); }
    await route.continue();
  });
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page.getByRole('alert')).toContainText('failed');
  await expect(alt).toHaveValue('Retry alt text');
  expect(calls).toBe(1);
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page).toHaveURL(/\/admin-app\/products\/[^/]+$/);
  expect(calls).toBe(2);
  expect((await state(page)).images.some(image => image.alt_text === 'Retry alt text')).toBeTruthy();
  await page.goto('/admin-app/products/playwright-base-product/edit');
  await expect(page.getByLabel('Alt text').first()).toHaveValue('Retry alt text');
});

test('failed reorder preserves intended local order and retries once', async ({ page }) => {
  await openEditor(page);
  const before = await ensureTwoImages(page, 'reorder-recovery');
  const ids = before.images.map(image => image.id);
  expect(ids.length).toBeGreaterThanOrEqual(2);
  let calls = 0;
  await page.route('**/api/admin/products/*/images/order/', async route => {
    calls += 1;
    if (calls === 1) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary reorder failure' }) });
    await route.continue();
  });
  await page.locator('.image-preview-item').nth(1).getByRole('button', { name: 'Move up' }).click();
  await expect(page.getByRole('alert')).toContainText('Temporary reorder failure');
  await expect(page.locator('.image-preview-item').first()).toContainText(/Image|Primary/);
  expect(calls).toBe(1);
  await page.getByRole('button', { name: 'Retry image order' }).click();
  await expect.poll(async () => (await state(page)).images.map(image => image.id)[0]).toBe(ids[1]);
  expect(calls).toBe(2);
  await page.reload();
  expect((await state(page)).images.map(image => image.id)[0]).toBe(ids[1]);
});

test('failed deletion preserves the image and retry promotes the replacement', async ({ page }) => {
  await openEditor(page);
  const before = await ensureTwoImages(page, 'delete-recovery');
  expect(before.images.length).toBeGreaterThanOrEqual(2);
  const primary = before.images.find(image => image.is_primary) || before.images[0];
  const replacement = before.images.find(image => image.id !== primary.id);
  const item = page.locator('.image-preview-item').filter({ has: page.locator(`img[src*="${primary.src.split('/').pop()}"]`) }).first();
  let calls = 0;
  await page.route(`**/api/admin/products/*/images/${primary.id}/`, async route => {
    if (route.request().method() === 'DELETE') { calls += 1; if (calls === 1) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary deletion failure' }) }); }
    await route.continue();
  });
  page.once('dialog', dialog => dialog.accept());
  await item.getByRole('button', { name: 'Delete' }).click();
  await expect(page.getByRole('alert')).toContainText('Temporary deletion failure');
  expect((await state(page)).images.some(image => image.id === primary.id)).toBeTruthy();
  expect(calls).toBe(1);
  page.once('dialog', dialog => dialog.accept());
  await item.getByRole('button', { name: 'Delete' }).click();
  await expect.poll(async () => (await state(page)).images.some(image => image.id === primary.id)).toBeFalsy();
  expect((await state(page)).images.find(image => image.id === replacement.id)?.is_primary).toBeTruthy();
  expect(calls).toBe(2);
  await page.reload();
  const finalState = await state(page);
  expect(finalState.images.some(image => image.id === primary.id)).toBeFalsy();
  expect(finalState.images.find(image => image.id === replacement.id)?.is_primary).toBeTruthy();
});

test('image mutation failures are visible and do not duplicate uploads', async ({ page }) => {
  await openEditor(page);
  let uploads = 0;
  await page.route('**/api/admin/products/*/images/', async route => {
    if (route.request().method() === 'POST') {
      uploads += 1;
      await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary image failure' }) });
    } else await route.continue();
  });
  await page.getByLabel('Upload additional images').setInputFiles({ name: 'failed-image.png', mimeType: 'image/png', buffer: png });
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page.getByRole('alert')).toContainText('operation');
  expect(uploads).toBe(1);
  await page.getByRole('button', { name: 'Save changes' }).first().click();
  await expect(page.getByRole('alert')).toContainText('operation');
  expect(uploads).toBe(2);
});
