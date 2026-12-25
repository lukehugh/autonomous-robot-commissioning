// Produce deterministic views from the recorded timeline, without resimulating a task.
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from 'playwright-core';

const replay = resolve(process.argv[2] || '../docs/playground.html');
const output = resolve(process.argv[3] || '../.local/preview');
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  ...(process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: 'chrome' }),
  args: ['--enable-unsafe-swiftshader', '--disable-dev-shm-usage'],
});
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  await page.context().setOffline(true);
  await page.goto(pathToFileURL(replay).toString());
  await page.waitForFunction(() => document.querySelector('#waiting').hidden);
  await page.selectOption('#speed', '4');
  await page.keyboard.press('Home');
  await page.evaluate(async () => {
    await document.fonts.ready;
    document.activeElement.blur();
    document.querySelector('#hint').style.display = 'none';
  });
  const total = await page.locator('#seek').evaluate((n) => Number(n.max));
  const fps = 15;
  const frames = Math.ceil((total * fps) / 4);
  for (let i = 0; i <= frames; i++) {
    await page.evaluate(
      (t) => {
        const slider = document.getElementById('seek');
        slider.value = t;
        slider.dispatchEvent(new Event('input'));
      },
      (total * i) / frames,
    );
    const image = await page.screenshot({ animations: 'disabled' });
    await writeFile(resolve(output, String(i).padStart(4, '0') + '.png'), image);
  }
  console.log('Recorded ' + (frames + 1) + ' frames at 15 fps, 4× replay speed.');
} finally {
  await browser.close();
}
