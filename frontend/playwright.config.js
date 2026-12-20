import { randomBytes } from 'node:crypto';
import { defineConfig, devices } from '@playwright/test';

const backendPort = process.env.PLAYWRIGHT_BACKEND_PORT || '8001';
const frontendPort = process.env.PLAYWRIGHT_FRONTEND_PORT || '5174';
const artifactRoot = process.env.PLAYWRIGHT_ARTIFACT_ROOT || `C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-playwright-artifacts-demo-${randomBytes(6).toString('hex')}`;

const generatedAdminUsername = process.env.PLAYWRIGHT_ADMIN_USERNAME || `playwright-admin-${randomBytes(6).toString('hex')}`;
const generatedAdminPassword = process.env.PLAYWRIGHT_ADMIN_PASSWORD || `Pw-${randomBytes(18).toString('base64url')}`;
const generatedTestPassword = process.env.PLAYWRIGHT_TEST_PASSWORD || `Test-${randomBytes(18).toString('base64url')}`;
const databaseName = process.env.PLAYWRIGHT_DB_NAME || `C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-playwright-${randomBytes(6).toString('hex')}.sqlite3`;
const mediaRoot = process.env.PLAYWRIGHT_MEDIA_ROOT || `C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-playwright-media-${randomBytes(6).toString('hex')}`;
const storageState = process.env.PLAYWRIGHT_STORAGE_STATE || 'C:\\Users\\OMEN\\AppData\\Local\\Temp\\opencode\\svaasa-playwright-admin-state.json';
process.env.PLAYWRIGHT_ADMIN_USERNAME = generatedAdminUsername;
process.env.PLAYWRIGHT_ADMIN_PASSWORD = generatedAdminPassword;
process.env.PLAYWRIGHT_TEST_PASSWORD = generatedTestPassword;
process.env.PLAYWRIGHT_API_BASE_URL = `http://127.0.0.1:${backendPort}/api`;

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: false,
  workers: 1,
  webServer: [
    {
      command: `python manage.py migrate --noinput && python manage.py ensure_playwright_fixtures && python manage.py runserver 127.0.0.1:${backendPort} --noreload`,
      cwd: '../backend',
      url: `http://127.0.0.1:${backendPort}/api/health/`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        DB_ENGINE: 'sqlite',
        DB_SQLITE_TIMEOUT: '30',
        DB_NAME: databaseName,
        DJANGO_ENV: 'demo',
        SVAASA_DEMO_MODE: process.env.PLAYWRIGHT_DEMO_MODE || 'False',
        CORS_ALLOWED_ORIGINS: `http://127.0.0.1:${frontendPort}`,
        CSRF_TRUSTED_ORIGINS: `http://127.0.0.1:${frontendPort}`,
        MEDIA_ROOT: mediaRoot,
        SVAASA_ADMIN_OWNER_USERNAME: generatedAdminUsername,
        DRF_THROTTLE_AUTH_REGISTER: '60/minute',
        PLAYWRIGHT_ADMIN_USERNAME: generatedAdminUsername,
        PLAYWRIGHT_ADMIN_PASSWORD: generatedAdminPassword,
        PLAYWRIGHT_TEST_PASSWORD: generatedTestPassword,
      },
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${frontendPort}`,
      cwd: '.',
      url: `http://127.0.0.1:${frontendPort}/`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        VITE_API_BASE_URL: `http://127.0.0.1:${backendPort}/api`,
        VITE_SVAASA_DEMO_MODE: process.env.PLAYWRIGHT_DEMO_MODE === 'False' ? 'false' : 'true',
      },
    },
  ],
  globalSetup: './playwright.global-setup.js',
  outputDir: `${artifactRoot}\\test-results`,
  reporter: [['list'], ['html', { open: 'never', outputFolder: `${artifactRoot}\\playwright-report` }]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || `http://127.0.0.1:${frontendPort}`,
    extraHTTPHeaders: { Origin: `http://127.0.0.1:${frontendPort}` },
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
