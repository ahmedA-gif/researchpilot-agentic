import { defineConfig } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const data = mkdtempSync(join(tmpdir(), 'researchpilot-browser-'));
const frontend = 'http://127.0.0.1:5183';
const backend = 'http://127.0.0.1:8013';

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  use: {
    baseURL: frontend,
    channel: process.env.CI ? undefined : 'chrome',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: 'uv run --no-sync python -m e2e.fixture_data && uv run --no-sync uvicorn backend.main:app --host 127.0.0.1 --port 8013',
      url: backend + '/api/v1/system/health',
      env: {
        DATABASE_URL: 'sqlite:///' + join(data, 'browser.db'),
        DATA_DIR: data, NVIDIA_API_KEY: '', APP_ENV: 'development',
        FIXTURE_ACCESS: 'true', PILOT_PASSWORD: '', INLINE_WORKER: 'false',
        ALLOWED_ORIGIN: frontend,
      },
    },
    {
      command: 'npm run dev -- --port 5183',
      url: frontend,
      env: { API_PROXY_TARGET: backend },
    },
  ],
});
