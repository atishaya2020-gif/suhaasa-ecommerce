import { randomBytes } from 'node:crypto';
import { defineConfig, devices } from '@playwright/test';

const generatedAdminUsername = process.env.PLAYWRIGHT_ADMIN_USERNAME || `playwright-admin-${randomBytes(6).toString('hex')}`;
const generatedAdminPassword = process.env.PLAYWRIGHT_ADMIN_PASSWORD || `Pw-${randomBytes(18).toString('base64url')}`;
const generatedTestPassword = process.env.PLAYWRIGHT_TEST_PASSWORD || `Test-${randomBytes(18).toString('base64url')}`;
process.env.PLAYWRIGHT_ADMIN_USERNAME = generatedAdminUsername;
process.env.PLAYWRIGHT_ADMIN_PASSWORD = generatedAdminPassword;
process.env.PLAYWRIGHT_TEST_PASSWORD = generatedTestPassword;

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list'], ['html', { open: 'never' }]],
  webServer: [
    {
      command: 'python manage.py migrate --noinput && python manage.py ensure_playwright_fixtures && python manage.py runserver 127.0.0.1:8001 --noreload',
      cwd: '../backend',
      url: 'http://127.0.0.1:8001/api/health/',
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        DB_ENGINE: 'sqlite',
        DB_NAME: process.env.PLAYWRIGHT_DB_NAME || 'C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-m322.sqlite3',
        DJANGO_ENV: 'demo',
        SVAASA_DEMO_MODE: process.env.PLAYWRIGHT_DEMO_MODE || 'True',
        CORS_ALLOWED_ORIGINS: 'http://127.0.0.1:5174',
        CSRF_TRUSTED_ORIGINS: 'http://127.0.0.1:5174',
        MEDIA_ROOT: 'C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-m322-media',
        SVAASA_ADMIN_OWNER_USERNAME: generatedAdminUsername,
        PLAYWRIGHT_ADMIN_USERNAME: generatedAdminUsername,
        PLAYWRIGHT_ADMIN_PASSWORD: generatedAdminPassword,
        PLAYWRIGHT_TEST_PASSWORD: generatedTestPassword,
      },
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 5174',
      cwd: '.',
      url: 'http://127.0.0.1:5174/',
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        VITE_API_BASE_URL: 'http://127.0.0.1:8001/api',
        VITE_SVAASA_DEMO_MODE: process.env.PLAYWRIGHT_DEMO_MODE === 'False' ? 'false' : 'true',
      },
    },
  ],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:5174',
    extraHTTPHeaders: { Origin: 'http://127.0.0.1:5174' },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    console: 'retain-on-failure',
    ...devices['Desktop Chrome'],
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
