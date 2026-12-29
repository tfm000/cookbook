import {defineConfig, devices} from '@playwright/test';

export default defineConfig({
  testDir: 'tests',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: process.env.CI ? [['github'], ['list'], ['html', {open: 'never'}]] : 'list',
  use: {baseURL: 'http://localhost:8765/', screenshot: 'only-on-failure', trace: 'retain-on-failure'},
  webServer: {
    command: 'python3 cookbook.py build _site && python3 -m http.server 8765 -d _site',
    url: 'http://localhost:8765/',
    reuseExistingServer: !process.env.CI,
  },
  projects: [
    {name: 'laptop-chrome', use: {...devices['Desktop Chrome']}},
    {name: 'laptop-firefox', use: {...devices['Desktop Firefox']}},
    {name: 'laptop-safari', use: {...devices['Desktop Safari']}},
    {name: 'phone-android', use: {...devices['Pixel 7']}},
    {name: 'phone-iphone', use: {...devices['iPhone 14']}},
  ],
});
