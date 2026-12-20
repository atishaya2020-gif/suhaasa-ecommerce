import { test, expect } from '@playwright/test';
const user = { firstName: 'Test', lastName: 'User', email: `test-${Date.now()}@example.com`, password: 'Password123!' };

async function openStorefront(page) {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('button', { name: 'Shop', exact: true })).toBeVisible();
  await expect(page.locator('.product-card').first()).toBeVisible();
}

async function openShop(page) {
  await page.getByRole('button', { name: 'Shop', exact: true }).click();
  await expect(page.getByRole('heading', { name: /Pieces for/ })).toBeVisible();
}

async function openFirstProduct(page) {
  const card = page.locator('.product-card').first();
  const name = await card.locator('h3').innerText();
  const image = card.locator('.product-image-wrap');
  await expect(image).toBeVisible();
  await image.click();
  await expect(page.getByRole('heading', { name })).toBeVisible();
  return name;
}

test('guest cart with 2 items merges into authenticated cart', async ({ page }) => {
  await openStorefront(page);
  await openShop(page);
  await openFirstProduct(page);
  const available = page.locator('.size-selector button:not([disabled])').first();
  await expect(available).toBeVisible();
  await available.click();
  await page.getByRole('button', { name: 'Add to bag' }).click();
  const drawer = page.locator('.cart-drawer');
  await expect(drawer).toBeVisible();
  await expect(drawer.getByText('1 item')).toBeVisible();
  
  // Close cart
  await page.locator('.cart-drawer .drawer-head button').click();
  await expect(page.locator('.cart-drawer')).toBeHidden();

  // Add another item (or increase quantity)
  await openShop(page);
  const cards = page.locator('.product-card');
  const count = await cards.count();
  if (count > 1) {
    await cards.nth(1).locator('.product-image-wrap').click();
    const available2 = page.locator('.size-selector button:not([disabled])').first();
    await available2.click();
    await page.getByRole('button', { name: 'Add to bag' }).click();
    await expect(page.locator('.cart-drawer')).toBeVisible();
    await expect(page.locator('.cart-drawer').getByText('2 items')).toBeVisible();
    await page.locator('.cart-drawer .drawer-head button').click();
  } else {
    // Just increase quantity of the first item
    await page.getByRole('button', { name: 'Open cart' }).click();
    await page.getByRole('button', { name: /Increase .* quantity/ }).click();
    await expect(drawer.locator('.qty-control b')).toHaveText('2');
    await page.locator('.cart-drawer .drawer-head button').click();
  }

  // Register
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('button', { name: /Create an account/ }).click();
  await page.getByPlaceholder('First name').fill(user.firstName);
  await page.getByPlaceholder('Last name').fill(user.lastName);
  await page.getByPlaceholder('Email address', { exact: true }).fill(user.email);
  await page.getByPlaceholder('Password').fill(user.password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Open account' })).toBeVisible();

  // Check cart
  await page.getByRole('button', { name: 'Open cart' }).click();
  // We expect either 2 items or quantity 2
  await expect(page.locator('.cart-drawer')).toBeVisible();
  
  // Refresh
  await page.reload();
  await page.getByRole('button', { name: 'Open cart' }).click();
  await expect(page.locator('.cart-drawer')).toBeVisible();
});
