// Uses only a local ARC executable, the loopback viewer and an installed copy of Chrome.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({
  ...(process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: 'chrome' }),
  args: ['--enable-unsafe-swiftshader', '--disable-dev-shm-usage'],
});
const run = await mkdtemp(join(tmpdir(), 'arc-viewer-'));
const page = await browser.newPage();
page.setDefaultTimeout(15000);
const errors = [];
page.on('pageerror', (error) => errors.push(String(error)));
const command = process.env.ARC_CLI || 'arc';

async function withViewer(mode, options, check) {
  const child = spawn(
    command,
    [mode, 'pick-and-place', '--watch', '--out', join(run, mode), ...options],
    {
      stdio: ['ignore', 'pipe', 'inherit'],
    },
  );
  const done = once(child, 'exit');
  let output = '';
  child.stdout.on('data', (data) => {
    output += data;
  });
  const url = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Viewer startup timeout')), 20000);
    timer.unref();
    child.on('error', reject);
    child.on('exit', () => reject(new Error('Viewer exited before startup ' + output)));
    child.stdout.on('data', () => {
      const found = output.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) {
        clearTimeout(timer);
        resolve(found[0]);
      }
    });
  });
  try {
    await page.goto(await url);
    await check();
  } finally {
    if (child.exitCode === null) child.kill('SIGINT');
    if (child.pid) await done;
  }
  return output;
}

const waitLive = () =>
  page.waitForFunction(
    () =>
      document.querySelector('#badge').textContent === 'LIVE' &&
      Number(document.querySelector('#seek').value) > 0.25,
  );

try {
  // Keep the station running while a slow browser seeks and reconnects.
  await withViewer('serve', ['--no-cameras', '--address', '127.0.0.1:*'], async () => {
    await waitLive();
    await page.keyboard.press('Home');
    await page.waitForFunction(() => !document.querySelector('#live').hidden);
    assert.equal(await page.inputValue('#seek'), '0');
    await page.click('#live');
    await waitLive();
    const t = Number(await page.inputValue('#seek'));
    await page.reload();
    await waitLive();
    await page.waitForFunction((last) => Number(document.querySelector('#seek').value) > last, t);
  });

  const output = await withViewer('demo', [], async () => {
    await page.waitForFunction(
      () =>
        document.querySelector('#badge').textContent === 'REPLAY' &&
        document.querySelectorAll('#checks .pass').length >= 4,
      null,
      { timeout: 50000 },
    );
    assert.equal(await page.locator('#checks .fail').count(), 0);
    assert.ok(await page.locator('#live').isHidden());
    await page.keyboard.press('Home');
    assert.equal(await page.inputValue('#seek'), '0');
  });
  assert.deepEqual(errors, []);
  assert.match(output, /trial-001  PASS/);
  console.log('Live follow, manual seeking, reconnect and final report passed.');
} finally {
  await browser.close();
  await rm(run, { recursive: true, force: true });
}
