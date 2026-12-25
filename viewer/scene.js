import * as T from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

export function unpack(data, Type = Uint8Array) {
  const raw = atob(data);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Type(bytes.buffer);
}

export async function decode(id) {
  const tag = document.getElementById(id);
  if (!tag.textContent.trim()) return null;
  const bytes = unpack(tag.textContent);
  tag.remove();
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).json();
}

function style(color, roughness = 0.56, metalness = 0.05, extra = {}) {
  return new T.MeshStandardMaterial({ color, roughness, metalness, ...extra });
}

function place(parent, geometry, material, xyz = [0, 0, 0], shadow = true) {
  const object = new T.Mesh(geometry, material);
  object.position.fromArray(xyz);
  object.castShadow = shadow;
  object.receiveShadow = true;
  parent.add(object);
  return object;
}

const rounded = (x, y, z, r = 0.002) => new RoundedBoxGeometry(x, y, z, 2, r);
function cylinder(r, h, n = 48) {
  return new T.CylinderGeometry(r, r, h, n).rotateX(Math.PI / 2);
}

function texture(width, height, draw) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  draw(canvas.getContext('2d'), width, height);
  const result = new T.CanvasTexture(canvas);
  result.colorSpace = T.SRGBColorSpace;
  result.anisotropy = 8;
  return result;
}

function ambient() {
  return texture(128, 128, (ctx) => {
    const shadow = ctx.createRadialGradient(64, 64, 6, 64, 64, 64);
    shadow.addColorStop(0, 'rgba(5,13,20,1)');
    shadow.addColorStop(0.48, 'rgba(5,13,20,.67)');
    shadow.addColorStop(1, 'rgba(5,13,20,0)');
    ctx.fillStyle = shadow;
    ctx.fillRect(0, 0, 128, 128);
  });
}

function shade(parent, map, x, y, z, w, h, opacity) {
  const g = new T.PlaneGeometry(w, h);
  const m = new T.MeshBasicMaterial({ map, transparent: true, opacity, depthWrite: false });
  const p = place(parent, g, m, [x, y, z], false);
  p.receiveShadow = false;
  return p;
}

function matSurface() {
  // A scale, a registration grid and corner marks on the actual 960 × 800 mm bench.
  return texture(2304, 1920, (ctx, w, h) => {
    ctx.fillStyle = '#435361';
    ctx.fillRect(0, 0, w, h);
    ctx.lineWidth = 1;
    for (let k = -8; k <= 16; k++) {
      const x = (0.16 + k * 0.05) * 2400,
        y = (0.4 + k * 0.05) * 2400;
      ctx.strokeStyle = k % 2 === 0 ? '#ffffff1c' : '#ffffff10';
      ctx.beginPath();
      ctx.moveTo(x, 45);
      ctx.lineTo(x, h - 45);
      ctx.moveTo(45, y);
      ctx.lineTo(w - 45, y);
      ctx.stroke();
    }
    ctx.strokeStyle = '#fff4';
    ctx.strokeRect(44, 44, w - 88, h - 88);
    ctx.fillStyle = '#cad9e39c';
    for (let i = 0; i <= 90; i++) {
      const depth = i % 5 === 0 ? 20 : 9;
      ctx.fillRect(72 + 24 * i, h - 44, 2, depth);
      ctx.fillRect(72 + 24 * i, 44 - depth, 2, depth);
    }
    for (const x of [98, w - 98])
      for (const y of [98, h - 98]) {
        ctx.fillStyle = '#fff9';
        ctx.fillRect(x - 22, y - 2, 44, 4);
        ctx.fillRect(x - 2, y - 22, 4, 44);
      }
  });
}

function bench(parent, ao) {
  const aluminum = style(0xaeb8c1, 0.32, 0.52);
  const rubber = style(0x283038, 0.72);
  const inset = style(0x4d5965, 0.42, 0.5);
  place(parent, rounded(0.96, 0.8, 0.048, 0.008), aluminum, [0.32, 0, -0.032]);
  const mat = rounded(0.958, 0.798, 0.009, 0.0035);
  // RoundedBox uses separate UVs per side, with the top face in XY.
  place(parent, mat, style(0xffffff, 0.81, 0, { map: matSurface() }), [0.32, 0, -0.0045]);
  for (const s of [-1, 1]) {
    place(parent, rounded(0.945, 0.001, 0.008, 0.0003), inset, [0.32, s * 0.4, -0.03]);
    place(parent, rounded(0.001, 0.785, 0.008, 0.0003), inset, [0.32 + 0.48 * s, 0, -0.03]);
    for (const k of [-1, 1]) {
      const x = 0.32 + s * 0.435,
        y = k * 0.355;
      place(parent, cylinder(0.022, 0.02), rubber, [x, y, -0.065]);
      place(parent, cylinder(0.005, 0.001, 16), inset, [0.32 + 0.47 * s, 0.388 * k, 0.0002]);
      place(parent, cylinder(0.002, 0.001, 6), rubber, [0.32 + 0.47 * s, 0.388 * k, 0.0008]);
      shade(parent, ao, x, y, -0.0746, 0.13, 0.13, 0.42);
    }
  }
  // The neutral studio plinth is a display aid. Parts remain free to fall off the table.
  shade(parent, ao, 0.32, 0, -0.0744, 1.75, 1.43, 0.38);
  const panel = texture(768, 104, (ctx) => {
    ctx.fillStyle = '#242a32';
    ctx.fillRect(0, 0, 768, 104);
    ctx.fillStyle = '#ff5c2b';
    ctx.fillRect(28, 24, 12, 56);
    ctx.fillStyle = 'white';
    ctx.font = 'bold 61px Arial';
    ctx.fillText('ARC', 64, 74);
    ctx.fillStyle = '#d7dfe4';
    ctx.font = '36px monospace';
    ctx.fillText('P L A Y G R O U N D', 290, 65);
  });
  const plaque = place(
    parent,
    new T.PlaneGeometry(0.158, 0.0214),
    new T.MeshBasicMaterial({ map: panel }),
    [0.01, -0.4008, -0.031],
    false,
  );
  plaque.rotation.x = Math.PI / 2;
}

const paints = {
  white: 0xf7f8fa,
  off_white: 0xb7c5cf,
  black: 0x273039,
  light_blue: 0x009bdd,
  green: 0x0ed8ad,
};
function pandaBody(parent, parts) {
  for (const part of parts) {
    const geo = new T.BufferGeometry();
    const xyz = new Float32Array(unpack(part.position, Int16Array));
    for (let i = 0; i < xyz.length; i++) xyz[i] /= part.scale;
    geo.setAttribute('position', new T.BufferAttribute(xyz, 3));
    geo.setAttribute('normal', new T.BufferAttribute(unpack(part.normal, Int8Array), 3, true));
    geo.setIndex(new T.BufferAttribute(unpack(part.index, Uint16Array), 1));
    const material = style(paints[part.material], 0.34, part.material === 'white' ? 0.12 : 0.27);
    place(parent, geo, material);
  }
}

function geometry(geom, model) {
  const [x, y, z] = geom.size;
  switch (geom.type) {
    case 'box':
      return Math.min(x, y, z) < 0.0008
        ? new T.BoxGeometry(2 * x, 2 * y, 2 * z)
        : rounded(x * 2, y * 2, z * 2, Math.min(x * 0.16, y * 0.16, z * 0.16, 0.003));
    case 'cylinder':
      return cylinder(x, y * 2, 64);
    case 'capsule':
      return new T.CapsuleGeometry(x, y * 2, 10, 28).rotateX(Math.PI / 2);
    case 'sphere':
      return new T.SphereGeometry(x, 32, 20);
    case 'ellipsoid':
      return new T.SphereGeometry(1, 32, 20).scale(x, y, z);
    case 'plane':
      return new T.PlaneGeometry(x * 2 || 8, y * 2 || 8);
    case 'mesh': {
      const data = model.meshes[geom.mesh];
      const out = new T.BufferGeometry();
      out.setAttribute('position', new T.Float32BufferAttribute(data.v, 3));
      out.setIndex(data.f);
      out.computeVertexNormals();
      return out;
    }
  }
}

function transform(mesh, geom) {
  mesh.position.fromArray(geom.pos);
  const [w, x, y, z] = geom.quat;
  mesh.quaternion.set(x, y, z, w);
}

function dispose(scene) {
  const materials = new Set();
  scene.traverse((obj) => {
    obj.geometry?.dispose();
    if (obj.material) materials.add(obj.material);
  });
  for (const m of materials) {
    m.map?.dispose();
    m.dispose();
  }
  scene.clear();
}

export class Stage {
  constructor(canvas, panda, safe) {
    this.canvas = canvas;
    this.safe = safe;
    this.panda = panda;
    this.scene = new T.Scene();
    const scene = this.scene;
    this.renderer = new T.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
    });
    const renderer = this.renderer;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = T.PCFShadowMap;
    this.camera = new T.PerspectiveCamera(33, 1, 0.008, 50);
    this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.minDistance = 0.14;
    this.controls.maxDistance = 6;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.addEventListener('change', () => {
      this.dirty = true;
    });
    const sun = new T.DirectionalLight(0xfff8ee, 1.9);
    sun.position.set(-0.2, -1.3, 2.1);
    sun.target.position.set(0.25, 0, 0.16);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, {
      left: -0.92,
      right: 0.92,
      top: 0.92,
      bottom: -0.92,
      near: 0.1,
      far: 4,
    });
    sun.shadow.radius = 3.8;
    sun.shadow.bias = -0.00019;
    sun.shadow.normalBias = 0.00065;
    const sky = new T.HemisphereLight(0xf5f9ff, 0xd4dae1, 1.43);
    sky.position.set(0, 0, 2);
    const rim = new T.DirectionalLight(0xdcecff, 1.05);
    rim.position.set(0.8, 1, 0.85);
    scene.add(sun, sun.target, sky, rim);
    place(
      scene,
      new T.PlaneGeometry(60, 60),
      new T.ShadowMaterial({ opacity: 0.045 }),
      [0, 0, -0.075],
      false,
    );
    this.group = new T.Group();
    scene.add(this.group);
    this.trace = false;
    this.active = '';
    const observer = new ResizeObserver(() => this.size());
    observer.observe(canvas);
    observer.observe(safe);
    this.home();
  }

  home() {
    const height = Math.max(this.canvas.clientHeight, 1);
    const compact = height < 440;
    // Keep a low installation in frame after the arm has been removed.
    const model = this.loaded?.model;
    const tabletop =
      model &&
      !Object.values(model.devices).includes('arm') &&
      model.geoms.some((g) => g.name === 'bench');
    this.controls.target.set(0.268, 0, tabletop ? 0.06 : compact ? 0.24 : 0.204);
    const aspect = Math.max(this.safe.clientWidth, 1) / height;
    const distance = Math.max(compact ? 2.9 : 2.55, 2.34 / aspect);
    this.camera.position
      .copy(this.controls.target)
      .add(new T.Vector3(0.74, -1.54, 1.15).normalize().multiplyScalar(distance));
    this.controls.update();
    this.pristine = true;
    this.dirty = true;
  }

  size() {
    if (this.pristine) this.home();
    this.dirty = true;
  }

  setCamera(name = '') {
    this.active = this.cameras?.[name] ? name : '';
    this.controls.enabled = !this.active;
    this.canvas.style.cursor = this.active ? 'default' : 'grab';
    this.dirty = true;
  }

  load(clip) {
    if (this.loaded === clip) return;
    this.loaded = clip;
    const model = clip.model;
    dispose(this.group);
    this.path = null;
    this.cameras = Object.create(null);
    const ao = ambient();
    this.shades = [];
    this.bodies = model.bodies.map((name) => {
      const body = new T.Group();
      body.name = name;
      this.group.add(body);
      return body;
    });
    const upgraded = new Set();
    for (const g of model.geoms) {
      const parent = this.bodies[g.body],
        name = parent.name;
      if (g.name === 'floor' && g.type === 'plane') continue;
      if (g.name === 'bench' && g.type === 'box' && g.size[0] === 0.48 && g.size[1] === 0.4) {
        bench(parent, ao);
        continue;
      }
      if (g.type === 'mesh' && g.mesh.startsWith(name + '_c') && Object.hasOwn(this.panda, name)) {
        if (!upgraded.has(name)) {
          pandaBody(parent, this.panda[name]);
          upgraded.add(name);
          if (name === 'link0') shade(parent, ao, 0, 0, 0.00032, 0.34, 0.32, 0.59);
        }
        continue;
      }
      const geo = geometry(g, model);
      if (!geo) continue;
      const [r, green, b, alpha] = g.rgba;
      const color = new T.Color().setRGB(r, green, b, T.SRGBColorSpace);
      const thin = Math.min(...g.size.slice(0, g.type === 'box' ? 3 : 2)) < 0.0007;
      const material = style(color, 0.58, 0.02, { transparent: alpha < 1, opacity: alpha });
      if (g.name === 'lamp') {
        material.emissive.copy(color);
        material.emissiveIntensity = 1;
      }
      const obj = place(parent, geo, material, g.pos, !thin);
      transform(obj, g);
      if (g.body && g.type === 'box' && !thin && /^(cube|domino\d+|tile\d+)$/.test(g.name)) {
        const w = 2 * g.size[0],
          h = 2 * g.size[1];
        const obj = shade(this.group, ao, 0, 0, 0.00026, w + 0.04, h + 0.04, 0.55);
        this.shades.push({ parent, obj, bottom: g.size[2] });
      }
    }
    for (const camera of model.cameras) {
      const cam = new T.PerspectiveCamera(camera.fov, 4 / 3, 0.015, 4.5);
      transform(cam, camera);
      this.bodies[camera.body].add(cam);
      this.cameras[camera.name] = cam;
    }
    this.tcp = null;
    if (model.sites.tcp) {
      this.tcp = new T.Object3D();
      this.tcp.position.fromArray(model.sites.tcp.pos);
      this.bodies[model.sites.tcp.body].add(this.tcp);
    }
    this.setCamera(this.active);
    if (this.pristine) this.home();
    this.dirty = true;
  }

  plotPath(frame) {
    if (this.path) this.path.visible = false;
    if (!this.trace || !this.tcp || frame < 1) return;
    const clip = this.loaded,
      site = clip.model.sites.tcp;
    if (!this.path || this.path.geometry.attributes.position.count < clip.length) {
      if (this.path) {
        this.path.removeFromParent();
        this.path.geometry.dispose();
        this.path.material.dispose();
      }
      const xyz = new Float32Array(Math.ceil(clip.length / 512) * 512 * 3);

      const line = new T.BufferGeometry();
      line.setAttribute('position', new T.BufferAttribute(xyz, 3));
      this.path = new T.Line(line, new T.LineBasicMaterial({ color: 0xff5422, depthTest: false }));
      this.path.frustumCulled = false;
      this.path.renderOrder = 3;
      this.group.add(this.path);
      this.path.length = 0;
    }
    const buffer = this.path.geometry.attributes.position;
    if (this.path.length < clip.length) {
      const v = new T.Vector3(),
        q = new T.Quaternion(),
        p = new T.Vector3();

      for (let i = this.path.length; i < clip.length; i++) {
        const j = i * clip.stride + 1 + 7 * (site.body - 1),
          arr = clip.data;
        q.set(arr[j + 4], arr[j + 5], arr[j + 6], arr[j + 3]);
        v.fromArray(site.pos).applyQuaternion(q).add(p.fromArray(arr, j));
        buffer.setXYZ(i, v.x, v.y, v.z);
      }
      this.path.length = clip.length;
      buffer.needsUpdate = true;
    }
    // A rolling window keeps very long commissioning sessions legible.
    const start = Math.max(0, frame - 1800);
    this.path.geometry.setDrawRange(start, frame + 1 - start);
    this.path.visible = true;
  }

  pose(clip, time) {
    this.load(clip);
    if (!this.dirty && this.time === time && this.frameCount === clip.length) return false;
    this.time = time;
    this.frameCount = clip.length;
    const data = clip.data,
      stride = clip.stride;
    let low = 0,
      high = clip.length - 1;
    while (low < high) {
      const mid = Math.ceil((low + high) / 2);
      if (data[mid * stride] <= time) low = mid;
      else high = mid - 1;
    }
    const a = low * stride,
      b = Math.min(clip.length - 1, low + 1) * stride;
    const u = a === b ? 0 : Math.max(0, Math.min(1, (time - data[a]) / (data[b] - data[a])));
    const target = new T.Vector3(),
      q = new T.Quaternion();
    for (let i = 1; i < this.bodies.length; i++) {
      const body = this.bodies[i],
        p = a + 1 + 7 * (i - 1),
        j = p + b - a;
      body.position.fromArray(data, p).lerp(target.fromArray(data, j), u);
      body.quaternion.set(data[p + 4], data[p + 5], data[p + 6], data[p + 3]);
      q.set(data[j + 4], data[j + 5], data[j + 6], data[j + 3]);
      body.quaternion.slerp(q, u);
    }
    this.joints = Object.create(null);
    const joints = clip.model.joints;
    for (let i = 0; i < joints.length; i++) {
      const j = stride - joints.length + i;
      this.joints[joints[i]] = data[a + j] * (1 - u) + data[b + j] * u;
    }
    for (const { parent, obj, bottom } of this.shades) {
      const p = parent.position;
      obj.position.set(p.x, p.y, 0.00036);
      obj.rotation.z = parent.rotation.z;
      obj.visible = p.z < 0.16 && p.z >= 0;
      obj.material.opacity = 0.61 * Math.exp(-Math.abs(p.z - bottom) * 36);
    }
    this.plotPath(low);
    this.render();
    return true;
  }

  render() {
    const w = this.canvas.clientWidth,
      h = this.canvas.clientHeight;
    if (!w || !h) return;
    const left = this.safe.offsetLeft,
      space = this.safe.clientWidth;
    const r = this.renderer;
    const current = this.cameras[this.active] || this.camera;
    if (w !== this.width || h !== this.height) {
      this.width = w;
      this.height = h;
      r.setSize(w, h, false);
    }
    // Keep the orbital target between the docked windows. Preserve the full
    // canvas behind them when the user orbits or pans out of that area.
    this.camera.setViewOffset(w, h, (w - space) / 2 - left, 0, w, h);
    r.setViewport(0, 0, w, h);
    r.setScissorTest(false);
    if (this.active) {
      r.setClearColor(0x1a2026, 1);
      r.clear();
      const cw = Math.min(space, (h * 4) / 3),
        ch = cw * 0.75;
      const x = left + (space - cw) / 2;
      r.setViewport(x, (h - ch) / 2, cw, ch);
      r.setScissor(x, (h - ch) / 2, cw, ch);
      r.setScissorTest(true);
    }
    r.setClearColor(this.active ? 0x3b4751 : 0x000000, this.active ? 1 : 0);
    r.render(this.scene, current);
    this.dirty = false;
  }

  marker() {
    return this.tcp?.getWorldPosition(new T.Vector3()).toArray();
  }

  tripod() {
    const inv = this.camera.quaternion.clone().invert();
    return [
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, 1],
    ]
      .map((a, i) => {
        const v = new T.Vector3(...a).applyQuaternion(inv);
        const color = ['#cf4b35', '#0b885e', '#2874bd'][i];
        return [
          v.z,
          '<line x1="36" y1="36" x2="' +
            (36 + v.x * 22) +
            '" y2="' +
            (36 - v.y * 22) +
            '" stroke="' +
            color +
            '" stroke-linecap="round" stroke-width="2"/><text x="' +
            (36 + v.x * 31) +
            '" y="' +
            (39 - v.y * 31) +
            '" font-size="10" text-anchor="middle" fill="' +
            color +
            '">' +
            'XYZ'[i] +
            '</text>',
        ];
      })
      .sort((a, b) => a[0] - b[0])
      .map((a) => a[1])
      .join('');
  }
}
