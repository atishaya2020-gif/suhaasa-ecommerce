import { expect } from '@playwright/test';

export const ADMIN_USERNAME = process.env.PLAYWRIGHT_ADMIN_USERNAME;
export const ADMIN_PASSWORD = process.env.PLAYWRIGHT_ADMIN_PASSWORD;
export const TEST_PASSWORD = process.env.PLAYWRIGHT_TEST_PASSWORD;

export async function loginStaff(page, destination = '/admin/') {
  await page.goto(`http://127.0.0.1:8001${destination}`);
  if (await page.getByLabel('Username:').count()) {
    await page.getByLabel('Username:').fill(ADMIN_USERNAME);
    await page.getByLabel('Password:').fill(ADMIN_PASSWORD);
    await page.getByRole('button', { name: 'Log in' }).click();
  }
  await expect(page).not.toHaveURL(/\/admin\/login/);
}
