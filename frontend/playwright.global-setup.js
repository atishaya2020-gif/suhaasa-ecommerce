import { request } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

export default async function globalSetup(config) {
  const backend = process.env.PLAYWRIGHT_API_BASE_URL?.replace(/\/api\/?$/, '') || 'http://127.0.0.1:8001';
  const username = process.env.PLAYWRIGHT_ADMIN_USERNAME;
  const password = process.env.PLAYWRIGHT_ADMIN_PASSWORD;
  const statePath = process.env.PLAYWRIGHT_STORAGE_STATE || 'C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-playwright-admin-state.json';
  await mkdir(statePath.substring(0, statePath.lastIndexOf('\\')), { recursive: true });
  const context = await request.newContext({ baseURL: backend });
  const loginPage = await context.get('/admin/login/');
  if (!loginPage.ok()) throw new Error(`Admin login page failed: ${loginPage.status()}`);
  const cookies = await context.storageState();
  const csrf = cookies.cookies.find(cookie => cookie.name === 'csrftoken')?.value;
  if (!csrf) throw new Error('Admin login page did not provide a CSRF cookie');
  const response = await context.post('/admin/login/', {
    form: { username, password, csrfmiddlewaretoken: csrf, next: '/admin/' },
    headers: { Referer: `${backend}/admin/login/` },
  });
  if (!response.ok() && response.status() !== 302) throw new Error(`Admin login failed: ${response.status()}`);
  await context.storageState({ path: statePath });
  await context.dispose();
  process.env.PLAYWRIGHT_ADMIN_STORAGE_STATE = statePath;
}
