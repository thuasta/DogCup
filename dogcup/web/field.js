import * as T from './vendor/three/build/three.module.js';

const blue = 0x1677d2,
  red = 0xd94236;
const box = new T.BoxGeometry();
const matte = (color) => new T.MeshStandardMaterial({ color, roughness: 0.77 });
const white = matte(0xffffff);
const z = new T.Vector3(0, 0, 1);

function piece(group, geometry, material, x, y, h) {
  const mesh = new T.Mesh(geometry, material);
  mesh.position.set(x, y, h);
  group.add(mesh);
  return mesh;
}
function block(group, material, x, y, h, l, w, d) {
  const m = piece(group, box, material, x, y, h);
  m.scale.set(l, w, d);
  return m;
}
function texture(w, h, paint) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  paint(canvas.getContext('2d'), w, h);
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.anisotropy = 2;
  return map;
}

function grass(length, width, goal) {
  return texture(2048, 1536, (ctx, w, h) => {
    ctx.fillStyle = '#38855e';
    ctx.fillRect(0, 0, w, h);
    const sx = w / (length + 3),
      sy = h / (width + 3);
    ctx.save();
    ctx.translate(w / 2, h / 2);
    ctx.scale(sx, sy);
    const x = length / 2,
      y = width / 2;
    for (let i = 0; i < 12; i++) {
      ctx.fillStyle = i % 2 ? '#449868' : '#409164';
      ctx.fillRect(-x + (length * i) / 12, -y, length / 12 + 0.004, width);
    }
    ctx.lineWidth = Math.max(0.04, length / 750);
    ctx.strokeStyle = '#ecf7e9';
    ctx.fillStyle = ctx.strokeStyle;
    ctx.strokeRect(-x, -y, length, width);
    ctx.beginPath();
    ctx.moveTo(0, -y);
    ctx.lineTo(0, y);
    ctx.stroke();
    function circle(a, b, r, fill = false) {
      ctx.beginPath();
      ctx.arc(a, b, r, 0, Math.PI * 2);
      fill ? ctx.fill() : ctx.stroke();
    }
    circle(0, 0, Math.min(width / 6, length / 6, 1.5));
    circle(0, 0, 0.065, true);
    for (const sign of [-1, 1]) {
      const area = Math.min(y * 0.82, goal * 0.8);
      ctx.strokeRect(sign * x, -area, -sign * length * 0.15, area * 2);
      ctx.strokeRect(sign * x, -goal * 0.57, -sign * length * 0.055, goal * 1.14);
      circle(sign * x * 0.79, 0, 0.05, true);
      for (const k of [-1, 1]) {
        ctx.beginPath();
        const start = sign === 1 ? (k === 1 ? Math.PI : Math.PI / 2) : k === 1 ? 1.5 * Math.PI : 0;
        ctx.arc(sign * x, k * y, 0.2, start, start + Math.PI / 2);
        ctx.stroke();
      }
    }
    ctx.restore();
    const pixels = ctx.getImageData(0, 0, w, h);
    let seed = 13;
    for (let i = 0; i < pixels.data.length; i += 4) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const noise = (seed >>> 27) - 16;
      for (let j = 0; j < 3; j++) pixels.data[i + j] += noise;
    }
    ctx.putImageData(pixels, 0, 0);
  });
}

function arena(rules) {
  const { length: L, width: W, goal_width: G, goal_height: H } = rules;
  const group = new T.Group();
  const turf = piece(
    group,
    new T.PlaneGeometry(L + 3, W + 3),
    new T.MeshStandardMaterial({ map: grass(L, W, G), roughness: 1 }),
    0,
    0,
    0,
  );
  turf.receiveShadow = true;
  const concrete = matte(0x647778),
    base = matte(0x203f40),
    sky = matte(0xdce6e4);
  block(group, concrete, 0, 0, -0.07, L + 22, W + 22, 0.1);
  const netMat = new T.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.58 });
  for (const s of [-1, 1]) {
    const x = (s * L) / 2,
      back = x + s * 0.46,
      y = G / 2 + 0.035;
    const paint = matte(s === 1 ? red : blue);
    const net = [];
    const line = (...v) => net.push(...v);
    for (const k of [-1, 1]) {
      block(group, white, x, y * k, H / 2, 0.07, 0.07, H).castShadow = true;
      block(group, paint, x, y * k, 0.12, 0.074, 0.074, 0.24);
      block(group, white, back, y * k, H / 2, 0.025, 0.025, H);
      for (let i = 0; i < 7; i++)
        line(x + ((back - x) * i) / 6, y * k, 0, x + ((back - x) * i) / 6, y * k, H);
      for (let i = 0; i <= 10; i++) line(x, y * k, (H * i) / 10, back, y * k, (H * i) / 10);
    }
    block(group, white, x, 0, H + 0.035, 0.07, G + 0.14, 0.07).castShadow = true;
    block(group, paint, back, 0, H, 0.04, G + 0.1, 0.04);
    for (let i = 0, n = Math.ceil(G / 0.085); i <= n; i++) {
      const a = -y + (2 * y * i) / n;
      line(back, a, 0, back, a, H);
      line(x, a, H, back, a, H);
    }
    for (let i = 0; i <= 10; i++) line(back, -y, (H * i) / 10, back, y, (H * i) / 10);
    for (let i = 0; i <= 6; i++) line(x + ((back - x) * i) / 6, -y, H, x + ((back - x) * i) / 6, y, H);
    const lines = new T.BufferGeometry();
    lines.setAttribute('position', new T.Float32BufferAttribute(net, 3));
    group.add(new T.LineSegments(lines, netMat));
    for (const k of [-1, 1]) {
      block(group, white, x, (k * W) / 2, 0.22, 0.018, 0.018, 0.44);
      block(group, paint, x + s * 0.075, (k * W) / 2, 0.39, 0.15, 0.018, 0.1);
    }
  }
  const seats = [],
    rail = matte(0x9baab0);
  for (let side = 0; side < 4; side++) {
    const wall = new T.Group();
    group.add(wall);
    wall.rotation.z = (side * Math.PI) / 2;
    const span = (side % 2 ? W : L) + 3,
      end = (side % 2 ? L : W) / 2 + 1.5;
    const banner = texture(1536, 128, (ctx, w, h) => {
      ctx.fillStyle = '#18322f';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = 'white';
      ctx.font = 'italic 900 76px "Avenir Next", sans-serif';
      ctx.fillText('DogCup', 68, 91);
      ctx.fillText('Go2', 832, 91);
      for (const a of [560, 1216]) {
        for (let i = 0; i < 4; i++) {
          ctx.fillStyle = i === 3 ? '#e6f4e8' : '#69c399';
          ctx.beginPath();
          const x = a + 40 * i;
          ctx.moveTo(x, 32);
          ctx.lineTo(x + 28, 32);
          ctx.lineTo(x - 4, 96);
          ctx.lineTo(x - 32, 96);
          ctx.fill();
        }
      }
    });
    banner.wrapS = T.RepeatWrapping;
    banner.repeat.x = Math.max(1, Math.round(span / 5));
    const board = piece(
      wall,
      new T.PlaneGeometry(span, 0.38),
      new T.MeshBasicMaterial({ map: banner }),
      0,
      end,
      0.19,
    );
    board.rotation.x = Math.PI / 2;
    block(wall, base, 0, end + 0.06, 0.19, span, 0.09, 0.38);
    for (let j = 0; j < 6; j++) {
      const h = 0.36 + 0.23 * j,
        wide = span + 1.05 * j;
      block(wall, concrete, 0, end + 0.45 + j * 0.49, h - 0.12, wide, 0.5, 0.24);
      for (let i = 0, n = Math.floor(wide / 0.35); i < n; i++) {
        if (i % 13 < 2) continue;
        const a = (i - n / 2) * 0.35;
        const color =
          (i + j * 5) % 7 < 2 ? 0xdce7e3 : side % 2 ? (side === 1 ? blue : red) : a < 0 ? blue : red;
        seats.push({ a, b: end + 0.55 + j * 0.49, h: h + 0.12, rot: wall.rotation.z, color });
      }
    }
    block(wall, base, 0, end + 3.25, 1.05, span + 6, 0.18, 2.1);
    block(wall, sky, 0, end + 3.25, 2.1, span + 6, 0.24, 0.07);
    for (let i = -1; i <= 1; i++) {
      const x = i * span * 0.45;
      block(wall, rail, x, end + 3.25, 2.8, 0.055, 0.055, 1.5);
      block(wall, base, x, end + 3.25, 3.55, 1, 0.16, 0.48);
      for (let j = -2; j <= 2; j++) block(wall, white, x + j * 0.18, end + 3.15, 3.55, 0.14, 0.08, 0.34);
    }
  }
  const bank = new T.InstancedMesh(box, matte(0xffffff), seats.length);
  const transform = new T.Object3D();
  seats.forEach(({ a, b, h, rot, color }, i) => {
    transform.position.set(a, b, h).applyAxisAngle(z, rot);
    transform.scale.set(0.29, 0.22, 0.27);
    transform.rotation.z = rot;
    transform.updateMatrix();
    bank.setMatrixAt(i, transform.matrix);
    bank.setColorAt(i, new T.Color(color));
  });
  group.add(bank);
  return group;
}

function release(group) {
  group.traverse((m) => {
    if (m.geometry && m.geometry !== box) m.geometry.dispose();
    if (m.material && m.material !== white) {
      m.material.map?.dispose();
      m.material.dispose();
    }
    if (m.isInstancedMesh) m.dispose();
  });
  group.removeFromParent();
}

function quat(q) {
  return new T.Quaternion(q[1], q[2], q[3], q[0]);
}
const kit = [blue, red].map((tint) => ({
  white: matte(tint),
  gray: matte(0xc9d3d9),
  black: matte(0x20262d),
  metal: matte(0x72808b),
  team: matte(tint),
  ring: new T.MeshBasicMaterial({ color: tint }),
}));
function robot(rig, team) {
  const root = new T.Group(),
    parts = [],
    cloth = kit[team];
  for (const link of rig.links) {
    const bone = new T.Group();
    if (link.parent < 0) root.add(bone);
    else {
      parts[link.parent].add(bone);
      bone.position.fromArray(link.pos);
    }
    parts.push(bone);
    for (const [shape, mat, pos, q] of link.pieces) {
      const geometry = rig.geometry[shape];
      const skin = shape === 4 || shape === 5 ? cloth.team : cloth[mat];
      const mesh = piece(bone, geometry, skin, ...pos);
      mesh.quaternion.copy(quat(q));
      mesh.castShadow = true;
    }
    if (link.axis) bone.userData.axis = new T.Vector3(...link.axis);
  }
  const ring = piece(root, new T.RingGeometry(0.395, 0.42, 56), cloth.ring, 0, 0, 0);
  const pointer = piece(root, new T.ConeGeometry(0.058, 0.13, 3), cloth.ring, 0, 0, 0);
  pointer.rotation.z = -Math.PI / 2;
  const angles = [],
    target = new T.Vector3(),
    rotation = new T.Quaternion();
  let fresh = true,
    yaw = 0;
  return {
    root,
    get yaw() {
      return yaw;
    },
    pose(q, selected, snap = false) {
      root.visible = !!q;
      if (!q) {
        fresh = true;
        return;
      }
      target.fromArray(q);
      rotation.copy(quat(q.slice(3, 7)));
      yaw = Math.atan2(2 * (q[3] * q[6] + q[4] * q[5]), 1 - 2 * (q[5] ** 2 + q[6] ** 2));
      ring.visible = pointer.visible = selected;
      for (let i = 1; i < parts.length; i++) angles[i] = q[rig.links[i].joint];
      if (fresh || snap || target.distanceTo(root.position) > 1) {
        root.position.copy(target);
        parts[0].quaternion.copy(rotation);
        for (let i = 1; i < parts.length; i++) parts[i].userData.angle = angles[i];
      }
      fresh = false;
    },
    animate(t) {
      if (!root.visible) return;
      root.position.lerp(target, t);
      parts[0].quaternion.slerp(rotation, t);
      ring.position.z = 0.008 - root.position.z;
      pointer.position.set(0.48 * Math.cos(yaw), 0.48 * Math.sin(yaw), 0.018 - root.position.z);
      pointer.rotation.z = yaw - Math.PI / 2;
      for (let i = 1; i < parts.length; i++) {
        const bone = parts[i],
          p = bone.userData;
        if (!p.axis) continue;
        p.angle += (angles[i] - p.angle) * t;
        bone.quaternion.setFromAxisAngle(p.axis, p.angle);
      }
    },
  };
}

export async function field(canvas) {
  const gl = canvas.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) throw new Error('需要 WebGL 2');
  const debug = gl.getExtension('WEBGL_debug_renderer_info');
  const software =
    debug && /swiftshader|llvmpipe|software/i.test(gl.getParameter(debug.UNMASKED_RENDERER_WEBGL));
  const renderer = new T.WebGLRenderer({ canvas, context: gl });
  renderer.setPixelRatio(software ? 0.65 : Math.min(1.7, devicePixelRatio));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = software ? T.BasicShadowMap : T.PCFShadowMap;
  const scene = new T.Scene(),
    camera = new T.PerspectiveCamera(51, 1, 0.025, 500);
  camera.up.copy(z);
  scene.background = new T.Color(0xbce3f1);
  scene.fog = new T.Fog(0xc8e2ec, 12, 60);
  scene.add(new T.HemisphereLight(0xebfaff, 0xd8dfcd, 1.85));
  const sun = new T.DirectionalLight(0xfff1d8, 2.24);
  sun.position.set(3, -4, 8);
  sun.castShadow = true;
  const shadowSize = software ? 512 : 1536;
  sun.shadow.mapSize.set(shadowSize, shadowSize);
  sun.shadow.normalBias = 0.008;
  scene.add(sun, sun.target);
  const [rig, bytes, map] = await Promise.all([
    fetch('go2.json').then((r) => r.json()),
    fetch('go2.bin').then((r) => r.arrayBuffer()),
    new T.TextureLoader().loadAsync('football.png'),
  ]);
  rig.geometry = rig.shapes.map(([offset, n, f]) => {
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.BufferAttribute(new Float32Array(bytes, offset, n * 3), 3));
    g.setIndex(new T.BufferAttribute(new Uint32Array(bytes, offset + n * 12, f * 3), 1));
    g.computeVertexNormals();
    return g;
  });
  map.colorSpace = T.SRGBColorSpace;
  const ball = piece(
    scene,
    new T.SphereGeometry(0.11, 32, 20),
    new T.MeshStandardMaterial({ map }),
    0,
    0,
    0.11,
  );
  ball.castShadow = true;
  const ballPos = new T.Vector3(),
    ballRot = new T.Quaternion();
  let ground = null,
    sizeKey = '',
    rules = null,
    view = 'follow',
    seat = '',
    snap = true,
    offset = 0,
    zoom = 1;
  const models = new Map(),
    eye = new T.Vector3(),
    look = new T.Vector3(),
    aim = new T.Vector3();
  const resize = new ResizeObserver(() => {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    snap = true;
  });
  resize.observe(canvas);
  function set(state, mode, selected, preview) {
    rules = state.rules;
    if (mode !== view || seat !== selected) {
      offset = 0;
      zoom = 1;
      snap = true;
    }
    view = mode;
    seat = selected;
    const key = [rules.length, rules.width].join();
    if (key !== sizeKey) {
      sizeKey = key;
      if (ground) release(ground);
      ground = arena(rules);
      scene.add(ground);
      snap = true;
      const radius = Math.max(6, rules.length * 0.6, rules.width * 0.6);
      Object.assign(sun.shadow.camera, {
        left: -radius,
        right: radius,
        top: radius,
        bottom: -radius,
        far: radius * 4,
      });
      sun.shadow.camera.updateProjectionMatrix();
      sun.position.set(0.45 * radius, -0.75 * radius, 1.2 * radius);
    }
    const current = state.robots ?? {};
    for (const k of Object.keys(current)) {
      if (models.has(k)) continue;
      const dog = robot(rig, k.startsWith('blue') ? 0 : 1);
      models.set(k, dog);
      scene.add(dog.root);
    }
    for (const [k, dog] of models) dog.pose(current[k]?.q, k === seat, preview);
    ball.visible = !!state.ball;
    if (ball.visible) {
      ballPos.fromArray(state.ball.q);
      ballRot.copy(quat(state.ball.q.slice(3, 7)));
      if (preview || ball.position.distanceTo(ballPos) > 1) ball.position.copy(ballPos);
    }
  }
  let last = 0,
    drag = null;
  function draw(now) {
    requestAnimationFrame(draw);
    if (!rules || canvas.hidden || document.hidden) return;
    const dt = Math.min(0.1, (now - last) * 0.001);
    last = now;
    const t = 1 - Math.exp(-dt * 39);
    for (const dog of models.values()) dog.animate(t);
    ball.position.lerp(ballPos, t);
    ball.quaternion.slerp(ballRot, t);
    const dog = models.get(seat);
    if (view === 'top' || !dog?.root.visible) {
      const h = Math.max(rules.width * 1.34, ((rules.length + 1.1) * 1.22) / camera.aspect);
      eye.set(0, -h * 0.18, h);
      look.set(0, 0, 0);
    } else {
      const a = dog.yaw + offset,
        p = dog.root.position;
      const f = new T.Vector3(Math.cos(a), Math.sin(a), 0);
      const gap = zoom * (camera.aspect < 1 ? 2.04 : 1.64);
      eye.copy(p).addScaledVector(f, -gap);
      eye.z = 0.28 + 0.63 * gap;
      look.copy(p).addScaledVector(f, 0.96);
      look.z = 0.1;
    }
    const blend = snap ? 1 : 1 - Math.exp(-dt * 11);
    camera.position.lerp(eye, blend);
    aim.lerp(look, blend);
    camera.lookAt(aim);
    snap = false;
    const distance = Math.max(12, rules.length * 1.2, rules.width * 1.2, camera.position.z * 1.1);
    scene.fog.near = distance;
    scene.fog.far = distance * 3.5;
    if (camera.far < scene.fog.far) {
      camera.far = scene.fog.far;
      camera.updateProjectionMatrix();
    }
    renderer.render(scene, camera);
  }
  canvas.addEventListener('pointerdown', (e) => {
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
  canvas.addEventListener(
    'wheel',
    (e) => {
      zoom = T.MathUtils.clamp(zoom + e.deltaY * 0.0015, 0.65, 3);
    },
    { passive: true },
  );
  requestAnimationFrame(draw);
  return {
    set,
    recenter() {
      offset = 0;
      zoom = 1;
    },
  };
}
