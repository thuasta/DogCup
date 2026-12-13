import * as T from './vendor/three/build/three.module.js';
import { makeStadium } from './stadium.js';
import { loadRig, squad } from './squad.js';

const vec = (...args) => new T.Vector3(...args);
const { clamp, degToRad } = T.MathUtils;

// The lobby is a posed pair, never a privileged view of a live match.
function showcase(red) {
  const pose = (x, y, yaw) => ({
    q: [
      x,
      y,
      0.294,
      Math.cos(yaw / 2),
      0,
      0,
      Math.sin(yaw / 2),
      -0.1,
      0.9,
      -1.81,
      0.1,
      0.9,
      -1.81,
      -0.1,
      0.9,
      -1.81,
      0.1,
      0.9,
      -1.81,
    ],
  });
  return {
    rules: { length: 9, width: 6, goal_width: 2.04, goal_height: 0.85, blue: 1, red: 1 },
    robots: {
      [red ? 'red_1' : 'blue_1']: pose(0.12, 0.16, -1.58),
      [red ? 'blue_1' : 'red_1']: pose(-1.05, 0.06, -0.12),
    },
    ball: { q: [0.08, -0.45, 0.11, 1, 0, 0, 0] },
  };
}
const displays = [showcase(false), showcase(true)];

function dispose(scene, ground) {
  ground.focus.dispose();
  scene.traverse((node) => {
    if (node.isInstancedMesh) node.dispose();
    if (node.isLight) node.dispose();
    if (node.isInstancedMesh && node.instanceMatrix.usage === T.DynamicDrawUsage) return;
    node.geometry?.dispose();
    node.material?.map?.dispose();
    node.material?.dispose();
  });
}

function eye(camera, body, lens) {
  const orientation = body.rotation
    .clone()
    .multiply(new T.Quaternion().setFromAxisAngle(vec(0, 1, 0), degToRad(lens.pitch_deg)));
  camera.position.set(lens.x_m, 0, lens.z_m).applyQuaternion(body.rotation).add(body.position);
  camera.up.set(0, 0, 1).applyQuaternion(orientation);
  camera.lookAt(vec(1, 0, 0).applyQuaternion(orientation).add(camera.position));
}

export async function field(canvas, { sensor = false, onStats } = {}) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: false });
  const gl = renderer.getContext();
  const debug = gl.getExtension('WEBGL_debug_renderer_info');
  const software =
    debug && /swiftshader|llvmpipe|software/i.test(gl.getParameter(debug.UNMASKED_RENDERER_WEBGL));
  renderer.shadowMap.type = T.PCFShadowMap;
  renderer.toneMapping = T.AgXToneMapping;
  renderer.info.autoReset = false;
  const loader = new T.TextureLoader();
  const [rig, turf, football] = await Promise.all([
    loadRig(),
    loader.loadAsync('turf.png'),
    loader.loadAsync('football.png'),
  ]);
  for (const map of [turf, football]) {
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 4;
    map.wrapS = map.wrapT = T.RepeatWrapping;
  }
  const camera = new T.PerspectiveCamera(42, 1, 0.025, 500);
  const target = vec(),
    focus = vec(),
    ballPos = vec(),
    ballRot = new T.Quaternion();
  let scene,
    ground,
    actors,
    key,
    state,
    mode,
    seat,
    snap = true;
  let offset = 0,
    zoom = 1,
    drag,
    last,
    scale = 1,
    samples = [];
  let quality = software ? 'lite' : 'auto';
  function resetTiming() {
    last = undefined;
    samples.length = 0;
  }
  function set(packet, view, selected) {
    if (
      mode !== view ||
      selected !== seat ||
      (view !== 'menu' && (packet.revision !== state?.revision || packet.lease !== state?.lease))
    ) {
      snap = true;
      zoom = 1;
      offset = 0;
      resetTiming();
    }
    mode = view;
    seat = selected;
    state = view === 'menu' ? displays[Number(!!selected?.startsWith('red'))] : packet;
    const rules = state.rules;
    const capacity = rules.blue + rules.red;
    const size = [rules.length, rules.width, rules.goal_width, rules.goal_height, capacity].join();
    if (size !== key) {
      if (scene) dispose(scene, ground);
      scene = new T.Scene();
      ground = makeStadium(scene, rules, { turf, football });
      actors = squad(scene, ground, rig, capacity);
      key = size;
      snap = true;
    }
  }
  function draw(now) {
    if (!sensor) requestAnimationFrame(draw);
    if (!state || (!sensor && (canvas.hidden || document.hidden))) return resetTiming();
    const w = sensor ? state.camera.width : canvas.clientWidth;
    const h = sensor ? state.camera.height : canvas.clientHeight;
    if (!w || !h) return resetTiming();
    const interval = last === undefined ? null : now - last;
    const dt = Math.min(0.12, (interval ?? 0) / 1000);
    if (interval === null) snap = true;
    last = now;
    const lite = quality === 'lite';
    const ratio = sensor
      ? 1
      : Math.min(
          devicePixelRatio,
          { auto: 1.25 * scale, lite: 0.78, high: 1.75 }[quality],
          Math.sqrt((lite ? 720000 : quality === 'high' ? 4000000 : 2100000) / (w * h)),
        );
    const width = Math.round(w * ratio),
      height = Math.round(h * ratio);
    if (canvas.width !== width || canvas.height !== height) renderer.setSize(width, height, false);
    renderer.shadowMap.enabled = !lite;
    const { ball, ballShadow } = ground;
    const blend = snap || sensor || state.preview ? 1 : 1 - Math.exp(-dt * 42);
    const self = actors(state.robots, seat, mode, blend);
    ball.visible = ballShadow.visible = !!state.ball;
    if (ball.visible) {
      const q = state.ball.q;
      ballPos.fromArray(q);
      ballRot.set(q[4], q[5], q[6], q[3]);
      ball.position.lerp(ballPos, ball.position.distanceTo(ballPos) > 1 ? 1 : blend);
      ball.quaternion.slerp(ballRot, blend);
      ballShadow.position.set(ball.position.x, ball.position.y, 0.01);
      ballShadow.material.opacity = clamp(1.15 - ball.position.z, 0.12, 1);
    }
    const { length: L, width: W } = state.rules;
    const wide = mode === 'broadcast' || mode === 'top';
    camera.aspect = w / h;
    camera.up.set(0, 0, 1);
    camera.far = Math.max(240, Math.max(L, W) * 8, (4 * L) / camera.aspect);
    camera.near = wide ? 0.4 : 0.025;
    camera.fov = mode === 'first' ? state.camera.fovy_deg : 42;
    camera.zoom = zoom;
    if (camera.view?.enabled) camera.clearViewOffset();
    scene.fog.density = (0.008 / Math.max(1, L / 22, W / 22)) * (wide ? Math.min(1, camera.aspect) : 1);
    if (mode === 'menu') {
      const compact = matchMedia('(orientation: portrait)').matches || (w < 650 && h > 510);
      const distance = compact
        ? Math.max(1.6, 1.72 / camera.aspect)
        : Math.max(1.47, 2.5 / camera.aspect);
      camera.position.set(0.71 * distance, -0.71 * distance, 0.52);
      camera.lookAt(compact ? -0.1 : 0, compact ? -0.06 : 0, 0.19);
      if (!compact) camera.setViewOffset(w, h, -w * 0.21, 0, w, h);
    } else if (mode === 'first') {
      eye(camera, self, state.camera);
    } else if (wide || !self) {
      const pitch = mode === 'top' ? Math.PI / 2 - 0.0001 : 1.04;
      const tangent = Math.tan(degToRad(camera.fov / 2));
      const vertical = camera.aspect < 0.88 && L > W;
      const [across, deep] = vertical ? [W / 2 + 0.4, L / 2 + 0.78] : [L / 2 + 0.78, W / 2 + 0.4];
      const d =
        (Math.max(across / camera.aspect, deep * Math.sin(pitch), 1.8) * 1.1) / tangent +
        deep * Math.cos(pitch);
      camera.position.set(0, -d * Math.cos(pitch), d * Math.sin(pitch));
      if (vertical) camera.position.applyAxisAngle(camera.up, -Math.PI / 2);
      camera.lookAt(0, 0, 0);
    } else {
      const yaw = self.yaw + offset;
      const forward = vec(Math.cos(yaw), Math.sin(yaw), 0);
      const d = camera.aspect < 0.85 ? 2.7 : 2.45;
      focus.copy(self.position).addScaledVector(forward, 0.52);
      if (ball.visible) {
        const side = vec(-forward.y, forward.x, 0);
        const lateral = side.dot(ball.position) - side.dot(self.position);
        const limit = Math.min(0.42, 0.48 * camera.aspect);
        focus.addScaledVector(side, clamp(lateral * 0.28, -limit, limit));
      }
      focus.z = 0.29;
      target.lerp(focus, snap ? 1 : 1 - Math.exp(-dt * 14));
      camera.position.copy(target).addScaledVector(forward, -d);
      camera.position.z += d * 0.4;
      camera.lookAt(target);
    }
    camera.updateProjectionMatrix();
    snap = false;
    ground.updateStands(camera.position);
    renderer.info.reset();
    ground.focus.prepare(renderer, camera, !sensor && !lite && !wide);
    renderer.render(scene, camera);
    if (sensor || mode === 'menu' || state.preview || interval === null) return;
    samples.push(interval);
    if (samples.length >= 60) {
      const fps = Math.round(60000 / samples.reduce((a, b) => a + b));
      const p95 = samples.sort((a, b) => a - b)[56];
      if (quality === 'auto') {
        if (fps < 51) scale = Math.max(0.55, scale - 0.12);
        else if (fps >= 58 && p95 < 21) scale = Math.min(1, scale + 0.04);
      }
      onStats?.({ fps, p95, width, height, calls: renderer.info.render.calls });
      samples.length = 0;
    }
  }
  if (sensor)
    return (packet) => {
      set(packet, 'first', packet.seat);
      draw(performance.now());
      return canvas.toDataURL('image/jpeg', 0.91).split(',')[1];
    };
  function magnify(factor) {
    if (mode !== 'menu' && !state?.preview) zoom = clamp(zoom * factor, 0.65, 2.4);
  }
  canvas.addEventListener('pointerdown', (e) => {
    if (mode !== 'follow') return;
    drag = [e.clientX, offset];
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', (e) => {
    if (drag) offset = drag[1] - (e.clientX - drag[0]) * 0.008;
  });
  canvas.addEventListener('lostpointercapture', () => {
    drag = null;
  });
  canvas.addEventListener('dblclick', () => {
    offset = 0;
    zoom = 1;
  });
  canvas.addEventListener('wheel', (e) => magnify(Math.exp(-e.deltaY * 0.0015)), { passive: true });
  document.addEventListener('visibilitychange', resetTiming);
  requestAnimationFrame(draw);
  return {
    set,
    magnify,
    quality(value) {
      quality = value;
      scale = 1;
      resetTiming();
    },
  };
}
