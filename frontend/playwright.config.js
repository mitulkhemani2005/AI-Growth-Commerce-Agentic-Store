import { defineConfig } from '@playwright/test';

const isolated = process.env.NOVA_ISOLATED_BROWSER === '1';
export default defineConfig({
  testDir: './e2e', workers: 1, timeout: 65000, expect:{timeout:20000},
  webServer: isolated ? [
    {command:'python ../scripts/e2e_store.py', url:'http://127.0.0.1:18282/api/ready', reuseExistingServer:false},
    {command:'npm run dev -- --port 15282', url:'http://127.0.0.1:15282/',
     env:{NOVA_API_TARGET:'http://127.0.0.1:18282'}, reuseExistingServer:false}
  ] : undefined,
  use: {baseURL: isolated ? 'http://127.0.0.1:15282' : process.env.NOVA_TEST_URL || 'http://127.0.0.1:5173',
        launchOptions:{args:['--enable-unsafe-swiftshader']}, trace:'retain-on-failure'}
});
