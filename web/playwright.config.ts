import { mkdirSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from '@playwright/test'

const port = 8190

function speech() {
  const rate = 24_000
  const wav = Buffer.alloc(44 + rate * 3 * 2)
  wav.write('RIFF')
  wav.writeUInt32LE(wav.length - 8, 4)
  wav.write('WAVEfmt ', 8)
  wav.writeUInt32LE(16, 16)
  wav.writeUInt16LE(1, 20)
  wav.writeUInt16LE(1, 22)
  wav.writeUInt32LE(rate, 24)
  wav.writeUInt32LE(rate * 2, 28)
  wav.writeUInt16LE(2, 32)
  wav.writeUInt16LE(16, 34)
  wav.write('data', 36)
  wav.writeUInt32LE(wav.length - 44, 40)
  for (let i = 0; i < rate; i++) wav.writeInt16LE(Math.sin(i / 12) * 12_000, 44 + i * 2)
  const file = resolve('node_modules/.tmp/speech.wav')
  mkdirSync(resolve('node_modules/.tmp'), { recursive: true })
  writeFileSync(file, wav)
  return file
}

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  workers: 4,
  expect: { timeout: 10_000 },
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    channel: process.env.E2E_BROWSER ?? 'chrome',
    viewport: { width: 1440, height: 900 },
    storageState: {
      cookies: [{ name: 'groundplan', value: 'tester', domain: '127.0.0.1', path: '/', expires: -1, httpOnly: true, secure: false, sameSite: 'Lax' }],
      origins: [],
    },
    permissions: ['microphone'],
    launchOptions: {
      args: [
        '--use-fake-device-for-media-stream',
        '--use-fake-ui-for-media-stream',
        `--use-file-for-fake-audio-capture=${speech()}`,
      ],
    },
    screenshot: 'only-on-failure',
  },
  outputDir: 'node_modules/.tmp/e2e',
  webServer: [`${port}`, '8195 --empty'].map((server) => ({
    command: `uv run python -m tests.serve ${server}`,
    cwd: '../server',
    url: `http://127.0.0.1:${server.split(' ')[0]}/api/health`,
  })),
})
