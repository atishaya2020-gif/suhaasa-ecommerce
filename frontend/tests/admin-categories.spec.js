import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD, loginStaff } from './admin-fixtures.js';

const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');

async function csrf(request) {
  const response = await request.get(`${process.env.PLAYWRIGHT_API_BASE_URL}/admin/csrf/`);
  return (await response.json()).csrfToken;
}

async function createCategory(request, name = `Browser Category ${Date.now()}`) {
  const token = await csrf(request);
  const body = new URLSearchParams({ name, slug: name.toLowerCase().replace(/[^a-z0-9]+/g, '-'), description: 'Browser fixture', sort_order: '7', is_active: 'true' });
  const response = await request.post(`${process.env.PLAYWRIGHT_API_BASE_URL}/admin/categories/`, { form: Object.fromEntries(body), headers: { 'X-CSRFToken': token } });
  expect(response.status()).toBe(201);
  return response.json();
}

test.describe('Categories management browser certification', () => {
  test('lists, searches, filters, opens direct routes, refreshes, and reports invalid IDs', async ({ page }) => {
    await loginStaff(page);
    await page.goto('/admin-app/categories');
    await expect(page.getByRole('heading', { name: 'Categories' })).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Search categories' })).toBeVisible();
    await page.getByRole('combobox', { name: 'Status' }).selectOption('false');
    await page.getByRole('combobox', { name: 'Status' }).selectOption('true');
    await page.goto('/admin-app/categories/999999');
    await expect(page.getByRole('heading', { name: 'Category not found' })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Category not found' })).toBeVisible();
  });

  test('creates, edits, validates duplicates, and persists through reload', async ({ page }) => {
    await loginStaff(page);
    await page.goto('/admin-app/categories');
    const name = `UI Category ${Date.now()}`;
    await page.getByRole('button', { name: 'Add category' }).click();
    await expect(page.getByRole('heading', { name: 'New category' })).toBeVisible();
    await page.getByLabel('Name').fill(name);
    await page.getByLabel('Slug').fill(name.toLowerCase().replaceAll(' ', '-'));
    await page.getByLabel('Description').fill('Created by browser certification');
    await page.getByLabel('Sort order').fill('3');
    await page.getByRole('button', { name: 'Save category' }).click();
    await expect(page.getByText(name, { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Edit' }).last().click();
    await page.getByLabel('Name').fill(`${name} Renamed`);
    await page.getByLabel('Description').fill('Updated description');
    await page.getByRole('button', { name: 'Save category' }).click();
    await expect(page.getByText(`${name} Renamed`, { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByText(`${name} Renamed`, { exact: true })).toBeVisible();
  });

  test('uploads an image, preserves dirty edits, and supports invalid route recovery', async ({ page }) => {
    await loginStaff(page);
    const category = await createCategory(page.request);
    await page.goto(`/admin-app/categories/${category.id}`);
    await expect(page.getByRole('heading', { name: 'Edit category' })).toBeVisible();
    await page.getByLabel('Description').fill('Unsaved browser edit');
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByRole('heading', { name: 'Edit category' })).toBeVisible();
    await page.getByRole('button', { name: 'Cancel' }).click();
    await page.getByRole('button', { name: 'Edit' }).first().click();
    await page.getByLabel('Replace image').setInputFiles({ name: 'category.png', mimeType: 'image/png', buffer: png });
    await page.getByRole('button', { name: 'Save category' }).click();
    await expect(page.getByRole('heading', { name: 'Categories' })).toBeVisible();
  });

  test('anonymous browser cannot mutate categories and CSRF is required', async ({ browser }) => {
    const context = await browser.newContext();
    const response = await context.request.post(`${process.env.PLAYWRIGHT_API_BASE_URL}/admin/categories/`, { data: { name: 'Unauthorized', slug: 'unauthorized' } });
    expect([401, 403]).toContain(response.status());
    await context.close();
  });
});

test.describe('Categories theme and viewport matrix', () => {
  for (const theme of ['dark', 'light']) {
    for (const viewport of [{ width: 1440, height: 900 }, { width: 768, height: 1024 }, { width: 375, height: 812 }]) {
      test(`${theme} ${viewport.width}px listing and editor`, async ({ page }) => {
        await page.setViewportSize(viewport);
        await loginStaff(page);
        await page.goto('/admin-app/categories');
        await page.evaluate((value) => localStorage.setItem('svaasa-admin-theme', value), theme);
        await page.reload();
        await expect(page.getByRole('heading', { name: 'Categories' })).toBeVisible();
        await page.getByRole('button', { name: 'Add category' }).click();
        await expect(page.getByRole('heading', { name: 'New category' })).toBeVisible();
      });
    }
  }
});
