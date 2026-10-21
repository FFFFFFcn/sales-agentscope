import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-support/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    reporters: 'default',
    testTimeout: 60_000,
    maxWorkers: 2,
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.test.{ts,tsx}', 'src/main.tsx', 'src/test-support/**'],
      reporter: ['text', 'json', 'json-summary', 'html'],
      reportsDirectory: './coverage/frontend',
      reportOnFailure: true,
      thresholds: {lines: 80, statements: 80, functions: 80, branches: 80},
    },
  },
});
