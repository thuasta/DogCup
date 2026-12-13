// Adapted from robocup_mujoco/workbench/ui/stadium.js for variable-size Go2 matches.
import * as T from './vendor/three/build/three.module.js';

const paint = (color) => new T.MeshBasicMaterial({ color });
export function surface(color, roughness, metalness = 0) {
  const mat = new T.MeshStandardMaterial({ color, roughness, metalness });
  // Medium-high contrast after AgX, before converting linear output to sRGB.
  mat.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <tonemapping_fragment>',
      `
      #include <tonemapping_fragment>
      vec3 rgb = pow(max(gl_FragColor.rgb, vec3(0.0)), vec3(1.19)) * 1.12;
      gl_FragColor.rgb = max(mix(vec3(dot(rgb, vec3(.2126,.7152,.0722))), rgb, 1.14), vec3(0.));
    `,
    );
  };
  return mat;
}
function canvasMap(width, height, draw) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  draw(canvas.getContext('2d'));
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.wrapS = map.wrapT = T.RepeatWrapping;
  map.anisotropy = 4;
  return map;
}

// A low-resolution irradiance grid gives the two touchlines different exposure.
// The paint and grass sample the same world-space falloff, independent of the camera.
function fieldPlane(w, h, L, W) {
  const geo = new T.PlaneGeometry(w, h, 72, 44);
  const pos = geo.attributes.position;
  const colors = [];
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i) / L,
      y = pos.getY(i) / W;
    const pool = (u, v) => Math.exp(-3.2 * (u * u + v * v));
    const lux =
      0.68 +
      0.48 * pool(x + 0.5, y + 0.21) +
      0.65 * pool(x - 0.48, y - 0.03) +
      0.23 * pool(x + 0.09, y - 0.42) -
      0.29 * T.MathUtils.smoothstep(y + 0.21 * x, 0.38, 0.99) -
      0.24 * T.MathUtils.smoothstep(Math.max(Math.abs(x), Math.abs(y)), 0.84, 1.13);
    colors.push(lux * 0.94, lux, lux * 1.03);
  }
  geo.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
  return geo;
}

function mesh(parent, geometry, material, x = 0, y = 0, z = 0) {
  const m = new T.Mesh(geometry, material);
  m.position.set(x, y, z);
  parent.add(m);
  return m;
}

// Match the five rows and seat pattern in scripts/generate_pitch_art.py.
// The long sides fill the corners; the short sides stop at the adjoining step.
function terrace(edge, length, geometry, material, overlap) {
  const deep = 0x104456,
    teal = 0x237787,
    lime = 0xbdda62,
    white = 0xd5e2de;
  const seats = [deep, deep, teal, teal, white, teal, deep, deep, lime, teal, teal];
  const group = new T.Group(),
    pieces = [];
  const box = (color, x, y, z, w, d, h, tilt = 0) => {
    const transform = new T.Matrix4().makeRotationX(tilt).scale(new T.Vector3(w, d, h));
    pieces.push([transform.setPosition(x, edge + y, z), new T.Color(color)]);
  };
  const strip = (color, y, z, d, h) => box(color, 0, y, z, length + 2 * y + overlap * d, d, h);
  function batch(layer) {
    const bank = new T.InstancedMesh(geometry, material, pieces.length);
    pieces.forEach(([matrix, color], i) => {
      bank.setMatrixAt(i, matrix);
      bank.setColorAt(i, color);
    });
    bank.layers.set(layer);
    group.add(bank);
    pieces.length = 0;
  }
  strip(0x43535f, -0.3, -0.042, 0.64, 0.07);
  strip(0x092638, 0.05, 0.17, 0.1, 0.42);
  strip(lime, 0.05, 0.39, 0.11, 0.02);
  const panels = Math.round(length),
    w = length / panels;
  for (let i = 0; i < panels; i++) {
    box(i % 2 ? deep : teal, (i + 0.5) * w - length / 2, -0.01, 0.19, w - 0.08, 0.03, 0.28);
  }
  batch(0); // Keep pitch-side boards in the sharp foreground.

  strip(0x082c38, 3.22, 1.38, 0.14, 2.76);
  strip(teal, 3.14, 2.32, 0.04, 0.09);
  strip(white, 3.2, 2.78, 0.31, 0.06);
  for (let row = 0; row < 5; row++) {
    const y = 0.41 + row * 0.61,
      z = 0.19 + row * 0.3;
    strip(0x66747e, y, z - 0.16, 0.61, 0.32);
    strip(0x17252f, y - 0.31, z - 0.05, 0.02, 0.044);
    const columns = Math.floor((length + 2 * y - 0.61) / (2 * 0.51));
    for (let column = -columns; column < columns; column++) {
      const i = ((column % 16) + 16) % 16;
      if (i === 7 || i === 8) continue;
      const x = (column + 0.5) * 0.51;
      const color = seats[(i + row) % seats.length];
      box(color, x, y, z + 0.054, 0.425, 0.37, 0.092);
      box(color, x, y + 0.165, z + 0.207, 0.425, 0.058, 0.24, -0.15);
    }
  }
  batch(STANDS);
  return group;
}

const STANDS = 1;

// Keep the playable scene out of the blur kernel, even through the goal net.
function standFocus(world) {
  const sky = world.background;
  const target = new T.WebGLRenderTarget(1, 1, {
    depthTexture: new T.DepthTexture(1, 1),
    colorSpace: T.SRGBColorSpace,
  });
  const backdrop = mesh(
    world,
    new T.PlaneGeometry(2, 2),
    new T.ShaderMaterial({
      depthWrite: false,
      uniforms: {
        stands: { value: target.texture },
        depthMap: { value: target.depthTexture },
        sky: { value: sky },
      },
      vertexShader: `
      varying vec2 coords, clip;
      varying vec3 viewRay;
      void main() {
        coords = uv;
        clip = vec2(projectionMatrix[2][2], projectionMatrix[3][2]);
        viewRay = vec3(position.xy / vec2(projectionMatrix[0][0], projectionMatrix[1][1]), -1.);
        gl_Position = vec4(position.xy, 1., 1.);
      }`,
      fragmentShader: `
      uniform sampler2D stands, depthMap;
      uniform vec3 sky;
      varying vec2 coords, clip;
      varying vec3 viewRay;
      void main() {
        // Radial distance, not just view Z: the eye lens covers a very wide arc.
        float depth = texture2D(depthMap, coords).r;
        float range = length(viewRay) * clip.y / (2. * depth - 1. + clip.x);
        vec2 size = vec2(textureSize(stands, 0));
        // Pair adjacent Gaussian weights with bilinear filtering: 5x5 at native
        // resolution in nine reads, without stretching coarse mip levels.
        float sigma = clamp(size.y * mix(.0006, .00115, smoothstep(6., 25., range)), .5, 1.25);
        vec2 weights = exp(-vec2(1., 4.) / (2. * sigma * sigma));
        float pair = weights.x + weights.y;
        vec2 stepUV = (1. + weights.y / pair) / size;
        float center = 1. / (1. + 2. * pair);
        float side = pair * center;
        vec4 color = vec4(0.);
        for (int i = -1; i <= 1; i++) for (int j = -1; j <= 1; j++) {
          float weight = (i == 0 ? center : side) * (j == 0 ? center : side);
          color += weight * texture2D(stands, coords + vec2(i, j) * stepUV);
        }
        gl_FragColor = vec4(color.rgb / max(color.a, .0001), 1.);
        #include <tonemapping_fragment>
        // The main scene clears to sky without tone mapping.
        gl_FragColor.rgb = mix(sky, gl_FragColor.rgb, color.a);
        #include <colorspace_fragment>
      }`,
    }),
  );
  backdrop.frustumCulled = false;
  backdrop.renderOrder = 100; // Only shade pixels left uncovered by opaque field geometry.
  backdrop.visible = false;
  return {
    prepare(renderer, camera, enabled) {
      if (!enabled) {
        backdrop.visible = false;
        camera.layers.enable(STANDS);
        return;
      }
      const { width, height } = renderer.domElement;
      target.setSize(width, height);
      const shadows = renderer.shadowMap.enabled;
      const alpha = renderer.getClearAlpha();
      camera.layers.set(STANDS);
      renderer.shadowMap.enabled = false;
      world.background = null;
      renderer.setClearAlpha(0);
      try {
        renderer.setRenderTarget(target);
        renderer.render(world, camera);
      } finally {
        renderer.setRenderTarget(null);
        renderer.setClearAlpha(alpha);
        world.background = sky;
        renderer.shadowMap.enabled = shadows;
        camera.layers.set(0);
      }
      backdrop.visible = true;
    },
    dispose: () => target.dispose(),
  };
}

function stands(world, L, W, gap) {
  const sides = [],
    geometry = new T.BoxGeometry();
  // Shade the bottom of each riser and the inside corner of the seat, even
  // without shadow maps. All four banks share this geometry.
  const pos = geometry.attributes.position,
    colors = [];
  for (let i = 0; i < pos.count; i++) {
    const light = pos.getZ(i) < 0 ? 0.32 : pos.getY(i) > 0 ? 0.58 : 1;
    colors.push(light, light, light);
  }
  geometry.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
  const material = new T.MeshLambertMaterial({ vertexColors: true });
  for (let i = 0; i < 4; i++) {
    const edge = (i % 2 ? L : W) + gap,
      length = ((i % 2 ? W : L) + gap) * 2;
    const block = terrace(edge, length, geometry, material, i % 2 ? -1 : 1);
    world.add(block);
    block.rotation.z = (i * Math.PI) / 2;
    sides.push({ block, edge, normal: new T.Vector3(0, 1, 0).applyQuaternion(block.quaternion) });
  }
  return (position) => {
    for (const { block, edge, normal } of sides) block.visible = position.dot(normal) < edge;
  };
}

function daylight(world, scale) {
  const dome = new T.SphereGeometry(120 * scale, 32, 18, 0, 2 * Math.PI, 0, Math.PI / 2);
  dome.rotateX(Math.PI / 2);
  const pos = dome.attributes.position,
    colors = [];
  const horizon = new T.Color(0xd9f3ff),
    zenith = new T.Color(0x347fc1);
  for (let i = 0; i < pos.count; i++) {
    const elevation = Math.max(0, pos.getZ(i) / dome.parameters.radius);
    const light = horizon.clone().lerp(zenith, 1 - Math.exp(-3.6 * elevation));
    colors.push(light.r, light.g, light.b);
  }
  dome.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
  mesh(
    world,
    dome,
    new T.MeshBasicMaterial({ vertexColors: true, side: T.BackSide, fog: false }),
  ).layers.set(STANDS);
}

export function makeStadium(world, field, textures) {
  const L = field.length / 2,
    W = field.width / 2;
  const scale = Math.max(1, L / 11, W / 11),
    border = 1.5;
  world.background = new T.Color(0xaccfdf);
  daylight(world, scale);
  world.fog = new T.FogExp2(0x90afbc, 0.008 / scale);
  const sky = new T.HemisphereLight(0xdcecff, 0xcedfdf, 1.6);
  sky.position.set(0, 0, 1);
  world.add(sky);
  const sun = new T.DirectionalLight(0xfff4e7, 3.8);
  sun.position.set(6, -7, 14).multiplyScalar(scale);
  sun.castShadow = true;
  const span = Math.hypot(L, W) + 2;
  Object.assign(sun.shadow.camera, {
    left: -span,
    right: span,
    top: span,
    bottom: -span,
    near: 0.1,
    far: 45 * scale,
  });
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -0.00024;
  sun.shadow.normalBias = 0.006;
  sun.shadow.radius = 1;
  world.add(sun);
  const rim = new T.DirectionalLight(0xd7eaff, 0.72);
  rim.position.set(-2, 3, 3.6);
  world.add(rim);
  for (const light of [sky, sun, rim]) light.layers.enable(STANDS);
  mesh(
    world,
    new T.PlaneGeometry(250 * scale, 250 * scale),
    paint(scale > 1 ? 0x273c40 : 0x485860),
    0,
    0,
    -0.04,
  ).layers.set(STANDS);
  const grass = textures.turf.clone();
  grass.repeat.set((L + border) * 0.875, (W + border) * 0.875);
  const turf = surface(0xd1f2e8, 1);
  turf.map = grass;
  turf.vertexColors = true;
  mesh(world, fieldPlane(2 * (L + border), 2 * (W + border), L, W), turf).receiveShadow = true;
  const marks = canvasMap(2048, 1280, (c) => {
    const a = L + 0.2,
      b = W + 0.2;
    c.translate(1024, 640);
    c.scale(1024 / a, 640 / b);
    c.strokeStyle = '#fafbea';
    c.lineWidth = Math.max(0.04, L / 350);
    c.strokeRect(-L, -W, L * 2, W * 2);
    c.beginPath();
    c.moveTo(0, -W);
    c.lineTo(0, W);
    c.stroke();
    c.beginPath();
    c.arc(0, 0, Math.min(L / 3, W / 3, 1.5), 0, Math.PI * 2);
    c.stroke();
    const cross = (x) => {
      const r = Math.min(0.12, L * 0.02);
      c.beginPath();
      c.moveTo(x - r, 0);
      c.lineTo(x + r, 0);
      c.moveTo(x, -r);
      c.lineTo(x, r);
      c.stroke();
    };
    cross(0);
    for (const s of [-1, 1]) {
      cross(s * L * 0.79);
      const area = Math.min(0.82 * W, 0.8 * field.goal_width);
      c.strokeRect(s * L, -area, -s * L * 0.3, 2 * area);
      c.strokeRect(s * L, -0.57 * field.goal_width, -s * L * 0.11, 1.14 * field.goal_width);
      for (const t of [-1, 1]) {
        c.save();
        c.scale(s, t);
        c.beginPath();
        c.arc(L, W, Math.min(0.2, 0.1 * W), Math.PI, 1.5 * Math.PI);
        c.stroke();
        c.restore();
      }
    }
  });
  const lines = surface(0xeaf5ec, 0.94);
  Object.assign(lines, { map: marks, transparent: true, depthWrite: false, vertexColors: true });
  mesh(world, fieldPlane(2 * L + 0.4, 2 * W + 0.4, L, W), lines, 0, 0, 0.003).receiveShadow = true;
  const white = surface(0xf9faff, 0.4, 0.12);
  const r = 0.035,
    H = field.goal_height + r,
    G = field.goal_width / 2 + r;
  const net = canvasMap(64, 64, (c) => {
    c.fillStyle = '#ffffff';
    c.fillRect(0, 0, 3, 64);
    c.fillRect(0, 0, 64, 3);
  });
  for (const s of [-1, 1]) {
    const x = L * s,
      d = 0.46 * s;
    for (const t of [-1, 1]) {
      const post = mesh(world, new T.CylinderGeometry(r, r, H, 12), white, x, t * G, H / 2);
      post.rotation.x = Math.PI / 2;
      post.castShadow = true;
      mesh(world, new T.BoxGeometry(Math.abs(d), r, r), white, x + d / 2, t * G, H);
    }
    mesh(world, new T.CylinderGeometry(r, r, 2 * G + r * 2, 12), white, x, 0, H).castShadow = true;
    function grid(w, h, X, Y, Z, rx, ry) {
      const map = net.clone();
      map.repeat.set(w / 0.09, h / 0.09);
      const mat = new T.MeshBasicMaterial({
        map,
        side: T.DoubleSide,
        transparent: true,
        opacity: 0.8,
        depthWrite: false,
      });
      mesh(world, new T.PlaneGeometry(w, h), mat, X, Y, Z).rotation.set(rx, ry, 0);
    }
    grid(H, 2 * G, x + d, 0, H / 2, 0, Math.PI / 2);
    grid(Math.abs(d), 2 * G, x + d / 2, 0, H, 0, 0);
    for (const t of [-1, 1]) grid(Math.abs(d), H, x + d / 2, t * G, H / 2, Math.PI / 2, 0);
  }
  const updateStands = stands(world, L, W, border + 0.6);
  const radius = 0.11;
  const ballMaterial = surface(0xffffff, 0.58);
  ballMaterial.map = textures.football.clone();
  const ball = mesh(world, new T.SphereGeometry(radius, 48, 32), ballMaterial);
  ball.castShadow = ball.receiveShadow = true;
  const shadow = canvasMap(64, 64, (c) => {
    const g = c.createRadialGradient(32, 32, 1, 32, 32, 32);
    g.addColorStop(0, '#021211b5');
    g.addColorStop(1, '#02121100');
    c.fillStyle = g;
    c.fillRect(0, 0, 64, 64);
  });
  const contact = (size) =>
    mesh(
      world,
      new T.PlaneGeometry(size, size * 0.78),
      new T.MeshBasicMaterial({ map: shadow, transparent: true, depthWrite: false }),
    );
  return { ball, contact, updateStands, focus: standFocus(world), ballShadow: contact(radius * 3.4) };
}
