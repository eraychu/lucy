/**
 * The editor's own 3D preview (a sibling of `frontend/tools/clip_render.html`, NOT a view of her live body): its own
 * renderer and its own VRM. Plays the COMPILED form that Python returns (through `buildOwnClip`) or a pak clip, with
 * orbit camera, bone picking by clicking the body, a selection marker and a "ghost" wire figure of the previous /
 * next key. Cleans up its mixer / geometry; the frame loop sleeps while the tab is hidden.
 */
import * as THREE from 'three';
import { loadVRM } from '../vrm/vrmLoader.js';
import { loadAnimationPack, packedClip } from '../vrm/packedClips.js';
import { buildOwnClip, exprTrack, OWN_EXPR_KEYS } from '../vrm/ownClips.js';
import { ALL_BONES } from './clipModel.js';

const VIEWS = {
  front: { yaw: 0, pitch: 0.06 },
  side: { yaw: Math.PI / 2, pitch: 0.06 },
  three: { yaw: 0.62, pitch: 0.14 },
  back: { yaw: Math.PI, pitch: 0.06 },
};

export function createViewport(host, canvas, hooks = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setClearColor(0x100a0d, 1);

  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x80748a, 1.5));
  const key = new THREE.DirectionalLight(0xffffff, 1.9);
  key.position.set(1.4, 2.4, 2.6);
  scene.add(key);
  const grid = new THREE.GridHelper(4, 16, 0x6c5560, 0x2e2229);
  scene.add(grid);

  const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 40);
  const cam = { yaw: VIEWS.front.yaw, pitch: VIEWS.front.pitch, dist: 3.6, target: new THREE.Vector3(0, 0.95, 0) };
  function placeCamera() {
    const cp = Math.cos(cam.pitch);
    camera.position.set(cam.target.x + cam.dist * Math.sin(cam.yaw) * cp, cam.target.y + cam.dist * Math.sin(cam.pitch),
      cam.target.z + cam.dist * Math.cos(cam.yaw) * cp);
    camera.lookAt(cam.target);
  }
  placeCamera();

  // ---- state
  let vrm = null, mixer = null, action = null, pack = null, mirror = false;
  let rest = null;                     // {bone: [x,y,z,w]} (lucyclip space)
  let duration = 0, time = 0, playing = false, loop = false, speed = 1;
  let exprFn = null;
  let selBone = '', ghostOn = false, ghostT = [null, null];
  const nodes = {};                    // bone -> normalized node
  const parentOf = {};                 // bone -> parent bone (normalized rig)
  let edges = [];                      // [childBone, parentBone]
  let raf = 0, last = 0, disposed = false, frames = 0;
  const tmp = new THREE.Vector3(), tmp2 = new THREE.Vector3();

  // ---- helpers drawn over the body
  const marker = new THREE.Mesh(new THREE.SphereGeometry(0.02, 14, 10),
    new THREE.MeshBasicMaterial({ color: 0xff6f8d, depthTest: false, transparent: true, opacity: 0.95 }));
  marker.renderOrder = 20; marker.visible = false; marker.frustumCulled = false;
  scene.add(marker);
  const limb = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0, 0.1, 0)]),
    new THREE.LineBasicMaterial({ color: 0xff6f8d, depthTest: false, transparent: true }));
  limb.renderOrder = 19; limb.visible = false; limb.frustumCulled = false;
  scene.add(limb);
  const ghosts = [0x60a5fa, 0xfb923c].map((c) => {
    const g = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: c, depthTest: false, transparent: true, opacity: 0.9 }));
    g.renderOrder = 18; g.visible = false; g.frustumCulled = false;
    scene.add(g);
    return g;
  });

  const ready = (async () => {
    try {
      ({ vrm } = await loadVRM('/model.vrm'));
      scene.add(vrm.scene);
      mirror = vrm.meta?.metaVersion === '0';
      mixer = new THREE.AnimationMixer(vrm.scene);
      for (const b of ALL_BONES) { const n = vrm.humanoid.getNormalizedBoneNode(b); if (n) nodes[b] = n; }
      const byNode = new Map(Object.entries(nodes).map(([b, n]) => [n, b]));
      for (const [b, n] of Object.entries(nodes)) {
        let p = n.parent;
        while (p && !byNode.has(p)) p = p.parent;
        if (p) { parentOf[b] = byNode.get(p); edges.push([b, byNode.get(p)]); }
      }
      pack = await loadAnimationPack();
      applyRest();
      return true;
    } catch (e) {
      console.warn('[anim] model yüklenemedi:', e && e.message ? e.message : e);
      return false;
    }
  })();

  // ---- pose
  const toModel = (q) => (mirror ? [-q[0], q[1], -q[2], q[3]] : q);
  function applyRest() {
    if (!vrm) return;
    vrm.humanoid.resetNormalizedPose?.();
    if (!rest) return;
    for (const [b, q] of Object.entries(rest)) {
      const n = nodes[b];
      if (n) { const m = toModel(q); n.quaternion.set(m[0], m[1], m[2], m[3]); }
    }
  }
  function releaseAction() {
    if (!mixer || !vrm) return;
    mixer.stopAllAction();
    mixer.uncacheRoot(vrm.scene);
    action = null;
    exprFn = null;
    duration = 0;
  }
  function useClip(clip, fn) {
    releaseAction();
    applyRest();
    action = mixer.clipAction(clip);
    action.setLoop(THREE.LoopOnce, 1);
    action.clampWhenFinished = true;
    action.play();
    action.paused = true;
    duration = clip.duration;
    exprFn = fn || null;
    time = Math.min(time, duration);
    apply(0);
    ghostSig = '';
    refreshGhost(false);
  }
  /** Pose at `time` (plus `dt` of spring-bone physics while playing). */
  function apply(dt) {
    if (!vrm || !action) return;
    action.time = Math.max(0, Math.min(duration - 1e-3, time));
    mixer.update(0);
    const em = vrm.expressionManager;
    if (em) {
      const w = exprFn ? exprFn(time) : {};
      for (const k of OWN_EXPR_KEYS) em.setValue(k, w[k] || 0);
    }
    vrm.update(dt);
    updateMarker();
  }

  function inPlace(clip) {
    // A preview keeps her in place: the hips' horizontal drift of a walk / run clip is dropped (height stays).
    const tracks = clip.tracks.map((t) => {
      if (!t.name.endsWith('.position') || t.values.length < 3) return t;
      const v = t.values.slice();
      for (let i = 0; i < v.length; i += 3) { v[i] = t.values[0]; v[i + 2] = t.values[2]; }
      return new THREE.VectorKeyframeTrack(t.name, t.times, v);
    });
    return new THREE.AnimationClip(clip.name, clip.duration, tracks);
  }

  // ---- public clip loaders
  async function setCompiled(compiled) {
    await ready;
    if (!vrm) return false;
    try {
      const clip = inPlace(buildOwnClip(compiled, vrm, { hipsHeight: pack ? pack.hipsHeight : 0 }));
      useClip(clip, exprTrack(compiled));
      return true;
    } catch (e) {
      console.warn('[anim] önizleme kurulamadı:', e && e.message ? e.message : e);
      return false;
    }
  }
  async function setPak(keyName) {
    await ready;
    if (!vrm) return 0;
    const clip = await packedClip(keyName, vrm);
    if (!clip) return 0;
    useClip(inPlace(clip), null);
    return clip.duration;
  }
  function clear() { releaseAction(); applyRest(); if (vrm) vrm.update(0); }
  function setRest(r) { rest = r; if (vrm && !action) { applyRest(); vrm.update(0); } }

  // ---- transport
  function seek(t) { time = Math.max(0, Math.min(duration, t)); apply(0); }
  function play() {
    if (!action) return;
    if (time >= duration - 1e-3) time = 0;
    playing = true; hooks.onPlayState && hooks.onPlayState(true);
  }
  function pause() { if (playing) { playing = false; hooks.onPlayState && hooks.onPlayState(false); } }

  function tick(now) {
    raf = 0;
    if (disposed || document.hidden) return;
    const dt = Math.min(0.1, Math.max(0, (now - last) / 1000));
    last = now;
    if (playing && action) {
      time += dt * speed;
      if (time >= duration) {
        if (loop) time %= duration || 1;
        else { time = duration; playing = false; hooks.onPlayState && hooks.onPlayState(false); }
      }
      apply(dt * speed);
      hooks.onTime && hooks.onTime(time, true);
    }
    renderer.render(scene, camera);
    frames++;
    raf = requestAnimationFrame(tick);
  }
  function startLoop() { if (!raf && !disposed && !document.hidden) { last = performance.now(); raf = requestAnimationFrame(tick); } }
  const onVis = () => { if (document.hidden) { if (raf) cancelAnimationFrame(raf); raf = 0; } else startLoop(); };
  document.addEventListener('visibilitychange', onVis);
  startLoop();

  // ---- size
  const ro = new ResizeObserver(() => {
    const w = Math.max(10, host.clientWidth), h = Math.max(10, host.clientHeight);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  });
  ro.observe(host);

  // ---- orbit / pick
  let drag = null;
  const onDown = (e) => {
    canvas.setPointerCapture?.(e.pointerId);
    drag = { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, pan: e.button === 2 || e.shiftKey, moved: false };
  };
  const onMove = (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    drag.x = e.clientX; drag.y = e.clientY;
    if (Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) > 4) drag.moved = true;
    if (!drag.moved) return;
    if (drag.pan) {
      const k = cam.dist * 0.0016;
      const right = tmp.set(1, 0, 0).applyQuaternion(camera.quaternion);
      const up = tmp2.set(0, 1, 0).applyQuaternion(camera.quaternion);
      cam.target.addScaledVector(right, -dx * k).addScaledVector(up, dy * k);
    } else {
      cam.yaw -= dx * 0.008;
      cam.pitch = Math.max(-1.2, Math.min(1.35, cam.pitch + dy * 0.006));
    }
    placeCamera();
  };
  const onUp = (e) => {
    if (!drag) return;
    const wasClick = !drag.moved && e.button !== 2;
    drag = null;
    if (wasClick) {
      const bone = pickBone(e.clientX, e.clientY);
      hooks.onPick && hooks.onPick(bone);
    }
  };
  const onWheel = (e) => {
    e.preventDefault();
    cam.dist = Math.max(0.5, Math.min(9, cam.dist * Math.exp(e.deltaY * 0.0012)));
    placeCamera();
  };
  const noMenu = (e) => e.preventDefault();
  canvas.addEventListener('pointerdown', onDown);
  canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointercancel', () => { drag = null; });
  canvas.addEventListener('wheel', onWheel, { passive: false });
  canvas.addEventListener('contextmenu', noMenu);

  const ray = new THREE.Raycaster();
  function worldPos(bone, out = new THREE.Vector3()) { const n = nodes[bone]; return n ? n.getWorldPosition(out) : null; }
  /** Nearest humanoid bone (by limb segment) to where the click hit the body; '' when it hit nothing. */
  function pickBone(cx, cy) {
    if (!vrm) return '';
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((cx - r.left) / r.width) * 2 - 1, -((cy - r.top) / r.height) * 2 + 1), camera);
    vrm.scene.updateMatrixWorld(true);
    const hit = ray.intersectObject(vrm.scene, true).find((h) => h.object.visible);
    if (!hit) return '';
    const p = hit.point;
    let best = '', bd = Infinity;
    const a = new THREE.Vector3(), b = new THREE.Vector3(), ab = new THREE.Vector3(), ap = new THREE.Vector3(), c = new THREE.Vector3();
    const seg = (bone, from, to) => {
      ab.subVectors(to, from);
      const l2 = ab.lengthSq() || 1e-9;
      const t = Math.max(0, Math.min(1, ap.subVectors(p, from).dot(ab) / l2));
      const d = c.copy(from).addScaledVector(ab, t).distanceTo(p);
      if (d < bd) { bd = d; best = bone; }
    };
    const hasChild = new Set();
    for (const [child, par] of edges) {
      hasChild.add(par);
      seg(par, worldPos(par, a), worldPos(child, b));
    }
    for (const bone of Object.keys(nodes)) {            // leaf bones: a short stub along the parent's direction
      if (hasChild.has(bone) || !parentOf[bone]) continue;
      worldPos(bone, a); worldPos(parentOf[bone], b);
      seg(bone, a, c.copy(a).addScaledVector(ab.subVectors(a, b), 0.7));
    }
    return best;
  }

  function updateMarker() {
    const n = selBone && nodes[selBone];
    marker.visible = limb.visible = !!n;
    if (!n) return;
    n.getWorldPosition(marker.position);
    const child = edges.find(([, par]) => par === selBone);
    const pa = limb.geometry.attributes.position;
    pa.setXYZ(0, marker.position.x, marker.position.y, marker.position.z);
    if (child) { const cp = worldPos(child[0], tmp); pa.setXYZ(1, cp.x, cp.y, cp.z); } else pa.setXYZ(1, marker.position.x, marker.position.y + 0.08, marker.position.z);
    pa.needsUpdate = true;
  }

  // ---- ghost: wire figure of the previous / next key of the selected bone
  function wirePositions() {
    const arr = new Float32Array(edges.length * 6);
    vrm.scene.updateMatrixWorld(true);
    edges.forEach(([c, p], i) => {
      worldPos(p, tmp).toArray(arr, i * 6);
      worldPos(c, tmp2).toArray(arr, i * 6 + 3);
    });
    return arr;
  }
  let ghostSig = '';
  function refreshGhost(force = false) {
    const sig = ghostOn ? `${ghostT[0]}|${ghostT[1]}|${duration}` : 'off';
    if (!force && sig === ghostSig) return;
    ghostSig = sig;
    if (!ghostOn || !action || !vrm) { ghosts.forEach((g) => { g.visible = false; }); return; }
    const keep = action.time;
    ghostT.forEach((t, i) => {
      const g = ghosts[i];
      if (t === null || t === undefined) { g.visible = false; return; }
      action.time = Math.max(0, Math.min(duration - 1e-3, t));
      mixer.update(0);
      const pos = wirePositions();
      g.geometry.dispose();
      g.geometry = new THREE.BufferGeometry();
      g.geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      g.visible = true;
    });
    action.time = keep;
    mixer.update(0);
  }
  function setGhost(on, prevT, nextT) {
    ghostOn = !!on; ghostT = [prevT, nextT];
    refreshGhost(false);
  }

  return {
    ready, setCompiled, setPak, clear, setRest, seek, play, pause,
    get playing() { return playing; },
    get time() { return time; },
    get duration() { return duration; },
    get hasClip() { return !!action; },
    get mirror() { return mirror; },
    get vrm() { return vrm; },
    get frames() { return frames; },
    setLoop(v) { loop = !!v; },
    setSpeed(v) { speed = Math.max(0.05, Number(v) || 1); },
    setView(name) {
      const v = VIEWS[name] || VIEWS.front;
      cam.yaw = v.yaw; cam.pitch = v.pitch; cam.dist = 3.6; cam.target.set(0, 0.95, 0);
      placeCamera();
    },
    focusBone(bone) { const p = worldPos(bone); if (p) { cam.target.copy(p); cam.dist = Math.min(cam.dist, 1.4); placeCamera(); } },
    setSelected(b) { selBone = b || ''; updateMarker(); },
    setGhost,
    setGrid(on) { grid.visible = !!on; },
    pickBone,
    /** Probe / tests: local quaternion and world position of a normalized bone, the screen point of a bone. */
    boneQuat(b) { const n = nodes[b]; return n ? n.quaternion.toArray() : null; },
    boneWorld(b) { const p = worldPos(b); return p ? p.toArray() : null; },
    boneScreen(b) {
      const p = worldPos(b); if (!p) return null;
      const r = canvas.getBoundingClientRect(); p.project(camera);
      return [r.left + (p.x + 1) / 2 * r.width, r.top + (1 - p.y) / 2 * r.height];
    },
    snapshot() { renderer.render(scene, camera); return canvas.toDataURL('image/png'); },
    dispose() {
      disposed = true;
      if (raf) cancelAnimationFrame(raf);
      document.removeEventListener('visibilitychange', onVis);
      ro.disconnect();
      releaseAction();
      mixer = null;
      scene.traverse((o) => { o.geometry && o.geometry.dispose && o.geometry.dispose(); });
      renderer.dispose();
    },
  };
}
