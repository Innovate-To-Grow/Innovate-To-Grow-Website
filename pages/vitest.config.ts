import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {defineConfig} from 'vitest/config';
import react from '@vitejs/plugin-react';

const configDir = dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': resolve(configDir, 'src'),
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/__tests__/core/setup/setup.ts'],
    testTimeout: 30000,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'lcov', 'json-summary'],
      reportsDirectory: 'coverage',
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/**/*.test.{ts,tsx}',
        'src/__tests__/**',
        'src/main.tsx',
        'src/app/providers/providers.tsx',
        'src/app/router/router.tsx',
        'src/vite-env.d.ts',
      ],
      // About one point under the measured totals (2026-12: 97.85 / 92.57 / 98.26 / 98.42), so a drop fails.
      thresholds: {
        statements: 97,
        branches: 91,
        functions: 97,
        lines: 97,
      },
    },
  },
});
