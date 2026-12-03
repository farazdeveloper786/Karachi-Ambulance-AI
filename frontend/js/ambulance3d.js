// Game-style 3D ambulances drawn with Three.js inside a MapLibre custom layer.
// The model is built from simple shapes (no downloaded assets): white body, red
// stripes, "AMBULANCE" livery, roof cross, flashing red/blue light bar, rolling
// wheels, headlight beams, brake lights and a soft shadow. Every vehicle gets its
// own projection matrix so positions stay perfectly stable at any zoom.
import * as THREE from "https://unpkg.com/three@0.160.0/build/three.module.js";

function canvasTexture(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

function redCross(g, cx, cy, s, color = "#d7192d") {
  g.fillStyle = color;
  g.fillRect(cx - s * 0.18, cy - s * 0.5, s * 0.36, s);
  g.fillRect(cx - s * 0.5, cy - s * 0.18, s, s * 0.36);
}

const TEX = {};
function textures() {
  if (TEX.side) return TEX;
  TEX.side = canvasTexture(1024, 384, (g, w, h) => {
    g.clearRect(0, 0, w, h);
    // battenburg-like check band
    const cell = 48;
    for (let i = 0; i < w / cell; i++) {
      g.fillStyle = i % 2 ? "#d7192d" : "#ffffff";
      g.fillRect(i * cell, h - 112, cell, 44);
      g.fillStyle = i % 2 ? "#ffffff" : "#ffd21f";
      g.fillRect(i * cell, h - 68, cell, 44);
    }
    redCross(g, 150, 150, 150);
    g.fillStyle = "#d7192d";
    g.font = "900 104px Arial, sans-serif";
    g.textBaseline = "middle";
    g.fillText("AMBULANCE", 270, 120);
    g.fillStyle = "#1b2b4a";
    g.font = "700 46px Arial, sans-serif";
    g.fillText("EMERGENCY  1122", 276, 205);
  });
  TEX.roof = canvasTexture(512, 512, (g, w, h) => {
    g.clearRect(0, 0, w, h);
    g.fillStyle = "#ffffff";
    g.beginPath(); g.arc(w / 2, h / 2, w * 0.46, 0, Math.PI * 2); g.fill();
    redCross(g, w / 2, h / 2, w * 0.62);
  });
  TEX.front = canvasTexture(512, 128, (g, w, h) => {
    g.clearRect(0, 0, w, h);
    g.save(); g.translate(w, 0); g.scale(-1, 1);
    g.fillStyle = "#d7192d"; g.font = "900 84px Arial, sans-serif"; g.textBaseline = "middle"; g.textAlign = "center";
    g.fillText("AMBULANCE", w / 2, h / 2);
    g.restore();
  });
  return TEX;
}

function box(w, h, d, mat, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  m.position.set(x, y, z);
  return m;
}

/** Build one ambulance. Units are metres; the front faces -Z (north before rotation). */
export function buildAmbulance(accent = "#ff3b4f") {
  const tx = textures();
  const white = new THREE.MeshStandardMaterial({ color: 0xf5f7fb, roughness: 0.38, metalness: 0.12 });
  const red = new THREE.MeshStandardMaterial({ color: 0xd7192d, roughness: 0.45, metalness: 0.1 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x1c2230, roughness: 0.75 });
  const glass = new THREE.MeshStandardMaterial({ color: 0x0c1a2c, roughness: 0.08, metalness: 0.85 });
  const tire = new THREE.MeshStandardMaterial({ color: 0x0b0b0d, roughness: 0.95 });
  const rim = new THREE.MeshStandardMaterial({ color: 0xc7ced8, roughness: 0.25, metalness: 0.9 });
  const chrome = new THREE.MeshStandardMaterial({ color: 0xaab3c0, roughness: 0.2, metalness: 0.95 });

  const root = new THREE.Group();
  const body = new THREE.Group();
  root.add(body);

  // shadow + siren glow on the road
  const shadow = new THREE.Mesh(new THREE.CircleGeometry(1, 32),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.38, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.scale.set(1.65, 3.55, 1); shadow.position.y = 0.04;
  root.add(shadow);
  const glowMat = (c) => new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: 0, depthWrite: false,
    blending: THREE.AdditiveBlending });
  const glowRed = new THREE.Mesh(new THREE.CircleGeometry(6.5, 40), glowMat(0xff2a3a));
  const glowBlue = new THREE.Mesh(new THREE.CircleGeometry(6.5, 40), glowMat(0x2a6bff));
  for (const [g, x] of [[glowRed, -2.2], [glowBlue, 2.2]]) {
    g.rotation.x = -Math.PI / 2; g.position.set(x, 0.06, -1.6); root.add(g);
  }

  // chassis + bodywork
  body.add(box(2.12, 0.42, 6.0, dark, 0, 0.55, 0.05));                  // skirt
  body.add(box(2.24, 2.12, 4.15, white, 0, 1.72, 0.98));                // patient box
  body.add(box(2.12, 1.4, 1.95, white, 0, 1.36, -2.07));                // cab
  body.add(box(2.06, 0.62, 0.75, white, 0, 1.0, -3.0));                 // hood / nose
  body.add(box(2.27, 0.3, 4.17, red, 0, 1.24, 0.98));                   // red band (box)
  body.add(box(2.15, 0.3, 1.97, red, 0, 1.24, -2.07));                  // red band (cab)
  body.add(box(2.1, 0.22, 0.79, red, 0, 0.98, -3.0));                   // red band (nose)
  const ws = box(1.94, 0.78, 0.06, glass, 0, 1.66, -3.02);              // windshield
  ws.rotation.x = -0.22; body.add(ws);
  body.add(box(2.16, 0.52, 1.15, glass, 0, 1.74, -2.12));               // side windows
  body.add(box(2.26, 0.42, 0.95, glass, 0, 2.18, 0.15));                // rear box windows
  body.add(box(1.3, 1.3, 0.04, glass, 0, 1.95, 3.07));                  // rear door window
  body.add(box(2.2, 0.16, 0.22, chrome, 0, 0.62, -3.42));               // front bumper
  body.add(box(2.2, 0.16, 0.22, chrome, 0, 0.62, 3.1));                 // rear bumper
  for (const x of [-1.16, 1.16]) body.add(box(0.12, 0.22, 0.14, dark, x, 1.95, -2.75)); // mirrors

  // livery decals
  const sideMat = new THREE.MeshBasicMaterial({ map: tx.side, transparent: true, depthWrite: false });
  for (const [x, ry] of [[1.125, Math.PI / 2], [-1.125, -Math.PI / 2]]) {
    const p = new THREE.Mesh(new THREE.PlaneGeometry(3.9, 1.46), sideMat);
    p.position.set(x, 1.6, 0.98); p.rotation.y = ry; body.add(p);
  }
  const roof = new THREE.Mesh(new THREE.PlaneGeometry(1.9, 1.9), new THREE.MeshBasicMaterial({ map: tx.roof, transparent: true }));
  roof.rotation.x = -Math.PI / 2; roof.position.set(0, 2.79, 1.05); body.add(roof);
  const front = new THREE.Mesh(new THREE.PlaneGeometry(1.7, 0.42), new THREE.MeshBasicMaterial({ map: tx.front, transparent: true }));
  front.position.set(0, 1.12, -3.385); front.rotation.y = Math.PI; body.add(front);

  // emergency light bar (cab roof) + corner beacons
  body.add(box(1.76, 0.12, 0.42, dark, 0, 2.12, -2.05));
  const redOn = new THREE.MeshBasicMaterial({ color: 0xff2335 });
  const blueOn = new THREE.MeshBasicMaterial({ color: 0x2f6bff });
  const lightsRed = [box(0.8, 0.2, 0.36, redOn.clone(), -0.43, 2.27, -2.05), box(0.22, 0.2, 0.22, redOn.clone(), -1.0, 2.88, 2.9)];
  const lightsBlue = [box(0.8, 0.2, 0.36, blueOn.clone(), 0.43, 2.27, -2.05), box(0.22, 0.2, 0.22, blueOn.clone(), 1.0, 2.88, 2.9)];
  lightsRed.push(box(0.22, 0.2, 0.22, redOn.clone(), -1.0, 2.88, -1.0));
  lightsBlue.push(box(0.22, 0.2, 0.22, blueOn.clone(), 1.0, 2.88, -1.0));
  [...lightsRed, ...lightsBlue].forEach((m) => body.add(m));

  // head / tail lights
  const head = new THREE.MeshBasicMaterial({ color: 0xfff6d8 });
  for (const x of [-0.78, 0.78]) body.add(box(0.42, 0.2, 0.06, head, x, 1.0, -3.4));
  const tailMat = new THREE.MeshBasicMaterial({ color: 0x7a0a12 });
  const tails = [box(0.24, 0.42, 0.06, tailMat, -0.95, 1.15, 3.08), box(0.24, 0.42, 0.06, tailMat, 0.95, 1.15, 3.08)];
  tails.forEach((t) => body.add(t));

  // headlight beams (soft cones on the road ahead)
  const beamMat = new THREE.MeshBasicMaterial({ color: 0xfff2c4, transparent: true, opacity: 0.11, depthWrite: false,
    blending: THREE.AdditiveBlending, side: THREE.DoubleSide });
  for (const x of [-0.75, 0.75]) {
    const cone = new THREE.Mesh(new THREE.ConeGeometry(1.5, 9, 24, 1, true), beamMat);
    cone.rotation.x = -Math.PI / 2; cone.position.set(x, 0.9, -7.8); body.add(cone);
  }

  // wheels (axis along X)
  const wheels = [];
  const tg = new THREE.CylinderGeometry(0.44, 0.44, 0.34, 24); tg.rotateZ(Math.PI / 2);
  const rg = new THREE.CylinderGeometry(0.26, 0.26, 0.36, 16); rg.rotateZ(Math.PI / 2);
  for (const [x, z] of [[-1.0, -2.05], [1.0, -2.05], [-1.0, 1.95], [1.0, 1.95]]) {
    const w = new THREE.Group();
    w.add(new THREE.Mesh(tg, tire));
    const r = new THREE.Mesh(rg, rim);
    w.add(r);
    w.add(box(0.37, 0.07, 0.5, dark)); // spoke so rotation is visible
    w.position.set(x, 0.44, z);
    root.add(w);
    wheels.push(w);
  }

  // lights
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xdfe9ff, 0x202028, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(-30, 60, 25);
  scene.add(sun);
  scene.add(root);

  return {
    scene, root, body, wheels, lightsRed, lightsBlue, glowRed, glowBlue, tails,
    setSiren(t) {
      // double-flash pattern: red red . blue blue .
      const p = Math.floor(t * 9) % 6;
      const r = p === 0 || p === 1 ? (p === 0 ? 1 : 0.15) : 0.08;
      const b = p === 3 || p === 4 ? (p === 3 ? 1 : 0.15) : 0.08;
      const rOn = p === 0, bOn = p === 3;
      lightsRed.forEach((m) => m.material.color.setHex(rOn ? 0xff2335 : 0x3a0a10));
      lightsBlue.forEach((m) => m.material.color.setHex(bOn ? 0x3d7bff : 0x0b1640));
      glowRed.material.opacity = r * 0.42;
      glowBlue.material.opacity = b * 0.42;
    },
    setBrake(on) { tails.forEach((t) => t.material.color.setHex(on ? 0xff1a2a : 0x7a0a12)); },
  };
}

/** MapLibre custom layer that renders all ambulances. */
export class FleetLayer {
  constructor() {
    this.id = "kems-fleet-3d";
    this.type = "custom";
    this.renderingMode = "3d";
    this.vehicles = new Map();
    this.camera = new THREE.Camera();
    this.rotX = new THREE.Matrix4().makeRotationX(Math.PI / 2);
    this.minZoom3D = 13.8;
  }

  onAdd(map, gl) {
    this.map = map;
    if (!this.renderer && !this.failed) {
      try {
        this.renderer = new THREE.WebGLRenderer({ canvas: map.getCanvas(), context: gl, antialias: true });
        this.renderer.autoClear = false;
      } catch (e) {
        // very old GPUs (WebGL 1 only): fall back to the 2D ambulance icons
        console.warn("3D ambulances disabled:", e);
        this.failed = true;
        this.minZoom3D = 99;
      }
    }
  }

  vehicleScale(zoom) {
    // exaggerate the model like a game so it stays readable when zoomed out
    return Math.min(11, Math.max(3.1, 3.1 * Math.pow(2, (17.8 - zoom) * 0.6)));
  }

  upsert(id, state) {
    let v = this.vehicles.get(id);
    if (!v) {
      v = { model: buildAmbulance(), lng: state.lng, lat: state.lat, heading: 0, roll: 0, wheel: 0, visible: true, seed: Math.random() * 3 };
      this.vehicles.set(id, v);
    }
    Object.assign(v, state);
    return v;
  }

  remove(id) {
    const v = this.vehicles.get(id);
    if (!v) return;
    v.model.scene.traverse((o) => { if (o.geometry) o.geometry.dispose(); });
    this.vehicles.delete(id);
    this.map?.triggerRepaint();
  }

  render(gl, matrix) {
    if (!this.vehicles.size || this.failed) return;
    const zoom = this.map.getZoom();
    const k = this.vehicleScale(zoom);
    const t = performance.now() / 1000;
    const m = new THREE.Matrix4().fromArray(matrix);
    this.renderer.resetState();
    for (const v of this.vehicles.values()) {
      if (!v.visible || zoom < this.minZoom3D) continue;
      const mc = maplibregl.MercatorCoordinate.fromLngLat([v.lng, v.lat], 0);
      const s = mc.meterInMercatorCoordinateUnits() * k;
      const local = new THREE.Matrix4().makeTranslation(mc.x, mc.y, mc.z)
        .scale(new THREE.Vector3(s, -s, s)).multiply(this.rotX);
      this.camera.projectionMatrix = m.clone().multiply(local);
      const mdl = v.model;
      mdl.root.rotation.y = (-v.heading * Math.PI) / 180;
      mdl.body.rotation.z = v.roll || 0;
      mdl.body.rotation.x = v.pitch || 0;
      mdl.wheels.forEach((w) => { w.rotation.x = -(v.wheel || 0) / k; });
      mdl.setSiren(t + v.seed);
      mdl.setBrake(!!v.braking);
      this.renderer.render(mdl.scene, this.camera);
    }
    this.map.triggerRepaint();
  }
}
