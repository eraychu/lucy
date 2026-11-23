// Lucy avatar çekirdeği: VRM yükler, Riko tarzı animasyon motorunu (AnimationMixer
// klipleri + prosedürel baş/göz/blink katmanı) çalıştırır, WebSocket'ten
// durum/duygu/dudak alır. Paket klip yolu yüklenemezse eski prosedürel Motion
// motoruna güvenli biçimde düşer.
import * as THREE from 'three';
import { Motion } from './avatar_motion.js';
import { Behavior } from './behavior.js';
import { damp } from './anim_util.js';
import { loadVRM } from './vrm/vrmLoader.js';
import { MovementController } from './vrm/movementController.js';
import { AnimationManager } from './vrm/animationManager.js';
import { Face } from './vrm/face.js';
import { SpeechGesture } from './vrm/speechGesture.js';
import { IdleChoreography } from './vrm/idleChoreography.js';
import { loadAnimationPack } from './vrm/packedClips.js';
import { SpringBoneTuner } from './vrm/springBoneTuner.js';
import { SpringColliders } from './vrm/springColliders.js';
import { GazeController } from './vrm/gazeController.js';
import { BodyLayer } from './vrm/bodyLayer.js';
import { InteractionController } from './vrm/interactionController.js';
import { PhysicsStates } from './vrm/physicsStates.js';
import { clientLog } from './systemLog.js';
import { withToken } from './auth.js';

// Paket klip URL'leri (animations.pak içindeki anahtarlar).
const CLIPS = {
  idle: 'animations/vrma_gen/mixamo/Idle.vrma',
  walk: 'animations/vrma_gen/mixamo/Walking_inplace.vrma',
  run: 'animations/vrma_gen/mixamo/female_locomotion_pack/running.vrma',
  wave: 'animations/vrma_gen/mixamo/Waving.vrma',
  jump: 'animations/vrma_gen/mixamo/female_locomotion_pack/jump.vrma',
  flip_forward: 'animations/vrma_gen/mixamo/Front Flip.vrma',
  flip_back: 'animations/vrma_gen/mixamo/Backflip.vrma',
  cartwheel: 'animations/vrma/Spin.vrma',
  dance: 'animations/vrma/Bling-Bang-Bang-Born.vrma',
  sit: 'animations/vrma_gen/mixamo/Sitting_idle.vrma',
  bow: 'animations/vrma/002_dogeza.vrma',
  celebrate: 'animations/vrma_gen/mixamo/Excited.vrma',
  turn_around: 'animations/vrma/Spin.vrma',
  come_back: 'animations/vrma_gen/mixamo/Walking_inplace.vrma',
  run_away: 'animations/vrma_gen/mixamo/female_locomotion_pack/running.vrma',
  lie: 'animations/vrma_gen/mixamo/Laying Sleeping.vrma',
  sad_idle: 'animations/vrma_gen/mixamo/Sad Idle.vrma',
  angry: 'animations/vrma_gen/mixamo/Angry.vrma',
  look_away: 'animations/vrma_gen/mixamo/Gestures Pack Basic/look away gesture.vrma',
  angry_gesture: 'animations/vrma_gen/mixamo/Gestures Pack Basic/angry gesture.vrma',
  bashful: 'animations/vrma_gen/mixamo/Bashful.vrma',
  nod: 'animations/vrma_gen/mixamo/Gestures Pack Basic/head nod yes.vrma',
  greet: 'animations/vrma/Greeting.vrma',
  relieved: 'animations/vrma_gen/mixamo/Gestures Pack Basic/relieved sigh.vrma',
  stand_to_sit: 'animations/vrma_gen/mixamo/female_locomotion_pack/Stand To Sit.vrma',
  sit_to_stand: 'animations/vrma_gen/mixamo/female_locomotion_pack/Sit To Stand.vrma',
};

// C5 W1 walk gait, shared with body/locomotion.py (same names; tests/walk_gait_test.py checks they match).
const YAW_DAMP = 8;                  // facing damp (1/s); the shell's walk ramp lasts as long as this turn
const WALK_NATURAL_H_PER_S = 0.81;   // walk clip at timeScale 1: zero-slip speed in window heights/s
const WALK_CADENCE_MIN = 0.8;        // clip timeScale bounds (no shuffle, no scurry)
const WALK_CADENCE_MAX = 1.25;

// lucy_presence action id -> CLIPS anahtarı
const ACTION_CLIPS = {
  wave: 'wave', jump: 'jump', flip_forward: 'flip_forward', flip_back: 'flip_back',
  cartwheel: 'cartwheel', dance: 'dance', sit: 'sit', bow: 'bow', celebrate: 'celebrate',
  turn_around: 'turn_around', come_back: 'come_back', run_away: 'run_away',
  walk: 'walk', run: 'run',
  lie_down: 'lie', sulk: 'sad_idle', angry: 'angry', look_away: 'look_away',
  relieved_sigh: 'relieved', stand_to_sit: 'stand_to_sit', sit_to_stand: 'sit_to_stand',
  bashful: 'bashful', nod: 'nod', greet: 'greet', angry_gesture: 'angry_gesture',
};

const BONES = [
  'hips', 'spine', 'chest', 'upperChest', 'neck', 'head',
  'leftShoulder', 'rightShoulder', 'leftUpperArm', 'rightUpperArm', 'leftLowerArm', 'rightLowerArm', 'leftHand', 'rightHand',
  'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes',
  'rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes',
];
for (const s of ['left', 'right']) {
  for (const f of ['Index', 'Middle', 'Ring', 'Little']) {
    for (const p of ['Proximal', 'Intermediate', 'Distal']) BONES.push(`${s}${f}${p}`);
  }
  BONES.push(`${s}ThumbProximal`);
}

// CLIP modunda alt vücut kemikleri YALNIZ mixer'dan okunur. `behavior` artık
// `setClipMode(true)` ile prosedürel gait'i tamamen kapatıyor; burada ek filtre
// gerekmez. (Eski CLIP_LEGS filtresi kaldırıldı.)

// Bacak rotasyon kanıtı (logs/system.log): sol/sağ upperLeg açılarının ters
// fazlı (180°) değiştiğini kanıtlamak için 0.5 sn'de bir örnek yazdırılır.
let legLogT = 0;

/**
 * @param {{container: HTMLElement, mode?: string, modelUrl?: string, onMessage?: Function}} opts
 * @returns {any}
 */
export function createAvatar({ container, mode = 'full', modelUrl = '/model.vrm', onMessage = null }) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  container.appendChild(renderer.domElement);

  // Android, uygulama arka plandayken WebView'in GL yüzeyini yok edebilir; bu
  // durumda siyah bir canvas ve görünmez bir hata kalır. Tüm durum sunucuda
  // olduğu için sayfayı yeniden yüklemek tam bir kurtarmadır.
  renderer.domElement.addEventListener('webglcontextlost', () => {
    console.error('[avatar] WebGL bağlamı kayboldu — sayfa yenileniyor');
    location.reload();
  });

  const scene = new THREE.Scene();
  const rootGroup = new THREE.Group();
  scene.add(rootGroup);
  const camera = new THREE.PerspectiveCamera(28, 1, 0.1, 20);
  const key = new THREE.DirectionalLight(0xfff5ee, 2.2);
  key.position.set(1.2, 1.8, 2.0);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x88bbff, 1.1);
  rim.position.set(-1.5, 1.6, -1.5);
  scene.add(rim);
  scene.add(new THREE.AmbientLight(0xffffff, 0.75));

  const motion = new Motion();               // güvenli yedek motor
  const input = { state: 'idle', emotion: 'neutral', amp: 0, blush: 0, mouse: { x: 0, y: 0 } };
  let targetAmp = 0;
  let vrm = null;
  let useClips = false;                       // paket klipleri hazır mı?
  let anim = null;
  let movement = null;
  let face = null;
  let speechGesture = null;
  let idleChoreo = null;
  let springTuner = null;
  let springColliders = null;
  let bodyLayer = null;       // C5 A3: breathing + weight sway (post-mixer)
  let gaze = null;
  let pendingGazeTarget = null;   // last shell gaze target pushed before the VRM loaded (null = cursor follow)
  let interaction = null;
  let physicsStates = null;
  let pointerPressed = false;
  let shakeT = 0;
  let facing = 0, facingTgt = 0, yawLogT = 0;
  let walkDir = null, walkK = 1, walkLoading = false;   // W1: active walk direction + clip cadence
  let landPoseTimer = null;   // iniş çömelmesi sonrası standing'e dönüş
  let lastMotion = { vx: 0, vy: 0 };
  let apiHitTest = null;      // raycast isabet testi (api.debug.hitTest)
  /** @type {{cx:number,minY:number,maxY:number,H:number,W:number,pad:number,bust:null|{ty:number,dist:number}}} */
  let frame = { cx: 0, minY: 0, maxY: 1.75, H: 1.75, W: 0.5, pad: 0.008, bust: null };
  // Tutma sırasında kamera biraz uzaklaşır (sallanan kol/bacak pencereye sığsın)
  // ve karakter ayakları yerden ~18 px kesilir ("havada tutuluyor" hissi).
  let distScale = 1, distScaleTgt = 1;
  let liftPx = 0, liftTgt = 0;
  // Python'dan gelen derinlik bilgisi (debug/ölçüm + "headroom" fallback modu).
  let depthInfo = { depth: 1, maxDepth: 1.22, headroom: false, h: 0 };
  const VALID_POSES = new Set(['standing', 'walking', 'sitting', 'ledge_sitting', 'lying_side', 'sleeping', 'sulking', 'grabbed', 'falling', 'landing']);
  // İniş süresi: core/posture/machine.py LANDING_SEC (0.9 sn) ile AYNI olmalı (tek iniş saati).
  const LANDING_MS = 900;
  const POSE_BASE = {
    standing: 'animations/vrma_gen/mixamo/Idle.vrma',
    sitting: 'animations/vrma_gen/mixamo/Sitting_idle.vrma',
    ledge_sitting: 'animations/vrma_gen/mixamo/Sitting_idle.vrma',
    lying_side: 'animations/vrma_gen/mixamo/Laying Sleeping.vrma',
    sleeping: 'animations/vrma_gen/mixamo/Laying Sleeping.vrma',
    sulking: 'animations/vrma_gen/mixamo/Sad Idle.vrma',
  };
  const POSE_GROUND_SNAP = new Set(['sitting', 'ledge_sitting', 'lying_side', 'sleeping', 'sulking']);
  // Pencere kenarında modeli tuvalde kaldırma payı (model boyuna oran). body/pet_config.py
  // LEDGE_SIT_DROP_RATIO = 0.29 + bu değer olmalı (kalça hizası korunur). Değiştirirsen ikisini birlikte değiştir.
  const LEDGE_FOOT_LIFT = 0.08;
  let posture = 'standing';
  let groundSnapOn = false;
  let groundSnapT = 0;
  let groundOffset = 0;
  let groundTarget = 0;
  const FIT_PAD = 0.008;     // pet modu: alt boşluk ~1 px
  const HOLD_DIST = 1.12;    // mesafe ÇARPANI (>1 = uzaklaş/küçül)
  const HOLD_LIFT = 18;      // px — tutulurken kamera hafif yukarı (dangling pozu kemikler verir)
  const nodes = new Map();
  const behavior = new Behavior({ rootGroup, nodes });
  behavior.setClipMode(false);   // paket klipleri yüklenince true olur
  let ws = null, retry = 1000, pingT = null;

  function stageSize() {
    // DİKKAT: canvas'a değil KAPSAYICIYA bak — three.js `setSize` canvas'ın
    // stil yüksekliğini px'e sabitler; viewport büyüyünce canvas eskisi gibi
    // kalır (bu yüzden yaklaşma büyümesi görünmüyordu).
    return {
      w: Math.max(1, container.clientWidth || window.innerWidth),
      h: Math.max(1, container.clientHeight || window.innerHeight),
    };
  }

  function resize() {
    const { w, h } = stageSize();
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    placeCamera();
  }

  /**
   * Kamerayı pencereye sığdırır ve AYAKLARI TABANA sabitler.
   *
   * Neden: pencere yüksekliği büyütülünce (yaklaşma) karakterin piksel boyu
   * pencere yüksekliğiyle doğru orantılı büyür (px_height = h/(1+pad)); alt
   * kenar görev çubuğunda kaldığı için ayaklar yerinde kalır. Genişlik
   * büyütmek ise yalnızca aspect'i değiştirir, boyutu ETKİLEMEZ.
   */
  function placeCamera() {
    if (!vrm) return;
    const { w, h } = stageSize();
    const tan = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
    if (frame.bust) {
      camera.position.set(frame.cx, frame.bust.ty, frame.bust.dist);
      camera.lookAt(frame.cx, frame.bust.ty, 0);
      camera.updateProjectionMatrix();
      return;
    }
    const pad = frame.pad;
    const dV = (frame.H * (1 + pad)) / (2 * tan);
    const dH = (frame.W * (1 + pad)) / (2 * tan * Math.max(0.15, w / h));
    let d = Math.max(dV, dH) * distScale;
    // Fallback modu: pencere sabit yükseklikte tutulur, derinlik kamera ile verilir.
    // Ölçek: en yakın derinlikte tam sığdırma (maxDepth/depth), uzakta uzaklaş.
    if (depthInfo.headroom) d *= Math.max(0.9, depthInfo.maxDepth) / Math.max(0.5, depthInfo.depth);
    const vh = 2 * d * tan;
    // Ayaklar alt kenardan (1 + lift) px yukarıda: her yükseklikte aynı.
    const camY = frame.minY + vh * (0.5 - (1 + liftPx) / h);
    camera.position.set(frame.cx, camY, d);
    camera.lookAt(frame.cx, camY, 0);
    camera.updateProjectionMatrix();
  }

  /** Test/debug: kadrajın sayısal doğrulaması (ayak/kafa boşluğu px). */
  function frameMetrics() {
    const { w, h } = stageSize();
    if (!vrm || frame.bust) {
      return { w, h, bust: !!frame.bust, dist: +camera.position.z.toFixed(3) };
    }
    const projTop = (y) => {
      const v = new THREE.Vector3(frame.cx, y, 0).project(camera);
      return (1 - (v.y * 0.5 + 0.5)) * h;
    };
    const feetTop = projTop(frame.minY);
    const headTop = projTop(frame.maxY);
    return {
      w, h,
      feetGapPx: +(h - feetTop).toFixed(2),
      headGapPx: +Math.max(0, headTop).toFixed(2),
      charPxHeight: +(feetTop - headTop).toFixed(2),
      expectedPxHeight: +(h / (1 + frame.pad)).toFixed(2),
      dist: +camera.position.z.toFixed(3),
      distScale: +distScale.toFixed(3),
      liftPx: +liftPx.toFixed(2),
      aspect: +(w / h).toFixed(3),
      H: +frame.H.toFixed(3),
      depth: +depthInfo.depth.toFixed(3),
      winH: depthInfo.h,
      headroom: !!depthInfo.headroom,
    };
  }

  // --- VRM yükle + motoru kur ---
  loadVRM(modelUrl).then(async ({ vrm: loaded }) => {
    vrm = loaded;
    clientLog('info', 'avatar', 'VRM yüklendi: ' + modelUrl);
    rootGroup.add(vrm.scene);

    const box = new THREE.Box3().setFromObject(vrm.scene);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const minY = box.min.y;
    const maxY = box.max.y;
    const midY = (minY + maxY) / 2;
    const H = Math.max(0.001, maxY - minY);
    // FOV'a göre tam-gövde sığdırma mesafesi (dikey, ~%3 üst/alt pay → ayak 5-10px içeride).
    const fovRad = THREE.MathUtils.degToRad(camera.fov);
    const fitDist = (H * 1.03) / (2 * Math.tan(fovRad / 2));
    // Yatay sığdırma için gövde genişliği: T-pozundaki açık kollar bbox'ı
    // şişirdiği için üst sınır koyuyoruz (aksi hâlde yaklaşma büyümesi kırpılır).
    const bodyW = Math.min(size.x, 0.58);
    if (mode === 'bust') {
      frame = {
        cx: center.x, minY, maxY, H,
        W: bodyW, pad: 0.02,
        bust: { ty: minY + H * 0.82, dist: fitDist * 0.6 },
      };
    } else {
      // Ayak tabanı sabit: alt boşluk her pencere yüksekliğinde ~1 px.
      frame = { cx: center.x, minY, maxY, H, W: bodyW, pad: FIT_PAD, bust: null };
    }
    clientLog('info', 'camera',
      `box.minY=${minY.toFixed(3)} maxY=${maxY.toFixed(3)} midY=${midY.toFixed(3)} H=${H.toFixed(3)}`
      + ` W=${bodyW.toFixed(3)} pad=${(frame.pad || 0).toFixed(3)}`
      + ` pxHeight@450=${(450 / (1 + (frame.pad || 0))).toFixed(1)} mode=${mode}`);
    for (const b of BONES) {
      const n = vrm.humanoid?.getNormalizedBoneNode(b);
      if (n) nodes.set(b, n);
    }
    setupHitProxies();
    if (vrm.lookAt) vrm.lookAt.target = null;   // AnimationManager kendi hedefini kurar

    anim = new AnimationManager(vrm);
    movement = new MovementController(vrm, anim);
    face = new Face();
    speechGesture = new SpeechGesture(movement, {
      getState: () => input.state,
      getEmotion: () => input.emotion,
      getAmp: () => input.amp,
    });
    idleChoreo = new IdleChoreography(movement, {
      getState: () => input.state,
      setEmotion: (e, ms) => { input.emotion = e; emoUntil = Date.now() + (ms || 2000); clearTimeout(emoTimer); },
    });
    springTuner = new SpringBoneTuner(vrm);
    physicsStates = new PhysicsStates(vrm, nodes);
    bodyLayer = new BodyLayer(nodes);
    springColliders = new SpringColliders(vrm);
    springColliders.install();
    springTuner.setColliders(springColliders);
    gaze = new GazeController(vrm, nodes, anim, camera);
    gaze.setBodyContext(() => ({
      walking: !!(movement && movement.baseUrl === CLIPS.walk),
      posture,
      held: !!(physicsStates && physicsStates.isHeld),
    }));
    if (pendingGazeTarget) gaze.setTarget(pendingGazeTarget[0], pendingGazeTarget[1]);
    pendingGazeTarget = null;
    interaction = new InteractionController({
      vrm,
      nodes,
      behavior,
      hitTest: (x, y) => hitTest(x, y),
      getState: () => input.state,
      getHeld: () => !!(physicsStates && physicsStates.isHeld),
      getGrabbed: () => !!(physicsStates && physicsStates.pose === 'grabbed'),
      setEmotion: (e, ms) => {
        input.emotion = e || 'neutral';
        emoUntil = Date.now() + (Number(ms) || 2000);
        clearTimeout(emoTimer);
      },
      playClip: (url) => (useClips && movement ? movement.playOnce(url, { lockPosition: true }) : Promise.resolve(false)),
      playUpperBodyClip: (url) => (useClips && movement ? movement.playUpperBodyOnce(url, { fade: 0.3 }) : Promise.resolve(false)),
      getPosture: () => posture,
      reportState: (payload) => reportCharacterState(payload),
      isBusy: () => !!(movement && (movement.isExternalPlaying || movement.isUpperPlaying)),
    });

    // Idle temel klibini paketten yükle. Başarısızsa prosedürel motora düş.
    try {
      await movement.setBase(CLIPS.idle, { fade: 0 });
      useClips = true;
      behavior.setClipMode(true);
      console.log('[avatar] animasyon paketi hazır — mixer klipleri etkin');
    } catch (e) {
      useClips = false;
      behavior.setClipMode(false);
      console.warn('[avatar] paket klibi yüklenemedi, prosedürel motora düşülüyor:', e?.message || e);
      clientLog('warning', 'avatar', 'paket klibi yüklenemedi: ' + (e?.message || e));
    }
    clientLog(useClips ? 'info' : 'warning', 'avatar',
      'motor hazır useClips=' + useClips + ' base=' + (movement && movement.baseUrl));

    resize();
    connect();
  }).catch((err) => {
    console.error('[avatar] VRM yüklenemedi:', err);
    clientLog('error', 'avatar', 'VRM yüklenemedi: ' + (err?.message || err));
  });

  // --- WebSocket ---
  function hydrateEmotion() {
    // Faz 2: yeni bağlantıda çok eksenli duygu anlık görüntüsünü al.
    try {
      fetch('/api/lucy/emotion', { cache: 'no-store' })
        .then((r) => r.json())
        .then((d) => {
          if (!d || typeof d !== 'object') return;
          if (d.label) input.emotion = d.label;
          input.blush = Math.max(0, Math.min(1, Number(d.flustered) || 0));
        })
        .catch(() => {});
    } catch (e) { /* yoksay */ }
  }

  function connect() {
    ws = new WebSocket(withToken(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`));
    ws.onopen = () => {
      retry = 1000;
      clearInterval(pingT);
      pingT = setInterval(() => ws.readyState === 1 && ws.send('{"type":"ping"}'), 20000);
      clientLog('info', 'ws', 'bağlandı');
      if (onMessage) onMessage({ type: '_open' });
      hydrateEmotion();
    };
    ws.onmessage = (ev) => { let d; try { d = JSON.parse(ev.data); } catch { return; } handle(d); };
    ws.onclose = () => {
      clearInterval(pingT);
      clientLog('warning', 'ws', 'kapandı, yeniden bağlanma ' + retry + 'ms');
      if (onMessage) onMessage({ type: '_close' });
      setTimeout(connect, retry);
      retry = Math.min(retry * 1.6, 8000);
    };
    ws.onerror = () => { clientLog('warning', 'ws', 'bağlantı hatası'); try { ws.close(); } catch { /* yoksay */ } };
  }

  // Cümle araları 'speaking -> idle -> speaking' titremesin: idle geçişi geciktir.
  let idleTimer = null, emoTimer = null, emoUntil = 0;
  function applyState(v) {
    const prev = input.state;
    input.state = v;
    clientLog('debug', 'anim', 'state ' + v);
    if (v !== 'speaking') targetAmp = 0;
    if (useClips && anim) anim.setState(v);
    if (v !== 'idle' && idleChoreo) idleChoreo.interrupt();
    if (prev === 'idle' && v === 'listening') motion.react('wake');
    if (prev === 'speaking' && v === 'idle') motion.react('done');
    clearTimeout(emoTimer);
    if (v === 'idle') {
      emoTimer = setTimeout(() => {
        if (Date.now() >= emoUntil) input.emotion = 'neutral';
      }, 2500);
    }
  }

  // Faz 0 poz izi: `kaynak | eski -> yeni` (yoksayılanlar `-x>`). Davranış değiştirmez.
  const poseTraceRing = [];
  function poseTrace(source, from, to, ignored = false) {
    if (from === to && !ignored) return;
    const e = { t: Date.now(), source: String(source || '?'), from: String(from || '-'), to: String(to || '-'), ignored: !!ignored };
    poseTraceRing.push(e);
    if (poseTraceRing.length > 100) poseTraceRing.shift();
    clientLog('info', 'pose_trace', `${e.source} | ${e.from} ${ignored ? '-x>' : '->'} ${e.to}`);
  }

  // Oturma/uzanma taban duruşu: tam gövde aksiyonları ayağa kaldırmasın.
  function isSeatedPosture() {
    return posture === 'sitting' || posture === 'ledge_sitting'
      || posture === 'lying_side' || posture === 'sleeping' || posture === 'sulking';
  }

  // Bir aksiyon komutunu paket klibiyle oynat; klip yoksa prosedürel Behavior.
  async function playActionClip(id) {
    const key = ACTION_CLIPS[id];
    const url = key && CLIPS[key];
    if (!useClips || !url || !movement) { behavior.trigger(id, {}); sendActionDone(id); return; }
    try {
      clientLog('info', 'anim', 'aksiyon: ' + id + ' -> ' + url);
      applyState('acting');
      await movement.playOnce(url, { lockPosition: false });
      if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'action_done', id }));
      applyState('idle');
    } catch (e) {
      console.warn('[avatar] aksiyon klibi hatası:', id, e);
      clientLog('error', 'anim', 'aksiyon hatası ' + id + ': ' + (e?.message || e));
      behavior.trigger(id, {});
    }
  }

  function handleAction(id, params = {}) {
    if (id === 'stop') {
      if (useClips && movement) movement.stop();
      behavior.trigger('stop');
      if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'action_done', id: 'stop' }));
      applyState('idle');
      return;
    }
    // Otururken tam gövde jesti taban klibi ezmesin: yalnız üst vücut.
    // Otururken HER aksiyon yalnız üst vücut (duruş geçişleri backend otoritesinden gelir).
    if (isSeatedPosture()) {
      const key = ACTION_CLIPS[id];
      const url = key && CLIPS[key];
      if (useClips && url && movement) {
        applyState('acting');
        Promise.resolve(movement.playUpperBodyOnce(url, { fade: 0.3 }))
          .then(() => {
            if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'action_done', id }));
            applyState('idle');
          })
          .catch(() => applyState('idle'));
      }
      return;
    }
    if (ACTION_CLIPS[id]) { playActionClip(id); return; }
    behavior.trigger(id, params);
    sendActionDone(id);
  }

  function sendActionDone(id) {
    try { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'action_done', id })); } catch { /* yoksay */ }
  }

  function handle(d) {
    if (d.type === 'state') {
      clearTimeout(idleTimer);
      if (d.value === 'idle' && input.state === 'speaking') idleTimer = setTimeout(() => applyState('idle'), 450);
      else applyState(d.value);
    } else if (d.type === 'emotion') {
      input.emotion = d.value || 'neutral';
      emoUntil = d.hold ? Date.now() + Number(d.hold) : 0;
      clearTimeout(emoTimer);
    } else if (d.type === 'lucy_emotion') {
      // Faz 2: çok eksenli duygu paketi tek doğru kaynak — frontend kendi
      // affection/annoyance hesabını bırakır, yalnız bunu dinler.
      input.emotion = d.label || input.emotion || 'neutral';
      input.blush = Math.max(0, Math.min(1, Number(d.flustered) || 0));
      emoUntil = Date.now() + 6000;
      clearTimeout(emoTimer);
    } else if (d.type === 'beden_durum') {
      if (bodyLayer) bodyLayer.setDurum(d);
    } else if (d.type === 'blush') {
      input.blush = Math.max(0, Math.min(1, Number(d.value) || 0));
    } else if (d.type === 'lip_sync') {
      if (!api.localAmp) targetAmp = d.value;
    } else if (d.type === 'action') {
      handleAction(d.id, d.params || {});
    } else if (d.type === 'posture') {
      // Duruşun TEK kaynağı backend PostureMachine; frontend karar vermez, çizer.
      api.debug.setPose(d.base || 'standing', 'authority:' + (d.source || '?'));
    }
    // Not: `lucy_state.pose` bir kural/izin alanıdır, duruş komutu DEĞİLDİR → çizilmez.
    // Eski korumasız `{type:'pose'}` mesajı kaldırıldı.
    if (onMessage) onMessage(d);
  }

  // Frontend durumunu (pose/temas/ekran) backend'e bildir.
  function reportCharacterState(payload) {
    try {
      fetch('/api/character-state', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload || {}),
        keepalive: true,
      }).catch(() => {});
    } catch { /* yoksay */ }
  }

  // --- Fare / imleç takibi (masaüstü penceresinden global imleç de gelir) ---
  function applyCursor(nx, ny, inside, pressed) {
    const rx = Number(nx) || 0;   // ham: pencere dışındaysa |değer| > 1
    const ry = Number(ny) || 0;
    const x = Math.max(-1, Math.min(1, rx));
    const y = Math.max(-1, Math.min(1, ry));
    input.mouse.x = x;
    input.mouse.y = y;
    if (anim) anim.setMouse(x, y);
    if (gaze) gaze.setCursor(rx, ry, inside !== false, !!pressed);
    if (interaction) interaction.setCursor(x, y, inside !== false, !!pressed);
  }

  window.addEventListener('mousemove', (e) => {
    const nx = (e.clientX / window.innerWidth) * 2 - 1;
    const ny = -(e.clientY / window.innerHeight) * 2 + 1;
    applyCursor(nx, ny, true, pointerPressed || e.buttons === 1);
  });
  window.addEventListener('pointerdown', () => {
    pointerPressed = true;
    if (interaction) interaction.setPointer(true);
  });
  window.addEventListener('pointerup', () => {
    pointerPressed = false;
    if (interaction) interaction.setPointer(false);
  });
  window.addEventListener('blur', () => {
    pointerPressed = false;
    if (interaction) interaction.setPointer(false);
  });
  window.addEventListener('resize', resize);
  const win = /** @type {any} */ (window);
  win.__setCursor = (x, y, pressed, inside) => {
    pointerPressed = !!pressed;
    applyCursor(x, y, inside !== false, pressed);
  };
  // Shell gaze target (body/gaze.py), cursor-normalised; null = follow the cursor again (C5 T1).
  // A target pushed before the VRM loads is buffered: the shell resends only on a move, so it would be lost.
  win.__setGazeTarget = (x, y) => {
    if (gaze) gaze.setTarget(x, y);
    else pendingGazeTarget = (x === null || x === undefined) ? null : [x, y];
  };

  // --- Tıklama/poke: modele raycast, bölgeye göre tepki ---
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  // PERFORMANS: SkinnedMesh raycast'i (100k+ köşe, morph/spring) headless'ta
  // ~80 ms sürüyordu → okşama sırasında 5 FPS. Artık kemiklere bağlı GÖRÜNMEZ
  // küçük proxy kürelere raycast yapılır (her biri 8x6 segment, ~0.05 ms).
  // Bölge adı proxy'nin userData'sından gelir; boş alanda null döner (Python
  // sürüklemeyi yalnız model üstünde başlatır).
  let hitProxies = [];        // { mesh, bone, region, offset }
  const HIT_PROXY_SPECS = [
    // Y'ler canlı kalibrasyondan (head 1.449, upperChest 1.247, hips 0.964,
    // upperLeg 0.918, lowerLeg ~0.5): bölge bantları ny 0.8→head, 0.5→cheek,
    // 0.3→chest, 0.0→waist, -0.1..-0.3→legs olacak şekilde.
    { region: 'head',     bones: ['head'],                          offset: [0, -0.05, 0], r: 0.210 },
    { region: 'chest',    bones: ['upperChest', 'chest'],           offset: [0, 0.02, 0],  r: 0.175 },
    { region: 'shoulder', bones: ['leftUpperArm', 'rightUpperArm'], offset: [0, 0.00, 0],  r: 0.080 },
    { region: 'waist',    bones: ['hips', 'spine'],                 offset: [0, 0.04, 0],  r: 0.150 },
    { region: 'legs',     bones: ['leftUpperLeg', 'rightUpperLeg'], offset: [0, -0.16, 0], r: 0.170 },
    { region: 'legs',     bones: ['leftLowerLeg', 'rightLowerLeg'], offset: [0, 0.00, 0],  r: 0.130 },
  ];

  function setupHitProxies() {
    const group = new THREE.Group();
    group.name = 'lucy-hit-proxies';
    scene.add(group);
    const geo = new THREE.SphereGeometry(1, 8, 6);
    const mat = new THREE.MeshBasicMaterial({ visible: false, depthWrite: false });
    hitProxies = [];
    for (const spec of HIT_PROXY_SPECS) {
      for (const bone of spec.bones) {
        if (!nodes.has(bone) && bone === 'upperChest') continue;
        if (!nodes.has(bone)) continue;
        const mesh = new THREE.Mesh(geo, mat);
        mesh.scale.setScalar(spec.r);
        mesh.userData.region = spec.region;
        mesh.frustumCulled = false;
        group.add(mesh);
        hitProxies.push({ mesh, bone, region: spec.region, offset: spec.offset });
      }
    }
    updateHitProxies();
    clientLog('info', 'touch', `hit proxy: ${hitProxies.length} küre (raycast hafifletildi)`);
  }

  function updateHitProxies() {
    if (!hitProxies.length) return;
    const wp = new THREE.Vector3();
    for (const p of hitProxies) {
      const b = nodes.get(p.bone);
      if (!b) { p.mesh.visible = false; continue; }
      b.getWorldPosition(wp);
      p.mesh.position.set(wp.x + p.offset[0], wp.y + p.offset[1], wp.z + p.offset[2]);
    }
  }

  // PERFORMANS: `Box3.setFromObject(vrm.scene)` tüm iskeleti (199 joint + mesh)
  // dolaşır — 1.2 sn'de bir tazelenir; raycast başına maliyet O(1) kalır.
  let boundsBox = null;
  let boundsAt = 0;
  let boundsPose = '';
  function modelBounds(force = false) {
    const now = performance.now();
    if (!vrm) return null;
    if (!force && boundsBox && boundsPose === posture && (now - boundsAt) < 1200) return boundsBox;
    boundsBox = new THREE.Box3().setFromObject(vrm.scene);
    boundsAt = now;
    boundsPose = posture;
    return boundsBox;
  }

  /**
   * Ekran NDC → model isabet bölgesi. Python, sürüklemeyi yalnızca modele
   * basıldığında başlatır (boş şeffaf alandan yanlışlıkla tutma olmaz).
   */
  function hitTest(nx, ny) {
    if (!vrm) return null;
    ndc.x = Math.max(-1, Math.min(1, Number(nx) || 0));
    ndc.y = Math.max(-1, Math.min(1, Number(ny) || 0));
    if (!hitProxies.length) setupHitProxies();
    raycaster.setFromCamera(ndc, camera);
    const hits = raycaster.intersectObjects(hitProxies.map((p) => p.mesh), false);
    if (!hits.length) return null;
    const box = modelBounds();
    const rel = box ? (hits[0].point.y - box.min.y) / Math.max(0.001, box.max.y - box.min.y) : 0.5;
    let region = hits[0].object.userData.region || 'chest';
    // Kafa bölgesi KÜRENİN KENDİ koordinatından (eskiden tüm model kutusuna göre `rel` kullanılıyordu;
    // kutu dinlenme pozunda önbelleklendiği için oturunca kafanın tamamı "cheek" çıkıyordu → yüz
    // okşanınca "yanağım" saçmalığı, canlı test 2026-11-18). Üst yarı = baş, yan üst = kulak,
    // alt yan = yanak, alt orta = yüz.
    if (region === 'head') {
      const m = hits[0].object;
      const r = Math.max(0.001, m.scale.x);
      const ly = (hits[0].point.y - m.position.y) / r;
      const lx = Math.abs(hits[0].point.x - m.position.x) / r;
      if (ly > 0.15) region = (lx > 0.62 ? 'ear' : 'head');
      else if (lx > 0.45) region = 'cheek';
      else region = 'face';
    }
    return { region, rel: +rel.toFixed(3), ny: +ndc.y.toFixed(3) };
  }
  apiHitTest = hitTest;

  // Sürükleme sonrası bırakma da tarayıcıda `click` üretir (pencere imleçle birlikte taşındığı için
  // sayfa koordinatı değişmez) → hayalet "poke". Ekran koordinatı ve süreyle ayırt edilir.
  let clickDown = null;
  renderer.domElement.addEventListener('pointerdown', (e) => {
    clickDown = { sx: e.screenX, sy: e.screenY, t: performance.now() };
  });
  renderer.domElement.addEventListener('click', (e) => {
    if (!vrm) return;
    const d = clickDown;
    clickDown = null;
    if (!d) return;
    if (Math.abs(e.screenX - d.sx) + Math.abs(e.screenY - d.sy) > 6) return;   // sürüklendi
    if (performance.now() - d.t > 300) return;                               // uzun basış = tutma
    if (physicsStates && physicsStates.isHeld) return;
    const rect = renderer.domElement.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    const ny = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    const hit = hitTest(nx, ny);
    if (!hit) return;
    const region = hit.region;
    if (interaction) interaction.poke(region);
    else behavior.poke(region);
    if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'poke', region }));
  });

  // --- Render döngüsü ---
  const clock = new THREE.Clock();
  function tick() {
    requestAnimationFrame(tick);
    const dt = Math.min(clock.getDelta(), 0.05);
    input.amp = damp(input.amp, targetAmp, 30, dt);
    if (vrm) {
      if (useClips) {
        // mixer kemikleri yazar → animManager baş/boyun üzerine yazar → face yüz → vrm.update
        const heldNow = !!(physicsStates && physicsStates.isHeld);
        const setupNow = !!(physicsStates && physicsStates.isPosture);
        if (gaze) gaze.preUpdate(dt, { state: input.state, held: heldNow });
        movement.update(dt);
        anim.update(dt);
        face.update(vrm, { emotion: input.emotion, state: input.state, amp: input.amp, blush: input.blush, t: anim.stateTimer }, dt);
        // Tutulurken/otururken jest/klip katmanları kapanır → poz çakışması olmaz.
        if (speechGesture && !heldNow) speechGesture.update(dt);
        if (idleChoreo && !heldNow && !setupNow) idleChoreo.update(dt);
        if (interaction) interaction.tick(dt, { state: input.state, held: heldNow, sitting: setupNow, posture: setupNow });
        const extra = behavior.update(input, dt);
        // Clip modunda `behavior` alt vücut yazmaz; üst vücut mikro-FX'leri
        // (göğüs yayı, poke, blush) taban klibin üzerine biner.
        if (extra.setBones) {
          for (const [name, r] of extra.setBones) {
            const n = nodes.get(name);
            if (n) n.rotation.set(r[0], r[1], r[2]);
          }
        }
        if (extra.addBones) {
          for (const [name, r] of extra.addBones) {
            const n = nodes.get(name);
            if (n) { n.rotation.x += r[0]; n.rotation.y += r[1]; n.rotation.z += r[2]; }
          }
        }
        if (extra.expr && (extra.expr.blush || 0) > 0.01) {
          try { vrm.expressionManager.setValue('blush', extra.expr.blush); } catch { /* yoksay */ }
        }
        // Kanıt logu: sol/sağ upperLeg + lowerLeg + foot rotasyonları 0.5 sn'de bir.
        // Ters fazlı (180°) adım → leftUpperLeg.x ve rightUpperLeg.x zıt işaretli
        // ve zamanla TERS yönde değişmeli. Donuksa değer sabit kalır.
        legLogT += dt;
        if (legLogT > 0.5) {
          legLogT = 0;
          const g = (name, axis) => {
            const nd = nodes.get(name);
            return nd ? Number(nd.rotation[axis]) : NaN;
          };
          try {
            clientLog('info', 'legs',
              `lu=${g('leftUpperLeg', 'x').toFixed(3)} ru=${g('rightUpperLeg', 'x').toFixed(3)} ` +
              `ll=${g('leftLowerLeg', 'x').toFixed(3)} rl=${g('rightLowerLeg', 'x').toFixed(3)} ` +
              `lf=${g('leftFoot', 'x').toFixed(3)} rf=${g('rightFoot', 'x').toFixed(3)} ` +
              `gaitOn=${behavior.gait ? behavior.gait.on : '?'} amp=${(behavior.gait ? behavior.gait.amp : 0).toFixed(2)}`);
          } catch { /* yoksay */ }
        }
      } else {
        // Güvenli yedek: eski prosedürel motor.
        const heldNow = !!(physicsStates && physicsStates.isHeld);
        const setupNow = !!(physicsStates && physicsStates.isPosture);
        if (gaze) gaze.preUpdate(dt, { state: input.state, held: heldNow });
        const out = motion.update(input, dt);
        for (const [name, r] of out.bones) { const n = nodes.get(name); if (n) n.rotation.set(r[0], r[1], r[2]); }
        const ex = vrm.expressionManager;
        if (ex) {
          for (const k of Object.keys(out.expr)) ex.setValue(k, out.expr[k]);
          ex.setValue('blink', out.blink);
        }
        if (interaction) interaction.tick(dt, { state: input.state, held: heldNow, sitting: setupNow, posture: setupNow });
        const extra = behavior.update(input, dt);
        if (extra.setBones) for (const [name, r] of extra.setBones) { const n = nodes.get(name); if (n) n.rotation.set(r[0], r[1], r[2]); }
        if (extra.addBones) for (const [name, r] of extra.addBones) { const n = nodes.get(name); if (n) { n.rotation.x += r[0]; n.rotation.y += r[1]; n.rotation.z += r[2]; } }
      }
      if (bodyLayer) bodyLayer.update(dt, { held: !!(physicsStates && physicsStates.isHeld) });
      // Yöne dönüş (yaw) + sahne içi yatay kaymayı sıfırla (yer değiştirmeyi sadece pencere yapar).
      facing = damp(facing, facingTgt, YAW_DAMP, dt);
      if (vrm.scene) vrm.scene.rotation.y = facing;
      rootGroup.position.x = 0;
      rootGroup.position.z = 0;
      yawLogT += dt;
      if (yawLogT > 0.5) {
        yawLogT = 0;
        if (Math.abs(facingTgt) > 0.01 || Math.abs(facing) > 0.01) {
          clientLog('debug', 'locomotion', `yaw=${facing.toFixed(2)} tgt=${facingTgt.toFixed(2)}`);
        }
      }

      // Tutma kamerası: yumuşak uzaklaş + ayakları yerden ~18 px kes.
      const held = !!(physicsStates && physicsStates.isHeld);
      distScaleTgt = held ? HOLD_DIST : 1;
      liftTgt = held ? HOLD_LIFT : 0;
      if (Math.abs(distScaleTgt - distScale) < 0.001) distScale = distScaleTgt;
      if (Math.abs(liftTgt - liftPx) < 0.1) liftPx = liftTgt;
      const ds = damp(distScale, distScaleTgt, 7, dt);
      const lp = damp(liftPx, liftTgt, 7, dt);
      const camMoved = Math.abs(ds - distScale) > 0.0008 || Math.abs(lp - liftPx) > 0.08;
      distScale = ds;
      liftPx = lp;
      if (camMoved) placeCamera();

      if (physicsStates) {
        // Mixer/animManager'dan SONRA: tutma pozu + sallanma burada uygulanır.
        physicsStates.apply(dt);
        const ms = physicsStates.getMotionState();
        const ra = physicsStates.held.accelRaw;
        const axPx = ra.x * 6000;
        const ayPx = ra.y * 6000;
        if (gaze) gaze.postUpdate(dt);
        if (interaction) {
          interaction.setMotion(ms.vx, ms.vy, axPx, ayPx, ms.energy);
          interaction.apply(dt);
        }
        if (springTuner) {
          const a = physicsStates.accel;
          springTuner.setExternalAccel(a.x, a.y, 0);
          springTuner.setMotionEnergy(Math.hypot(ms.vx, ms.vy), Math.hypot(axPx, ayPx));
          springTuner.setProfile(physicsStates.isHeld ? 'held' : 'normal');
          // Etek: çömelme/oturma sırasında öne açılmasın (arka gravity bias).
          const landCrouch = Number(physicsStates.last && physicsStates.last.landing) || 0;
          springTuner.setCrouch(Math.max(landCrouch, physicsStates.isPosture ? 1 : 0));
        }
      }
      if (springTuner) springTuner.update(dt, clock.elapsedTime);
      if (anim && typeof anim.applyGazeHead === 'function') anim.applyGazeHead(nodes.get('head'));
      vrm.update(dt);
      applyGroundSnap(dt);
      updateHitProxies();   // tıklama/poke proxy'leri son poza göre hizala
      const done = behavior.consumeDone();
      if (done) {
        if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'action_done', id: done.id }));
        applyState('idle');
      }
    }

    // Fizik / rüzgar testi: kökü kısa süre salla → saç/etek SpringBone dalgalanır.
    if (shakeT > 0) {
      shakeT = Math.max(0, shakeT - dt);
      const p = 1 - shakeT;
      const s = Math.exp(-3 * p) * Math.sin(p * Math.PI * 6) * 0.09;
      rootGroup.position.x = s;
      rootGroup.rotation.z = s * 0.5;
      rootGroup.rotation.y = s * 0.6;
    } else if (rootGroup.position.x !== 0 || rootGroup.rotation.z !== 0 || rootGroup.rotation.y !== 0) {
      rootGroup.position.x = 0;
      rootGroup.rotation.z = 0;
      rootGroup.rotation.y = 0;
    }

    renderer.render(scene, camera);
  }

  resize();
  tick();

  /** Pozun en alt noktasını pencere alt kenarına (ledge üstü) hizalar. */
  const LOW_BONES = ['leftToes', 'rightToes', 'leftFoot', 'rightFoot', 'leftLowerLeg', 'rightLowerLeg',
    'hips', 'head', 'leftHand', 'rightHand', 'leftLowerArm', 'rightLowerArm'];
  const SOLE_PAD = 0.035;   // kemik merkezi ile taban/deri arası (m)
  const _lowV = new THREE.Vector3();
  function lowestBoneY() {
    let low = Infinity;
    for (const name of LOW_BONES) {
      const b = nodes.get(name);
      if (!b) continue;
      b.getWorldPosition(_lowV);
      if (_lowV.y < low) low = _lowV.y;
    }
    return low - SOLE_PAD;
  }

  function applyGroundSnap(dt) {
    if (!vrm) return;
    if (!groundSnapOn) {
      groundTarget = 0;
      groundOffset = damp(groundOffset, 0, 8, dt);
      rootGroup.position.y = groundOffset;
      return;
    }
    groundSnapT += dt;
    if (groundSnapT >= 0.1) {
      groundSnapT = 0;
      if (posture === 'ledge_sitting') {
        // Pencere kenarında: SABİT kaldırma. Kalça hizası Python'da LEDGE_SIT_DROP_RATIO ile aynı oranda
        // telafi edilir (body/pet_config.py) → kalça kenarda kalır, sarkan ayak için altta pay olur
        // (canlı test 2026-11-18: aşağıdaki ayak bilekten kesiliyordu).
        groundTarget = frame.H * LEDGE_FOOT_LIFT;
      } else {
        // Eskiden Box3.setFromObject: three.js SkinnedMesh kutusunu bir kez (dinlenme pozunda) önbellekler
        // → oturma pozunun alt noktası hiç ölçülmüyordu. Artık kemiklerin dünya Y'si (ucuz ve güncel).
        const baseMin = lowestBoneY() - groundOffset;
        if (Number.isFinite(baseMin)) groundTarget = frame.minY - baseMin;
      }
    }
    groundOffset = damp(groundOffset, groundTarget, 10, dt);
    rootGroup.position.y = groundOffset;
  }

  /** Poz taban klibini yükle; yeni pozlar için tek yol. */
  async function setPoseBase(pose) {
    const p = String(pose || 'standing');
    posture = p;
    groundSnapOn = POSE_GROUND_SNAP.has(p);
    if (!useClips || !movement) {
      try { behavior.trigger((p === 'sitting' || p === 'ledge_sitting') ? 'sit' : 'stop'); } catch { /* yoksay */ }
      return;
    }
    const url = POSE_BASE[p] || POSE_BASE.standing;
    const speed = p === 'sleeping' ? 0.6 : 1;
    try {
      await movement.setBase(url, { fade: 0.35, lockPosition: true, speed });
    } catch { /* paket yoksa prosedürel motor devrede */ }
  }

  function restoreIdleBase() {
    posture = 'standing';
    groundSnapOn = false;
    groundTarget = 0;
    if (!useClips || !movement) {
      try { behavior.trigger('stop'); } catch { /* yoksay */ }
      return;
    }
    try {
      Promise.resolve(movement.setBase(CLIPS.idle, { fade: 0.30, lockPosition: true })).catch(() => {});
      clientLog('info', 'ledge', 'pose base -> idle');
    } catch { /* yoksay */ }
  }

  const api = {
    send(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); },
    sendCommand(text) { api.send({ type: 'command', text }); },
    inject(d) { handle(d); },
    // Telefon sesi kendi hoparlöründe çalarken dudak hareketi yerel ses seviyesinden gelir.
    localAmp: false,
    setAmp(v) { targetAmp = v; },
    motion,
    behavior,
    // run_jarvis3d / panel için üst-seviye köprüler (debug'a delege eder).
    setLocomotion(dir, pxPerSec) { try { api.debug.setLocomotion(dir, pxPerSec); } catch { /* yoksay */ } },
    setPose(p, source) { try { api.debug.setPose(p, source || 'api'); } catch { /* yoksay */ } },
    setMotion(vx, vy) { try { api.debug.setMotion(vx, vy); } catch { /* yoksay */ } },
    setGrabRegion(region) { try { return api.debug.setGrabRegion(region); } catch { return null; } },
    setLanding(impact) { try { return api.debug.setLanding(impact); } catch { return null; } },
    setPointer(pressed) { try { api.debug.setPointer(pressed); } catch { /* yoksay */ } },
    bump() { try { api.debug.bump(); } catch { /* yoksay */ } },
    reportState(payload) { try { api.debug.reportState(payload); } catch { /* yoksay */ } },
    get state() { return input.state; },
    get pose() { return posture; },
    get ready() { return !!vrm; },
    get engine() { return { anim, movement, face, speechGesture, idleChoreo, springTuner, springColliders, bodyLayer, physicsStates, gaze, interaction, useClips }; },
    // Test/debug paneli için temiz arayüz.
    debug: {
      playClip(url) { return movement ? movement.playOnce(url, { lockPosition: true }) : Promise.resolve(false); },
      stop() { if (movement) movement.stop(); applyState('idle'); },
      setState(s) { applyState(s); },
      setExpression(e) { input.emotion = e || 'neutral'; emoUntil = Date.now() + 600000; clearTimeout(emoTimer); },
      setMouth(v) { applyState('speaking'); targetAmp = Math.max(0, Math.min(1, Number(v) || 0)); },
      shake() { shakeT = 1.3; },
      setWind(v) { if (springTuner) springTuner.setWind(v); return springTuner ? springTuner.wind : 0; },
      physics() { return springTuner ? springTuner.getSummary() : null; },
      /** Tutma bölgesi: kafa/omuz/bel/bacak ağırlıklandırması. */
      setGrabRegion(region) {
        try {
          const r = physicsStates ? physicsStates.setGrabRegion(String(region || 'waist')) : null;
          clientLog('info', 'hold', 'grab region=' + r);
          return r;
        } catch { return null; }
      },
      /** İniş darbesi (px/s) → squash şiddeti. */
      setLanding(impact) {
        try {
          const v = physicsStates ? physicsStates.setLandingImpact(Number(impact) || 0) : 0;
          clientLog('info', 'hold', `landing impact=${(+impact || 0).toFixed(0)} normalized=${v.toFixed(2)}`);
          return v;
        } catch { return 0; }
      },
      setPointer(pressed) { if (interaction) interaction.setPointer(!!pressed); },
      poke(region) { return interaction ? interaction.poke(region) : null; },
      pokeAt(nx, ny) { return interaction ? interaction.pokeAt(nx, ny) : null; },
      headpatTest(ms) { return interaction ? interaction.headpatTest(ms) : false; },
      interactionState() { return interaction ? interaction.getState() : null; },
      gazeState() { return gaze ? gaze.getState() : null; },
      colliders() { return springColliders ? springColliders.getState() : null; },
      /**
       * Walk direction + optional commanded window speed (px/s, W1). The clip cadence follows the speed
       * (timeScale = speed / natural stride speed at this window height, within WALK_CADENCE_MIN..MAX); a
       * repeated call with the same direction only updates the cadence (no new fade).
       */
      setLocomotion(dir, pxPerSec) {
        try {
          // Yön haritası: 'forward' = izleyiciye dönük (pencere büyür),
          // 'back' = sırtı dönük (pencere küçülür).
          const YAW = { left: -Math.PI / 2, right: Math.PI / 2, forward: 0, back: Math.PI };
          const d = String(dir || '').toLowerCase();
          const v = Number(pxPerSec);
          const k = (Number.isFinite(v) && v > 0)
            ? Math.min(WALK_CADENCE_MAX, Math.max(WALK_CADENCE_MIN, v / (WALK_NATURAL_H_PER_S * stageSize().h)))
            : null;
          if (d && d === walkDir && d in YAW) {
            if (k !== null && movement) {
              walkK = k;
              if (!walkLoading && movement.baseUrl === CLIPS.walk) movement.setBaseSpeed(k);
            }
            if (walkLoading || (movement && movement.baseUrl === CLIPS.walk) || !useClips) return;
          }
          if (!d || d === 'stop') {
            walkDir = null;
            walkLoading = false;
            // The fading walk steps at its slowest cadence (the body is settling, not striding on).
            if (movement && movement.baseUrl === CLIPS.walk) movement.setBaseSpeed(WALK_CADENCE_MIN);
            // KESİN bitir: yürüme klibini idle'a crossfade et, durumu idle yap.
            if (movement && useClips) {
              if (movement.stopWalk) movement.stopWalk(CLIPS.idle, { fade: 0.28 });
              else movement.setBase(CLIPS.idle, { fade: 0.28, lockPosition: true });
            }
            facingTgt = 0;
            applyState('idle');
            clientLog('info', 'locomotion', 'arrived/stop -> stopWalk -> idle');
            return;
          }
          if (!(d in YAW)) {
            clientLog('warning', 'locomotion', 'bilinmeyen yön: ' + d + ' (yoksayıldı)');
            return;
          }
          walkDir = d;
          walkK = k === null ? 1 : k;
          if (movement && useClips) {
            walkLoading = true;
            movement.setBase(CLIPS.walk, { fade: 0.2, lockPosition: true, speed: walkK }).then(() => {
              // Cadence updates that arrived while the clip loaded.
              if (walkDir === d && movement.baseUrl === CLIPS.walk) movement.setBaseSpeed(walkK);
            }).catch(() => {}).finally(() => { if (walkDir === d) walkLoading = false; });
          }
          facingTgt = YAW[d];
          clientLog('debug', 'locomotion', 'dir=' + d + ' tgt=' + facingTgt.toFixed(2));
        } catch { /* yoksay */ }
      },
      setPose(p, source) {
        try {
          const pose = String(p || 'standing').toLowerCase();
          if (!VALID_POSES.has(pose)) return posture;
          const prevPose = posture;
          poseTrace(source || 'debug', prevPose, pose);
          const walking = !!(movement && movement.baseUrl === CLIPS.walk);
          if (physicsStates) physicsStates.setPose(pose);
          clientLog('info', 'pose', pose);
          // REGRESYON KORUMASI: `lucy_state {pose:'standing'}` mesajı periyodik
          // gelir. Her gelişte restoreIdleBase() çağırmak AKTİF YÜRÜMEYİ iptal
          // ediyordu (walk aksiyonu w=0'a düşüp idle w=1 devralıyordu → ayaklar
          // donuk). Yalnızca gerçekten poz değiştiyse ve yürümüyorsak idle
          // tabanını yeniden kur.
          if (pose === 'standing') {
            if (!walking && prevPose !== 'standing') restoreIdleBase();
          } else if (POSE_BASE[pose] && pose !== 'walking') {
            setPoseBase(pose).catch(() => {});
          } else {
            groundSnapOn = false;
            groundTarget = 0;
          }
          if (pose === 'sitting' || pose === 'ledge_sitting' || pose === 'lying_side' || pose === 'sleeping' || pose === 'sulking') {
            applyState('idle');
          }
          if (pose !== 'landing' && landPoseTimer) {
            clearTimeout(landPoseTimer);
            landPoseTimer = null;
          }
          if (pose === 'landing') {
            landPoseTimer = setTimeout(() => {
              landPoseTimer = null;
              poseTrace('timer:landing', posture, 'standing');
              if (physicsStates) physicsStates.setPose('standing');
              posture = 'standing';
            }, LANDING_MS);
          }
          posture = pose;
          return posture;
        } catch { return posture; }
      },
      /** Pencere hızı (px/s, +y yukarı) → taşınma salınımı. */
      setMotion(vx, vy) {
        try {
          if (physicsStates) physicsStates.setMotion(Number(vx) || 0, Number(vy) || 0);
          lastMotion = { vx: +(+vx || 0).toFixed(1), vy: +(+vy || 0).toFixed(1) };
        } catch { /* yoksay */ }
      },
      /** Test: kadraj ölçümleri (ayak/kafa boşluğu, piksel boy, mesafe). */
      frameMetrics() { try { return frameMetrics(); } catch { return null; } },
      poseTrace() { return poseTraceRing.slice(); },
      groundState() { return { on: groundSnapOn, offset: +groundOffset.toFixed(4), target: +groundTarget.toFixed(4) }; },
      /** Test: ekran NDC → bölge (head/chest/waist/legs) veya null. */
      hitTest(nx, ny) { try { return apiHitTest ? apiHitTest(nx, ny) : null; } catch { return null; } },
      /** Python derinlik köprüsü: {depth, h, headroom} → gerekiyorsa kamerayı güncelle. */
      setDepthInfo(info) {
        try {
          const d = Number((info || {}).depth);
          const mx = Number((info || {}).maxDepth);
          depthInfo = {
            depth: (isFinite(d) && d > 0) ? d : 1,
            maxDepth: (isFinite(mx) && mx > 0) ? mx : 1.22,
            headroom: !!(info || {}).headroom,
            h: Number((info || {}).h) || 0,
          };
          placeCamera();
          return depthInfo;
        } catch { return null; }
      },
      /** Test: kemik bazlı tutma durumu (lean/pitch/accel). */
      holdState() {
        try {
          const st = physicsStates ? physicsStates.getMotionState() : null;
          const b = (n) => {
            const nd = nodes.get(n);
            if (!nd) return null;
            const e = nd.matrixWorld.elements;
            return { x: +e[12].toFixed(4), y: +e[13].toFixed(4), z: +e[14].toFixed(4) };
          };
          const rot = (n) => {
            const nd = nodes.get(n);
            return nd
              ? { x: +nd.rotation.x.toFixed(3), y: +nd.rotation.y.toFixed(3), z: +nd.rotation.z.toFixed(3) }
              : null;
          };
          return {
            pose: physicsStates ? physicsStates.pose : null,
            held: !!(physicsStates && physicsStates.isHeld),
            last: physicsStates ? physicsStates.last : null,
            landing: physicsStates && physicsStates.last ? physicsStates.last.landing : 0,
            grab: st ? st.grab : null,
            channels: st,
            motion: lastMotion,
            rot: {
              hips: rot('hips'), spine: rot('spine'), chest: rot('chest'),
              leftUpperArm: rot('leftUpperArm'), rightUpperArm: rot('rightUpperArm'),
              leftUpperLeg: rot('leftUpperLeg'), rightUpperLeg: rot('rightUpperLeg'),
              leftLowerLeg: rot('leftLowerLeg'), leftFoot: rot('leftFoot'),
            },
            world: { hips: b('hips'), head: b('head'), leftHand: b('leftHand'), leftFoot: b('leftFoot') },
          };
        } catch { return null; }
      },
      /** Test/panel: yaklaş (forward) / uzaklaş (back) / yön. */
      walk(dir) { api.setLocomotion(dir); },
      /** Test/panel: 1.6 s sağa-sola taşıma + bırakma (sallanma gözlemi). */
      holdTest() {
        try {
          if (physicsStates) physicsStates.setPose('grabbed');
          applyState('idle');
          const t0 = performance.now();
          const step = () => {
            const t = (performance.now() - t0) / 1000;
            if (t > 1.6) {
              if (physicsStates) physicsStates.setPose('falling');
              api.debug.setMotion(0, 0);
              setTimeout(() => { if (physicsStates) physicsStates.setPose('landing'); }, 260);
              return;
            }
            const vx = Math.sin(t * Math.PI * 2 * 0.8) * 900;   // px/s
            if (physicsStates) physicsStates.setMotion(vx, 0);
            requestAnimationFrame(step);
          };
          requestAnimationFrame(step);
          return true;
        } catch { return false; }
      },
      bump() { try { if (physicsStates) physicsStates.kick(); } catch { /* yoksay */ } },
      reportState(payload) { reportCharacterState(payload); },
      listClips() { return loadAnimationPack().then((p) => (p ? p.keys.slice() : [])); },
    },
  };
  win.__lucy = api;
  return api;
}
