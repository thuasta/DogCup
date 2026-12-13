import { field } from './field.js';

const $ = (q) => document.querySelector(q),
  all = (q) => [...document.querySelectorAll(q)];
const form = $('#setup'),
  panel = $('#panel'),
  canvas = $('#pitch'),
  image = $('#feed');
const button = $('.primary'),
  seat = $('#seat'),
  error = $('[role=alert]'),
  notice = $('#notice');
const label = (s) => (s ? `${s.startsWith('blue') ? '蓝' : '红'} ${s.split('_')[1]}` : '观赛');
const kinds = { example: '示例 SDK', sdk: 'SDK', human: '玩家', open: '空位' };
const phases = { set: '待开球', play: '进行中', paused: '已暂停', finished: '终场' };
const fields = ['length', 'width', 'blue', 'red', 'seconds'];
const inputs = Object.fromEntries(
  [...fields, 'mode', 'fill'].map((name) => [name, form.elements.namedItem(name)]),
);
const keys = new Set(),
  pressed = new Set([
    'KeyW',
    'KeyA',
    'KeyS',
    'KeyD',
    'KeyQ',
    'KeyE',
    'ArrowLeft',
    'ArrowRight',
    'ArrowUp',
    'ArrowDown',
    'ShiftLeft',
    'Space',
  ]);
const key = new URLSearchParams(location.hash.slice(1)).get('host');
let arena,
  socket,
  state,
  view = 'follow',
  stick = [0, 0],
  dirty = false,
  preview = null,
  busy = false;
let pending = [],
  lastRoster = '',
  previewTimer,
  noticeTimer,
  first = true,
  lastEvent = '',
  lastImage = '',
  polling = false;
function icon(el, name) {
  el.style.setProperty('--icon', `url("vendor/lucide/icons/${name}.svg")`);
  if (el.parentElement.title) el.parentElement.setAttribute('aria-label', el.parentElement.title);
}
all('[data-icon]').forEach((el) => icon(el, el.dataset.icon));
function toast(text) {
  clearTimeout(noticeTimer);
  notice.textContent = text;
  notice.hidden = false;
  noticeTimer = setTimeout(() => (notice.hidden = true), 2200);
}
function report(err) {
  if (panel.hidden) toast(err.message);
  else {
    error.hidden = false;
    error.textContent = err.message;
  }
}
function send(op, options = {}) {
  return new Promise((resolve, reject) => {
    if (socket?.readyState !== 1) return reject(new Error('连接中断'));
    socket.send(JSON.stringify({ op, ...options }));
    pending.push({ resolve, reject, op });
  });
}
async function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onmessage = (e) => {
    const job = pending.shift(),
      reply = JSON.parse(e.data);
    if (reply.error) {
      job.reject(new Error(reply.error));
      return;
    }
    if (!reply.preview) receive(reply);
    job.resolve(reply);
  };
  socket.onclose = () => {
    pending.splice(0).forEach((p) => p.reject(new Error('球场已断开')));
    state = null;
    first = true;
    resetInput();
    button.disabled = true;
    $('#loading').hidden = false;
    $('#loading').textContent = '连接中断，正在重连';
    setTimeout(connect, 1300);
  };
  socket.onopen = () => send('hello', { key: key || '' }).catch(report);
}
function formRules() {
  const rules = { mode: inputs.mode.value };
  for (const name of fields) rules[name] = inputs[name].valueAsNumber;
  return rules;
}
function renderSeats(roster, preferred) {
  const selected = preferred ?? seat.value;
  const names = Object.keys(roster);
  seat.replaceChildren();
  for (const k of names) {
    const available = !['sdk', 'human'].includes(roster[k]) || state.seat === k || dirty;
    const option = new Option(`${label(k)}  ·  ${state.seat === k ? '我' : kinds[roster[k]]}`, k);
    option.disabled = !available;
    seat.add(option);
  }
  seat.add(new Option((dirty ? inputs.mode.value : state.mode) === 'full' ? '观赛' : '不入席', ''));
  const available = [...seat.options].filter((x) => !x.disabled);
  seat.value = available.find((x) => x.value === selected)?.value ?? available[0].value;
  $('#rosterCount').textContent = `${names.length} 台 Go2`;
  $('#roster').replaceChildren(
    ...names.map((k) => {
      const item = document.createElement('span'),
        tag = document.createElement('b');
      tag.className = k.split('_')[0];
      tag.textContent = label(k);
      item.append(tag, document.createTextNode(k === state.seat && !dirty ? '我' : kinds[roster[k]]));
      return item;
    }),
  );
}
function fillForm(initial = false) {
  clearTimeout(previewTimer);
  dirty = false;
  preview = null;
  error.hidden = true;
  for (const k of fields) inputs[k].value = state.rules[k];
  inputs.mode.value = state.mode;
  inputs.fill.checked = state.fill;
  const preferPlayer = initial && (!state.host || state.phase === 'set' || state.mode !== 'full');
  renderSeats(state.roster, state.seat || (preferPlayer ? Object.keys(state.roster)[0] : ''));
  syncFields();
}
function syncFields() {
  const r = formRules();
  $('#total').textContent = `${r.blue || 0} v ${r.red || 0}`;
  all('[data-size]').forEach((b) =>
    b.classList.toggle('active', b.dataset.size === `${r.length},${r.width}`),
  );
}
let serial = 0;
function edited() {
  const id = ++serial;
  dirty = true;
  preview = null;
  error.hidden = true;
  syncFields();
  clearTimeout(previewTimer);
  if (!form.checkValidity()) {
    button.disabled = true;
    return;
  }
  button.disabled = true;
  previewTimer = setTimeout(async () => {
    try {
      const sample = await send('preview', { rules: formRules() });
      if (id !== serial || !dirty) return;
      preview = sample;
      renderSeats(
        Object.fromEntries(
          Object.keys(sample.robots).map((k) => [k, inputs.fill.checked ? 'example' : 'open']),
        ),
      );
      render();
    } catch (err) {
      if (dirty && id === serial) report(err);
    }
  }, 110);
}
$('#configuration').addEventListener('input', edited);
all('[data-size]').forEach(
  (b) =>
    (b.onclick = () => {
      [inputs.length.value, inputs.width.value] = b.dataset.size.split(',');
      edited();
    }),
);
seat.onchange = () => render();
function receive(packet) {
  const changed = state && JSON.stringify(packet.rules) !== JSON.stringify(state.rules);
  const lost = state?.seat && !packet.seat;
  if (state?.revision !== packet.revision || state?.lease !== packet.lease) {
    resetInput();
    lastImage = '';
    image.removeAttribute('src');
  }
  state = packet;
  if (first || changed || lost) {
    first = false;
    fillForm(!lost);
    panel.hidden = false;
    $('#configuration').hidden = !state.host;
    $('#loading').hidden = true;
  }
  const roster = JSON.stringify([packet.roster, packet.seat]);
  if (roster !== lastRoster && !dirty) {
    lastRoster = roster;
    renderSeats(packet.roster);
  }
  const event = packet.event && JSON.stringify(packet.event);
  if (event && event !== lastEvent)
    toast(packet.event.kind === 'goal' ? `${packet.event.team === 0 ? '蓝队' : '红队'}进球` : '出界');
  lastEvent = event;
  render();
}
function render() {
  if (!state || !arena) return;
  const { phase, score, elapsed, rules, host, mode } = state;
  const lobby = phase === 'set',
    playing = phase === 'play',
    ended = phase === 'finished';
  const editing = !panel.hidden;
  const target = editing && (preview || (lobby && mode === 'full')) ? seat.value : state.seat;
  const current = preview || state;
  const firstPerson = !preview && state.seat && (mode === 'camera' || view === 'first');
  const noView = !preview && !state.seat && mode !== 'full';
  canvas.hidden = !!firstPerson || noView;
  image.hidden = !firstPerson;
  const waiting = noView || (firstPerson && !current.jpeg);
  $('#loading').hidden = !waiting;
  if (waiting) $('#loading').textContent = noView ? '等待入席' : '正在获取前视图';
  if (firstPerson && current.jpeg && lastImage !== current.jpeg) {
    lastImage = current.jpeg;
    image.src = 'data:image/jpeg;base64,' + lastImage;
  }
  if (!canvas.hidden) arena.set(current, view, target, !!preview);
  $('#blueScore').textContent = score[0];
  $('#redScore').textContent = score[1];
  const left = Math.max(
    0,
    Math.ceil((preview?.rules.seconds ?? rules.seconds) - (preview ? 0 : elapsed)),
  );
  $('time').textContent =
    `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')}`;
  $('#phase').textContent = preview ? '预览' : phases[phase];
  $('#who').textContent = target ? `${label(target)} · Go2` : '观赛';
  $('#dot').style.background = target?.startsWith('red') ? 'var(--red)' : 'var(--blue)';
  $('#readout').textContent =
    !editing && state.self
      ? `${Math.hypot(...state.self.velocity_mps).toFixed(2)} m/s`
      : `${current.rules.length} × ${current.rules.width} m`;
  $('#clockTools').hidden = editing;
  $('#close').hidden = lobby && !state.seat && mode !== 'full';
  $('#copy').hidden = !host;
  $('#pause').hidden = !host || ended || lobby;
  $('#kickoff').hidden = !host || ended || lobby;
  const pauseName = playing ? '暂停比赛' : '继续比赛';
  $('#pause').title = pauseName;
  icon($('#pause i'), playing ? 'pause' : 'play');
  $('#edit').hidden = editing;
  $('#touch').hidden = editing || !state.seat || !playing;
  $('#identity').hidden = noView;
  $('#views').hidden = noView;
  all('[data-view]').forEach((b) => {
    b.hidden =
      (mode === 'camera' && !preview) || (b.dataset.view === 'first' && (!state.seat || editing));
    b.classList.toggle('active', view === b.dataset.view);
  });
  $('h1').textContent = host ? (lobby ? '开一场比赛' : ended ? '比赛结束' : '比赛设置') : '加入比赛';
  $('.primary span').textContent = !host
    ? '加入比赛'
    : dirty || ended
      ? '开新局'
      : lobby
        ? '开球'
        : playing
          ? '返回比赛'
          : '继续比赛';
  button.disabled = busy || (dirty && !preview);
  $('#join').hidden = dirty || !host || ended || lobby || !seat.value || state.seat === seat.value;
  $('#leave').hidden = dirty || !state.seat;
}
async function act(fn) {
  if (busy) return;
  busy = true;
  error.hidden = true;
  render();
  try {
    await fn();
  } catch (err) {
    report(err);
  } finally {
    busy = false;
    render();
  }
}
async function switchSeat(desired) {
  if (desired === state.seat) return;
  if (desired) await send('claim', { seat: desired, kind: 'human' });
  else if (state.seat) await send('leave');
}
function collapse() {
  fillForm();
  panel.hidden = true;
  view = state.seat ? 'follow' : 'top';
  resetInput();
  render();
}
form.onsubmit = (e) => {
  e.preventDefault();
  act(async () => {
    const desired = seat.value || null;
    if (dirty) {
      await send('new', { rules: formRules(), fill: inputs.fill.checked, seat: desired, play: true });
    } else {
      await switchSeat(desired);
      if (state.host && state.phase === 'finished') await send('reset');
      if (state.host && state.phase !== 'play') await send('play');
    }
    collapse();
  });
};
$('#join').onclick = () =>
  act(async () => {
    await switchSeat(seat.value);
    if (state.phase !== 'set') collapse();
  });
$('#leave').onclick = () =>
  act(async () => {
    await send('leave');
    fillForm();
    seat.value = '';
  });
$('#copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(`${location.origin}/`);
    toast('已复制本机玩家链接');
  } catch {
    toast(`${location.origin}/`);
  }
};
$('#edit').onclick = () => {
  stop();
  panel.hidden = false;
  fillForm();
  render();
};
$('#close').onclick = collapse;
$('#pause').onclick = () => act(() => send(state.phase === 'play' ? 'pause' : 'play'));
$('#kickoff').onclick = () => act(() => send('kickoff'));
$('#fullscreen').onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch (e) {
    toast('当前浏览器不支持全屏');
  }
};
all('[data-view]').forEach(
  (b) =>
    (b.onclick = () => {
      view = b.dataset.view;
      arena.recenter();
      render();
    }),
);

function resetInput() {
  keys.clear();
  stick = [0, 0];
  $('#stick span').style.transform = '';
}
function stop() {
  resetInput();
  if (state?.seat) send('stop').catch(report);
}
addEventListener('keydown', (e) => {
  if (!panel.hidden || !state?.seat || !pressed.has(e.code)) return;
  e.preventDefault();
  if (e.repeat || state.phase !== 'play') return;
  if (e.code === 'Space') {
    stop();
    return;
  }
  keys.add(e.code);
});
addEventListener('keyup', (e) => keys.delete(e.code));
addEventListener('blur', stop);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stop();
});
function pointer(e) {
  const box = $('#stick').getBoundingClientRect();
  const x = e.clientX - box.left - box.width / 2,
    y = e.clientY - box.top - box.height / 2;
  const d = Math.max(40, Math.hypot(x, y));
  stick = [-y / d, -x / d];
  $('#stick span').style.transform = `translate(${(x / d) * 32}px,${(y / d) * 32}px)`;
}
$('#stick').onpointerdown = (e) => {
  e.currentTarget.setPointerCapture(e.pointerId);
  pointer(e);
};
$('#stick').onpointermove = (e) => {
  if (e.currentTarget.hasPointerCapture(e.pointerId)) pointer(e);
};
$('#stick').onlostpointercapture = () => {
  stick = [0, 0];
  $('#stick span').style.transform = '';
};
all('[data-key]').forEach((b) => {
  b.onpointerdown = (e) => {
    b.setPointerCapture(e.pointerId);
    keys.add(b.dataset.key);
  };
  b.onlostpointercapture = () => keys.delete(b.dataset.key);
});
function velocity() {
  const held = (...codes) => Number(codes.some((code) => keys.has(code)));
  const clamp = (x) => Math.max(-1, Math.min(1, x));
  const x = clamp(held('KeyW', 'ArrowUp') - held('KeyS', 'ArrowDown') + stick[0]);
  const y = clamp(held('KeyA') - held('KeyD') + stick[1]);
  return [
    x * (x > 0 ? (held('ShiftLeft') ? 1.85 : 1.18) : 0.8),
    y * 0.78,
    held('KeyQ', 'ArrowLeft') - held('KeyE', 'ArrowRight'),
  ];
}
async function poll() {
  if (!state || polling || busy) return;
  polling = true;
  try {
    const moving = panel.hidden && state.phase === 'play' && state.seat && !document.hidden;
    await send(moving ? 'move' : 'observe', {
      revision: state.revision,
      lease: state.lease,
      v: moving ? velocity() : undefined,
      image: view === 'first',
    });
  } catch (err) {
    if (state) await send('observe').catch(report);
  } finally {
    polling = false;
  }
}
try {
  arena = await field(canvas);
  connect();
  setInterval(poll, 33);
} catch (err) {
  $('#loading').textContent = `球场加载失败：${err.message}`;
  console.error(err);
}
