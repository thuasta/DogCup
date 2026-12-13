import { field } from './field.js';
import { radar, chase } from './radar.js';

const $ = (q) => document.querySelector(q),
  all = (q) => [...document.querySelectorAll(q)];
const form = $('#setup'),
  panel = $('#panel'),
  canvas = $('#pitch'),
  image = $('#feed');
const button = $('.primary'),
  seat = $('#seat'),
  settings = $('#settings'),
  error = $('[role=alert]'),
  notice = $('#notice');
const label = (s) => (s ? `${s.startsWith('blue') ? '蓝' : '红'} ${s.split('_')[1]}` : '观赛');
const kinds = { example: '示例 SDK', sdk: 'SDK', human: '玩家', open: '空位' };
const phases = { set: '待开球', play: '进行中', paused: '已暂停', finished: '终场' };
const modes = { full: '全状态', partial: '部分观测', camera: '摄像头' };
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
  selected = '',
  fromMatch = false,
  chasing = false,
  touch = matchMedia('(pointer: coarse)').matches,
  stick = [0, 0],
  stickPointer = null,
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
    $('#signal').textContent = '连接中';
    $('#signal').classList.remove('online');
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
function previewRoster() {
  return Object.fromEntries(
    Object.keys(preview.robots).map((k) => [k, inputs.fill.checked ? 'example' : 'open']),
  );
}
function renderSeats(roster, preferred) {
  const names = Object.keys(roster);
  const available = names.filter(
    (k) => dirty || !['sdk', 'human'].includes(roster[k]) || state.seat === k,
  );
  const choice = preferred ?? selected;
  selected = available.includes(choice) || choice === '' ? choice : (available[0] ?? '');
  seat.replaceChildren();
  for (const team of ['blue', 'red']) {
    const members = names.filter((k) => k.startsWith(team));
    if (!members.length) continue;
    const row = document.createElement('div');
    row.className = team;
    row.style.setProperty('--columns', Math.min(5, members.length));
    const name = document.createElement('b');
    name.textContent = team === 'blue' ? '蓝方' : '红方';
    row.append(name);
    for (const k of members) {
      const item = document.createElement('label'),
        input = document.createElement('input'),
        number = document.createElement('span');
      const mine = k === state.seat && !dirty;
      item.title = `${label(k)} · ${mine ? '我' : kinds[roster[k]]}`;
      item.dataset.kind = mine
        ? '我'
        : { example: 'AI', sdk: 'SDK', human: '玩家', open: '' }[roster[k]];
      Object.assign(input, {
        name: 'seat',
        type: 'radio',
        value: k,
        checked: k === selected,
        disabled: !available.includes(k),
      });
      input.setAttribute('aria-label', item.title);
      number.textContent = k.split('_')[1];
      item.append(input, number);
      row.append(item);
    }
    seat.append(row);
  }
}
function fillForm(initial = false) {
  clearTimeout(previewTimer);
  dirty = false;
  serial++;
  preview = null;
  error.hidden = true;
  for (const k of fields) inputs[k].value = state.rules[k];
  inputs.mode.value = state.mode;
  inputs.fill.checked = state.fill;
  renderSeats(state.roster, state.seat || (initial ? Object.keys(state.roster)[0] : ''));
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
function edited(change = true) {
  const id = ++serial;
  if (change) dirty = true;
  preview = null;
  error.hidden = true;
  syncFields();
  clearTimeout(previewTimer);
  if (!form.checkValidity()) {
    $('#done').disabled = true;
    return;
  }
  $('#done').disabled = true;
  previewTimer = setTimeout(async () => {
    try {
      const sample = await send('preview', { rules: formRules() });
      if (id !== serial || settings.hidden) return;
      preview = sample;
      if (dirty) renderSeats(previewRoster());
      $('#done').disabled = false;
      render();
    } catch (err) {
      if (id === serial) report(err);
    }
  }, 110);
}
$('#configuration').addEventListener('input', () => edited());
all('[data-size]').forEach(
  (b) =>
    (b.onclick = () => {
      [inputs.length.value, inputs.width.value] = b.dataset.size.split(',');
      edited();
    }),
);
seat.onchange = (e) => {
  selected = e.target.value;
  render();
};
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
    fillForm(true);
    panel.hidden = false;
    $('#lobby').hidden = false;
    settings.hidden = true;
    $('#configuration').hidden = !state.host;
    $('#signal').textContent = state.host ? '主场在线' : '球场在线';
    $('#signal').classList.add('online');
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
  if (!packet.ball) chasing = false;
  render();
}
function render() {
  if (!state || !arena) return;
  const { phase, score, elapsed, rules, host, mode } = state;
  const lobby = phase === 'set',
    playing = phase === 'play',
    ended = phase === 'finished';
  const editing = !panel.hidden;
  const current = !settings.hidden && preview ? preview : state;
  const target = editing ? selected : state.seat;
  const firstPerson = !editing && state.seat && mode === 'camera';
  const noView = !editing && !state.seat && mode !== 'full';
  canvas.hidden = !!firstPerson || noView;
  image.hidden = !firstPerson;
  const waiting = noView || (firstPerson && !current.jpeg);
  $('#loading').hidden = !waiting;
  if (waiting) $('#loading').textContent = noView ? '等待入席' : '正在获取前视图';
  if (firstPerson && current.jpeg && lastImage !== current.jpeg) {
    lastImage = current.jpeg;
    image.src = 'data:image/jpeg;base64,' + lastImage;
  }
  if (!canvas.hidden)
    arena.set(current, editing ? (current.preview ? 'broadcast' : 'menu') : view, target);
  $('#match').hidden = $('#bar').hidden = $('#hud').hidden = editing;
  $('#blueScore').textContent = score[0];
  $('#redScore').textContent = score[1];
  const left = Math.max(0, Math.ceil(rules.seconds - elapsed));
  $('time').textContent =
    `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')}`;
  $('#phase').textContent = phases[phase];
  $('#who').textContent = target ? `${label(target)} · Go2` : '观赛';
  $('#readout').textContent =
    !editing && state.self
      ? `${Math.hypot(...state.self.velocity_mps).toFixed(2)} m/s`
      : `${current.rules.length} × ${current.rules.width} m`;
  const draft = dirty ? formRules() : rules;
  $('#teams').textContent = `${draft.blue} VS ${draft.red}`;
  $('#summary').textContent =
    `${draft.length} × ${draft.width} m · ${modes[draft.mode]} · ${dirty ? '新局' : phases[phase]}`;
  const spectator = draft.mode === 'full' ? '全场观战' : '不入席';
  $('#selection').textContent = selected
    ? `${label(selected)} 号 · ${dirty ? (inputs.fill.checked ? kinds.example : kinds.open) : kinds[state.roster[selected]]}`
    : spectator;
  $('#watch span').textContent = spectator;
  $('#watch').hidden = !host && draft.mode !== 'full';
  $('#watch').setAttribute('aria-pressed', String(!selected));
  $('#copy').hidden = !host;
  $('#pause').hidden = !host || ended || lobby;
  $('#kickoff').hidden = !host || lobby;
  $('#kickoff').title = ended ? '再来一局' : '重新开球';
  $('#kickoff').setAttribute('aria-label', $('#kickoff').title);
  const pauseName = playing ? '暂停比赛' : '继续比赛';
  $('#pause').title = pauseName;
  icon($('#pause i'), playing ? 'pause' : 'play');
  $('#touch').hidden = editing || !touch || !state.seat || !playing;
  $('#joystick').hidden = $('#actions').hidden = !state.seat;
  $('#joystick').setAttribute('aria-pressed', String(touch));
  $('#views').hidden = noView || mode === 'camera';
  $('#camera').value = view;
  for (const option of $('#camera').options)
    option.disabled =
      (!state.seat && ['follow', 'first'].includes(option.value)) ||
      (option.value === 'first' && !state.camera);
  $('#sight span').textContent = noView ? '未入席' : modes[mode];
  $('#radar').hidden = editing || !form.elements.radar.checked || !$('#touch').hidden || !state.robots;
  if (!$('#radar').hidden) radar($('#radar'), state);
  $('#performance').hidden = !form.elements.metrics.checked || noView;
  if (firstPerson)
    $('#performance').textContent = state.jpeg
      ? `${state.camera.renderer ?? 'ray'} · 帧龄 ${Math.round(state.image_age_s * 1000)} ms`
      : '';
  $('#chase').hidden = mode === 'camera';
  $('#chase').disabled = !playing || !state.ball;
  $('#chase').setAttribute('aria-pressed', String(chasing));
  $('#stop').disabled = !playing;
  $('#order').textContent = !playing
    ? phases[phase]
    : chasing
      ? '正在追球'
      : state.self?.posture === 'unstable'
        ? '姿态不稳'
        : '手动控制';
  $('.primary span').textContent = !host
    ? selected
      ? '加入比赛'
      : spectator
    : dirty || ended
      ? '开新局'
      : lobby
        ? '开球'
        : playing
          ? '返回比赛'
          : '继续比赛';
  button.disabled = busy || (dirty && !preview) || (!host && !selected && mode !== 'full');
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
  view = state.seat ? 'follow' : 'broadcast';
  resetInput();
  render();
}
form.onsubmit = (e) => {
  e.preventDefault();
  if (!settings.hidden) {
    $('#done').click();
    return;
  }
  act(async () => {
    const desired = selected || null;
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
$('#watch').onclick = () => {
  selected = '';
  for (const input of seat.querySelectorAll('input')) input.checked = false;
  render();
};
$('#leave').onclick = () =>
  act(async () => {
    resetInput();
    if (state.seat) await send('leave');
    panel.hidden = false;
    fillForm(true);
  });
$('#copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(`${location.origin}/`);
    toast('已复制本机玩家链接');
  } catch {
    toast(`${location.origin}/`);
  }
};
let display = { quality: 'auto', radar: true, metrics: false };
let previousDraft;
function openSettings() {
  if (!state || busy) return;
  fromMatch = panel.hidden;
  if (fromMatch) {
    stop();
    fillForm();
  }
  previousDraft = { selected, preview, fill: inputs.fill.checked };
  panel.hidden = false;
  $('#lobby').hidden = true;
  settings.hidden = false;
  $('#done').disabled = false;
  if (state.host) edited(false);
  render();
}
function closeSettings() {
  clearTimeout(previewTimer);
  serial++;
  if (!dirty) preview = null;
  error.hidden = true;
  settings.hidden = true;
  $('#lobby').hidden = false;
  panel.hidden = fromMatch && !dirty;
  render();
}
$('#configure').onclick = $('#customize').onclick = $('#edit').onclick = openSettings;
$('#cancel').onclick = () => {
  if (settings.hidden || !state) return;
  fillForm();
  if (previousDraft.preview) {
    dirty = true;
    preview = previousDraft.preview;
    for (const k of fields) inputs[k].value = preview.rules[k];
    inputs.mode.value = preview.rules.mode;
    inputs.fill.checked = previousDraft.fill;
    syncFields();
    renderSeats(previewRoster(), previousDraft.selected);
  } else if (!fromMatch) renderSeats(state.roster, previousDraft.selected);
  for (const name of ['radar', 'metrics']) form.elements[name].checked = display[name];
  form.elements.quality.value = display.quality;
  closeSettings();
};
$('#done').onclick = () => {
  if (!form.reportValidity()) return;
  display = {
    quality: form.elements.quality.value,
    radar: form.elements.radar.checked,
    metrics: form.elements.metrics.checked,
  };
  arena.quality(display.quality);
  closeSettings();
};
$('#pause').onclick = () => act(() => send(state.phase === 'play' ? 'pause' : 'play'));
$('#kickoff').onclick = () =>
  act(async () => {
    if (state.phase !== 'finished') return send('kickoff');
    await send('reset');
    await send('play');
  });
$('#fullscreen').onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch (e) {
    toast('当前浏览器不支持全屏');
  }
};
$('#camera').onchange = (e) => {
  view = e.target.value;
  render();
};
$('#near').onclick = () => arena.magnify(1.16);
$('#far').onclick = () => arena.magnify(1 / 1.16);
$('#joystick').onclick = () => {
  stop();
  touch = !touch;
  render();
};
$('#stop').onclick = stop;
$('#chase').onclick = () => {
  if (chasing) stop();
  else {
    resetInput();
    chasing = true;
  }
  render();
};

function releaseStick() {
  const pad = $('#stick');
  if (stickPointer !== null && pad.hasPointerCapture(stickPointer))
    pad.releasePointerCapture(stickPointer);
  stickPointer = null;
  stick = [0, 0];
  $('#stick span').style.transform = '';
}
function resetInput() {
  chasing = false;
  keys.clear();
  releaseStick();
}
function stop() {
  resetInput();
  if (state?.seat) send('stop').catch(report);
}
addEventListener('keydown', (e) => {
  if (e.code === 'Escape' && !settings.hidden) $('#cancel').click();
  if (e.target.tagName === 'SELECT' && e.code.startsWith('Arrow')) return;
  if (!panel.hidden || !state?.seat || !pressed.has(e.code)) return;
  e.preventDefault();
  if (e.repeat || state.phase !== 'play') return;
  if (e.code === 'Space') {
    stop();
    return;
  }
  chasing = false;
  keys.add(e.code);
});
addEventListener('keyup', (e) => keys.delete(e.code));
addEventListener('blur', stop);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stop();
});
function pointer(e) {
  chasing = false;
  const box = $('#stick').getBoundingClientRect();
  const x = e.clientX - box.left - box.width / 2,
    y = e.clientY - box.top - box.height / 2;
  const d = Math.max(40, Math.hypot(x, y));
  stick = [-y / d, -x / d];
  $('#stick span').style.transform = `translate(${(x / d) * 32}px,${(y / d) * 32}px)`;
}
$('#stick').onpointerdown = (e) => {
  if (stickPointer !== null) return;
  stickPointer = e.pointerId;
  e.currentTarget.setPointerCapture(e.pointerId);
  pointer(e);
};
$('#stick').onpointermove = (e) => {
  if (e.pointerId === stickPointer && e.currentTarget.hasPointerCapture(e.pointerId)) pointer(e);
};
$('#stick').onlostpointercapture = (e) => {
  if (e.pointerId === stickPointer) releaseStick();
};
all('[data-key]').forEach((b) => {
  b.onpointerdown = (e) => {
    chasing = false;
    b.setPointerCapture(e.pointerId);
    keys.add(b.dataset.key);
  };
  b.onlostpointercapture = () => keys.delete(b.dataset.key);
});
function velocity() {
  if (chasing && state.ball) return chase(state);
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
    });
  } catch (err) {
    if (state) await send('observe').catch(report);
  } finally {
    polling = false;
  }
}
try {
  arena = await field(canvas, {
    onStats({ fps, p95, width, height, calls }) {
      $('#performance').textContent =
        `${fps} FPS · P95 ${p95.toFixed(1)} ms · ${width}×${height} · ${calls} calls`;
    },
  });
  connect();
  setInterval(poll, 33);
} catch (err) {
  $('#loading').textContent = `球场加载失败：${err.message}`;
  report(new Error($('#loading').textContent));
  console.error(err);
}
