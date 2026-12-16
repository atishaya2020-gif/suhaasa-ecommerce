import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

for (const viewport of [
  { name: '375', width: 375, height: 812 },
  { name: '768', width: 768, height: 900 },
  { name: '1024', width: 1024, height: 900 },
  { name: '1440', width: 1440, height: 900 },
]) {
  for (const theme of ['light', 'dark']) {
    test(`capture admin ${theme} ${viewport.name}px`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.goto('/admin-app/login');
      await page.getByLabel('Username').fill(ADMIN_USERNAME);
      await page.getByLabel('Password').fill(ADMIN_PASSWORD);
      await page.getByRole('button', { name: /Enter administration/i }).click();
      await expect(page.getByRole('heading', { name: /Good morning|Good afternoon|Good evening/i })).toBeVisible();
      const currentTheme = await page.locator('html').getAttribute('data-admin-theme');
      if (currentTheme !== theme) await page.getByRole('button', { name: new RegExp(`Switch to ${theme}`, 'i') }).click();
      await expect(page.locator('html')).toHaveAttribute('data-admin-theme', theme);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
      await page.screenshot({ path: `test-results/admin-${theme}-${viewport.name}.png`, fullPage: true });
    });
  }
}
