// Browser smoke test. Chrome is external to npm and is never bundled with a replay.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from 'playwright-core';
import { appendAgent, thoughtAt } from './agent.js';

// The same stream ID in two roles belongs to two different cards. A seek
// backwards must also rewind the text shown in the detail dialog.
const clip = {};
const part = {
  kind: 'thinking',
  id: '1',
  session: 'engineering',
  t: 2,
  start: 1,
  text: 'A',
  done: false,
};
appendAgent(clip, [part, { ...part, session: '001', text: 'X', done: true }]);
appendAgent(clip, [{ ...part, t: 4, text: 'B', done: true }]);
assert.equal(clip.received, 3);
assert.equal(clip.agent.length, 2);
assert.deepEqual(thoughtAt(clip.agent[0], 4), { text: 'AB', done: true });
assert.deepEqual(thoughtAt(clip.agent[0], 3), { text: 'A', done: false });
assert.equal(thoughtAt(clip.agent[0], 1).text, '');
assert.equal(thoughtAt(clip.agent[1], 4).text, 'X');
assert.deepEqual(thoughtAt({ t: 1, until: 3, text: 'ABCD' }, 2), { text: 'AB', done: false });

const browser = await chromium.launch({
  ...(process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: 'chrome' }),
  args: ['--enable-unsafe-swiftshader', '--disable-dev-shm-usage'],
});
const page = await browser.newPage({ viewport: { width: 1344, height: 826 } });
const errors = [],
  requests = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('request', (r) => {
  if (/^https?:/.test(r.url())) requests.push(r.url());
});
const title = () => page.locator('#title').textContent();
const stop = async () => {
  await page.keyboard.press('Home');
};
const seek = async (t) => {
  await page.locator('#seek').evaluate((input, t) => {
    input.value = t;
    input.dispatchEvent(new Event('input'));
  }, t);
};
const snap = async (name) => {
  if (process.env.ARC_SCREENSHOTS)
    await page.screenshot({ path: resolve(process.env.ARC_SCREENSHOTS, name + '.png') });
};
const visible = async (id) => page.locator(id).isVisible();
const drag = async (selector, dx, dy) => {
  const { x, y, width, height } = await page.locator(selector).boundingBox();
  await page.mouse.move(x + width / 2, y + height / 2);
  await page.mouse.down();
  await page.mouse.move(x + width / 2 + dx, y + height / 2 + dy, { steps: 6 });
  await page.mouse.up();
};
const widthOf = async (id) => (await page.locator(id).boundingBox()).width;
const open = async (file) => {
  await page.goto(pathToFileURL(resolve(file)).toString());
  await page.waitForFunction(() => document.querySelector('#waiting').hidden, null, {
    timeout: 15000,
  });
  await stop();
};
try {
  await page.context().setOffline(true);
  await open(process.argv[2] || '../docs/playground.html');
  assert.equal(await page.locator('#tasks button').count(), 4);
  assert.equal(await title(), 'Spell It');
  assert.ok(!(await visible('#agent')));
  assert.ok(!(await visible('#moments')));
  await snap('desktop');
  await page.click('#play');
  await page.waitForFunction(() => Number(document.getElementById('seek').value) > 0.12);
  await page.keyboard.press('Space');
  await seek(3.5);
  assert.equal(await page.textContent('#now'), '00:03.5');
  await page.click('[data-panel="devices"]');
  assert.match(await page.textContent('#devices'), /arm_01/);
  await page.click('#trace');
  await page.click('[data-camera="wrist"]');
  await snap('wrist');
  await page.click('[data-camera="overhead"]');
  await page.keyboard.press('End');
  await snap('overhead');
  await page.keyboard.press('r');
  assert.equal(await page.locator('#cameras .active').textContent(), 'Orbit');
  await page.click('#trace');
  await page.click('#expand');
  assert.equal(await visible('aside'), false);
  await page.keyboard.press('Escape');
  assert.equal(await visible('aside'), true);
  await page.click('#order');
  assert.ok(await visible('#modal'));
  await page.click('#close');
  await page.click('#about');
  await page.getByText('Open source notices').click();
  assert.match(await page.textContent('#dialog-content'), /Apache License/);
  await page.keyboard.press('Escape');
  for (const [i, name] of ['Spell It', 'Pick and Place', 'Light Chase', 'Domino Relay'].entries()) {
    await page.locator('#tasks button').nth(i).click();
    await stop();
    assert.equal(await title(), name);
    await page.locator('.event').nth(2).click();
    assert.ok(Number(await page.inputValue('#seek')) > 0);
    await page.keyboard.press('End');
    await page.click('[data-panel="checks"]');
    assert.ok((await page.locator('#checks .pass').count()) >= 4);
    assert.equal(await page.locator('#checks .fail').count(), 0);
    await snap('task' + i);
  }
  for (const [width, height] of [
    [1440, 900],
    [1024, 768],
    [820, 1120],
    [390, 844],
    [360, 780],
  ]) {
    await page.setViewportSize({ width, height });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.ok(await visible('#play'));
  }
  await snap('mobile');
  if (process.argv[3]) {
    await page.setViewportSize({ width: 1360, height: 820 });
    await open(process.argv[3]);
    assert.equal(await page.inputValue('#clips'), 'development');
    assert.ok(await visible('#agent'));
    assert.ok(await visible('#activity'));
    assert.ok(!(await visible('#reasoning')));
    await page.keyboard.press('m');
    assert.match(await page.textContent('#dialog-content'), /First assistance request/);
    assert.match(await page.textContent('#dialog-content'), /Station revised/);
    await page.keyboard.press('Escape');
    const center = await widthOf('#safe');
    for (const id of ['agent', 'inspector']) {
      const panel = '#' + id;
      const width = await widthOf(panel);
      await drag(panel + ' .resize', id === 'agent' ? 50 : -50, 0);
      assert.ok((await widthOf(panel)) > width + 25);
      await page.click(panel + '-dock');
      await drag(panel + ' .handle', id === 'agent' ? 130 : -130, 65);
      assert.ok((await widthOf('#safe')) > center);
      assert.ok(await visible(panel + '-dock'));
      await page.click(panel + '-dock');
      assert.equal(await widthOf('#safe'), center);
      await page.click(panel + '-fold');
      assert.ok((await widthOf(panel)) < width);
      assert.ok((await widthOf('#safe')) > center);
      await page.click(panel + '-fold');
      assert.equal(await widthOf('#safe'), center);
    }
    assert.equal(await page.locator('.entry.report').count(), 0);
    await page.click('#agent-next');
    assert.equal(await page.locator('.entry.tool').count(), 1);
    await page.keyboard.press('End');
    assert.match(await page.textContent('.entry.request'), /XYZ gantry/);
    assert.match(await page.textContent('.entry.reply'), /XYZ table installed/);
    assert.match(await page.textContent('.entry.reply .estimate'), /USD 198\.00/);
    assert.equal(await page.locator('.entry.report').count(), 1);
    assert.equal(await page.locator('.entry.tool').count(), 4);
    assert.equal(await page.locator('.entry.tool img').count(), 2);
    assert.ok(await page.locator('.entry.message').count());
    await page.locator('.entry.tool .entry-link').last().click();
    assert.ok(await visible('.entry.tool .pending'));
    assert.ok(await visible('.event.in-call.selected'));
    assert.equal(await page.locator('.entry.report').count(), 0);
    await page.keyboard.press('End');
    await page.click('#present');
    assert.ok(!(await visible('#brief')) && !(await visible('#tabs')));
    assert.ok((await visible('#agent')) && (await visible('#activity')));
    await page.setViewportSize({ width: 390, height: 844 });
    const action = await page.locator('.event.selected').boundingBox();
    const feed = await page.locator('#activity').boundingBox();
    assert.ok(action.y >= feed.y && action.y + action.height <= feed.y + feed.height + 1);
    await page.setViewportSize({ width: 1360, height: 820 });
    await snap('presentation');
    await page.keyboard.press('Escape');
    assert.ok(await visible('#tabs'));
    for (const [width, height] of [
      [820, 1100],
      [375, 812],
      [844, 390],
      [1360, 820],
    ]) {
      await page.setViewportSize({ width, height });
      assert.ok((await visible('#agent')) && (await visible('#activity')));
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    await page.locator('.entry.tool .entry-open').nth(1).click();
    assert.match(await page.textContent('#dialog-content'), /set_z/);
    await page.keyboard.press('Escape');
    await page.locator('.entry.tool .entry-time').first().click();
    assert.equal(await page.locator('.entry.reply').count(), 0);
    await page.keyboard.press('Home');
    await page.click('[data-panel="devices"]');
    assert.match(await page.textContent('#devices'), /arm_01/);
    await page.keyboard.press('End');
    assert.doesNotMatch(await page.textContent('#devices'), /arm_01/);
    assert.match(await page.textContent('#devices'), /set_x/);
    await snap('gantry');
    await page.keyboard.press('Home');
    await page.selectOption('#speed', '8');
    await page.waitForFunction(() => document.querySelector('#clips').value === 'trial-001');
    assert.ok(await visible('#handoff'));
    await page.waitForSelector('#agent', { state: 'hidden' });
    assert.ok(await visible('#activity'));
    await stop();
    assert.ok(!(await visible('#handoff')));
    await page.selectOption('#clips', 'development');
    await stop();
    assert.ok(await visible('#agent'));
    await page.selectOption('#clips', 'trial-001');
    await stop();
    assert.ok(!(await visible('#handoff')));
    await page.click('[data-panel="checks"]');
    assert.ok((await page.locator('#checks .pass').count()) >= 4);
  }
  if (process.argv[4]) {
    await open(process.argv[4]);
    assert.equal(await title(), 'Spell It');
    assert.equal(await page.inputValue('#clips'), 'development');
    await page.click('#moments');
    assert.match(await page.textContent('#dialog-content'), /First tool error/);
    assert.match(await page.textContent('#dialog-content'), /First image in Agent/);
    await snap('moments');
    const moment = (text) => page.locator('.moment').filter({ hasText: text }).click();
    await moment('First gripper command');
    assert.ok(Number(await page.inputValue('#seek')) >= 126);
    await page.keyboard.press('Space');
    await seek(130.62);
    assert.match(await page.textContent('.event.selected'), /Set gripper width/);
    await page.keyboard.press('Home');
    await seek(6.5);
    assert.match(await page.textContent('.entry.failed .entry-output'), /AttributeError/);
    await seek(70.4);
    assert.equal(await page.locator('.entry img').count(), 2);
    assert.ok(await visible('#reasoning'));
    await page.click('#reasoning');
    assert.equal(await page.locator('.entry.thinking').count(), 0);
    await page.click('#reasoning');
    await seek(129);
    assert.ok(await visible('.entry.tool .pending'));
    assert.ok(await visible('.event.in-call.selected'));
    await page.keyboard.press('End');
    assert.equal(await page.locator('.entry.thinking').count(), 26);
    assert.equal(await page.locator('.entry.tool').count(), 36);
    assert.equal(await page.locator('.entry img').count(), 4);
    assert.ok(await visible('.entry.report'));
    const program = await readFile(
      new URL('../examples/spell-it/delivery/main.py', import.meta.url),
      'utf8',
    );
    await page
      .locator('.entry.tool')
      .filter({ hasText: 'mkdir -p /work/program' })
      .locator('.entry-open')
      .click();
    // The replay retains the recorded SDK import. Compare the entire controller body.
    const [, body] = program.split('import Workstation, Pose, DeviceError');
    assert.ok(body && (await page.textContent('#dialog-content')).includes(body));
    await page.keyboard.press('Escape');
    await page.click('#order');
    assert.match(await page.textContent('#dialog-content'), /USD 0\.073085856/);
    await page.keyboard.press('Escape');
    for (const id of ['trial-001', 'trial-002', 'trial-003']) {
      await page.selectOption('#clips', id);
      await stop();
      await seek(await page.getAttribute('#seek', 'max'));
      assert.ok(!(await visible('#agent')));
      assert.match(await page.textContent('.event.selected'), /Order accepted/);
    }
    await page.setViewportSize({ width: 360, height: 640 });
    await page.click('#moments');
    await moment('Handoff');
    await page.waitForFunction(() => document.querySelector('#clips').value === 'trial-001');
    await page.click('#moments');
    await moment('Final inspection');
    assert.equal(await page.inputValue('#clips'), 'trial-003');
    assert.match(await page.textContent('.event.selected'), /Order accepted/);
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));

    const limited = await browser.newPage({ offline: true, viewport: { width: 390, height: 844 } });
    await limited.addInitScript(() => {
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
        return kind.startsWith('webgl') ? null : get.call(this, kind, ...args);
      };
    });
    await limited.goto(page.url());
    await limited.waitForSelector('#waiting a');
    assert.match(await limited.textContent('#waiting'), /WebGL 2/);
    assert.match(await limited.getAttribute('#waiting a', 'href'), /spell-it\.mp4$/);
    if (process.env.ARC_SCREENSHOTS)
      await limited.screenshot({ path: resolve(process.env.ARC_SCREENSHOTS, 'no-webgl.png') });
    await limited.close();
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(requests, []);
  console.log('Offline playback, controls, camera switching, viewports and checks passed.');
} finally {
  await browser.close();
}
