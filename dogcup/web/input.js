import { chase } from './radar.js';

const bindings = new Set([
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

export function controls({ hasSeat, enabled, onStop }) {
  const pad = document.querySelector('#stick');
  const handle = pad.querySelector('span');
  const keys = new Set();
  const input = { chasing: false, reset, stop, velocity };
  let stick = [0, 0],
    stickPointer = null;

  function releaseStick() {
    if (stickPointer !== null && pad.hasPointerCapture(stickPointer))
      pad.releasePointerCapture(stickPointer);
    stickPointer = null;
    stick = [0, 0];
    handle.style.transform = '';
  }
  function reset() {
    input.chasing = false;
    keys.clear();
    releaseStick();
  }
  function stop() {
    reset();
    onStop();
  }
  addEventListener('keydown', (e) => {
    if (e.target.tagName === 'SELECT' && e.code.startsWith('Arrow')) return;
    if (!hasSeat() || !bindings.has(e.code)) return;
    // Space must not activate a focused resume button while the clock is paused.
    e.preventDefault();
    if (e.repeat || !enabled()) return;
    if (e.code === 'Space') return stop();
    input.chasing = false;
    keys.add(e.code);
  });
  addEventListener('keyup', (e) => keys.delete(e.code));
  addEventListener('blur', stop);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stop();
  });

  function pointer(e) {
    input.chasing = false;
    const box = pad.getBoundingClientRect();
    const x = e.clientX - box.left - box.width / 2,
      y = e.clientY - box.top - box.height / 2;
    const d = Math.max(40, Math.hypot(x, y));
    stick = [-y / d, -x / d];
    handle.style.transform = `translate(${(x / d) * 32}px,${(y / d) * 32}px)`;
  }
  pad.onpointerdown = (e) => {
    if (!enabled() || stickPointer !== null) return;
    stickPointer = e.pointerId;
    pad.setPointerCapture(e.pointerId);
    pointer(e);
  };
  pad.onpointermove = (e) => {
    if (e.pointerId === stickPointer && pad.hasPointerCapture(e.pointerId)) pointer(e);
  };
  pad.onlostpointercapture = (e) => {
    if (e.pointerId === stickPointer) releaseStick();
  };
  for (const button of document.querySelectorAll('[data-key]')) {
    button.onpointerdown = (e) => {
      if (!enabled()) return;
      input.chasing = false;
      button.setPointerCapture(e.pointerId);
      keys.add(button.dataset.key);
    };
    button.onlostpointercapture = () => keys.delete(button.dataset.key);
  }

  function velocity(state) {
    if (input.chasing && state.ball) return chase(state);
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
  return input;
}
