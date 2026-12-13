import * as T from './vendor/three/build/three.module.js';
import { surface } from './stadium.js';

const vec = (...args) => new T.Vector3(...args);
const colors = [new T.Color(0x125fda), new T.Color(0xce163c)];
const white = new T.Color(0xffffff);

export async function loadRig() {
  const [rig, bytes] = await Promise.all([
    fetch('go2.json').then((r) => r.json()),
    fetch('go2.bin').then((r) => r.arrayBuffer()),
  ]);
  const shapes = rig.shapes.map(([offset, n, f]) => {
    const geometry = new T.BufferGeometry();
    geometry.setAttribute('position', new T.BufferAttribute(new Float32Array(bytes, offset, n * 3), 3));
    geometry.setIndex(new T.BufferAttribute(new Uint32Array(bytes, offset + n * 12, f * 3), 1));
    geometry.computeVertexNormals();
    return { geometry, count: 0 };
  });
  const materials = {
    team: surface(0xffffff, 0.29, 0.15),
    gray: surface(0xced6df, 0.38, 0.22),
    black: surface(0x232833, 0.54, 0.18),
    metal: surface(0xa4aab1, 0.32, 0.39),
  };
  for (const link of rig.links) {
    if (link.axis) link.axis = vec(...link.axis);
    link.pieces = link.pieces.map(([index, key, pos, [w, x, y, z]]) => {
      const shape = shapes[index];
      shape.team = index === 4 || index === 5 || key === 'white';
      shape.material = materials[shape.team ? 'team' : key];
      shape.count++;
      return {
        shape,
        local: new T.Matrix4()
          .makeRotationFromQuaternion(new T.Quaternion(x, y, z, w))
          .setPosition(...pos),
      };
    });
  }
  return { shapes, links: rig.links };
}

// One draw per distinct Go2 mesh, even when several legs and seats share it.
export function squad(scene, ground, rig, capacity) {
  const bodies = new Map();
  const links = rig.links.map(() => new T.Matrix4());
  const local = new T.Matrix4(),
    world = new T.Matrix4();
  for (const shape of rig.shapes) {
    const batch = new T.InstancedMesh(shape.geometry, shape.material, capacity * shape.count);
    batch.instanceMatrix.setUsage(T.DynamicDrawUsage);
    batch.frustumCulled = false;
    batch.castShadow = batch.receiveShadow = true;
    shape.batch = batch;
    scene.add(batch);
  }
  const marker = new T.Mesh(
    new T.RingGeometry(0.385, 0.402, 64),
    new T.MeshBasicMaterial({ color: 0xd6f98b }),
  );
  scene.add(marker);
  function update(robots, selected, mode, blend) {
    marker.visible = false;
    for (const shape of rig.shapes) shape.batch.count = 0;
    for (const [seat, body] of bodies) {
      if (!robots[seat]) {
        body.shadow.visible = false;
        body.active = false;
      }
    }
    for (const [seat, { q }] of Object.entries(robots)) {
      if (!bodies.has(seat)) {
        const shadow = ground.contact(0.93);
        shadow.material.opacity = 0.37;
        bodies.set(seat, { position: vec(), rotation: new T.Quaternion(), shadow, joints: q.slice(7) });
      }
      const body = bodies.get(seat);
      const { position, rotation, joints, shadow } = body;
      const target = vec(...q.slice(0, 3));
      const t = !body.active || position.distanceTo(target) > 1 ? 1 : blend;
      body.active = true;
      position.lerp(target, t);
      rotation.slerp(new T.Quaternion(q[4], q[5], q[6], q[3]), t);
      const { x, y, z, w } = rotation;
      body.yaw = Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z));
      shadow.visible = true;
      shadow.position.set(position.x, position.y, 0.008);
      shadow.rotation.z = body.yaw;
      if (seat === selected && mode === 'first') continue;
      if (seat === selected && mode !== 'menu') {
        marker.visible = true;
        marker.position.set(position.x, position.y, 0.011);
      }
      const tint = colors[Number(seat.startsWith('red'))];
      for (const [i, link] of rig.links.entries()) {
        if (link.parent < 0) links[i].makeRotationFromQuaternion(rotation).setPosition(position);
        else {
          if (!link.axis) continue;
          const j = link.joint - 7;
          joints[j] += (q[link.joint] - joints[j]) * t;
          local.makeRotationAxis(link.axis, joints[j]).setPosition(...link.pos);
          links[i].multiplyMatrices(links[link.parent], local);
        }
        for (const piece of link.pieces) {
          const { batch, team } = piece.shape;
          batch.setMatrixAt(batch.count, world.multiplyMatrices(links[i], piece.local));
          batch.setColorAt(batch.count++, team ? tint : white);
        }
      }
    }
    for (const { batch } of rig.shapes) {
      batch.instanceMatrix.needsUpdate = true;
      if (batch.instanceColor) batch.instanceColor.needsUpdate = true;
    }
    return bodies.get(selected);
  }
  return update;
}
