// Run from the repo root with Playwright on NODE_PATH. Starts an isolated match.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const output = 'outputs/browser';
const { once } = require('node:events');
const backend = spawn(process.env.PYTHON || '.venv/bin/python', ['-m', 'dogcup'], {
  stdio: ['ignore', 'pipe', 'inherit'],
});
const errors = [];
const evidence = {};
let browser;

async function hostURL() {
  for await (const line of createInterface({ input: backend.stdout })) {
    if (line.startsWith('Match host: ')) return line.split(' ')[2];
  }
  throw new Error('server failed to start');
}
async function shot(page, name) {
  await page.waitForTimeout(360);
  await page.screenshot({ path: `${output}/${name}.png` });
  const stats = await page.evaluate(async () => {
    const from = document.querySelector('#feed').hidden
      ? document.querySelector('#pitch')
      : document.querySelector('#feed');
    const c = document.createElement('canvas');
    c.width = 120;
    c.height = 80;
    const ctx = c.getContext('2d');
    await new Promise((resolve) =>
      requestAnimationFrame(() => {
        ctx.drawImage(from, 0, 0, 120, 80);
        resolve();
      }),
    );
    const data = ctx.getImageData(0, 0, 120, 80).data;
    const colors = new Set(),
      samples = [];
    for (let i = 0; i < data.length; i += 4) {
      colors.add((data[i] << 16) | (data[i + 1] << 8) | data[i + 2]);
      samples.push(data[i + 1]);
    }
    return { colors: colors.size, samples };
  });
  assert(stats.colors > 30, `${name} blank canvas`);
  console.log(name, stats.colors, page.latest?.seat, page.latest?.tick);
  evidence[name] = stats.colors;
  return stats.samples;
}
async function pageFor(url, width, height, mobile = false) {
  const page = await browser.newPage({
    viewport: { width, height },
    isMobile: mobile,
    hasTouch: mobile,
  });
  page.setDefaultTimeout(30000);
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text());
  });
  page.on('response', (r) => {
    if (!r.ok()) errors.push(r.url());
  });
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const v = JSON.parse(payload);
      if (!v.preview && !v.error) {
        if (page.latest?.seat && !v.seat) console.log('seat released', v.phase, v.tick);
        page.latest = v;
      }
    }),
  );
  await page.goto(url);
  await page.waitForSelector('.primary:enabled');
  return page;
}
async function play(page) {
  await page.click('.primary:enabled');
  await page.waitForSelector('#panel[hidden]', { state: 'attached' });
  await page.waitForFunction(() => document.querySelector('#phase').textContent === '进行中');
}
async function main() {
  const url = await hostURL();
  fs.mkdirSync(output, { recursive: true });
  const args =
    process.platform === 'darwin'
      ? ['--use-angle=metal', '--enable-gpu']
      : ['--enable-unsafe-swiftshader'];
  browser = await chromium.launch({ args });
  const p = await pageFor(url, 1366, 820);
  assert.equal(await p.inputValue('#seat'), 'blue_1');
  assert.equal(await p.inputValue('[name=length]'), '9');
  await p.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text) => {
          window.copied = text;
        },
      },
    }),
  );
  await p.click('#copy');
  assert.equal(await p.evaluate(() => window.copied), url.split('#')[0]);
  await p.waitForSelector('#notice[hidden]', { state: 'attached' });
  await shot(p, 'setup');
  await play(p);
  const before = await shot(p, 'kickoff');
  await p.keyboard.down('w');
  await p.waitForTimeout(1100);
  const after = await shot(p, 'drive');
  await p.keyboard.press('Space');
  await p.keyboard.down('w'); // auto-repeat after emergency stop
  await p.waitForTimeout(800);
  await p.keyboard.up('w');
  evidence.travel = p.latest.self.position_m[0];
  evidence.afterStopSpeed = Math.hypot(...p.latest.self.velocity_mps);
  evidence.changedPixels = before.filter((x, i) => Math.abs(x - after[i]) > 10).length;
  assert(evidence.travel > 0.1 && evidence.changedPixels > 200);
  assert(evidence.afterStopSpeed < 0.3);
  await p.click('#pause');
  await p.waitForFunction(() => document.querySelector('#phase').textContent === '已暂停');
  const t = p.latest.tick;
  await p.waitForTimeout(300);
  assert.equal(p.latest.tick, t);
  await p.click('#pause');
  await p.click('#kickoff');
  await p.click('[data-view=first]');
  await p.waitForFunction(() => document.querySelector('#feed').naturalWidth === 320);
  await shot(p, 'camera');
  await p.click('[data-view=top]');
  await shot(p, 'top');
  await p.click('#edit');
  await p.click('#leave');
  await p.waitForSelector('#leave[hidden]', { state: 'attached' });
  await play(p);
  assert.equal(p.latest.seat, null);
  await p.click('#edit');
  assert.equal(await p.inputValue('#seat'), '');
  await p.selectOption('#seat', 'blue_1');
  await p.click('[data-size="6,4"]');
  await p.fill('[name=length]', '7.5');
  await p.fill('[name=red]', '2');
  await p.uncheck('[name=fill]');
  await p.check('[value=partial]');
  await p.waitForSelector('.primary:enabled');
  await play(p);
  assert.equal(p.latest.rules.length, 7.5);
  assert.equal(p.latest.mode, 'partial');
  assert.equal(p.latest.roster.red_2, 'open');
  const player = await pageFor(url.split('#')[0], 390, 844, true);
  assert.equal(player.latest.host, false);
  assert(!('robots' in player.latest));
  assert(await player.isDisabled('#seat option[value=blue_1]'));
  await player.selectOption('#seat', 'red_2');
  await play(player);
  await shot(player, 'mobile-play');
  assert.equal(player.latest.seat, 'red_2');
  await player.close();
  await p.click('#edit');
  await p.check('[value=camera]');
  await p.fill('[name=blue]', '0');
  await p.fill('[name=red]', '1');
  await p.waitForSelector('.primary:enabled');
  await play(p);
  await p.waitForFunction(() => document.querySelector('#feed').naturalWidth === 320);
  assert(!('ball' in p.latest || 'robots' in p.latest));
  assert.equal(p.latest.seat, 'red_1');
  await p.close();
  const phone = await pageFor(url, 390, 844, true);
  await phone.check('[value=full]');
  await phone.click('[data-size="9,6"]');
  await phone.fill('[name=blue]', '1');
  await phone.check('[name=fill]');
  await phone.waitForSelector('.primary:enabled');
  await phone.selectOption('#seat', 'blue_1');
  await phone.locator('.scroll').evaluate((el) => (el.scrollTop = 0));
  await shot(phone, 'mobile-setup');
  await play(phone);
  const box = await phone.locator('#stick').boundingBox();
  await phone.mouse.move(box.x + 56, box.y + 12);
  await phone.mouse.down();
  await phone.waitForTimeout(900);
  await phone.mouse.up();
  evidence.mobileTravel = phone.latest.self.position_m[0];
  assert(evidence.mobileTravel > 0.05);
  await phone.click('#edit');
  await phone.setViewportSize({ width: 844, height: 390 });
  await shot(phone, 'landscape');
  assert.deepEqual(errors, []);
  fs.writeFileSync(`${output}/browser.json`, JSON.stringify(evidence, null, 2) + '\n');
}
main()
  .catch((err) => {
    console.error(err);
    process.exitCode = 1;
  })
  .finally(async () => {
    console.log({ errors, evidence });
    await browser?.close();
    if (backend.exitCode === null) {
      const exit = once(backend, 'exit');
      backend.kill('SIGINT');
      await exit;
    }
  });
