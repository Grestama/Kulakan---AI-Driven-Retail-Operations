"use client";

import * as React from "react";
import * as THREE from "three";
import { cn } from "@/lib/utils/cn";
import { CardboardBoxes3D } from "@/components/ui/CardboardBoxes3D";

export type AuthVisualMode = "login" | "register" | "onboarding";
export type SceneFocusTarget = "receipt" | "boxes" | "ring" | "qr" | null;

export interface Kulakan3DSceneProps {
  mode: AuthVisualMode;
  focusTarget?: SceneFocusTarget;
  paused?: boolean;
  className?: string;
}

function createReceiptCanvasTexture(): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 320;
  canvas.height = 420;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  ctx.fillStyle = "#FCFBF8";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // Top terracotta header
  ctx.fillStyle = "#F08F5C";
  ctx.fillRect(0, 0, canvas.width, 34);

  ctx.strokeStyle = "#CBD5E1";
  ctx.lineWidth = 4;
  ctx.strokeRect(2, 2, canvas.width - 4, canvas.height - 4);

  ctx.fillStyle = "#253042";
  ctx.font = "bold 22px sans-serif";
  ctx.fillText("NOTA KULAKAN", 26, 76);

  ctx.fillStyle = "#64748B";
  ctx.font = "14px monospace";
  ctx.fillText("BATCH #FEFO-01  •  H-3", 26, 102);

  ctx.strokeStyle = "#CBD5E1";
  ctx.setLineDash([7, 5]);
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(24, 122);
  ctx.lineTo(canvas.width - 24, 122);
  ctx.stroke();
  ctx.setLineDash([]);

  const rows = [
    { y: 160, w: 132, price: "42.000", tag: "#5A9C7A" },
    { y: 204, w: 112, price: "28.500", tag: "#5A9C7A" },
    { y: 248, w: 146, price: "65.000", tag: "#F08F5C" },
    { y: 292, w: 102, price: "19.000", tag: "#5A9C7A" },
  ];

  for (const row of rows) {
    ctx.fillStyle = row.tag;
    ctx.beginPath();
    ctx.arc(32, row.y - 5, 6, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = "#475569";
    ctx.fillRect(48, row.y - 10, row.w, 10);

    ctx.fillStyle = "#253042";
    ctx.font = "bold 16px monospace";
    ctx.fillText(row.price, 224, row.y);
  }

  ctx.fillStyle = "#EBF0F5";
  ctx.fillRect(22, 336, canvas.width - 44, 54);
  ctx.fillStyle = "#39455B";
  ctx.font = "bold 17px sans-serif";
  ctx.fillText("TOTAL TERVERIFIKASI", 36, 369);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  return texture;
}

function createKraftBox(
  width: number,
  height: number,
  depth: number,
  colorHex: number,
  tapeColorHex = 0xf4ead8,
): THREE.Group {
  const group = new THREE.Group();

  const bodyGeo = new THREE.BoxGeometry(width, height, depth);
  const bodyMat = new THREE.MeshStandardMaterial({
    color: colorHex,
    roughness: 0.52,
    metalness: 0.08,
  });
  group.add(new THREE.Mesh(bodyGeo, bodyMat));

  const edgeGeo = new THREE.EdgesGeometry(bodyGeo);
  const edgeMat = new THREE.LineBasicMaterial({
    color: 0x734a28,
    transparent: true,
    opacity: 0.36,
  });
  group.add(new THREE.LineSegments(edgeGeo, edgeMat));

  // Packing tape strip along top + slight overhang on front/back
  const tapeGeo = new THREE.BoxGeometry(width * 0.24, 0.032, depth + 0.024);
  const tapeMat = new THREE.MeshStandardMaterial({
    color: tapeColorHex,
    roughness: 0.32,
    metalness: 0.04,
  });
  const tapeMesh = new THREE.Mesh(tapeGeo, tapeMat);
  tapeMesh.position.y = height / 2 + 0.008;
  group.add(tapeMesh);

  // Glowing coral FEFO label on front face
  const badgeGeo = new THREE.BoxGeometry(width * 0.25, height * 0.18, 0.025);
  const badgeMat = new THREE.MeshStandardMaterial({
    color: 0xf08f5c,
    emissive: 0xb54b1c,
    emissiveIntensity: 0.35,
    roughness: 0.3,
  });
  const badgeMesh = new THREE.Mesh(badgeGeo, badgeMat);
  badgeMesh.position.set(width * 0.22, height * 0.14, depth / 2 + 0.008);
  group.add(badgeMesh);

  return group;
}

/**
 * Interactive procedural Three.js 3D diorama (zero external assets):
 * - Click & drag 360° orbit rotation with silky frame-rate-independent inertia
 * - Cursor-tracking specular light & parallax tilt
 * - Click/tap scan pulse burst + feature-chip focus reactions
 */
export function Kulakan3DScene({
  mode,
  focusTarget = null,
  paused = false,
  className,
}: Kulakan3DSceneProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const modeRef = React.useRef<AuthVisualMode>(mode);
  const focusRef = React.useRef<SceneFocusTarget>(focusTarget);
  const pausedRef = React.useRef<boolean>(paused);
  const [webglFailed, setWebglFailed] = React.useState(false);

  React.useEffect(() => {
    modeRef.current = mode;
  }, [mode]);

  React.useEffect(() => {
    focusRef.current = focusTarget;
  }, [focusTarget]);

  React.useEffect(() => {
    pausedRef.current = paused;
  }, [paused]);

  React.useEffect(() => {
    const container = containerRef.current;
    if (!container || typeof window === "undefined") {
      return;
    }

    const reducedMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    if (!renderer || !renderer.getContext()) {
      renderer?.dispose();
      setWebglFailed(true);
      return;
    }

    const scene = new THREE.Scene();
    const initialW = Math.max(container.clientWidth, 320);
    const initialH = Math.max(container.clientHeight, 320);
    const initialAspect = initialW / initialH;
    const computeCameraZ = (aspect: number) =>
      aspect >= 1.0 ? 7.35 : 7.35 * (1.0 / Math.max(aspect, 0.7));

    const camera = new THREE.PerspectiveCamera(35, initialAspect, 0.1, 50);
    camera.position.set(0, 2.05, computeCameraZ(initialAspect));
    camera.lookAt(0, -0.02, 0);

    // Cap DPR at 1.5 for crisp visuals + rock-solid 60/120fps on full-bleed canvases
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.setSize(initialW, initialH, false);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    container.appendChild(renderer.domElement);

    // Sculpted studio lighting (Nordic Slate + Warm Terracotta Coral)
    const hemiLight = new THREE.HemisphereLight(0xf1f5f9, 0x1e293b, 1.25);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(0xfff5e8, 1.85);
    keyLight.position.set(4.2, 6.4, 5.0);
    scene.add(keyLight);

    // Interactive coral light that subtly follows cursor for live 3D highlights
    const coralRimLight = new THREE.PointLight(0xf08f5c, 5.4, 14, 1.4);
    coralRimLight.position.set(-2.4, 2.2, 2.8);
    scene.add(coralRimLight);

    const coolFillLight = new THREE.PointLight(0x88acd4, 3.6, 14, 1.4);
    coolFillLight.position.set(3.2, 1.6, -2.0);
    scene.add(coolFillLight);

    // Bold hero-scale master assembly centered in full-bleed card
    const rootGroup = new THREE.Group();
    rootGroup.position.set(0, -0.04, 0);
    rootGroup.scale.setScalar(1.02);
    scene.add(rootGroup);

    // Sleek dark slate pedestal + subtle bevel collar
    const pedestalGeo = new THREE.CylinderGeometry(1.92, 2.1, 0.24, 56);
    const pedestalMat = new THREE.MeshStandardMaterial({
      color: 0x222c3d,
      roughness: 0.42,
      metalness: 0.36,
    });
    const pedestal = new THREE.Mesh(pedestalGeo, pedestalMat);
    pedestal.position.y = -0.78;
    rootGroup.add(pedestal);

    const haloRingGeo = new THREE.TorusGeometry(2.01, 0.036, 16, 72);
    const haloRingMat = new THREE.MeshStandardMaterial({
      color: 0xf08f5c,
      emissive: 0xf08f5c,
      emissiveIntensity: 0.9,
      roughness: 0.22,
    });
    const haloRing = new THREE.Mesh(haloRingGeo, haloRingMat);
    haloRing.rotation.x = Math.PI / 2;
    haloRing.position.y = -0.64;
    rootGroup.add(haloRing);

    // Primary graceful diagonal 3D orbital ellipse (angled clearly away from camera plane!)
    const outerTrackPivot = new THREE.Group();
    outerTrackPivot.position.y = 0.26;
    outerTrackPivot.rotation.set(Math.PI / 2 + 0.46, 0, -0.24);
    rootGroup.add(outerTrackPivot);

    const outerTrackGeo = new THREE.TorusGeometry(2.38, 0.017, 12, 84);
    const outerTrackMat = new THREE.MeshBasicMaterial({
      color: 0xb6cae0,
      transparent: true,
      opacity: 0.44,
    });
    const outerTrack = new THREE.Mesh(outerTrackGeo, outerTrackMat);
    outerTrackPivot.add(outerTrack);

    // Secondary warm counter-angled accent ring for rich 3D depth
    const innerTrackPivot = new THREE.Group();
    innerTrackPivot.position.y = 0.18;
    innerTrackPivot.rotation.set(Math.PI / 2 - 0.56, 0.2, 0.28);
    rootGroup.add(innerTrackPivot);

    const innerTrackGeo = new THREE.TorusGeometry(2.14, 0.011, 10, 72);
    const innerTrackMat = new THREE.MeshBasicMaterial({
      color: 0xf08f5c,
      transparent: true,
      opacity: 0.32,
    });
    const innerTrack = new THREE.Mesh(innerTrackGeo, innerTrackMat);
    innerTrackPivot.add(innerTrack);

    // Stacked kraft batch crates
    const boxCluster = new THREE.Group();
    boxCluster.position.set(-0.36, -0.05, -0.06);
    rootGroup.add(boxCluster);

    const boxBaseLeft = createKraftBox(1.22, 0.86, 1.06, 0xdda978);
    boxBaseLeft.position.set(-0.34, -0.14, 0.18);
    boxBaseLeft.rotation.y = 0.26;
    boxCluster.add(boxBaseLeft);

    const boxBaseRight = createKraftBox(1.08, 0.78, 0.98, 0xc48e5d);
    boxBaseRight.position.set(0.68, -0.18, -0.18);
    boxBaseRight.rotation.y = -0.18;
    boxCluster.add(boxBaseRight);

    const boxTop = createKraftBox(0.92, 0.72, 0.88, 0xebc297);
    boxTop.position.set(-0.12, 0.72, 0.08);
    boxTop.rotation.y = 0.44;
    boxCluster.add(boxTop);

    // Floating Smart Receipt Card with crisp receipt texture + glowing scanner beam
    const receiptGroup = new THREE.Group();
    receiptGroup.position.set(1.04, 0.74, 0.58);
    receiptGroup.rotation.set(-0.06, -0.36, 0.03);
    rootGroup.add(receiptGroup);

    const receiptTexture = createReceiptCanvasTexture();
    const receiptGeo = new THREE.BoxGeometry(1.16, 1.54, 0.048);
    const paperEdgeMat = new THREE.MeshStandardMaterial({
      color: 0xe2e8f0,
      roughness: 0.55,
    });
    const receiptFaceMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: receiptTexture ?? undefined,
      roughness: 0.4,
      metalness: 0.04,
    });
    receiptGroup.add(
      new THREE.Mesh(receiptGeo, [
        paperEdgeMat,
        paperEdgeMat,
        paperEdgeMat,
        paperEdgeMat,
        receiptFaceMat,
        paperEdgeMat,
      ]),
    );

    const scanBeamGeo = new THREE.BoxGeometry(1.3, 0.058, 0.095);
    const scanBeamMat = new THREE.MeshStandardMaterial({
      color: 0xffb184,
      emissive: 0xf08f5c,
      emissiveIntensity: 1.55,
      transparent: true,
      opacity: 0.94,
      roughness: 0.18,
    });
    const scanBeam = new THREE.Mesh(scanBeamGeo, scanBeamMat);
    scanBeam.position.set(0, 0.35, 0.036);
    receiptGroup.add(scanBeam);

    // Orbiting FEFO status spheres (botanical sage, warm coral, soft steel)
    const orbitGroup = new THREE.Group();
    orbitGroup.position.y = 0.24;
    rootGroup.add(orbitGroup);

    const nodeConfigs = [
      { angle: 0.4, radius: 2.26, y: 0.58, color: 0x5a9c7a, size: 0.145 },
      { angle: 2.5, radius: 2.32, y: -0.06, color: 0xf08f5c, size: 0.165 },
      { angle: 4.6, radius: 2.2, y: 0.42, color: 0xa6bed8, size: 0.125 },
    ];
    const orbitNodes = nodeConfigs.map((cfg) => {
      const geo = new THREE.SphereGeometry(cfg.size, 24, 24);
      const mat = new THREE.MeshStandardMaterial({
        color: cfg.color,
        emissive: cfg.color,
        emissiveIntensity: 0.5,
        roughness: 0.22,
        metalness: 0.24,
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.userData = cfg;
      orbitGroup.add(mesh);
      return mesh;
    });

    // Subtle floating ambient dust motes (single GPU draw call)
    const particleCount = 22;
    const particlePositions = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i += 1) {
      const a = (i / particleCount) * Math.PI * 2;
      const r = 1.9 + ((i * 37) % 100) * 0.014;
      particlePositions[i * 3] = Math.cos(a) * r;
      particlePositions[i * 3 + 1] = -0.4 + ((i * 53) % 100) * 0.022;
      particlePositions[i * 3 + 2] = Math.sin(a) * r * 0.8;
    }
    const particleGeo = new THREE.BufferGeometry();
    particleGeo.setAttribute("position", new THREE.BufferAttribute(particlePositions, 3));
    const particleMat = new THREE.PointsMaterial({
      color: 0xf6c5a8,
      size: 0.065,
      transparent: true,
      opacity: 0.6,
      sizeAttenuation: true,
    });
    const particles = new THREE.Points(particleGeo, particleMat);
    rootGroup.add(particles);

    // Interactive state: pointer hover parallax + click-drag 360° orbit + click pulse burst
    let pointerX = 0;
    let pointerY = 0;
    let isHovering = false;
    let isDragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let dragMovedDist = 0;
    let dragYawOffset = 0;
    let dragPitchOffset = 0;
    let yawVelocity = 0;
    let pulseEnergy = 0;

    let currentRotY = -0.16;
    let currentRotX = 0.04;
    let currentScale = 1.02;
    let currentCamX = 0;
    const targetReceiptScaleVec = new THREE.Vector3(1, 1, 1);

    const handlePointerDown = (event: PointerEvent) => {
      isDragging = true;
      dragStartX = event.clientX;
      dragStartY = event.clientY;
      dragMovedDist = 0;
      yawVelocity = 0;
      if (container.setPointerCapture) {
        try {
          container.setPointerCapture(event.pointerId);
        } catch {
          // Ignore synthetic pointer events without active pointerId
        }
      }
    };

    const handlePointerMove = (event: PointerEvent) => {
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      isHovering = true;
      const nx = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      const ny = ((event.clientY - rect.top) / rect.height) * 2 - 1;
      pointerX = Math.max(-1, Math.min(1, nx));
      pointerY = Math.max(-1, Math.min(1, ny));

      if (isDragging) {
        const dx = event.clientX - dragStartX;
        const dy = event.clientY - dragStartY;
        dragStartX = event.clientX;
        dragStartY = event.clientY;
        dragMovedDist += Math.hypot(dx, dy);

        const deltaYaw = dx * 0.0085;
        dragYawOffset += deltaYaw;
        yawVelocity = deltaYaw * 48;
        dragPitchOffset = Math.max(-0.32, Math.min(0.32, dragPitchOffset + dy * 0.0045));
      }
    };

    const handlePointerUp = (event: PointerEvent) => {
      if (isDragging && dragMovedDist < 6) {
        // Crisp tap/click triggers an interactive scan & spring pulse!
        pulseEnergy = 1;
      }
      isDragging = false;
      if (container.releasePointerCapture) {
        try {
          container.releasePointerCapture(event.pointerId);
        } catch {
          // Ignore if capture wasn't set
        }
      }
    };

    const handlePointerLeave = () => {
      isHovering = false;
      if (!isDragging) {
        pointerX = 0;
        pointerY = 0;
      }
    };

    container.addEventListener("pointerdown", handlePointerDown);
    container.addEventListener("pointermove", handlePointerMove, { passive: true });
    container.addEventListener("pointerup", handlePointerUp);
    container.addEventListener("pointercancel", handlePointerUp);
    container.addEventListener("pointerleave", handlePointerLeave, { passive: true });

    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(Math.round(entry.contentRect.width), 100);
        const h = Math.max(Math.round(entry.contentRect.height), 100);
        const aspect = w / h;
        camera.aspect = aspect;
        camera.position.z = computeCameraZ(aspect);
        camera.updateProjectionMatrix();
        renderer?.setSize(w, h, false);
      }
    });
    resizeObserver.observe(container);

    let animFrameId: number | null = null;
    const clock = new THREE.Clock();
    let elapsedTotal = 0;

    const updateFrame = (dt: number) => {
      elapsedTotal += dt;
      const elapsed = elapsedTotal;
      const currentMode = modeRef.current;
      const focus = focusRef.current;

      // Frame-rate independent exponential smoothing (silky on 60Hz, 120Hz, 144Hz)
      const smoothFast = 1 - Math.exp(-9.5 * dt);
      const smoothMed = 1 - Math.exp(-5.8 * dt);
      const smoothSlow = 1 - Math.exp(-3.4 * dt);

      // Carry smooth momentum after dragging, then gently ease pitch back to center
      if (!isDragging) {
        dragYawOffset += yawVelocity * dt;
        yawVelocity *= Math.exp(-3.2 * dt);
        dragPitchOffset *= Math.exp(-3.6 * dt);
      }

      // Decay click pulse energy smoothly
      pulseEnergy *= Math.exp(-4.2 * dt);

      const modeYaw =
        currentMode === "register" ? 0.34 : currentMode === "onboarding" ? 0.52 : -0.16;
      const focusYaw =
        focus === "receipt"
          ? 0.42
          : focus === "boxes"
            ? -0.35
            : focus === "qr"
              ? 0.72
              : focus === "ring"
                ? 0.12
                : 0;

      const hoverParallaxYaw = isDragging ? 0 : pointerX * 0.34;
      const hoverParallaxPitch = isDragging ? 0 : pointerY * 0.14;
      const idleSway = isDragging ? 0 : Math.sin(elapsed * 0.55) * 0.14;

      const targetRotY = modeYaw + focusYaw + dragYawOffset + hoverParallaxYaw + idleSway;
      const targetRotX = 0.04 + dragPitchOffset + hoverParallaxPitch;
      const targetScale =
        (isHovering || focus ? 1.055 : 1.02) + Math.sin(pulseEnergy * Math.PI) * 0.07;
      const targetCamX = currentMode === "register" ? -0.18 : 0;

      currentRotY += (targetRotY - currentRotY) * smoothFast;
      currentRotX += (targetRotX - currentRotX) * smoothFast;
      currentScale += (targetScale - currentScale) * smoothMed;
      currentCamX += (targetCamX - currentCamX) * smoothSlow;

      rootGroup.rotation.y = currentRotY;
      rootGroup.rotation.x = currentRotX;
      rootGroup.scale.setScalar(currentScale);
      camera.position.x = currentCamX;
      camera.lookAt(0, -0.02, 0);

      // Interactive coral rim light smoothly tracks pointer
      const targetLightX = -2.2 + pointerX * 3.2;
      const targetLightY = 2.2 - pointerY * 1.4;
      coralRimLight.position.x += (targetLightX - coralRimLight.position.x) * smoothMed;
      coralRimLight.position.y += (targetLightY - coralRimLight.position.y) * smoothMed;
      coralRimLight.intensity =
        (currentMode === "register" ? 6.2 : 5.4) + pulseEnergy * 3.8 + (focus ? 1.0 : 0);

      // Independent smooth float animations + reactive focus highlights
      const boxLift = (focus === "boxes" ? 0.16 : 0) + pulseEnergy * 0.18;
      boxTop.position.y = 0.72 + boxLift + Math.sin(elapsed * 1.55) * 0.06;
      boxCluster.position.y = -0.05 + pulseEnergy * 0.06;

      const receiptTargetY = 0.74 + (focus === "receipt" ? 0.16 : 0) + Math.sin(elapsed * 1.7 + 0.8) * 0.075;
      receiptGroup.position.y += (receiptTargetY - receiptGroup.position.y) * smoothMed;
      receiptGroup.rotation.z = 0.03 + Math.sin(elapsed * 1.15) * 0.035;
      const receiptScale = focus === "receipt" ? 1.09 : 1 + pulseEnergy * 0.06;
      targetReceiptScaleVec.set(receiptScale, receiptScale, receiptScale);
      receiptGroup.scale.lerp(targetReceiptScaleVec, smoothMed);

      // Sweeping OCR coral scanner beam across receipt (boosts on click or receipt focus)
      const scanSpeed = focus === "receipt" ? 2.7 : 1.9;
      scanBeam.position.y = Math.sin(elapsed * scanSpeed) * 0.58;
      scanBeamMat.emissiveIntensity =
        1.35 + Math.abs(Math.cos(elapsed * scanSpeed)) * 0.75 + pulseEnergy * 2.0;

      // Pedestal halo pulse
      haloRingMat.emissiveIntensity =
        0.88 + Math.sin(elapsed * 2.2) * 0.16 + pulseEnergy * 1.4 + (focus === "ring" ? 0.65 : 0);

      // Orbiting FEFO spheres & sweeping tilted rings
      const orbitSpeed = focus === "boxes" || focus === "ring" ? 0.78 : 0.48;
      for (const node of orbitNodes) {
        const cfg = node.userData as { angle: number; radius: number; y: number };
        const a = cfg.angle + elapsed * orbitSpeed;
        node.position.set(
          Math.cos(a) * cfg.radius,
          cfg.y + Math.sin(elapsed * 1.7 + cfg.angle) * 0.14,
          Math.sin(a) * cfg.radius * 0.76,
        );
      }

      outerTrack.rotation.z = elapsed * 0.24;
      innerTrack.rotation.z = -elapsed * 0.3;
      particles.rotation.y = elapsed * 0.12;
    };

    if (reducedMotion) {
      updateFrame(0.6);
      renderer.render(scene, camera);
    } else {
      const animate = () => {
        if (!document.hidden && !pausedRef.current) {
          const dt = Math.min(clock.getDelta(), 0.05);
          updateFrame(dt);
          renderer?.render(scene, camera);
        } else {
          clock.getDelta();
        }
        animFrameId = window.requestAnimationFrame(animate);
      };
      animFrameId = window.requestAnimationFrame(animate);
    }

    return () => {
      if (animFrameId !== null) {
        window.cancelAnimationFrame(animFrameId);
      }
      resizeObserver.disconnect();
      container.removeEventListener("pointerdown", handlePointerDown);
      container.removeEventListener("pointermove", handlePointerMove);
      container.removeEventListener("pointerup", handlePointerUp);
      container.removeEventListener("pointercancel", handlePointerUp);
      container.removeEventListener("pointerleave", handlePointerLeave);

      scene.traverse((obj) => {
        if (
          obj instanceof THREE.Mesh ||
          obj instanceof THREE.LineSegments ||
          obj instanceof THREE.Points
        ) {
          obj.geometry.dispose();
          const mat = obj.material;
          if (Array.isArray(mat)) {
            mat.forEach((m) => m.dispose());
          } else {
            mat.dispose();
          }
        }
      });
      receiptTexture?.dispose();
      renderer?.dispose();
      if (renderer?.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, []);

  if (webglFailed) {
    return (
      <div
        className={cn(
          "pointer-events-none flex items-center justify-center",
          className ?? "relative h-72 w-full xl:h-80",
        )}
      >
        <CardboardBoxes3D variant="showcase" className="h-72 w-full max-w-[22rem]" />
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      data-testid="kulakan-3d-scene"
      data-scene-mode={mode}
      aria-hidden="true"
      className={cn(
        "cursor-grab touch-none select-none active:cursor-grabbing",
        className ?? "relative h-72 w-full xl:h-80",
      )}
    />
  );
}
