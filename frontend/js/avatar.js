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
import { loadBodyOff, isOff } from './vrm/bodyOff.js';
import { loadAnimationPack, registerInlineClip, ownClipReady, compiledOf } from './vrm/packedClips.js';
import { createActionTracker, exprTrack } from './vrm/ownClips.js';
import { SpringBoneTuner } from './vrm/springBoneTuner.js';
import { SpringColliders } from './vrm/springColliders.js';
import { GazeController } from './vrm/gazeController.js';
import { BodyLayer } from './vrm/bodyLayer.js';
import { InteractionController } from './vrm/interactionController.js';
import { PhysicsStates } from './vrm/physicsStates.js';
import { clientLog } from './systemLog.js';
import { perfOn, perfFrame } from './perfProbe.js';
import { minFrameGapMs, nextDelayMs, clampDt, changedFast } from './frameBudget.js';
import { withToken, qtSecret } from './auth.js';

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
// C5 X1 crossing flight: additive leg tuck over the mixer while she is in the air (shell `__lucy.flight`).
const FLIGHT_OUT_S = 0.3;            // tuck ease-out under the landing crouch
const FLIGHT_FADE_MIN = 0.1, FLIGHT_FADE_MAX = 0.6;   // base crossfade bounds at takeoff (s)
const SEAT_FADE_MAX = 1.0;           // sliding off a seat: the seat unfolds over the whole fall (shell: ~t_air)
// X1 r4: the seat unfold starts with the scoot over the edge (shell `__lucy.unseat`, before the takeoff), so a late
// `flight` message or a stalled frame cannot squeeze it; it spans scoot + fall.
const UNSEAT_FADE_MIN = 0.3, UNSEAT_FADE_MAX = 1.4;
// Crossing crouch (launch dip / landing squash), applied ADDITIVELY on the clip legs, feet kept on the floor by
// lowering the root. physicsStates' landing spring writes absolute leg targets at full weight, which cut the clip's
// bent knee to its targets in one frame (probe: 43-75 rad/s on the legs at every crossing landing).
// X1 r3: the legs are a critically damped spring driven by a LOAD (no velocity kick, so no one-frame dip): the
// landing load is the impact, saturating (the legs absorb a hard landing over a longer time, not deeper without
// limit) and released as the legs take it; the brace load is held until the takeoff releases it.
const CROUCH_OMEGA = 16.0;           // leg spring (1/s), zeta = 1
const CROUCH_LOAD_MAX = 0.95, CROUCH_LOAD_SAT = 0.55;   // load = MAX * tanh(impact / SAT)
const CROUCH_ABSORB_S = 0.12, CROUCH_ABSORB_K = 0.06;   // load release time = S + K * impact
const BRACE_LOAD = 0.6;              // launch dip load per unit plan crouch
const LAND_PREDICT_MAX_MS = 5000;    // a predicted touchdown further than this from now is not trusted (clocks)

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
  // Web views (phone / PC page) draw a big canvas: cap the pixel ratio there (the desktop pet keeps its own).
  const WEB_DPR_MAX = 1.5;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, mode === 'full' ? 2 : WEB_DPR_MAX));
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
  let mouthTone = null;   // brightness of the sound now (lip_sync `tone`, 0 dark o/u .. 1 bright e/i); null = unknown
  let vrm = null;
  let useClips = false;                       // paket klipleri hazır mı?
  let anim = null;
  let movement = null;
  let actionTracker = null;                   // per-frame evidence for action_done (ownClips.js)
  let face = null;
  let speechGesture = null;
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
  let flightSt = null;        // C5 X1: {on, t, dur, w0, w, tuck, k, lead, landAt, imp} while airborne / easing out
  // C5 X1: crouch spring (x > 0 = crouched) driven by load P * exp(-t / tau) (tau Infinity = held).
  const crossCrouch = { x: 0, v: 0, P: 0, tau: Infinity, t: 0 };
  let seatUnfoldEnd = 0;      // performance.now() at which a shell-started seat unfold (edge_sit scoot) completes
  const unfolding = () => performance.now() < seatUnfoldEnd;
  let crossLandHold = 0;      // performance.now() of a predicted touchdown: the late `landing` pose must not squash
  const LAND_HOLD_MS = 1500;  // ... within this long (an aborted flight's later normal drop squashes as usual)
  let crossC = 0, crossDrop = 0;        // current crouch amount, root drop that keeps the feet on the floor
  let apiHitTest = null;      // raycast isabet testi (api.debug.hitTest)
  /** @type {{cx:number,minY:number,maxY:number,H:number,W:number,pad:number,bust:null|{ty:number,dist:number}}} */
  let frame = { cx: 0, minY: 0, maxY: 1.75, H: 1.75, W: 0.5, pad: 0.008, bust: null };
  let framings = null;   // { bust, full } once the VRM is measured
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
  // Gönderilen ama sunucudan `command_ack` alınmamış komutlar: aynı kimlikle yeniden bağlanınca bir kez daha yollanır,
  // sunucu aynı kimliği ikinci kez uygulamaz. Aynı sokette ikinci kez yollanmaz.
  // Otomatik yeniden deneme yalnızca teslim güvenliği penceresidir (asistan/kişilik süre sınırı değil):
  // sunucudaki _COMMAND_DEDUP_TTL = 300000 ms (300 sn); 240 sn bu pencerenin 60 sn altında kalır.
  const COMMAND_RETRY_WINDOW_MS = 240000;
  const MAX_PENDING_COMMANDS = 64;
  const pendingCommands = new Map();
  let commandSeq = 0;

  function newCommandId() {
    try {
      if (typeof crypto !== 'undefined' && crypto && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
    } catch { /* yoksay */ }
    commandSeq += 1;
    return 'cmd-' + Date.now().toString(36) + '-' + commandSeq.toString(36) + '-' + Math.random().toString(36).slice(2, 10);
  }

  function clearPendingCommandTimer(item) {
    if (item && item.expiryTimer != null) {
      clearTimeout(item.expiryTimer);
      item.expiryTimer = null;
    }
  }

  function expirePendingCommand(id) {
    const item = pendingCommands.get(id);
    if (!item) return;
    clearPendingCommandTimer(item);
    pendingCommands.delete(id);
    if (onMessage) onMessage({ type: 'command_delivery_uncertain', id });
  }

  function expireDuePendingCommands() {
    const now = Date.now();
    for (const [id, item] of Array.from(pendingCommands)) {
      if (now - item.createdAt >= COMMAND_RETRY_WINDOW_MS) expirePendingCommand(id);
    }
  }

  function schedulePendingExpiry(item) {
    clearPendingCommandTimer(item);
    const delay = Math.max(0, item.createdAt + COMMAND_RETRY_WINDOW_MS - Date.now());
    item.expiryTimer = setTimeout(() => {
      item.expiryTimer = null;
      expireDuePendingCommands();
      if (pendingCommands.has(item.id)) schedulePendingExpiry(item);
    }, delay);
  }

  function sendPendingCommands() {
    if (!ws || ws.readyState !== 1) return;
    expireDuePendingCommands();   // tarayıcı zamanlayıcıları askıya alınabilir: yeniden bağlanınca göndermeden önce süresi dolanı at
    const socket = ws;
    for (const item of pendingCommands.values()) {
      if (item.sentOn === socket) continue;
      try {
        socket.send(JSON.stringify(item.payload));
        item.sentOn = socket;
      } catch (err) {
        clientLog('warning', 'ws', 'komut gönderilemedi: ' + (err?.message || err));
        break;
      }
    }
  }
  let bodyReady = false;   // body messages are drawn only once the VRM + clips are loaded
  // One Lucy, several views (core/body_views): only the LEAD view picks her small moves (idle fidgets, mood
  // gestures) and sends them; the other views mirror them (`body_fx`). The desktop page leads until told.
  let isLead = mode === 'full';
  let shown = true;        // the page's own layout shows the avatar (the phone's admin tab hides it)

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
    if (mode !== 'full') {
      // Engineering bound for a big monitor: at most ~2.4 MP drawn (1920x1080 at 1.15x); CSS size unchanged.
      const want = Math.min(window.devicePixelRatio || 1, WEB_DPR_MAX);
      renderer.setPixelRatio(Math.max(0.75, Math.min(want, Math.sqrt(2.4e6 / Math.max(1, w * h)))));
    }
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

  // --- Wardrobe (core/wardrobe): the backend says which outfit she wears; this page loads exactly that file and
  // reports back (`outfit_state`) once it is on screen or could not be loaded. That report is the only proof of a
  // change. A different outfit id arriving later (`outfit` message) reloads the whole page: the body keeps nothing but
  // the model (window position = the shell, pose / state / conversation = backend, re-applied on every page load).
  let outfitId = null;       // the outfit id this page asked for (null: an explicit modelUrl, or the backend was unreachable)
  let outfitReport = null;   // {id, ok, err}: sent as soon as the socket is open
  async function resolveModel() {
    if (modelUrl !== '/model.vrm') return modelUrl;
    try {
      const r = await fetch('/api/wardrobe/now', { cache: 'no-store' });
      const d = await r.json();
      if (d && d.id && d.url) { outfitId = String(d.id); return d.url; }
    } catch { /* the bare URL serves the current outfit too */ }
    return modelUrl;
  }
  function sendOutfitReport() {
    try {
      if (outfitReport && ws && ws.readyState === 1) {
        ws.send(JSON.stringify({ type: 'outfit_state', ...outfitReport }));
        outfitReport = null;
      }
    } catch { /* yoksay */ }
  }

  // --- VRM yükle + motoru kur ---
  let loadedUrl = modelUrl;
  resolveModel().then((url) => { loadedUrl = url; return loadVRM(url); }).then(async ({ vrm: loaded }) => {
    vrm = loaded;
    clientLog('info', 'avatar', 'VRM yüklendi: ' + loadedUrl);
    if (outfitId) outfitReport = { id: outfitId, ok: true };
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
    // Phone (2026-11-26): both framings kept so the page can switch bust card <-> full body behind the chat.
    framings = {
      bust: { cx: center.x, minY, maxY, H, W: bodyW, pad: 0.02, bust: { ty: minY + H * 0.82, dist: fitDist * 0.6 } },
      // Ayak tabanı sabit: alt boşluk her pencere yüksekliğinde ~1 px.
      full: { cx: center.x, minY, maxY, H, W: bodyW, pad: mode === 'bust' ? 0.1 : FIT_PAD, bust: null },
    };
    frame = mode === 'bust' ? framings.bust : framings.full;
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
    actionTracker = createActionTracker(movement, onActionEnd);
    face = new Face();
    speechGesture = new SpeechGesture(movement, {
      getState: () => input.state,
      getEmotion: () => input.emotion,
      getAmp: () => input.amp,
    });
    loadBodyOff();   // the one switch-off list (config/body_off.json) for the pickers below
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
      playClip: (url) => {
        if (isLead) sendFx('clip', url);   // mood gestures / touch reactions: the other views mirror the lead
        return useClips && movement ? movement.playOnce(url, { lockPosition: true }) : Promise.resolve(false);
      },
      playUpperBodyClip: (url) => (useClips && movement ? movement.playUpperBodyOnce(url, { fade: 0.3 }) : Promise.resolve(false)),
      getPosture: () => posture,
      reportState: (payload) => reportCharacterState(payload),
      isBusy: () => !!(movement && (movement.isExternalPlaying || movement.isUpperPlaying)),
    });
    interaction.passive = !isLead;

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
    bodyReady = true;
    reportView();   // she is drawn here only now: the desktop window may hide (no moment with no Lucy)
    sendOutfitReport();
    if (!ws) connect();   // phone ('bust') is already connected: chat must not wait for the 16.8 MB model
  }).catch((err) => {
    console.error('[avatar] VRM yüklenemedi:', err);
    clientLog('error', 'avatar', 'VRM yüklenemedi: ' + (err?.message || err));
    // Tell the backend honestly (it keeps the previous outfit and sends every view back to it); the socket is needed
    // for that even though the body never came up.
    if (outfitId) outfitReport = { id: outfitId, ok: false, err: String(err?.message || err).slice(0, 120) };
    if (outfitReport) { if (!ws) connect(); else sendOutfitReport(); }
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
    const socket = new WebSocket(withToken(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`));
    ws = socket;
    socket.onopen = () => {
      if (ws !== socket) { try { socket.close(); } catch { /* yoksay */ } return; }
      retry = 1000;
      clearInterval(pingT);
      pingT = setInterval(() => ws === socket && socket.readyState === 1 && socket.send('{"type":"ping"}'), 20000);
      clientLog('info', 'ws', 'bağlandı');
      if (onMessage) onMessage({ type: '_open' });
      hydrateEmotion();
      reportView();
      sendOutfitReport();
      sendPendingCommands();
    };
    socket.onmessage = (ev) => {
      if (ws !== socket) return;
      let d; try { d = JSON.parse(ev.data); } catch { return; }
      handle(d);
    };
    socket.onclose = () => {
      if (ws !== socket) return;
      clearInterval(pingT);
      pingT = null;
      for (const item of pendingCommands.values()) if (item.sentOn === socket) item.sentOn = null;
      clientLog('warning', 'ws', 'kapandı, yeniden bağlanma ' + retry + 'ms');
      if (onMessage) onMessage({ type: '_close' });
      setTimeout(() => { if (ws === socket) connect(); }, retry);
      retry = Math.min(retry * 1.6, 8000);
    };
    socket.onerror = () => {
      clientLog('warning', 'ws', 'bağlantı hatası');
      if (ws === socket) { try { socket.close(); } catch { /* yoksay */ } }
    };
  }

  // Cümle araları 'speaking -> idle -> speaking' titremesin: idle geçişi geciktir.
  let idleTimer = null, emoTimer = null, emoUntil = 0;
  function applyState(v) {
    const prev = input.state;
    input.state = v;
    clientLog('debug', 'anim', 'state ' + v);
    if (v !== 'speaking') targetAmp = 0;
    if (useClips && anim) anim.setState(v);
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

  // An own move written for a posture (compiled `base` sit / lie, A3) ends when the posture changes to another one: it was
  // solved against that pose, so over a different base it would drag the torso and arms back into the old pose. A LOOP
  // (compiled `loop`, up to 12 s) without a `base` is a standing move and counts the same way: sitting down must not leave
  // its arms in the air for the rest of the loop. A one-shot move without any new field (every move before A3) is never
  // touched by this.
  const POSE_BASE_KIND = { sitting: 'sit', ledge_sitting: 'sit', lying_side: 'lie', sleeping: 'lie' };
  let ownBaseMove = null;   // { id, base, layer, loop } of the posture-bound / looping own move that is playing
  function stopOwnBaseMove() {
    const m = ownBaseMove;
    if (!m || !movement) return;
    ownBaseMove = null;
    // the tracker then reports it honestly as interrupted
    try { if (m.layer === 'full') movement.stop(); else movement.stopUpper(0.3); } catch { /* yoksay */ }
  }
  function endOwnBaseMove(pose) {
    if (!ownBaseMove) return;
    if ((POSE_BASE_KIND[pose] || 'stand') === ownBaseMove.base) return;
    stopOwnBaseMove();
  }

  // Own-move expression layer (a `lucyclip` with an `expr` track): weights are applied right after `face.update`,
  // eased in/out at the clip's ends. `face.update` / the blink logic re-set every value each frame, so dropping the
  // layer restores them without any bookkeeping. Mouth visemes are never in the track (ownClips.OWN_EXPR_KEYS).
  const OWN_EXPR_EASE_S = 0.25;
  let ownExpr = null;   // { id, fn, dur, t, env, ending }
  function startOwnExpr(id, fn) {
    ownExpr = { id, fn, dur: fn.duration, t: 0, env: ownExpr ? ownExpr.env : 0, ending: false };
  }
  function applyOwnExpr(dt) {
    const x = ownExpr;
    if (!x) return;
    x.t += dt;
    const want = (!x.ending && x.t < x.dur - OWN_EXPR_EASE_S) ? 1 : 0;
    x.env = damp(x.env, want, 10, dt);
    const em = vrm && vrm.expressionManager;
    if (em && x.env > 0.002) {
      const w = x.fn(x.t);
      for (const k of x.fn.keys) {
        try { const cur = em.getValue(k) || 0; em.setValue(k, cur + (w[k] - cur) * x.env); } catch { /* yoksay */ }
      }
    }
    if (want === 0 && x.env < 0.01) ownExpr = null;
  }

  // action_done is EVIDENCE: { type, id, ok, played_s, aborted, reason }. ok is true only for an action that really ran
  // (a found clip played to its end with its mixer weight >= 0.5 for >= 80 % of the time it should be strong, see
  // ownClips.createActionTracker). The server ignores fields it does not know (older servers read just `id`).
  function sendActionDone(id, ev = {}) {
    try {
      if (!ws || ws.readyState !== 1) return;
      const ok = ev.ok === true;
      ws.send(JSON.stringify({
        type: 'action_done', id, ok, played_s: Number(ev.played_s) || 0, aborted: ev.aborted === true,
        reason: ok ? '' : String(ev.reason || 'failed'),
      }));
    } catch { /* yoksay */ }
  }

  // The tracker measured one clip action to its end (or its failure).
  function onActionEnd(id, ev) {
    const d = ev.detail || {};
    clientLog(ev.ok ? 'info' : 'warning', 'anim',
      `aksiyon bitti: ${id} ok=${ev.ok} played=${ev.played_s}s strong=${d.ratio}${ev.reason ? ' reason=' + ev.reason : ''}`);
    if (ownExpr && ownExpr.id === id) ownExpr.ending = true;
    if (ownBaseMove && ownBaseMove.id === id) ownBaseMove = null;
    sendActionDone(id, ev);
    if (!ev.aborted) applyState('idle');   // a cut-off one: whoever cut it owns the state now
  }

  // Play one clip as an action (a pak clip or one of her own moves) and report it honestly.
  // layer 'full': net travel stripped, in-place sway kept (clipUtils): a flip/run no longer leaves the window and snaps
  // back at the fade, and the start offset matches the base loop. layer 'upper': upper body only over the live base,
  // so she can walk or sit and gesture.
  async function playClipAction(id, url, layer, { own = false, expr = false } = {}) {
    let found = false;
    try {
      // An own clip is fetched and built first: a failure is then never cached by the controller (it keeps nulls).
      found = (!own || await ownClipReady(url, vrm)) && await movement.has(url);
    } catch (e) {
      clientLog('error', 'anim', 'aksiyon klibi hatası ' + id + ': ' + (e?.message || e));
    }
    if (!found) {
      clientLog('warning', 'anim', 'aksiyon klibi yok: ' + id + ' -> ' + url);
      sendActionDone(id, { ok: false, reason: 'no_clip' });
      return;
    }
    try {
      clientLog('info', 'anim', 'aksiyon: ' + id + ' -> ' + url + ' (' + layer + ')');
      applyState('acting');
      if (own && expr) {
        const c = compiledOf(url);
        const fn = c ? exprTrack(c) : null;
        if (fn && fn.keys.length) startOwnExpr(id, fn);
      }
      if (own) {
        const cb = compiledOf(url);
        const kind = !cb ? '' : (cb.base === 'sit' || cb.base === 'lie') ? cb.base : (cb.loop ? 'stand' : '');
        ownBaseMove = kind ? { id, base: kind, layer, loop: !!cb.loop } : null;
      }
      const entry = actionTracker.begin(id, layer, { fade: 0.3 });
      const p = layer === 'upper'
        ? movement.playUpperBodyOnce(url, { fade: 0.3 })
        : movement.playOnce(url, { lockPosition: true });
      actionTracker.attach(entry, p);   // reports once, from the per-frame evidence (tick)
    } catch (e) {
      console.warn('[avatar] aksiyon klibi hatası:', id, e);
      clientLog('error', 'anim', 'aksiyon hatası ' + id + ': ' + (e?.message || e));
      sendActionDone(id, { ok: false, reason: 'error' });
      applyState('idle');
    }
  }

  // Pack missing (no mixer clips): the old procedural body. One done per action: a finite one reports itself when it
  // ends (behavior.consumeDone in tick), a continuous one (walk/run/dance) is reported as started.
  const legacyStart = new Map();
  function legacyAction(id, params) {
    behavior.trigger(id, params);
    const a = behavior.action;
    if (!a || a.id !== id) { sendActionDone(id, { ok: false, reason: 'unknown_action' }); return; }
    if (a.dur === Infinity) sendActionDone(id, { ok: true });
    else legacyStart.set(id, performance.now());
  }

  const OWN_ACTION_ID = /^own_[A-Za-z0-9_-]{1,64}$/;

  function handleAction(id, params = {}) {
    id = String(id || '');
    if (id === 'stop') {
      if (useClips && movement) movement.stop();
      behavior.trigger('stop');
      sendActionDone('stop', { ok: true });
      applyState('idle');
      return;
    }
    // Otururken tam gövde jesti taban klibi ezmesin: yalnız üst vücut.
    // Otururken HER aksiyon yalnız üst vücut (duruş geçişleri backend otoritesinden gelir).
    const seated = isSeatedPosture();
    if (id.startsWith('own_')) {
      // One of her own moves: the clip URL comes with the action (`lucyclip:<id>@<rev>`), layer 'upper' (default) or 'full'.
      const p = params && typeof params === 'object' ? params : {};
      const url = typeof p.clip === 'string' ? p.clip : '';
      if (!OWN_ACTION_ID.test(id)) { sendActionDone(id, { ok: false, reason: 'unknown_action' }); return; }
      if (!url) { sendActionDone(id, { ok: false, reason: 'no_clip' }); return; }
      if (!useClips || !movement) { sendActionDone(id, { ok: false, reason: 'no_body' }); return; }
      if (url.startsWith('lucyclip-inline:') && p.compiled) registerInlineClip(url, p.compiled);
      playClipAction(id, url, (seated || p.layer !== 'full') ? 'upper' : 'full', { own: true, expr: p.expr !== false });
      return;
    }
    if (!useClips || !movement) { legacyAction(id, params); return; }
    const key = ACTION_CLIPS[id];
    const url = key && CLIPS[key];
    if (!url) {
      behavior.trigger(id, params);   // clip mode: a no-op by design; nothing played, so nothing is "done"
      clientLog('warning', 'anim', 'bilinmeyen aksiyon: ' + id);
      sendActionDone(id, { ok: false, reason: 'unknown_action' });
      return;
    }
    playClipAction(id, url, seated ? 'upper' : 'full');
  }

  function sendFx(kind, url) {
    try { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'body_fx', kind, url: url || '' })); } catch { /* yoksay */ }
  }

  // View kinds (core/body_views): the desktop pet, the PC page (/pc: takes her body), any other page (a mirror).
  function viewKind() {
    if (mode === 'full') return 'masaustu';
    return document.body && document.body.dataset.page === 'pc' ? 'pc' : 'web';
  }

  // Honest "in front of him" for the PC page (6g): `document.hidden` is false for a tab that sits behind other windows,
  // so the desktop body hid for a page nobody saw. The page counts as in front only while its window has focus or the
  // pointer moved over it lately (a covered page gets neither). The desktop shell / phone pages keep Page Visibility.
  const POINTER_FRESH_MS = 20000;   // engineering: pointer evidence goes stale (nobody is over the page any more)
  let lastPointerAt = 0;
  function inFrontOfHim() {
    if (document.hidden) return false;
    if (viewKind() !== 'pc') return true;
    let focused = false;
    try { focused = document.hasFocus(); } catch { /* yoksay */ }
    return focused || (Date.now() - lastPointerAt) < POINTER_FRESH_MS;
  }
  let lastReportedVisible = null;

  /** Tell the server what this view is and whether her avatar is on its screen now (Page Visibility + layout +
   *  in-front evidence). Re-evaluated on focus/blur/pointer and on a slow timer so a covered page gives her back. */
  function reportView() {
    try {
      if (ws && ws.readyState === 1) {
        const visible = !!(bodyReady && shown && inFrontOfHim());
        lastReportedVisible = visible;
        ws.send(JSON.stringify({ type: 'view', kind: viewKind(), visible }));
      }
    } catch { /* yoksay */ }
  }
  function reevaluateView() {
    const visible = !!(bodyReady && shown && inFrontOfHim());
    if (visible !== lastReportedVisible) reportView();
  }
  document.addEventListener('visibilitychange', reportView);
  window.addEventListener('focus', reportView);
  window.addEventListener('blur', () => setTimeout(reevaluateView, 150));   // focus may only have moved inside the page
  window.addEventListener('pointermove', () => {
    const wasStale = (Date.now() - lastPointerAt) >= POINTER_FRESH_MS;
    lastPointerAt = Date.now();
    if (wasStale) reevaluateView();
  }, { passive: true });
  setInterval(reevaluateView, 4000);   // engineering: pointer evidence expiring / a window covering the page has no event
  window.addEventListener('pagehide', () => { shown = false; reportView(); });

  /** A small move the lead view picked: mirror it here (never over a seat, a hold or a walk). */
  function mirrorFx(d) {
    if (!bodyReady || isLead || !movement || !useClips) return;
    if (physicsStates && (physicsStates.isHeld || physicsStates.isPosture)) return;
    if (walkDir || walkLoading || movement.isExternalPlaying) return;
    if (d.kind === 'smile') { input.emotion = 'happy'; emoUntil = Date.now() + 2600; return; }
    if (d.url && !isOff(d.url)) movement.playOnce(String(d.url), { lockPosition: true }).catch(() => {});
  }

  // Server messages that change what her body draws end a low-rate wait at once (frameBudget; engineering).
  const WAKE_TYPES = new Set(['state', 'emotion', 'lucy_emotion', 'blush', 'lip_sync', 'action', 'posture', 'body_fx',
    'beden_durum', 'outfit']);
  function handle(d) {
    if (WAKE_TYPES.has(d.type)) markActive();
    if (d.type === 'view_role') {
      isLead = !!d.lead;
      if (interaction) interaction.passive = !isLead;
      return;
    }
    if (d.type === 'body_fx') { mirrorFx(d); return; }
    if (d.type === 'outfit') {
      // The wardrobe authority named another outfit than the one this page asked for: reload (clean model swap).
      if (outfitId && d.id && String(d.id) !== outfitId) {
        clientLog('info', 'avatar', 'kıyafet değişti: ' + outfitId + ' -> ' + d.id + ' (sayfa yenileniyor)');
        location.reload();
      }
      return;
    }
    if (d.type === 'command_ack') {
      const id = typeof d.id === 'string' ? d.id : '';
      if (id && pendingCommands.has(id)) {
        clearPendingCommandTimer(pendingCommands.get(id));
        pendingCommands.delete(id);
      }
      if (onMessage) onMessage(d);
      return;
    }
    if (!bodyReady) { if (onMessage) onMessage(d); return; }   // chat/state UI works before the body loads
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
      if (!api.localAmp) { targetAmp = d.value; mouthTone = Number.isFinite(d.tone) ? d.tone : null; }
    } else if (d.type === 'action') {
      handleAction(d.id, d.params || {});
    } else if (d.type === 'unity_body') {
      // her Unity body draws her now: this canvas keeps rendering (hit mask, touch, drag read it) but is not seen
      renderer.domElement.style.transition = 'opacity 0.18s';
      renderer.domElement.style.opacity = d.on ? '0' : '1';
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
    markActive();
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
    markActive();   // the head will turn: full rate while it does (sent only on a change)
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
  let gapLogT = 0;
  // --- Frame budget (frameBudget.js): the draw rate follows what her body is doing. Every vsync while she moves, talks,
  // gestures, is held or something settles; ~IDLE_FPS once nothing has changed for HOLD_MS. The next frame is asked for
  // after a timer (so the compositor is not driven at 144-240 Hz for a still body); any sign of activity wakes it at once.
  const FULL_RATE_PARAM = (() => { try { return new URLSearchParams(location.search).get('fps') === 'full'; } catch { return false; } })();
  let renderTimer = 0;            // pending setTimeout before the next requestAnimationFrame (0 = a frame is already asked)
  let lastActiveAt = performance.now();
  let motionBusy = false;         // the window is moving / being thrown (physicsStates energy), set by the frame
  let lastSig = null, lastSigAt = 0, lastPose = '', lastEmo = '';
  /** Anything that just happened (a message, a pointer, a shell call) counts as activity and ends a wait at once. */
  function markActive() {
    lastActiveAt = performance.now();
    if (renderTimer) { clearTimeout(renderTimer); renderTimer = 0; requestAnimationFrame(tick); }
  }
  document.addEventListener('visibilitychange', markActive);
  window.addEventListener('focus', markActive);
  window.addEventListener('pointermove', markActive, { passive: true });
  window.addEventListener('keydown', markActive, { passive: true });
  /** True while the body needs every vsync: loading, any non-idle state, a clip / walk / hold / flight / camera or gaze
   *  settle. Reads state only; the hold time after the last activity lives in minFrameGapMs. */
  function bodyBusy(now) {
    if (!shown) return false;
    if (!vrm || !bodyReady) return true;
    if (input.state !== 'idle' || pointerPressed || shakeT > 0 || flightSt || motionBusy) return true;
    if (walkDir || walkLoading) return true;
    if (movement && (movement.isExternalPlaying || movement.isUpperPlaying)) return true;
    if (behavior && behavior.gait && behavior.gait.on) return true;
    if (physicsStates && physicsStates.isHeld) return true;
    if (gaze && gaze.cursor && now - gaze.cursor.lastMove < 1500) return true;   // the cursor is moving: she follows it
    const pose = physicsStates ? String(physicsStates.pose) : '';
    if (pose !== lastPose || input.emotion !== lastEmo) { lastPose = pose; lastEmo = input.emotion; return true; }
    // Smooth quantities still converging (look, camera, crouch, mouth, blush, facing): moving faster than the epsilon.
    const sig = [facing, distScale, liftPx, crossC, input.amp, input.blush,
      gaze ? gaze.look.x : 0, gaze ? gaze.look.y : 0, gaze ? gaze.weight : 0, gaze ? gaze.bodyYaw : 0];
    const moved = changedFast(lastSig, sig, (now - lastSigAt) / 1000);
    lastSig = sig; lastSigAt = now;
    return moved;
  }
  function scheduleNext(frameStart) {
    renderTimer = 0;
    const now = performance.now();
    let active = true;
    try { active = bodyBusy(now); } catch { active = true; }
    if (active) lastActiveAt = now;
    // Opt-out for deterministic probes (virtual clock) and A/B measurements: `?fps=full` or window.__lucyFullRate.
    const gap = (window.__lucyFullRate || FULL_RATE_PARAM) ? 0 : minFrameGapMs({ active, sinceActiveMs: now - lastActiveAt });
    if (gap <= 0) { requestAnimationFrame(tick); return; }
    renderTimer = setTimeout(() => { renderTimer = 0; requestAnimationFrame(tick); }, nextDelayMs(gap, now - frameStart));
  }
  function tick() {
    const t0 = performance.now();
    try { drawFrame(); } finally { scheduleNext(t0); }
  }
  function drawFrame() {
    if (!shown) { clock.getDelta(); return; }   // the page hides her (admin tab): no body work, no draw
    const rawDt = clock.getDelta();
    const dt = clampDt(rawDt, 0.05);
    const perfT0 = perfOn() ? performance.now() : 0;   // opt-in frame probe (JARVIS_BODY_TELEMETRY=1)
    // Render-stall evidence (X1 live: content froze ~0.3-0.4 s around crossings): a long frame gap is logged with
    // what the body was doing, so a slot can tell a renderer stall from a shell (window) stall.
    if (rawDt > 0.15 && clock.elapsedTime - gapLogT > 1) {
      gapLogT = clock.elapsedTime;
      // > 0.3 s is a visible freeze (warning); shorter gaps are body telemetry (server drops them unless
      // JARVIS_BODY_TELEMETRY=1), so normal use under load does not fill system.log.
      clientLog(rawDt > 0.3 ? 'warning' : 'debug', 'render', `frame gap ${(rawDt * 1000).toFixed(0)}ms pose=${posture}`
        + ` flight=${flightSt ? (flightSt.on ? 'air' : 'out') : 'none'} crouch=${crossC.toFixed(2)}`);
    }
    input.amp = damp(input.amp, targetAmp, 60, dt);   // light: the server envelope is already 40 fps (less lag)
    if (vrm) {
      if (useClips) {
        // mixer kemikleri yazar → animManager baş/boyun üzerine yazar → face yüz → vrm.update
        const heldNow = !!(physicsStates && physicsStates.isHeld);
        const setupNow = !!(physicsStates && physicsStates.isPosture);
        if (gaze) gaze.preUpdate(dt, { state: input.state, held: heldNow });
        movement.update(dt);
        if (actionTracker) actionTracker.tick(dt);   // action_done evidence: read-only on the mixer weights
        anim.update(dt);
        face.update(vrm, { emotion: input.emotion, state: input.state, amp: input.amp, tone: mouthTone, blush: input.blush, t: anim.stateTimer }, dt);
        applyOwnExpr(dt);   // her own move's expression track, over the face (no-op without one)
        // Tutulurken/otururken jest/klip katmanları kapanır → poz çakışması olmaz.
        if (speechGesture && !heldNow) speechGesture.update(dt);
        // No idle fidget clip: her idle is the base loop; a move is her own decision (Eray 2026-12-15).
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
        // Body telemetry only (the server dropped it otherwise after a POST every 0.5 s; perf slice 2026-11-23).
        legLogT += dt;
        if (legLogT > 0.5 && perfT0) {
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
        if (perfT0 && (Math.abs(facingTgt) > 0.01 || Math.abs(facing) > 0.01)) {   // debug: telemetry only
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
        applyCrossing(dt);
        const ms = physicsStates.getMotionState();
        motionBusy = ms.energy > 0.01 || physicsStates.held.accelEnergy > 0.01;   // the window moves / is flung (frame budget)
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
          springTuner.setCrouch(Math.max(landCrouch, crossC, physicsStates.isPosture ? 1 : 0));
        }
      }
      if (springTuner) springTuner.update(dt, clock.elapsedTime);
      if (anim && typeof anim.applyGazeHead === 'function') anim.applyGazeHead(nodes.get('head'));
      vrm.update(dt);
      applyGroundSnap(dt);
      if (crossDrop > 0) rootGroup.position.y -= crossDrop;   // X1 crouch: feet stay on the floor
      updateHitProxies();   // tıklama/poke proxy'leri son poza göre hizala
      const done = behavior.consumeDone();
      if (done) {
        const t0 = legacyStart.get(done.id);
        legacyStart.delete(done.id);
        if (done.id !== 'stop') sendActionDone(done.id, { ok: true, played_s: t0 ? (performance.now() - t0) / 1000 : 0 });   // 'stop' is reported by its handler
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

    if (perfT0) {
      const perfT1 = performance.now();
      renderer.render(scene, camera);
      perfFrame(rawDt * 1000, perfT1 - perfT0, performance.now() - perfT1, renderer);
    } else {
      renderer.render(scene, camera);
    }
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

  /** Drop physicsStates' own absolute landing squash; returns its impact (0..1.2). The crossing crouch takes it. */
  function takeLandingSpring() {
    const land = physicsStates && physicsStates._land;
    if (!land) return 0;
    const imp = Math.max(-land.x, 0);
    land.x = 0;
    land.v = 0;
    physicsStates._landTime = 0;
    return imp;
  }

  /** Landing load on the crouch spring: impact-scaled but saturating; a harder landing is absorbed for longer. */
  function landCrouch(imp) {
    const i = Math.max(0, Number(imp) || 0);
    if (i <= 0) return;
    const P = CROUCH_LOAD_MAX * Math.tanh(i / CROUCH_LOAD_SAT);
    const st = crossCrouch;
    const cur = Number.isFinite(st.tau) ? st.P * Math.exp(-st.t / st.tau) : st.P;
    if (P <= cur) return;   // a deeper load is already on the legs
    st.P = P;
    st.tau = CROUCH_ABSORB_S + CROUCH_ABSORB_K * i;
    st.t = 0;
  }

  /**
   * Touchdown of a crossing flight: the tuck eases out and the landing load goes on the legs NOW. Called by the
   * predicted touchdown (shell's ballistic landing time, so a late `landing` message cannot delay the crouch) or by
   * the landing message itself, whichever comes first; the other one is then a no-op.
   */
  function touchdown(imp, why) {
    const f = flightSt;
    if (!f || !f.on) return;
    f.on = false;
    f.t = 0;
    f.w0 = f.w;
    f.dur = FLIGHT_OUT_S;
    crossLandHold = performance.now();
    takeLandingSpring();
    landCrouch(imp);
    clientLog('info', 'locomotion', `touchdown (${why}) impact=${(+imp || 0).toFixed(2)}`);
  }

  /** The crossing flight ends: landed (the squash moves to the crouch spring) or aborted mid-air (a normal fall). */
  function endFlight() {
    if (!flightSt || !flightSt.on) return;
    if (physicsStates && physicsStates.pose === 'landing') {
      const imp = takeLandingSpring();
      touchdown(imp, 'landing');
      return;
    }
    flightSt.on = false;
    flightSt.t = 0;
    flightSt.w0 = flightSt.w;
    flightSt.dur = FLIGHT_OUT_S;
    if (physicsStates && physicsStates.pose === 'flight') {
      physicsStates.setPose(posture === 'falling' ? 'falling' : 'standing');
    }
    clientLog('info', 'locomotion', 'flight end');
  }

  /** Crouch spring step (zeta 1) toward its load; sub-stepped so a long frame stays stable. */
  function stepCrouch(st, dt) {
    const w = CROUCH_OMEGA;
    let left = Math.max(0, dt);
    while (left > 1e-6) {
      const h = Math.min(left, 1 / 240);
      left -= h;
      st.t += h;
      const L = Number.isFinite(st.tau) ? st.P * Math.exp(-st.t / st.tau) : st.P;
      st.v += (w * w * (L - st.x) - 2 * w * st.v) * h;
      st.x += st.v * h;
    }
    const L = Number.isFinite(st.tau) ? st.P * Math.exp(-st.t / st.tau) : st.P;
    if (L < 0.002 && Math.abs(st.x) < 0.002 && Math.abs(st.v) < 0.02) {
      st.x = 0; st.v = 0; st.P = 0; st.tau = Infinity; st.t = 0;
    }
  }

  /**
   * C5 X1 crossing layer (after the mixer and physicsStates), additive on the clip pose:
   * - flight tuck: weight eases in at takeoff and out under the landing (smoothstep, weight-continuous); the
   *   window's vertical speed shapes it (rising draws the knees up, a fast descent lets the legs reach down);
   * - predicted touchdown: the shell's ballistic landing time (wall clock) starts the landing on time;
   * - crouch: the launch dip / landing squash spring, the root lowered so the lowest bone stays where it was. The
   *   squat is balanced (thigh forward = shin back, foot flat) with the torso leaning in, so the head stays over the
   *   feet instead of tipping back.
   * Rig signs (measured with the probe): upperLeg -x = thigh forward, lowerLeg +x = knee flex, foot -x = toes up,
   * leftUpperArm +z / rightUpperArm -z = arm up.
   */
  function applyCrossing(dt) {
    const add = (name, ax, az) => {
      const n = nodes.get(name);
      if (n) { n.rotation.x += ax; if (az) n.rotation.z += az; }
    };
    if (flightSt && flightSt.on && flightSt.landAt > 0 && Date.now() >= flightSt.landAt) {
      touchdown(flightSt.imp, 'predicted');
    }
    const f = flightSt;
    if (f) {
      f.t += dt;
      const u = Math.min(1, f.t / f.dur);
      f.w = f.w0 + ((f.on ? 1 : 0) - f.w0) * (u * u * (3 - 2 * u));
      const h = Math.max(1, stageSize().h);
      const kT = Math.min(1, Math.max(0.35, 0.65 + (Number(lastMotion.vy) || 0) / (3 * h)));
      f.k = damp(f.k, kT, 6, dt);
      const a = f.w * f.tuck * f.k;
      if (a > 0.0005) {
        const lead = f.lead === 'left' ? 'left' : 'right', trail = lead === 'left' ? 'right' : 'left';
        add(lead + 'UpperLeg', -0.70 * a);
        add(lead + 'LowerLeg', 0.95 * a);
        add(trail + 'UpperLeg', -0.40 * a);
        add(trail + 'LowerLeg', 0.65 * a);
        add('spine', 0.08 * a);
      }
      if (f.w > 0.0005) {
        add('leftUpperArm', 0, 0.28 * f.w);
        add('rightUpperArm', 0, -0.28 * f.w);
      }
      if (!f.on && u >= 1) flightSt = null;
    }
    crossC = 0;
    crossDrop = 0;
    const cc = crossCrouch;
    if (cc.x !== 0 || cc.v !== 0 || cc.P > 0) {
      stepCrouch(cc, dt);
      crossC = Math.max(0, cc.x);
    }
    if (crossC > 0.0005 && !(physicsStates && physicsStates.isPosture)) {
      const low0 = lowestBoneY();
      const c = crossC;
      for (const side of ['left', 'right']) {
        add(side + 'UpperLeg', -0.70 * c);
        add(side + 'LowerLeg', 1.40 * c);
        add(side + 'Foot', -0.70 * c);
      }
      add('spine', 0.22 * c);
      add('chest', 0.10 * c);
      const low1 = lowestBoneY();
      if (Number.isFinite(low0) && Number.isFinite(low1)) crossDrop = Math.max(0, low1 - low0);
    }
  }

  /** Poz taban klibini yükle; yeni pozlar için tek yol. */
  async function setPoseBase(pose) {
    const p = String(pose || 'standing');
    posture = p;
    groundSnapOn = POSE_GROUND_SNAP.has(p);
    seatUnfoldEnd = 0;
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
    // X1 r4: already on idle (after a crossing flight): a new 0.3 s crossfade would squeeze a seat unfold or a
    // stride fade still running on its own schedule, so the base is left as it is.
    if (movement.baseUrl === CLIPS.idle) return;
    try {
      Promise.resolve(movement.setBase(CLIPS.idle, { fade: 0.30, lockPosition: true })).catch(() => {});
      clientLog('info', 'ledge', 'pose base -> idle');
    } catch { /* yoksay */ }
  }

  const api = {
    send(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); },
    // 6m: inside Lucy's own Qt window the shell injected a per-process secret (`core/local_session`); sending it makes this
  // typed text "typed in her own window" — the only typed channel a red-line approval at the PC accepts. Everywhere else
  // (the browser /pc page, the phone) there is no secret, the text is ordinary chat.
  sendCommand(text) {
    expireDuePendingCommands();
    if (pendingCommands.size >= MAX_PENDING_COMMANDS) return null;
    const id = newCommandId();
    const s = qtSecret();
    const payload = s ? { type: 'command', id, text, qt: s } : { type: 'command', id, text };
    const item = { id, text, payload, sentOn: null, createdAt: Date.now(), expiryTimer: null };
    pendingCommands.set(id, item);
    schedulePendingExpiry(item);
    sendPendingCommands();
    return id;
  },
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
    brace(dir, crouch) { try { api.debug.brace(dir, crouch); } catch { /* yoksay */ } },
    flight(dir, tuck, fade, landAt, impact) {
      try { api.debug.flight(dir, tuck, fade, landAt, impact); } catch { /* yoksay */ }
    },
    unseat(dir, fade) { try { api.debug.unseat(dir, fade); } catch { /* yoksay */ } },
    setPointer(pressed) { try { api.debug.setPointer(pressed); } catch { /* yoksay */ } },
    bump() { try { api.debug.bump(); } catch { /* yoksay */ } },
    reportState(payload) { try { api.debug.reportState(payload); } catch { /* yoksay */ } },
    get state() { return input.state; },
    get pose() { return posture; },
    get ready() { return !!vrm; },
    /** Phone: 'bust' (head and shoulders) or 'full' (whole body). No-op before the model loads. */
    setFraming(m) { if (framings && framings[m]) { frame = framings[m]; resize(); } },
    /** The page's own layout shows (true) or hides (false, e.g. the admin tab) her avatar: one-visible-body rule. */
    setShown(v) { shown = !!v; markActive(); reportView(); },
    get engine() { return { anim, movement, face, speechGesture, springTuner, springColliders, bodyLayer, physicsStates, gaze, interaction, useClips }; },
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
          // Crossing (X1): the real touchdown came before the predicted one -> land now (crouch spring, no squash).
          if (flightSt && flightSt.on) touchdown(v, 'landing');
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
          // Same for a looping full-body own move: it would stay over the walk base (legs frozen while the window slides).
          if (ownBaseMove && ownBaseMove.loop && ownBaseMove.layer === 'full') stopOwnBaseMove();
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
      /**
       * C5 X1 crossing: stop the walk clip but keep facing `dir` (left/right) for a jump / edge seat, and dip
       * `crouch` (0..1) as launch anticipation. The dip is a load on the crouch spring, held until the takeoff
       * releases it (the legs extend into the push-off). The shell decides when to take off.
       */
      brace(dir, crouch) {
        try {
          const YAW = { left: -Math.PI / 2, right: Math.PI / 2 };
          const d = String(dir || '').toLowerCase();
          if (walkDir) {
            walkDir = null;
            walkLoading = false;
            if (movement && movement.baseUrl === CLIPS.walk) movement.setBaseSpeed(WALK_CADENCE_MIN);
            // As setLocomotion('stop'): also when the walk clip is still loading (a short leg to the edge).
            if (movement && useClips) {
              if (movement.stopWalk) movement.stopWalk(CLIPS.idle, { fade: 0.28 });
              else movement.setBase(CLIPS.idle, { fade: 0.28, lockPosition: true });
            }
            applyState('idle');
          }
          if (d in YAW) facingTgt = YAW[d];
          const c = Math.min(1, Math.max(0, Number(crouch) || 0));
          if (c > 0 && !(physicsStates && physicsStates.isPosture)) {
            // The crossing crouch spring (additive): the brace load holds the dip until the takeoff.
            crossCrouch.P = Math.max(crossCrouch.P, BRACE_LOAD * c);
            crossCrouch.tau = Infinity;
            crossCrouch.t = 0;
          }
          clientLog('info', 'locomotion', `brace dir=${d} crouch=${c.toFixed(2)}`);
        } catch { /* yoksay */ }
      },
      /**
       * C5 X1 crossing flight. `dir` left/right = takeoff: the walk or seat base crossfades to idle over `fade` s
       * (the stride / the seat unfolds in the air instead of a cut), the tuck eases in (`tuck` 0..1 from the shell's
       * launch), and the posture 'falling' that follows is drawn as a flight: no held dangle, no hold camera, the
       * brace load is released (the legs extend). `landAt` (epoch ms) + `impact` (0..1.2): the shell's ballistic
       * touchdown; the landing crouch starts then even when the `landing` message is late. `dir` null = landed /
       * aborted: the tuck eases out under the landing crouch (load-driven spring, no one-frame squash).
       */
      flight(dir, tuck, fade, landAt, impact) {
        try {
          const YAW = { left: -Math.PI / 2, right: Math.PI / 2 };
          const d = String(dir || '').toLowerCase();
          if (d in YAW) {
            const seat = !(walkDir || walkLoading) && POSE_GROUND_SNAP.has(posture);
            const fd = Math.min(seat ? SEAT_FADE_MAX : FLIGHT_FADE_MAX, Math.max(FLIGHT_FADE_MIN, Number(fade) || 0.3));
            // Takeoff releases the brace load (critically damped: the legs extend, no rebound pop).
            if (crossCrouch.P > 0) { crossCrouch.P = 0; crossCrouch.tau = Infinity; crossCrouch.t = 0; }
            crossLandHold = 0;
            if (walkDir || walkLoading) {
              walkDir = null;
              walkLoading = false;
              if (movement && movement.baseUrl === CLIPS.walk) movement.setBaseSpeed(WALK_CADENCE_MIN);
              if (movement && useClips) {
                if (movement.stopWalk) movement.stopWalk(CLIPS.idle, { fade: fd });
                else movement.setBase(CLIPS.idle, { fade: fd, lockPosition: true });
              }
              applyState('idle');
            } else if (seat && movement && useClips) {
              // Sliding off a seat (edge_sit): the seat unfolds to standing over the whole fall (the mixer base is
              // the seat; physicsStates holds no seat pose), so a short render stall cannot show it as a cut.
              // Already unfolding since the scoot (`unseat`, X1 r4): that schedule stays, no second crossfade.
              groundSnapOn = false;
              groundTarget = 0;
              if (!unfolding()) {
                Promise.resolve(movement.setBase(CLIPS.idle, { fade: fd, lockPosition: true })).catch(() => {});
              }
            }
            facingTgt = YAW[d];
            const w = flightSt ? flightSt.w : 0;
            const la = Number(landAt) || 0;
            const trust = la > 0 && Math.abs(la - Date.now()) < LAND_PREDICT_MAX_MS;
            flightSt = { on: true, t: 0, dur: Math.max(0.12, Math.min(0.8 * fd, 0.5)), w0: w, w,
                         tuck: Math.min(1, Math.max(0, Number(tuck) || 0)), k: flightSt ? flightSt.k : 0.65, lead: d,
                         landAt: trust ? la : 0, imp: Math.max(0, Number(impact) || 0) };
            clientLog('info', 'locomotion', `flight dir=${d} tuck=${flightSt.tuck.toFixed(2)} fade=${fd.toFixed(2)}`
              + (trust ? ` land_in=${((la - Date.now()) / 1000).toFixed(2)}s impact=${flightSt.imp.toFixed(2)}` : ''));
            return;
          }
          endFlight();
        } catch { /* yoksay */ }
      },
      /**
       * C5 X1 r4 edge_sit: she scoots over the edge to slide off; the seat starts unfolding now, on the shell's
       * timeline (`fade` s = scoot + fall), before the takeoff. The posture stays the shell's (still 'sitting' until
       * the takeoff's 'falling'); this only starts the rendered transition so a late `flight` cannot squeeze it.
       */
      unseat(dir, fade) {
        try {
          if (walkDir || walkLoading || !POSE_GROUND_SNAP.has(posture) || !movement || !useClips) return;
          const YAW = { left: -Math.PI / 2, right: Math.PI / 2 };
          const d = String(dir || '').toLowerCase();
          if (d in YAW) facingTgt = YAW[d];
          const fd = Math.min(UNSEAT_FADE_MAX, Math.max(UNSEAT_FADE_MIN, Number(fade) || 0.6));
          groundSnapOn = false;
          groundTarget = 0;
          seatUnfoldEnd = performance.now() + fd * 1000;
          Promise.resolve(movement.setBase(CLIPS.idle, { fade: fd, lockPosition: true })).catch(() => {});
          clientLog('info', 'locomotion', `unseat dir=${d} fade=${fd.toFixed(2)}`);
        } catch { /* yoksay */ }
      },
      setPose(p, source) {
        try {
          const pose = String(p || 'standing').toLowerCase();
          if (!VALID_POSES.has(pose)) return posture;
          const prevPose = posture;
          poseTrace(source || 'debug', prevPose, pose);
          // A walk already commanded (clip still loading) counts too: no idle base under a route that walks on.
          const walking = !!(movement && movement.baseUrl === CLIPS.walk) || !!walkDir || walkLoading;
          // A crossing flight's 'falling' is drawn as a flight (X1); a repeated falling/landing (shell + authority
          // echo) does not restart the fall / the landing spring.
          const phys = (pose === 'falling' && flightSt && flightSt.on) ? 'flight' : pose;
          if (physicsStates && !(pose === prevPose && (pose === 'falling' || pose === 'landing'))) {
            physicsStates.setPose(phys);
            if (pose === 'landing') {
              // Same call: no frame of physicsStates' absolute squash. Already touched down on the predicted
              // time: the crouch is on the legs, this late `landing` only drops the squash it re-armed.
              if (flightSt && flightSt.on) endFlight();
              else if (crossLandHold && performance.now() - crossLandHold < LAND_HOLD_MS) takeLandingSpring();
              crossLandHold = 0;
            }
          }
          clientLog('info', 'pose', pose);
          if (pose !== prevPose) endOwnBaseMove(pose);
          // REGRESYON KORUMASI: `lucy_state {pose:'standing'}` mesajı periyodik
          // gelir. Her gelişte restoreIdleBase() çağırmak AKTİF YÜRÜMEYİ iptal
          // ediyordu (walk aksiyonu w=0'a düşüp idle w=1 devralıyordu → ayaklar
          // donuk). Yalnızca gerçekten poz değiştiyse ve yürümüyorsak idle
          // tabanını yeniden kur.
          if (pose === 'standing') {
            if (!walking && prevPose !== 'standing') restoreIdleBase();
          } else if (POSE_BASE[pose] && pose !== 'walking') {
            // A late echo of the same seat while it is already unfolding (edge_sit scoot) does not re-seat her.
            if (!(pose === prevPose && unfolding())) setPoseBase(pose).catch(() => {});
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
  // The shell and panels drive the body through these calls (walk, pose, flight, brace, a clip ...): each one ends a
  // low-rate wait at once. Read-only probes are left alone so a polling panel does not keep her at full rate.
  const READ_ONLY_CALLS = new Set(['hitTest', 'gazeState', 'interactionState', 'physics', 'colliders', 'listClips',
    'reportState', 'setGrabRegion']);
  for (const host of [api, api.debug]) {
    for (const name of Object.keys(host)) {
      const d = Object.getOwnPropertyDescriptor(host, name);
      if (!d || typeof d.value !== 'function' || READ_ONLY_CALLS.has(name)) continue;
      const fn = d.value;
      host[name] = function (...args) { markActive(); return fn.apply(this, args); };
    }
  }
  win.__lucy = api;
  // Phone (Eray 2026-11-26, away on mobile data): connect at once; the model can arrive later or never.
  if (mode === 'bust') connect();
  return api;
}
