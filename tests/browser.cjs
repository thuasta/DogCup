// Run from the repo root with Playwright on NODE_PATH. Starts an isolated match.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const output = 'outputs/browser';
const { once } = require('node:events');
const scale = Number(process.env.CAMERA_SCALE || 1);
const backend = spawn(
  process.env.PYTHON || '.venv/bin/python',
  [
    '-m',
    'dogcup',
    '--camera-renderer',
    process.env.CAMERA_RENDERER || 'ray',
    '--camera-scale',
    String(scale),
  ],
  {
    stdio: ['ignore', 'pipe', 'inherit'],
  },
);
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
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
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
  page.on('websocket', (ws) => {
    page.socket = ws;
    ws.on('framesent', ({ payload }) => {
      const command = JSON.parse(payload);
      if (command.op === 'move') page.velocity = command.v;
    });
    ws.on('framereceived', ({ payload }) => {
      const v = JSON.parse(payload);
      if (!v.preview && !v.error) {
        if (page.latest?.seat && !v.seat) console.log('seat released', v.phase, v.tick);
        page.latest = v;
      }
    });
  });
  await page.goto(url);
  await page.waitForSelector('.primary:enabled');
  return page;
}
async function advance(page, ticks) {
  const end = page.latest.tick + ticks;
  await page.socket.waitForEvent('framereceived', ({ payload }) => JSON.parse(payload).tick >= end);
}
async function checkRenderer(url, packet) {
  const page = await browser.newPage();
  await page.route('**/renderer-test', (route) =>
    route.fulfill({
      contentType: 'text/html',
      body: '<canvas style="width:160px;height:90px"></canvas>',
    }),
  );
  await page.goto(new URL('/renderer-test', url).href);
  const result = await page.evaluate(async (state) => {
    const { field } = await import('./field.js');
    const { WebGLRenderTarget } = await import('./vendor/three/build/three.module.js');
    const canvas = document.querySelector('canvas');
    const stats = [];
    let draw;
    window.requestAnimationFrame = (callback) => (draw = callback);
    const arena = await field(canvas, { onStats: ({ fps, p95 }) => stats.push([fps, p95]) });
    arena.quality('high');
    arena.set(state, 'follow', 'blue_1');
    draw(1000);
    let releases = 0;
    const dispose = WebGLRenderTarget.prototype.dispose;
    WebGLRenderTarget.prototype.dispose = function () {
      if (this.depthTexture) releases++;
      dispose.call(this);
    };
    for (const mode of ['top', 'follow', 'broadcast', 'follow']) {
      arena.set(state, mode, 'blue_1');
      draw(2000);
    }
    const switches = releases;
    for (const quality of ['lite', 'high']) {
      arena.quality(quality);
      for (let i = 0; i <= 60; i++) draw(5000 + i * 20);
    }
    return { switches, stats, error: canvas.getContext('webgl2').getError() };
  }, packet);
  await page.close();
  assert.deepEqual(result, {
    switches: 0,
    stats: [
      [50, 20],
      [50, 20],
    ],
    error: 0,
  });
}
async function checkHandshake(url) {
  const page = await browser.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  // Stall the first handshake, then use the real browser socket for retries.
  await page.addInitScript(() => {
    const Socket = window.WebSocket;
    window.WebSocket = class {
      constructor() {
        window.WebSocket = Socket;
      }
      close() {
        window.handshakeClosed = true;
      }
    };
  });
  await page.goto(url.split('#')[0]);
  await page.waitForFunction(
    () => window.handshakeClosed && document.querySelector('#loading').textContent.includes('超时'),
  );
  await page.waitForSelector('#lobby .primary:enabled');
  await page.close();
}
async function checkReconnect(url) {
  const page = await browser.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  let drop = false;
  let connections = 0;
  await page.routeWebSocket('**/ws', (client) => {
    const server = client.connectToServer();
    const id = ++connections;
    server.onMessage((message) => {
      if (id !== 1 || !drop) client.send(message);
    });
  });
  await page.goto(url.split('#')[0]);
  await page.waitForSelector('.primary:enabled');
  await play(page);
  await page.keyboard.down('w');
  drop = true;
  await page.click('#stop');
  await page.waitForFunction(() => document.querySelector('#loading').textContent.includes('超时'));
  await page.waitForSelector('#lobby .primary:enabled');
  assert.equal(connections, 2);
  assert.equal(await page.locator('[data-kind="我"]').count(), 0);
  await page.keyboard.up('w');
  await page.close();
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
  assert.equal(await p.inputValue('#seat :checked'), 'blue_1');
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
  await checkRenderer(url, p.latest);
  await p.click('#configure');
  await p.waitForSelector('#done:enabled');
  await shot(p, 'settings');
  await p.click('#done');
  await play(p);
  const before = await shot(p, 'kickoff');
  await p.click('#chase');
  assert.equal(await p.getAttribute('#chase', 'aria-pressed'), 'true');
  await p.click('#stop');
  await p.keyboard.down('w');
  await advance(p, 55);
  const after = await shot(p, 'drive');
  await p.keyboard.press('Space');
  await p.keyboard.down('w'); // auto-repeat after emergency stop
  await advance(p, 40);
  await p.keyboard.up('w');
  evidence.travel = p.latest.self.position_m[0];
  evidence.afterStopSpeed = Math.hypot(...p.latest.self.velocity_mps);
  evidence.changedPixels = before.filter((x, i) => Math.abs(x - after[i]) > 10).length;
  assert(evidence.travel > 0.1 && evidence.changedPixels > 200);
  assert(evidence.afterStopSpeed < 0.3);
  await p.click('#pause');
  await p.waitForFunction(() => document.querySelector('#phase').textContent === '已暂停');
  const t = p.latest.tick;
  await p.focus('#pause');
  await p.keyboard.press('Space');
  for (let i = 0; i < 5; i++) await p.socket.waitForEvent('framereceived');
  assert.equal(p.latest.phase, 'paused');
  assert.equal(p.latest.tick, t);
  await p.click('#pause');
  await p.click('#kickoff');
  await p.selectOption('#camera', 'first');
  await shot(p, 'first');
  assert(await p.isHidden('#feed'));
  assert(!('jpeg' in p.latest));
  await p.selectOption('#camera', 'broadcast');
  await shot(p, 'broadcast');
  await p.selectOption('#camera', 'top');
  await shot(p, 'top');
  await p.selectOption('#camera', 'follow');
  await shot(p, 'follow-again');
  await p.click('#edit');
  const revision = p.latest.revision;
  await p.check('[value=lite]');
  await p.uncheck('[name=radar]');
  await p.click('#done');
  assert(await p.isHidden('#radar'));
  assert.equal(p.latest.revision, revision);
  assert.notEqual(await p.textContent('time'), '03:00');
  await p.click('#leave');
  await p.waitForSelector('#lobby');
  assert.equal(p.latest.seat, null);
  await checkHandshake(url);
  await checkReconnect(url);
  await p.click('#watch');
  await play(p);
  assert.equal(p.latest.seat, null);
  await p.click('#edit');
  await p.click('[data-size="6,4"]');
  await p.fill('[name=length]', '7.5');
  await p.fill('[name=red]', '2');
  await p.uncheck('[name=fill]');
  await p.check('[value=partial]');
  await p.click('#done');
  await p.click('#configure');
  await p.fill('[name=red]', '3');
  await p.click('#cancel');
  assert.equal(await p.inputValue('[name=red]'), '2');
  await p.check('#seat [value=blue_1]');
  await play(p);
  assert.equal(p.latest.rules.length, 7.5);
  assert.equal(p.latest.mode, 'partial');
  assert.equal(p.latest.roster.red_2, 'open');
  const player = await pageFor(url.split('#')[0], 390, 844, true);
  assert.equal(player.latest.host, false);
  assert(!('robots' in player.latest));
  assert(await player.isDisabled('#seat [value=blue_1]'));
  await player.check('#seat [value=red_2]');
  await play(player);
  await shot(player, 'mobile-play');
  assert.equal(player.latest.seat, 'red_2');
  await player.selectOption('#camera', 'first');
  await shot(player, 'mobile-first');
  assert(!('jpeg' in player.latest));
  await player.close();
  await p.click('#edit');
  await p.check('[value=camera]');
  await p.fill('[name=blue]', '0');
  await p.fill('[name=red]', '1');
  await p.click('#done');
  await play(p);
  await p.waitForFunction((s) => document.querySelector('#feed').naturalWidth === 320 * s, scale);
  assert.equal(p.latest.camera.height, 180 * scale);
  await shot(p, 'camera');
  assert((await p.isHidden('#views')) && (await p.isHidden('#radar')) && (await p.isHidden('#pitch')));
  assert(!('ball' in p.latest || 'robots' in p.latest));
  assert.equal(p.latest.seat, 'red_1');
  await p.close();
  const phone = await pageFor(url, 390, 844, true);
  await phone.click('#configure');
  await phone.check('[value=full]');
  await phone.click('[data-size="9,6"]');
  await phone.fill('[name=blue]', '1');
  await phone.check('[name=fill]');
  await phone.locator('.scroll').evaluate((el) => (el.scrollTop = 0));
  await phone.waitForSelector('#done:enabled');
  await shot(phone, 'mobile-settings');
  await phone.click('#done');
  await phone.check('#seat [value=blue_1]');
  await shot(phone, 'mobile-setup');
  await play(phone);
  const box = await phone.locator('#stick').boundingBox();
  await phone.mouse.move(box.x + 56, box.y + 12);
  await phone.mouse.down();
  await advance(phone, 45);
  assert(phone.velocity[0] > 1);
  evidence.mobileTravel = phone.latest.self.position_m[0];
  assert(evidence.mobileTravel > 0.05);
  await phone.keyboard.press('Space');
  await phone.mouse.move(box.x + 57, box.y + 12);
  await advance(phone, 10);
  assert.deepEqual(phone.velocity, [0, 0, 0]);
  await phone.mouse.up();
  await phone.click('#edit');
  await phone.setViewportSize({ width: 844, height: 390 });
  await shot(phone, 'landscape');
  await phone.click('#cancel');
  await phone.click('#leave');
  await phone.waitForSelector('#lobby');
  await shot(phone, 'landscape-setup');
  await phone.setViewportSize({ width: 1366, height: 820 });
  await phone.click('#configure');
  await phone.click('[data-size="22,14"]');
  await phone.fill('[name=blue]', '11');
  await phone.fill('[name=red]', '11');
  await phone.fill('[name=seconds]', '2');
  await phone.uncheck('[name=fill]');
  await phone.check('[value=high]');
  await phone.waitForSelector('#done:enabled');
  await shot(phone, 'eleven-preview');
  await phone.click('#done');
  assert.equal(await phone.locator('#seat input').count(), 22);
  await phone.click('#watch');
  await play(phone);
  assert.equal(Object.keys(phone.latest.robots).length, 22);
  await shot(phone, 'eleven');
  await phone.waitForFunction(() => document.querySelector('#phase').textContent === '终场');
  assert.equal(await phone.textContent('time'), '00:00');
  const ended = phone.latest.revision;
  await phone.click('#kickoff');
  await phone.waitForFunction(() => document.querySelector('#phase').textContent === '进行中');
  assert(phone.latest.revision > ended && phone.latest.elapsed < 2);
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
