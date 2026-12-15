/**
 * Kulakan Showcase — Interactive Roaming 3D Chibi Clay Bunny Mascot ("Kula")
 * Aesthetics & Behaviors:
 *   - Chibi 3D vinyl/clay toy proportions & soft matte PBR shading
 *   - Larger presence with full 3D greeting wave, blinking, cursor head-tracking & scroll-wind ears
 *   - Real-time 3D Walk Cycle, autonomous roaming, page-side shifting (features left / gallery right)
 *   - Frame-perching: hops up and sits playfully on top of UI cards/frames with dangling legs
 *   - Interactive Grab & Drag-and-Drop onto any frame or floor + triple-click 360° spin Easter egg
 *   - 3D Contact Cameo peeking over #contact IG DM card
 */

import {
  ACESFilmicToneMapping,
  CanvasTexture,
  CapsuleGeometry,
  CircleGeometry,
  CylinderGeometry,
  DirectionalLight,
  DoubleSide,
  ExtrudeGeometry,
  Group,
  HemisphereLight,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
  Shape,
  SphereGeometry,
  SRGBColorSpace,
  TorusGeometry,
  WebGLRenderer,
} from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { gsap } from 'gsap';

const PEEK_STORAGE_KEY = 'kula-mascot-peek';
const FRAME_SELECTORS = [
  '#exploded-stage-shell',
  '.laptop-lid',
  '#ba-compare',
  '.explainer-card',
  '.gallery-card',
];

let mascotRoot = null;
let stageBtn = null;
let canvasEl = null;
let bubbleEl = null;
let menuEl = null;
let perchMenuBtn = null;
let fxLayer = null;

let mode = 'idle'; // 'idle' | 'walking' | 'sitting' | 'hopping' | 'dragging' | 'peeking'
let isMenuOpen = false;
let isPeeking = false;
let isWaving = false;
let currentSectionKey = '';
let perchedFrame = null;
let perchedAnchorRatio = 0.82; // horizontal anchor along top of frame
let motionTween = null;

const pos = { x: 0, y: 0 };
let dragVelX = 0;

let bubbleHideTimer = null;
let idleActionTimer = null;
let sitReleaseTimer = null;
let clickCount = 0;
let clickResetTimer = null;
let suppressClickUntil = 0;
let sectionObserver = null;
let mainRigCtrl = null;
let cameoCleanup = null;
let hasInitialized = false;

const SECTION_REACTIONS = {
  home: { mood: 'wave', text: 'Halo! Aku Kula!' },
  story: { mood: 'curious', text: 'Awal mula lahirnya Kulakan!' },
  'try-kulakan': { mood: 'excited', text: 'Coba demo 3D di atas!' },
  ekosistem: { mood: 'proud', text: 'UMKM & Pemasok menyatu!' },
  founder: { mood: 'wave', text: 'Kenalan sama tim kami!' },
  faq: { mood: 'curious', text: 'Cek jawaban singkat ini!' },
  contact: { mood: 'wave', text: 'DM kami di Instagram ya!' },
};

function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function getStageSize() {
  if (stageBtn) {
    const w = stageBtn.offsetWidth;
    const h = stageBtn.offsetHeight;
    if (w > 20 && h > 20) return { w, h };
  }
  const vw = window.innerWidth;
  if (vw <= 420) return { w: 96, h: 114 };
  if (vw <= 720) return { w: 116, h: 138 };
  return { w: 182, h: 214 };
}

function getFloorY() {
  const { h } = getStageSize();
  return Math.max(12, window.innerHeight - h - 10);
}

function clampX(x) {
  const { w } = getStageSize();
  return MathUtils.clamp(x, 8, Math.max(8, window.innerWidth - w - 8));
}

function applyMascotPosition(x, y) {
  const { w, h } = getStageSize();
  const cx = clampX(x);
  const cy = MathUtils.clamp(y, 8, Math.max(8, window.innerHeight - h - 8));
  pos.x = cx;
  pos.y = cy;

  if (!mascotRoot) return;
  mascotRoot.style.transform = `translate3d(${Math.round(cx)}px, ${Math.round(cy)}px, 0)`;

  const isLeftSide = cx + w * 0.5 < window.innerWidth * 0.48;
  const isNearTop = cy < 220;
  mascotRoot.classList.toggle('is-left-side', isLeftSide);
  mascotRoot.classList.toggle('is-near-top', isNearTop);
}

function setMode(nextMode) {
  mode = nextMode;
  if (!mascotRoot) return;
  mascotRoot.classList.toggle('is-sitting', nextMode === 'sitting');
  mascotRoot.classList.toggle('is-walking', nextMode === 'walking');
  mascotRoot.classList.toggle('is-dragging', nextMode === 'dragging');
  updatePerchMenuLabel();
}

function updatePerchMenuLabel() {
  if (!perchMenuBtn) return;
  const label = perchMenuBtn.querySelector('[data-perch-label]');
  if (!label) return;
  label.textContent = perchedFrame ? 'Turun & Jalan' : 'Duduk di Frame';
}

function killMotionTween() {
  if (motionTween) {
    motionTween.kill();
    motionTween = null;
  }
}

function createShadowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(64, 64, 6, 64, 64, 60);
  grad.addColorStop(0, 'rgba(26, 36, 52, 0.34)');
  grad.addColorStop(0.55, 'rgba(26, 36, 52, 0.14)');
  grad.addColorStop(1, 'rgba(26, 36, 52, 0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new CanvasTexture(canvas);
  tex.colorSpace = SRGBColorSpace;
  return tex;
}

function createKulakanChestTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 220;
  const ctx = canvas.getContext('2d');

  const drawFallback = () => {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.save();
    ctx.textBaseline = 'middle';

    ctx.font = '900 108px Georgia, "Times New Roman", serif';
    ctx.fillStyle = '#f3bf58';
    ctx.fillText('K', 82, 114);

    ctx.fillStyle = '#1b4d9b';
    ctx.fillText('K', 74, 110);

    ctx.font = '800 76px "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, sans-serif';
    ctx.fillStyle = '#1b4d9b';
    ctx.fillText('ulakan', 158, 114);
    ctx.restore();
  };

  drawFallback();

  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.needsUpdate = true;

  const img = new Image();
  img.onload = () => {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const padX = 24;
    const availW = canvas.width - padX * 2;
    const scale = Math.min(availW / img.width, (canvas.height - 20) / img.height);
    const drawW = img.width * scale;
    const drawH = img.height * scale;
    ctx.drawImage(
      img,
      (canvas.width - drawW) * 0.5,
      (canvas.height - drawH) * 0.5,
      drawW,
      drawH
    );
    texture.needsUpdate = true;
  };
  img.src = '/assets/Logo_Kulakan_wordmark.png';

  return texture;
}

function createStudioMaterials() {
  return {
    fur: new MeshStandardMaterial({ color: '#fbf8f4', roughness: 0.62, metalness: 0.02 }),
    earPink: new MeshStandardMaterial({ color: '#f7a4ae', roughness: 0.68, metalness: 0.0 }),
    eyeDark: new MeshStandardMaterial({ color: '#141820', roughness: 0.08, metalness: 0.14 }),
    eyeHighlight: new MeshBasicMaterial({ color: '#ffffff' }),
    brow: new MeshStandardMaterial({ color: '#241e1b', roughness: 0.55, metalness: 0.0 }),
    blush: new MeshStandardMaterial({ color: '#ff96a1', roughness: 0.74, metalness: 0.0 }),
    nose: new MeshStandardMaterial({ color: '#f28290', roughness: 0.45, metalness: 0.02 }),
    mouthDark: new MeshStandardMaterial({ color: '#8b2434', roughness: 0.52, metalness: 0.0 }),
    tongue: new MeshStandardMaterial({ color: '#f47b8c', roughness: 0.52, metalness: 0.0 }),
    tooth: new MeshStandardMaterial({ color: '#ffffff', roughness: 0.28, metalness: 0.02 }),
    shirt: new MeshStandardMaterial({ color: '#ffffff', roughness: 0.64, metalness: 0.01 }),
    jeans: new MeshStandardMaterial({ color: '#3f5b82', roughness: 0.74, metalness: 0.02 }),
    jeansCuff: new MeshStandardMaterial({ color: '#2b405d', roughness: 0.78, metalness: 0.02 }),
    shoeYellow: new MeshStandardMaterial({ color: '#f4be41', roughness: 0.46, metalness: 0.03 }),
    shoeNavy: new MeshStandardMaterial({ color: '#344b68', roughness: 0.54, metalness: 0.02 }),
    soleWhite: new MeshStandardMaterial({ color: '#ffffff', roughness: 0.44, metalness: 0.02 }),
  };
}

function addStudioLighting(scene) {
  const hemi = new HemisphereLight('#fffaf4', '#adc0d8', 1.45);
  scene.add(hemi);

  const key = new DirectionalLight('#fff4e6', 1.65);
  key.position.set(3.2, 4.8, 5.6);
  scene.add(key);

  const fill = new DirectionalLight('#cfe2fa', 0.78);
  fill.position.set(-4.0, 2.2, 3.2);
  scene.add(fill);

  const rim = new DirectionalLight('#f59e70', 0.92);
  rim.position.set(-1.6, 3.4, -4.4);
  scene.add(rim);
}

function buildDShapedMouthMesh(mats) {
  const group = new Group();
  const shape = new Shape();
  shape.moveTo(-0.145, 0.015);
  shape.lineTo(0.145, 0.015);
  shape.bezierCurveTo(0.155, -0.14, -0.155, -0.14, -0.145, 0.015);

  const cavityGeo = new ExtrudeGeometry(shape, {
    depth: 0.045,
    bevelEnabled: true,
    bevelThickness: 0.014,
    bevelSize: 0.01,
    bevelSegments: 3,
    curveSegments: 16,
  });
  cavityGeo.center();
  const cavity = new Mesh(cavityGeo, mats.mouthDark);
  group.add(cavity);

  const tongueGeo = new SphereGeometry(0.088, 16, 12);
  const tongue = new Mesh(tongueGeo, mats.tongue);
  tongue.scale.set(1.18, 0.56, 0.48);
  tongue.position.set(0, -0.045, 0.018);
  group.add(tongue);

  const toothGeo = new RoundedBoxGeometry(0.072, 0.044, 0.032, 3, 0.012);
  const tooth = new Mesh(toothGeo, mats.tooth);
  tooth.position.set(0, 0.042, 0.022);
  group.add(tooth);

  return group;
}

function buildEyePair(mats) {
  const makeOneEye = (side) => {
    const holder = new Group();
    holder.position.set(side * 0.305, 0.045, 0.555);
    holder.rotation.y = side * 0.1;

    const eyeball = new Mesh(new SphereGeometry(0.162, 22, 18), mats.eyeDark);
    eyeball.scale.set(0.9, 1.18, 0.42);
    holder.add(eyeball);

    const catchBig = new Mesh(new SphereGeometry(0.052, 14, 12), mats.eyeHighlight);
    catchBig.position.set(-0.038, 0.068, 0.058);
    holder.add(catchBig);

    const catchSmall = new Mesh(new SphereGeometry(0.022, 12, 10), mats.eyeHighlight);
    catchSmall.position.set(0.044, -0.045, 0.062);
    holder.add(catchSmall);

    return holder;
  };

  const makeHappyArc = (side) => {
    const arc = new Mesh(
      new TorusGeometry(0.112, 0.028, 10, 22, Math.PI),
      mats.brow
    );
    arc.position.set(side * 0.305, 0.01, 0.585);
    arc.rotation.y = side * 0.09;
    arc.visible = false;
    return arc;
  };

  return {
    eyeL: makeOneEye(-1),
    eyeR: makeOneEye(1),
    happyL: makeHappyArc(-1),
    happyR: makeHappyArc(1),
  };
}

function buildChibiBunnyRig({ peekOnly = false } = {}) {
  const mats = createStudioMaterials();
  const root = new Group();
  const bodyRoot = new Group();
  root.add(bodyRoot);

  const disposables = [];
  const trackGeo = (geo) => {
    disposables.push(geo);
    return geo;
  };

  // --- Head Group ---
  const headGroup = new Group();
  headGroup.position.set(0, peekOnly ? -0.34 : -0.1, 0);
  bodyRoot.add(headGroup);

  const headMesh = new Mesh(
    trackGeo(new RoundedBoxGeometry(1.48, 1.24, 1.18, 8, 0.5)),
    mats.fur
  );
  headMesh.position.set(0, 0.56, 0);
  headGroup.add(headMesh);

  const tuftA = new Mesh(trackGeo(new SphereGeometry(0.105, 14, 12)), mats.fur);
  tuftA.scale.set(0.95, 1.2, 0.85);
  tuftA.position.set(-0.04, 1.2, 0.06);
  headGroup.add(tuftA);

  const tuftB = new Mesh(trackGeo(new SphereGeometry(0.075, 14, 12)), mats.fur);
  tuftB.scale.set(0.9, 1.15, 0.85);
  tuftB.position.set(0.06, 1.17, 0.04);
  headGroup.add(tuftB);

  const makeEar = (side) => {
    const earPivot = new Group();
    earPivot.position.set(side * 0.38, 1.07, -0.02);
    earPivot.rotation.z = -side * 0.16;
    earPivot.rotation.x = 0.04;

    const outer = new Mesh(trackGeo(new CapsuleGeometry(0.2, 0.54, 12, 20)), mats.fur);
    outer.scale.set(1.0, 1.02, 0.62);
    outer.position.set(0, 0.42, 0);
    earPivot.add(outer);

    const inner = new Mesh(trackGeo(new CapsuleGeometry(0.115, 0.38, 10, 16)), mats.earPink);
    inner.scale.set(1.0, 1.0, 0.38);
    inner.position.set(0, 0.4, 0.082);
    earPivot.add(inner);

    return earPivot;
  };

  const earLGroup = makeEar(-1);
  const earRGroup = makeEar(1);
  headGroup.add(earLGroup, earRGroup);

  const faceGroup = new Group();
  faceGroup.position.set(0, 0.54, 0);
  headGroup.add(faceGroup);

  const { eyeL, eyeR, happyL, happyR } = buildEyePair(mats);
  faceGroup.add(eyeL, eyeR, happyL, happyR);

  const browGeo = trackGeo(new TorusGeometry(0.105, 0.021, 10, 20, Math.PI * 0.72));
  const browL = new Mesh(browGeo, mats.brow);
  browL.position.set(-0.305, 0.275, 0.575);
  browL.rotation.set(0, -0.1, 0.42);
  faceGroup.add(browL);

  const browR = new Mesh(browGeo, mats.brow);
  browR.position.set(0.305, 0.275, 0.575);
  browR.rotation.set(0, 0.1, 0.46);
  faceGroup.add(browR);

  const blushGeo = trackGeo(new SphereGeometry(0.132, 16, 12));
  const blushL = new Mesh(blushGeo, mats.blush);
  blushL.scale.set(1.18, 0.62, 0.25);
  blushL.position.set(-0.465, -0.135, 0.525);
  blushL.rotation.y = -0.24;
  faceGroup.add(blushL);

  const blushR = new Mesh(blushGeo, mats.blush);
  blushR.scale.set(1.18, 0.62, 0.25);
  blushR.position.set(0.465, -0.135, 0.525);
  blushR.rotation.y = 0.24;
  faceGroup.add(blushR);

  const nose = new Mesh(trackGeo(new SphereGeometry(0.062, 16, 12)), mats.nose);
  nose.scale.set(1.28, 0.85, 0.76);
  nose.position.set(0, -0.055, 0.605);
  faceGroup.add(nose);

  const mouthGroup = buildDShapedMouthMesh(mats);
  mouthGroup.position.set(0, -0.215, 0.578);
  faceGroup.add(mouthGroup);

  if (peekOnly) {
    const makePeekPaw = (side) => {
      const pawGroup = new Group();
      pawGroup.position.set(side * 0.56, -0.38, 0.6);
      const paw = new Mesh(trackGeo(new SphereGeometry(0.165, 18, 14)), mats.fur);
      paw.scale.set(1.18, 0.82, 0.95);
      pawGroup.add(paw);
      return pawGroup;
    };

    const pawL = makePeekPaw(-1);
    const pawR = makePeekPaw(1);
    bodyRoot.add(pawL, pawR);

    return {
      root,
      bodyRoot,
      headGroup,
      earLGroup,
      earRGroup,
      eyeL,
      eyeR,
      happyL,
      happyR,
      mouthGroup,
      pawL,
      pawR,
      dispose: () => {
        disposables.forEach((g) => g.dispose());
        Object.values(mats).forEach((m) => m.dispose());
      },
    };
  }

  // --- Full Body Costume ---
  const torsoGroup = new Group();
  torsoGroup.position.set(0, -0.5, 0);
  bodyRoot.add(torsoGroup);

  const shirtBody = new Mesh(
    trackGeo(new RoundedBoxGeometry(0.92, 0.82, 0.74, 6, 0.26)),
    mats.shirt
  );
  torsoGroup.add(shirtBody);

  const chestTexture = createKulakanChestTexture();
  const chestMat = new MeshStandardMaterial({
    map: chestTexture,
    transparent: true,
    alphaTest: 0.04,
    roughness: 0.68,
    metalness: 0.0,
    side: DoubleSide,
  });
  const chestPlane = new Mesh(trackGeo(new PlaneGeometry(0.76, 0.33)), chestMat);
  chestPlane.position.set(0, 0.05, 0.376);
  torsoGroup.add(chestPlane);

  const hips = new Mesh(
    trackGeo(new RoundedBoxGeometry(0.88, 0.34, 0.7, 5, 0.14)),
    mats.jeans
  );
  hips.position.set(0, -0.92, 0);
  bodyRoot.add(hips);

  const tailGroup = new Group();
  tailGroup.position.set(0, -0.94, -0.4);
  const tailMain = new Mesh(trackGeo(new SphereGeometry(0.18, 16, 14)), mats.fur);
  const tailSub = new Mesh(trackGeo(new SphereGeometry(0.12, 12, 10)), mats.fur);
  tailSub.position.set(0.06, 0.07, -0.05);
  tailGroup.add(tailMain, tailSub);
  bodyRoot.add(tailGroup);

  const makeLeg = (side) => {
    const legPivot = new Group();
    legPivot.position.set(side * 0.23, -1.04, 0);

    const thigh = new Mesh(trackGeo(new CylinderGeometry(0.18, 0.165, 0.34, 18)), mats.jeans);
    thigh.position.set(0, -0.14, 0);
    legPivot.add(thigh);

    const cuff = new Mesh(trackGeo(new CylinderGeometry(0.188, 0.188, 0.095, 18)), mats.jeansCuff);
    cuff.position.set(0, -0.29, 0);
    legPivot.add(cuff);

    const shoeGroup = new Group();
    shoeGroup.position.set(0, -0.4, 0.07);

    const sneakerBody = new Mesh(
      trackGeo(new RoundedBoxGeometry(0.32, 0.16, 0.44, 5, 0.075)),
      mats.shoeYellow
    );
    shoeGroup.add(sneakerBody);

    const navyCollar = new Mesh(
      trackGeo(new RoundedBoxGeometry(0.305, 0.11, 0.24, 4, 0.05)),
      mats.shoeNavy
    );
    navyCollar.position.set(0, 0.04, -0.09);
    shoeGroup.add(navyCollar);

    const whiteSole = new Mesh(
      trackGeo(new RoundedBoxGeometry(0.34, 0.075, 0.47, 4, 0.036)),
      mats.soleWhite
    );
    whiteSole.position.set(0, -0.075, 0);
    shoeGroup.add(whiteSole);

    const laceA = new Mesh(trackGeo(new RoundedBoxGeometry(0.16, 0.025, 0.035, 2, 0.01)), mats.soleWhite);
    laceA.position.set(0, 0.082, 0.035);
    const laceB = new Mesh(trackGeo(new RoundedBoxGeometry(0.16, 0.025, 0.035, 2, 0.01)), mats.soleWhite);
    laceB.position.set(0, 0.075, 0.09);
    shoeGroup.add(laceA, laceB);

    legPivot.add(shoeGroup);
    return legPivot;
  };

  const legLGroup = makeLeg(-1);
  const legRGroup = makeLeg(1);
  bodyRoot.add(legLGroup, legRGroup);

  const makeArm = (side) => {
    const armPivot = new Group();
    armPivot.position.set(side * 0.48, -0.24, 0.02);

    const sleeve = new Mesh(trackGeo(new CapsuleGeometry(0.145, 0.12, 10, 16)), mats.shirt);
    sleeve.position.set(side * 0.06, -0.08, 0);
    sleeve.rotation.z = side * 0.35;
    armPivot.add(sleeve);

    const armFur = new Mesh(trackGeo(new CapsuleGeometry(0.12, 0.25, 10, 16)), mats.fur);
    armFur.position.set(side * 0.14, -0.24, 0.02);
    armFur.rotation.z = side * 0.32;
    armPivot.add(armFur);

    const paw = new Mesh(trackGeo(new SphereGeometry(0.138, 16, 14)), mats.fur);
    paw.scale.set(1.05, 0.96, 0.92);
    paw.position.set(side * 0.19, -0.37, 0.04);
    armPivot.add(paw);

    return armPivot;
  };

  const armLGroup = makeArm(-1);
  const armRGroup = makeArm(1);
  bodyRoot.add(armLGroup, armRGroup);

  const shadowTexture = createShadowTexture();
  const shadowMat = new MeshBasicMaterial({
    map: shadowTexture,
    transparent: true,
    depthWrite: false,
  });
  const shadowMesh = new Mesh(trackGeo(new CircleGeometry(0.76, 32)), shadowMat);
  shadowMesh.rotation.x = -Math.PI * 0.5;
  shadowMesh.position.set(0, -1.53, 0);
  root.add(shadowMesh);

  return {
    root,
    bodyRoot,
    headGroup,
    earLGroup,
    earRGroup,
    eyeL,
    eyeR,
    happyL,
    happyR,
    mouthGroup,
    torsoGroup,
    armLGroup,
    armRGroup,
    legLGroup,
    legRGroup,
    tailGroup,
    shadowMesh,
    dispose: () => {
      disposables.forEach((g) => g.dispose());
      Object.values(mats).forEach((m) => m.dispose());
      chestTexture.dispose();
      chestMat.dispose();
      shadowTexture.dispose();
      shadowMat.dispose();
    },
  };
}

function setHappyEyes(rig, happy) {
  if (!rig) return;
  rig.eyeL.visible = !happy;
  rig.eyeR.visible = !happy;
  rig.happyL.visible = happy;
  rig.happyR.visible = happy;
}

function spawnParticles(count = 5, includeDust = false) {
  if (!fxLayer || prefersReducedMotion()) return;
  const variants = ['star', 'coral', 'navy'];

  for (let i = 0; i < count; i++) {
    const p = document.createElement('span');
    const isDust = includeDust && i < 2;
    const type = isDust ? 'dust' : variants[i % variants.length];
    p.className = `kula-particle kula-particle--${type}`;
    fxLayer.appendChild(p);

    const angle = isDust
      ? (i === 0 ? Math.PI * 0.92 : Math.PI * 0.08)
      : -Math.PI * (0.18 + (i / Math.max(1, count - 1)) * 0.64) + (Math.random() - 0.5) * 0.25;
    const dist = isDust ? 30 + Math.random() * 14 : 38 + Math.random() * 28;
    const dx = Math.cos(angle) * dist;
    const dy = isDust ? -6 - Math.random() * 8 : Math.sin(angle) * dist - 16;

    gsap.fromTo(
      p,
      { x: 0, y: 0, scale: 0.3, opacity: 1, rotation: 0 },
      {
        x: dx,
        y: dy,
        scale: isDust ? 1.15 : 0.95,
        opacity: 0,
        rotation: isDust ? 0 : (Math.random() - 0.5) * 220,
        duration: isDust ? 0.42 : 0.62,
        ease: 'power2.out',
        onComplete: () => p.remove(),
      }
    );
  }
}

function findVisibleFrames() {
  const candidates = [];
  const vh = window.innerHeight;
  for (const selector of FRAME_SELECTORS) {
    document.querySelectorAll(selector).forEach((el) => {
      const rect = el.getBoundingClientRect();
      if (rect.width < 220 || rect.height < 120) return;
      if (rect.top < 110 || rect.top > vh - 96) return;
      candidates.push({ el, rect });
    });
  }
  return candidates;
}

function findBestVisibleFrame(preferredEl = null) {
  if (preferredEl && preferredEl.isConnected) {
    const rect = preferredEl.getBoundingClientRect();
    if (rect.width >= 220 && rect.top >= 110 && rect.top <= window.innerHeight - 96) {
      return preferredEl;
    }
  }
  const list = findVisibleFrames();
  if (!list.length) return null;

  const targetMid = window.innerHeight * 0.44;
  list.sort((a, b) => Math.abs(a.rect.top - targetMid) - Math.abs(b.rect.top - targetMid));
  return list[0].el;
}

function findDropFrameAt(centerX, hipY) {
  const list = findVisibleFrames();
  for (const { el, rect } of list) {
    if (centerX >= rect.left - 18 && centerX <= rect.right + 18 && Math.abs(hipY - rect.top) <= 72) {
      return el;
    }
  }
  return null;
}

function getSeatCoordsForFrame(frameEl, preferredCenterRatio = 0.82) {
  const rect = frameEl.getBoundingClientRect();
  const { w, h } = getStageSize();
  const insetRatio = MathUtils.clamp(preferredCenterRatio, 0.16, 0.86);
  const rawX = rect.left + rect.width * insetRatio - w * 0.5;
  const seatX = clampX(rawX);
  const seatY = Math.max(8, rect.top - h * 0.77);
  return { seatX, seatY, rect };
}

function mountMain3DMascot() {
  if (!canvasEl) return null;

  let renderer = null;
  try {
    renderer = new WebGLRenderer({
      canvas: canvasEl,
      alpha: true,
      antialias: true,
      powerPreference: 'high-performance',
    });
  } catch {
    return null;
  }

  renderer.outputColorSpace = SRGBColorSpace;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  renderer.setClearColor(0x000000, 0);

  const scene = new Scene();
  addStudioLighting(scene);

  const camera = new PerspectiveCamera(34, 182 / 214, 0.1, 30);
  camera.position.set(0.04, 0.14, 6.45);
  camera.lookAt(0, 0.06, 0);

  const rig = buildChibiBunnyRig({ peekOnly: false });
  rig.bodyRoot.position.y = -0.04;
  rig.bodyRoot.rotation.y = -0.06;
  scene.add(rig.root);

  const syncSize = () => {
    const { w, h } = getStageSize();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();

    if (mode === 'sitting' && perchedFrame && perchedFrame.isConnected) {
      const { seatX, seatY } = getSeatCoordsForFrame(perchedFrame, perchedAnchorRatio);
      applyMascotPosition(seatX, seatY);
    } else if (mode !== 'dragging') {
      applyMascotPosition(pos.x, getFloorY());
    }
  };
  syncSize();
  window.addEventListener('resize', syncSize, { passive: true });

  let targetHeadY = 0;
  let targetHeadX = 0;
  let scrollEarPitch = 0;
  let scrollTimer = null;
  let blinkTimer = null;
  let rafId = 0;
  const startTime = performance.now();

  const triggerBlink = () => {
    window.clearTimeout(blinkTimer);
    if (prefersReducedMotion()) return;
    const delay = 2200 + Math.random() * 2600;
    blinkTimer = window.setTimeout(() => {
      if (rig.eyeL.visible) {
        const isDouble = Math.random() < 0.3;
        const tl = gsap.timeline();
        tl.to([rig.eyeL.scale, rig.eyeR.scale], { y: 0.08, duration: 0.075, ease: 'power2.in' })
          .to([rig.eyeL.scale, rig.eyeR.scale], { y: 1, duration: 0.1, ease: 'power2.out' });
        if (isDouble) {
          tl.to([rig.eyeL.scale, rig.eyeR.scale], { y: 0.08, duration: 0.065, delay: 0.08, ease: 'power2.in' })
            .to([rig.eyeL.scale, rig.eyeR.scale], { y: 1, duration: 0.09, ease: 'power2.out' });
        }
      }
      triggerBlink();
    }, delay);
  };
  triggerBlink();

  const canHover = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (canHover && !prefersReducedMotion()) {
    window.addEventListener(
      'pointermove',
      (e) => {
        if (!stageBtn || isPeeking || mode === 'walking') return;
        const rect = stageBtn.getBoundingClientRect();
        const cx = rect.left + rect.width * 0.5;
        const cy = rect.top + rect.height * 0.38;
        const dx = MathUtils.clamp((e.clientX - cx) / 360, -1, 1);
        const dy = MathUtils.clamp((e.clientY - cy) / 340, -1, 1);
        targetHeadY = dx * 0.34;
        targetHeadX = dy * 0.18;
      },
      { passive: true }
    );
  }

  if (!prefersReducedMotion()) {
    let lastY = window.scrollY;
    window.addEventListener(
      'scroll',
      () => {
        const currentY = window.scrollY;
        const delta = currentY - lastY;
        lastY = currentY;
        if (Math.abs(delta) < 3) return;
        scrollEarPitch = MathUtils.clamp(-delta * 0.008, -0.26, 0.26);
        window.clearTimeout(scrollTimer);
        scrollTimer = window.setTimeout(() => {
          scrollEarPitch = 0;
        }, 160);
      },
      { passive: true }
    );
  }

  const animate = (now) => {
    rafId = window.requestAnimationFrame(animate);
    if (document.hidden) return;

    const t = (now - startTime) * 0.001;

    if (mode === 'sitting') {
      // Keep seated Kula scroll-locked cleanly onto the frame top edge
      if (!perchedFrame || !perchedFrame.isConnected) {
        hopDownToFloor({ announce: false });
      } else {
        const rect = perchedFrame.getBoundingClientRect();
        if (rect.top < 84 || rect.top > window.innerHeight - 54 || rect.width < 180) {
          hopDownToFloor({ announce: false });
        } else {
          const { seatX, seatY } = getSeatCoordsForFrame(perchedFrame, perchedAnchorRatio);
          applyMascotPosition(seatX, seatY);
        }
      }

      // Seated dangling legs + relaxed happy posture
      const breath = Math.sin(t * 2.2);
      rig.bodyRoot.position.y = -0.04 + breath * 0.022;
      rig.bodyRoot.rotation.x = MathUtils.lerp(rig.bodyRoot.rotation.x, -0.04, 0.12);
      rig.bodyRoot.rotation.y = MathUtils.lerp(rig.bodyRoot.rotation.y, -0.08, 0.12);
      rig.bodyRoot.rotation.z = Math.sin(t * 1.4) * 0.028;
      rig.legLGroup.rotation.x = MathUtils.lerp(
        rig.legLGroup.rotation.x,
        -1.22 + Math.sin(t * 3.1) * 0.22,
        0.16
      );
      rig.legRGroup.rotation.x = MathUtils.lerp(
        rig.legRGroup.rotation.x,
        -1.22 - Math.sin(t * 3.1) * 0.22,
        0.16
      );
      if (!isWaving) {
        rig.armLGroup.rotation.z = MathUtils.lerp(rig.armLGroup.rotation.z, -0.22, 0.12);
        rig.armRGroup.rotation.z = MathUtils.lerp(rig.armRGroup.rotation.z, 0.22, 0.12);
      }
      rig.headGroup.rotation.y = MathUtils.lerp(rig.headGroup.rotation.y, targetHeadY, 0.08);
      rig.headGroup.rotation.x = MathUtils.lerp(rig.headGroup.rotation.x, targetHeadX, 0.08);
      rig.shadowMesh.visible = false;
    } else if (mode === 'walking') {
      const walkPhase = t * 11.5;
      rig.legLGroup.rotation.x = Math.sin(walkPhase) * 0.62;
      rig.legRGroup.rotation.x = -Math.sin(walkPhase) * 0.62;
      rig.armLGroup.rotation.x = -Math.sin(walkPhase) * 0.48;
      rig.armRGroup.rotation.x = Math.sin(walkPhase) * 0.48;
      rig.armLGroup.rotation.z = MathUtils.lerp(rig.armLGroup.rotation.z, 0, 0.15);
      rig.armRGroup.rotation.z = MathUtils.lerp(rig.armRGroup.rotation.z, 0, 0.15);
      rig.bodyRoot.position.y = -0.04 + Math.abs(Math.sin(walkPhase)) * 0.105;
      rig.bodyRoot.rotation.x = MathUtils.lerp(rig.bodyRoot.rotation.x, 0.08, 0.14);
      rig.bodyRoot.rotation.z = Math.sin(walkPhase) * 0.055;
      rig.headGroup.rotation.y = MathUtils.lerp(rig.headGroup.rotation.y, 0, 0.1);
      rig.headGroup.rotation.x = MathUtils.lerp(rig.headGroup.rotation.x, -0.04, 0.1);
      rig.shadowMesh.visible = true;
      rig.shadowMesh.scale.setScalar(1 - Math.abs(Math.sin(walkPhase)) * 0.14);
    } else if (mode === 'dragging') {
      const kick = Math.sin(t * 18) * 0.46;
      rig.legLGroup.rotation.x = kick;
      rig.legRGroup.rotation.x = -kick;
      rig.armLGroup.rotation.z = MathUtils.lerp(rig.armLGroup.rotation.z, -1.65, 0.2);
      rig.armRGroup.rotation.z = MathUtils.lerp(rig.armRGroup.rotation.z, 1.65, 0.2);
      rig.bodyRoot.rotation.z = MathUtils.lerp(rig.bodyRoot.rotation.z, MathUtils.clamp(-dragVelX * 0.014, -0.28, 0.28), 0.18);
      rig.bodyRoot.rotation.y = MathUtils.lerp(rig.bodyRoot.rotation.y, -0.06, 0.12);
      rig.bodyRoot.position.y = -0.02;
      rig.shadowMesh.visible = false;
    } else if (mode !== 'hopping') {
      // Idle or Peeking
      const breath = Math.sin(t * 2.3);
      rig.bodyRoot.position.y = -0.04 + breath * 0.032;
      rig.bodyRoot.rotation.z = Math.sin(t * 1.15) * 0.025;
      rig.bodyRoot.rotation.x = MathUtils.lerp(rig.bodyRoot.rotation.x, 0, 0.12);
      rig.bodyRoot.rotation.y = MathUtils.lerp(rig.bodyRoot.rotation.y, -0.06, 0.1);
      rig.bodyRoot.scale.set(1 - breath * 0.012, 1 + breath * 0.016, 1 - breath * 0.012);
      rig.legLGroup.rotation.x = MathUtils.lerp(rig.legLGroup.rotation.x, 0, 0.16);
      rig.legRGroup.rotation.x = MathUtils.lerp(rig.legRGroup.rotation.x, 0, 0.16);
      rig.shadowMesh.visible = !isPeeking;
      rig.shadowMesh.scale.setScalar(1 - breath * 0.04);

      if (!isWaving) {
        rig.armLGroup.rotation.x = MathUtils.lerp(rig.armLGroup.rotation.x, 0, 0.14);
        rig.armRGroup.rotation.x = MathUtils.lerp(rig.armRGroup.rotation.x, 0, 0.14);
        rig.armLGroup.rotation.z = Math.sin(t * 1.8) * 0.04;
        rig.armRGroup.rotation.z = -Math.sin(t * 1.8) * 0.04;
      }

      rig.headGroup.rotation.y = MathUtils.lerp(rig.headGroup.rotation.y, targetHeadY, 0.08);
      rig.headGroup.rotation.x = MathUtils.lerp(rig.headGroup.rotation.x, targetHeadX, 0.08);
    }

    const earSway = Math.sin(t * 2.1) * 0.055;
    rig.earLGroup.rotation.z = 0.16 + earSway;
    rig.earRGroup.rotation.z = -0.16 - earSway * 0.9;
    rig.earLGroup.rotation.x = MathUtils.lerp(rig.earLGroup.rotation.x, 0.04 + scrollEarPitch, 0.12);
    rig.earRGroup.rotation.x = MathUtils.lerp(rig.earRGroup.rotation.x, 0.04 + scrollEarPitch * 0.85, 0.12);
    rig.tailGroup.rotation.y = Math.sin(t * (mode === 'walking' ? 8.5 : 4.2)) * 0.14;

    renderer.render(scene, camera);
  };

  if (prefersReducedMotion()) {
    renderer.render(scene, camera);
  } else {
    rafId = window.requestAnimationFrame(animate);
  }

  return {
    rig,
    playTalkChirp: () => {
      if (prefersReducedMotion()) return;
      gsap.killTweensOf(rig.mouthGroup.scale);
      gsap.fromTo(
        rig.mouthGroup.scale,
        { y: 0.42 },
        {
          y: 1.24,
          duration: 0.085,
          repeat: 5,
          yoyo: true,
          ease: 'sine.inOut',
          onComplete: () => gsap.set(rig.mouthGroup.scale, { y: 1 }),
        }
      );
      gsap.fromTo(
        rig.headGroup.rotation,
        { z: -0.05 },
        {
          z: 0.05,
          duration: 0.14,
          repeat: 3,
          yoyo: true,
          ease: 'sine.inOut',
          onComplete: () => gsap.set(rig.headGroup.rotation, { z: 0 }),
        }
      );
    },
    playGreetingWave: () => {
      if (prefersReducedMotion() || isWaving || isPeeking || mode === 'walking' || mode === 'hopping' || mode === 'dragging') return;
      isWaving = true;
      setHappyEyes(rig, true);

      const tl = gsap.timeline({
        onComplete: () => {
          isWaving = false;
          setHappyEyes(rig, false);
        },
      });

      tl.to(rig.armRGroup.rotation, { z: 2.02, x: -0.28, duration: 0.2, ease: 'back.out(1.6)' })
        .to(rig.headGroup.rotation, { z: -0.09, duration: 0.2, ease: 'power2.out' }, 0)
        .to(rig.armRGroup.rotation, {
          z: 1.66,
          duration: 0.14,
          repeat: 7,
          yoyo: true,
          ease: 'sine.inOut',
        })
        .to(rig.armRGroup.rotation, { z: 0, x: 0, duration: 0.28, ease: 'elastic.out(1, 0.55)' })
        .to(rig.headGroup.rotation, { z: 0, duration: 0.28, ease: 'elastic.out(1, 0.55)' }, '<');
    },
    playEarBounce: () => {
      if (prefersReducedMotion()) return;
      gsap.fromTo(
        [rig.earLGroup.scale, rig.earRGroup.scale],
        { y: 0.9, x: 1.08 },
        { y: 1, x: 1, duration: 0.36, ease: 'elastic.out(1, 0.42)' }
      );
    },
    playHop: ({ celebrate = false, onLand } = {}) => {
      if (mode === 'hopping' || mode === 'dragging') return;
      if (prefersReducedMotion()) {
        spawnParticles(5, false);
        onLand?.();
        return;
      }

      const prevMode = perchedFrame ? 'sitting' : 'idle';
      mode = 'hopping';
      setHappyEyes(rig, true);
      gsap.killTweensOf(rig.bodyRoot.position);
      gsap.killTweensOf(rig.bodyRoot.scale);

      const tl = gsap.timeline({
        onComplete: () => {
          mode = perchedFrame ? 'sitting' : prevMode;
          setHappyEyes(rig, false);
          onLand?.();
        },
      });

      tl.to(rig.bodyRoot.scale, { x: 1.13, y: 0.84, z: 1.12, duration: 0.11, ease: 'power2.in' })
        .to(rig.bodyRoot.position, { y: -0.16, duration: 0.11, ease: 'power2.in' }, 0)
        .to(rig.shadowMesh.scale, { x: 1.16, y: 1.16, duration: 0.11, ease: 'power2.in' }, 0)
        .add(() => spawnParticles(celebrate ? 7 : 5, true))
        .to(rig.bodyRoot.scale, { x: 0.92, y: 1.1, z: 0.92, duration: 0.21, ease: 'power2.out' })
        .to(rig.bodyRoot.position, { y: 0.42, duration: 0.21, ease: 'power2.out' }, '<')
        .to(rig.shadowMesh.scale, { x: 0.65, y: 0.65, duration: 0.21, ease: 'power2.out' }, '<')
        .to(rig.armLGroup.rotation, { z: -1.78, x: -0.2, duration: 0.18, ease: 'power2.out' }, '<')
        .to(rig.armRGroup.rotation, { z: 1.78, x: -0.2, duration: 0.18, ease: 'power2.out' }, '<')
        .to(rig.bodyRoot.scale, { x: 1.1, y: 0.88, z: 1.1, duration: 0.14, ease: 'power2.in' })
        .to(rig.bodyRoot.position, { y: -0.09, duration: 0.14, ease: 'power2.in' }, '<')
        .to(rig.shadowMesh.scale, { x: 1.12, y: 1.12, duration: 0.14, ease: 'power2.in' }, '<')
        .to(rig.bodyRoot.scale, { x: 1, y: 1, z: 1, duration: 0.42, ease: 'elastic.out(1, 0.42)' })
        .to(rig.bodyRoot.position, { y: -0.04, duration: 0.42, ease: 'elastic.out(1, 0.42)' }, '<')
        .to(rig.shadowMesh.scale, { x: 1, y: 1, duration: 0.32, ease: 'power2.out' }, '<')
        .to([rig.armLGroup.rotation, rig.armRGroup.rotation], { z: 0, x: 0, duration: 0.34, ease: 'elastic.out(1, 0.5)' }, '<');
    },
    playSpinEasterEgg: () => {
      if (mode === 'hopping' || mode === 'dragging' || prefersReducedMotion()) return;
      const prevMode = mode === 'sitting' ? 'sitting' : 'idle';
      mode = 'hopping';
      setHappyEyes(rig, true);

      gsap.timeline({
        onComplete: () => {
          rig.bodyRoot.rotation.y = -0.06;
          mode = prevMode;
          setHappyEyes(rig, false);
        },
      })
        .to(rig.bodyRoot.scale, { x: 1.14, y: 0.83, z: 1.14, duration: 0.1, ease: 'power2.in' })
        .add(() => spawnParticles(9, true))
        .to(rig.bodyRoot.position, { y: 0.48, duration: 0.24, ease: 'power2.out' })
        .to(rig.bodyRoot.scale, { x: 0.94, y: 1.07, z: 0.94, duration: 0.24, ease: 'power2.out' }, '<')
        .to(rig.bodyRoot.rotation, { y: -0.06 + Math.PI * 2, duration: 0.48, ease: 'power2.inOut' }, '<')
        .to(rig.bodyRoot.position, { y: -0.04, duration: 0.2, ease: 'power2.in' })
        .to(rig.bodyRoot.scale, { x: 1, y: 1, z: 1, duration: 0.38, ease: 'elastic.out(1, 0.42)' });
    },
    destroy: () => {
      window.cancelAnimationFrame(rafId);
      window.clearTimeout(blinkTimer);
      window.removeEventListener('resize', syncSize);
      rig.dispose();
      renderer.dispose();
    },
  };
}

function walkToX(targetX, { onArrive, bubbleText } = {}) {
  if (!mascotRoot || isPeeking || mode === 'dragging') return;
  const cx = clampX(targetX);
  const dx = cx - pos.x;

  if (Math.abs(dx) < 16 || prefersReducedMotion()) {
    applyMascotPosition(cx, getFloorY());
    setMode('idle');
    if (bubbleText) showBubble(bubbleText, 2600);
    onArrive?.();
    return;
  }

  killMotionTween();
  perchedFrame = null;
  window.clearTimeout(sitReleaseTimer);
  setMode('walking');

  if (bubbleText) showBubble(bubbleText, 2600);

  if (mainRigCtrl?.rig) {
    gsap.to(mainRigCtrl.rig.bodyRoot.rotation, {
      y: dx > 0 ? 0.78 : -0.82,
      duration: 0.22,
      ease: 'power2.out',
    });
  }

  const duration = MathUtils.clamp(Math.abs(dx) / 145, 0.65, 2.6);
  const proxy = { x: pos.x, y: pos.y };
  let lastDustAt = 0;

  motionTween = gsap.to(proxy, {
    x: cx,
    y: getFloorY(),
    duration,
    ease: 'power1.inOut',
    onUpdate: () => {
      applyMascotPosition(proxy.x, proxy.y);
      const now = performance.now();
      if (now - lastDustAt > 360) {
        lastDustAt = now;
        spawnParticles(2, true);
      }
    },
    onComplete: () => {
      motionTween = null;
      setMode('idle');
      if (mainRigCtrl?.rig) {
        gsap.to(mainRigCtrl.rig.bodyRoot.rotation, {
          y: -0.06,
          duration: 0.25,
          ease: 'power2.out',
        });
      }
      onArrive?.();
    },
  });
}

function hopOntoFrame(frameEl, { announce = true, preferredRatio } = {}) {
  if (!frameEl || !frameEl.isConnected || isPeeking) return false;
  killMotionTween();
  openMenu(false);
  window.clearTimeout(sitReleaseTimer);

  const rect = frameEl.getBoundingClientRect();
  const { w } = getStageSize();
  if (typeof preferredRatio === 'number') {
    perchedAnchorRatio = MathUtils.clamp(preferredRatio, 0.16, 0.86);
  } else {
    // Sit neatly on the closer side of the frame top edge without blocking center content
    perchedAnchorRatio = pos.x + w * 0.5 < window.innerWidth * 0.48 ? 0.18 : 0.84;
  }

  perchedFrame = frameEl;
  const { seatX, seatY } = getSeatCoordsForFrame(frameEl, perchedAnchorRatio);

  if (prefersReducedMotion()) {
    applyMascotPosition(seatX, seatY);
    setMode('sitting');
    if (announce) showBubble('Asyik, duduk di sini!', 2800);
    return true;
  }

  setMode('hopping');
  if (mainRigCtrl?.rig) {
    setHappyEyes(mainRigCtrl.rig, true);
  }

  const startX = pos.x;
  const startY = pos.y;
  const peakY = Math.max(8, Math.min(startY, seatY) - 48);
  const progress = { t: 0 };

  spawnParticles(6, true);
  motionTween = gsap.to(progress, {
    t: 1,
    duration: 0.62,
    ease: 'power2.inOut',
    onUpdate: () => {
      const p = progress.t;
      const liveTarget = perchedFrame.isConnected
        ? getSeatCoordsForFrame(perchedFrame, perchedAnchorRatio)
        : { seatX, seatY };
      const curX = MathUtils.lerp(startX, liveTarget.seatX, p);
      // Quadratic Bezier arc from startY -> peakY -> liveTarget.seatY
      const inv = 1 - p;
      const curY = inv * inv * startY + 2 * inv * p * peakY + p * p * liveTarget.seatY;
      applyMascotPosition(curX, curY);
    },
    onComplete: () => {
      motionTween = null;
      setMode('sitting');
      if (mainRigCtrl?.rig) {
        setHappyEyes(mainRigCtrl.rig, false);
        gsap.fromTo(
          mainRigCtrl.rig.bodyRoot.scale,
          { x: 1.12, y: 0.86, z: 1.12 },
          { x: 1, y: 1, z: 1, duration: 0.36, ease: 'elastic.out(1, 0.42)' }
        );
      }
      spawnParticles(4, false);
      if (announce) {
        showBubble('Asyik, duduk di sini!', 2800);
      }
      // On desktop idle sit, hop back down naturally after a playful rest
      sitReleaseTimer = window.setTimeout(() => {
        if (mode === 'sitting' && !isMenuOpen) {
          hopDownToFloor({ announce: false });
        }
      }, 11500);
    },
  });

  // Also trigger cute 3D mid-air leg/arm tuck during jump
  if (mainRigCtrl?.rig) {
    const r = mainRigCtrl.rig;
    gsap.timeline()
      .to([r.armLGroup.rotation, r.armRGroup.rotation], { z: (i) => (i === 0 ? -1.4 : 1.4), duration: 0.22, ease: 'power2.out' })
      .to([r.armLGroup.rotation, r.armRGroup.rotation], { z: (i) => (i === 0 ? -0.22 : 0.22), duration: 0.32, ease: 'power2.inOut' });
  }

  return true;
}

function hopDownToFloor({ targetX, announce = true, onLandWalkTo } = {}) {
  killMotionTween();
  window.clearTimeout(sitReleaseTimer);
  perchedFrame = null;

  const endX = clampX(typeof targetX === 'number' ? targetX : pos.x);
  const endY = getFloorY();

  if (prefersReducedMotion()) {
    applyMascotPosition(endX, endY);
    setMode('idle');
    if (typeof onLandWalkTo === 'number') walkToX(onLandWalkTo);
    return;
  }

  setMode('hopping');
  const startX = pos.x;
  const startY = pos.y;
  const peakY = Math.max(8, Math.min(startY, endY) - 24);
  const progress = { t: 0 };

  motionTween = gsap.to(progress, {
    t: 1,
    duration: 0.48,
    ease: 'power2.in',
    onUpdate: () => {
      const p = progress.t;
      const inv = 1 - p;
      const curX = MathUtils.lerp(startX, endX, p);
      const curY = inv * inv * startY + 2 * inv * p * peakY + p * p * endY;
      applyMascotPosition(curX, curY);
    },
    onComplete: () => {
      motionTween = null;
      applyMascotPosition(endX, getFloorY());
      setMode('idle');
      if (mainRigCtrl?.rig) {
        gsap.fromTo(
          mainRigCtrl.rig.bodyRoot.scale,
          { x: 1.13, y: 0.85, z: 1.13 },
          { x: 1, y: 1, z: 1, duration: 0.38, ease: 'elastic.out(1, 0.42)' }
        );
      }
      spawnParticles(5, true);
      if (announce) showBubble('Hup! Mendarat!', 2400);
      if (typeof onLandWalkTo === 'number') {
        window.setTimeout(() => walkToX(onLandWalkTo, { onArrive: () => mainRigCtrl?.playGreetingWave() }), 180);
      }
    },
  });
}

function mountContactCameo() {
  if (typeof cameoCleanup === 'function') {
    cameoCleanup();
    cameoCleanup = null;
  }

  const slot = document.querySelector('[data-kula-cameo="contact"]');
  if (!slot) return;

  slot.innerHTML = '<canvas class="kula-cameo-canvas"></canvas>';
  const cCanvas = slot.querySelector('.kula-cameo-canvas');
  if (!cCanvas) return;

  let cRenderer = null;
  try {
    cRenderer = new WebGLRenderer({
      canvas: cCanvas,
      alpha: true,
      antialias: true,
      powerPreference: 'default',
    });
  } catch {
    return;
  }

  cRenderer.outputColorSpace = SRGBColorSpace;
  cRenderer.toneMapping = ACESFilmicToneMapping;
  cRenderer.toneMappingExposure = 1.12;
  cRenderer.setClearColor(0x000000, 0);

  const cScene = new Scene();
  addStudioLighting(cScene);

  const cCam = new PerspectiveCamera(32, 156 / 112, 0.1, 20);
  cCam.position.set(0, 0.58, 5.25);
  cCam.lookAt(0, 0.54, 0);

  const cRig = buildChibiBunnyRig({ peekOnly: true });
  cScene.add(cRig.root);

  const syncCameoSize = () => {
    const rect = slot.getBoundingClientRect();
    const w = Math.max(96, Math.round(rect.width || 156));
    const h = Math.max(64, Math.round(rect.height || 112));
    cRenderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    cRenderer.setSize(w, h, false);
    cCam.aspect = w / h;
    cCam.updateProjectionMatrix();
  };
  syncCameoSize();
  window.addEventListener('resize', syncCameoSize, { passive: true });

  let isVisible = false;
  let rafId = 0;
  let cBlinkTimer = null;
  const cStart = performance.now();

  const renderCameoFrame = (now) => {
    rafId = 0;
    if (!isVisible && !prefersReducedMotion()) return;
    const t = (now - cStart) * 0.001;
    cRig.headGroup.position.y = -0.34 + Math.sin(t * 2.2) * 0.03;
    cRig.earLGroup.rotation.z = 0.16 + Math.sin(t * 2.0) * 0.06;
    cRig.earRGroup.rotation.z = -0.16 - Math.sin(t * 2.0) * 0.06;
    cRenderer.render(cScene, cCam);
    if (!prefersReducedMotion() && isVisible) {
      rafId = window.requestAnimationFrame(renderCameoFrame);
    }
  };

  const runCameoBlink = () => {
    cBlinkTimer = window.setTimeout(() => {
      if (isVisible) {
        gsap.timeline()
          .to([cRig.eyeL.scale, cRig.eyeR.scale], { y: 0.08, duration: 0.08, ease: 'power2.in' })
          .to([cRig.eyeL.scale, cRig.eyeR.scale], { y: 1, duration: 0.1, ease: 'power2.out' });
      }
      runCameoBlink();
    }, 2500 + Math.random() * 2600);
  };
  if (!prefersReducedMotion()) runCameoBlink();

  const igCard = slot.closest('.ig-dm-stage')?.querySelector('.ig-dm-card');
  const igInput = document.getElementById('ig-dm-input');
  const exciteCameo = () => {
    if (prefersReducedMotion()) return;
    gsap.timeline()
      .to(cRig.headGroup.position, { y: -0.27, duration: 0.15, ease: 'power2.out' })
      .to(cRig.headGroup.position, { y: -0.34, duration: 0.35, ease: 'elastic.out(1, 0.45)' })
      .to([cRig.pawL.position, cRig.pawR.position], { y: -0.32, duration: 0.14, yoyo: true, repeat: 1 }, 0);
  };
  igCard?.addEventListener('mouseenter', exciteCameo);
  igInput?.addEventListener('focus', exciteCameo);

  const cameoObs = new IntersectionObserver(
    (entries) => {
      const visibleNow = entries.some((entry) => entry.isIntersecting);
      isVisible = visibleNow;
      if (visibleNow) {
        cRenderer.render(cScene, cCam);
        if (!prefersReducedMotion() && !rafId) {
          rafId = window.requestAnimationFrame(renderCameoFrame);
        }
      } else if (rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
    },
    { threshold: 0.05 }
  );
  cameoObs.observe(slot);

  cameoCleanup = () => {
    cameoObs.disconnect();
    window.cancelAnimationFrame(rafId);
    window.clearTimeout(cBlinkTimer);
    window.removeEventListener('resize', syncCameoSize);
    igCard?.removeEventListener('mouseenter', exciteCameo);
    igInput?.removeEventListener('focus', exciteCameo);
    cRig.dispose();
    cRenderer.dispose();
  };
}

function showBubble(text, duration = 3500) {
  if (!bubbleEl || isPeeking || isMenuOpen || mode === 'dragging') return;
  window.clearTimeout(bubbleHideTimer);
  bubbleEl.textContent = text;
  bubbleEl.classList.add('is-visible');
  mainRigCtrl?.playTalkChirp();

  bubbleHideTimer = window.setTimeout(() => {
    bubbleEl?.classList.remove('is-visible');
  }, duration);
}

function hideBubble() {
  window.clearTimeout(bubbleHideTimer);
  bubbleEl?.classList.remove('is-visible');
}

function openMenu(open) {
  if (!menuEl || !stageBtn) return;
  isMenuOpen = open;
  if (open) updatePerchMenuLabel();
  menuEl.classList.toggle('is-open', open);
  stageBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (open) hideBubble();
}

function setPeekMode(peeking, { announce = true } = {}) {
  isPeeking = peeking;
  if (!mascotRoot) return;
  killMotionTween();
  perchedFrame = null;
  window.clearTimeout(sitReleaseTimer);

  if (peeking) {
    const { w } = getStageSize();
    openMenu(false);
    hideBubble();
    applyMascotPosition(window.innerWidth - w - 12, getFloorY());
    mascotRoot.classList.add('is-peeking');
    setMode('peeking');
    mainRigCtrl?.playEarBounce();
  } else {
    mascotRoot.classList.remove('is-peeking');
    setMode('idle');
    applyMascotPosition(pos.x, getFloorY());
    mainRigCtrl?.playHop();
    window.setTimeout(() => mainRigCtrl?.playGreetingWave(), 480);
    if (announce) {
      showBubble('Halo lagi! Yuk eksplor!', 2800);
    }
  }

  try {
    sessionStorage.setItem(PEEK_STORAGE_KEY, peeking ? '1' : '0');
  } catch {
    // Ignore storage errors
  }
}

function scheduleIdleActions() {
  window.clearTimeout(idleActionTimer);
  if (prefersReducedMotion()) return;

  const wait = 5800 + Math.random() * 3600;
  idleActionTimer = window.setTimeout(() => {
    if (!isPeeking && !isMenuOpen && mode === 'idle') {
      const vw = window.innerWidth;
      const { w } = getStageSize();
      const roll = Math.random();

      if (vw >= 720) {
        const frame = roll < 0.36 ? findBestVisibleFrame() : null;
        if (frame) {
          hopOntoFrame(frame, { announce: true });
        } else if (roll < 0.72) {
          const onLeft = pos.x + w * 0.5 < vw * 0.48;
          const targetX = onLeft
            ? clampX(vw - w - (22 + Math.random() * 140))
            : clampX(22 + Math.random() * 140);
          walkToX(targetX, {
            onArrive: () => mainRigCtrl?.playGreetingWave(),
          });
        } else {
          mainRigCtrl?.playGreetingWave();
        }
      } else {
        mainRigCtrl?.playGreetingWave();
      }
    }
    scheduleIdleActions();
  }, wait);
}

function bindDragInteraction() {
  let pointerDown = false;
  let didDrag = false;
  let pointerId = null;
  let startClientX = 0;
  let startClientY = 0;
  let startPosX = 0;
  let startPosY = 0;
  let lastClientX = 0;
  let dragBubbleShown = false;

  const finishDrag = (e) => {
    if (!pointerDown || (pointerId !== null && e.pointerId !== pointerId)) return;
    pointerDown = false;
    pointerId = null;
    dragVelX = 0;

    if (!didDrag) return;
    suppressClickUntil = performance.now() + 260;

    const { w, h } = getStageSize();
    const hitFrame = findDropFrameAt(pos.x + w * 0.5, pos.y + h * 0.77);
    if (hitFrame) {
      const rect = hitFrame.getBoundingClientRect();
      const ratio = MathUtils.clamp((pos.x + w * 0.5 - rect.left) / Math.max(1, rect.width), 0.14, 0.86);
      hopOntoFrame(hitFrame, { announce: true, preferredRatio: ratio });
    } else {
      hopDownToFloor({ targetX: pos.x, announce: true });
    }
  };

  stageBtn.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    if (isPeeking) return;

    pointerDown = true;
    didDrag = false;
    dragBubbleShown = false;
    pointerId = e.pointerId;
    startClientX = e.clientX;
    startClientY = e.clientY;
    lastClientX = e.clientX;
    startPosX = pos.x;
    startPosY = pos.y;
  });

  window.addEventListener('pointermove', (e) => {
    if (!pointerDown || (pointerId !== null && e.pointerId !== pointerId)) return;
    const dx = e.clientX - startClientX;
    const dy = e.clientY - startClientY;

    if (!didDrag && Math.hypot(dx, dy) > 8) {
      didDrag = true;
      killMotionTween();
      perchedFrame = null;
      window.clearTimeout(sitReleaseTimer);
      openMenu(false);
      setMode('dragging');
      if (!dragBubbleShown) {
        dragBubbleShown = true;
        hideBubble();
      }
    }

    if (didDrag) {
      dragVelX = e.clientX - lastClientX;
      lastClientX = e.clientX;
      applyMascotPosition(startPosX + dx, startPosY + dy);
    }
  });

  window.addEventListener('pointerup', finishDrag);
  window.addEventListener('pointercancel', finishDrag);
}

export function initKulakanMascot() {
  if (hasInitialized || document.getElementById('kula-mascot')) return;
  hasInitialized = true;

  mascotRoot = document.createElement('aside');
  mascotRoot.id = 'kula-mascot';
  mascotRoot.className = 'kula-mascot';
  mascotRoot.setAttribute('aria-label', 'Maskot 3D interaktif Kulakan');

  mascotRoot.innerHTML = `
    <div class="kula-bubble" id="kula-bubble" role="status" aria-live="polite"></div>

    <div class="kula-menu" id="kula-menu" role="dialog" aria-label="Pintasan Kula">
      <div class="kula-menu-head">
        <span class="kula-menu-title">Kula &bull; Maskot 3D</span>
        <span class="kula-menu-badge">Kulakan</span>
      </div>
      <button type="button" class="kula-menu-item" data-kula-action="perch">
        <span data-perch-label>Duduk di Frame</span>
        <span aria-hidden="true">&#8593;</span>
      </button>
      <a href="/index.html#try-kulakan" class="kula-menu-item" data-kula-action="demo">
        <span>Coba Demo 3D</span>
        <span class="kula-menu-dot" aria-hidden="true"></span>
      </a>
      <a href="/features.html" class="kula-menu-item" data-kula-action="features">
        <span>Jelajah Fitur</span>
        <span aria-hidden="true">&rarr;</span>
      </a>
      <a href="/gallery.html" class="kula-menu-item" data-kula-action="gallery">
        <span>Galeri Pratinjau</span>
        <span aria-hidden="true">&rarr;</span>
      </a>
      <button type="button" class="kula-menu-item kula-menu-item--muted" data-kula-action="peek">
        <span>Mode Intip</span>
        <span aria-hidden="true">&#8628;</span>
      </button>
    </div>

    <button
      type="button"
      class="kula-stage-btn"
      id="kula-stage-btn"
      aria-label="Sapa Kula, maskot kelinci 3D Kulakan"
      aria-expanded="false"
      aria-controls="kula-menu"
    >
      <span class="kula-fx-layer" id="kula-fx-layer" aria-hidden="true"></span>
      <canvas class="kula-canvas" id="kula-canvas" aria-hidden="true"></canvas>
    </button>
  `;

  document.body.appendChild(mascotRoot);

  stageBtn = mascotRoot.querySelector('#kula-stage-btn');
  canvasEl = mascotRoot.querySelector('#kula-canvas');
  bubbleEl = mascotRoot.querySelector('#kula-bubble');
  menuEl = mascotRoot.querySelector('#kula-menu');
  perchMenuBtn = mascotRoot.querySelector('[data-kula-action="perch"]');
  fxLayer = mascotRoot.querySelector('#kula-fx-layer');

  const path = window.location.pathname.toLowerCase();
  const { w } = getStageSize();
  const initialX = path.includes('features') ? 22 : window.innerWidth - w - 22;
  applyMascotPosition(initialX, getFloorY());

  mainRigCtrl = mountMain3DMascot();
  bindDragInteraction();
  scheduleIdleActions();

  try {
    if (sessionStorage.getItem(PEEK_STORAGE_KEY) === '1') {
      setPeekMode(true, { announce: false });
    }
  } catch {
    // Ignore storage errors
  }

  stageBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (performance.now() < suppressClickUntil) return;

    if (isPeeking) {
      setPeekMode(false, { announce: true });
      return;
    }

    clickCount += 1;
    window.clearTimeout(clickResetTimer);
    clickResetTimer = window.setTimeout(() => {
      clickCount = 0;
    }, 1150);

    if (clickCount >= 3) {
      clickCount = 0;
      openMenu(false);
      mainRigCtrl?.playSpinEasterEgg();
      showBubble('Yay! Semangat UMKM!', 3200);
      return;
    }

    mainRigCtrl?.playHop({ celebrate: !isMenuOpen });
    openMenu(!isMenuOpen);
  });

  menuEl.addEventListener('click', (e) => {
    const actionEl = e.target.closest('[data-kula-action]');
    if (!actionEl) return;

    const action = actionEl.getAttribute('data-kula-action');
    if (action === 'peek') {
      e.preventDefault();
      setPeekMode(true, { announce: false });
      return;
    }

    if (action === 'perch') {
      e.preventDefault();
      openMenu(false);
      if (perchedFrame) {
        const vw = window.innerWidth;
        const { w: stageW } = getStageSize();
        const walkTarget = pos.x + stageW * 0.5 < vw * 0.48
          ? clampX(pos.x + 140)
          : clampX(pos.x - 140);
        hopDownToFloor({ announce: false, onLandWalkTo: walkTarget });
      } else {
        const frame = findBestVisibleFrame();
        if (frame) {
          hopOntoFrame(frame, { announce: true });
        } else {
          mainRigCtrl?.playHop({ celebrate: true });
          showBubble('Scroll ke frame dulu ya!', 2600);
        }
      }
      return;
    }

    openMenu(false);
    mainRigCtrl?.playHop();
  });

  document.addEventListener('click', (e) => {
    if (!isMenuOpen) return;
    if (!mascotRoot.contains(e.target)) {
      openMenu(false);
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && isMenuOpen) {
      openMenu(false);
    }
  });
}

export function syncKulakanMascotPage() {
  if (!mascotRoot) initKulakanMascot();

  if (sectionObserver) {
    sectionObserver.disconnect();
    sectionObserver = null;
  }

  currentSectionKey = '';
  openMenu(false);
  perchedFrame = null;
  window.clearTimeout(sitReleaseTimer);
  if (mode === 'sitting' || mode === 'walking' || mode === 'hopping') {
    killMotionTween();
    setMode(isPeeking ? 'peeking' : 'idle');
    applyMascotPosition(pos.x, getFloorY());
  }

  mountContactCameo();

  const path = window.location.pathname.toLowerCase();
  const { w } = getStageSize();

  if (path.includes('features')) {
    if (!isPeeking) {
      walkToX(22, {
        bubbleText: 'Keliling fitur di sisi kiri!',
        onArrive: () => mainRigCtrl?.playGreetingWave(),
      });
    }
    return;
  }

  if (path.includes('gallery')) {
    if (!isPeeking) {
      walkToX(window.innerWidth - w - 22, {
        bubbleText: 'Intip layar aplikasi!',
        onArrive: () => mainRigCtrl?.playGreetingWave(),
      });
    }
    return;
  }

  // Returned to index.html — shift smoothly back to right edge on desktop if standing on left
  if (!isPeeking && pos.x < window.innerWidth * 0.4) {
    walkToX(window.innerWidth - w - 22, {
      onArrive: () => mainRigCtrl?.playGreetingWave(),
    });
  }

  const sections = Object.keys(SECTION_REACTIONS)
    .map((id) => document.getElementById(id))
    .filter(Boolean);

  if (!sections.length) return;

  if (window.scrollY < 160 && !isPeeking) {
    window.setTimeout(() => {
      if (!currentSectionKey && !isPeeking && !isMenuOpen && mode === 'idle') {
        currentSectionKey = 'home';
        const first = SECTION_REACTIONS.home;
        showBubble(first.text, 3600);
        mainRigCtrl?.playGreetingWave();
      }
    }, 650);
  }

  sectionObserver = new IntersectionObserver(
    (entries) => {
      if (isPeeking || isMenuOpen || mode === 'dragging') return;
      let best = null;
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        if (!best || entry.intersectionRatio > best.intersectionRatio) {
          best = entry;
        }
      }
      if (!best) return;

      const id = best.target.id;
      if (!id || id === currentSectionKey || !SECTION_REACTIONS[id]) return;

      currentSectionKey = id;
      const reaction = SECTION_REACTIONS[id];
      showBubble(reaction.text, 3200);

      if (mode === 'idle') {
        if (id === 'home' || id === 'contact') {
          mainRigCtrl?.playGreetingWave();
        } else if (id === 'try-kulakan') {
          mainRigCtrl?.playHop();
        } else {
          mainRigCtrl?.playEarBounce();
        }
      }
    },
    { threshold: [0.32, 0.55] }
  );

  sections.forEach((sec) => sectionObserver.observe(sec));
}
