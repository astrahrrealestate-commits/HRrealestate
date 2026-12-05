"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { cn } from "@/lib/utils";

export type AstraCharacterMood = "idle" | "thinking" | "listening";

interface AstraCharacterProps {
  mood?: AstraCharacterMood;
  size?: "sm" | "md" | "lg";
  interactive?: boolean;
  onClick?: () => void;
  className?: string;
}

const REACTION_CAPTIONS = [
  "Hi! Ready when you are.",
  "Spin me around or ask anything!",
  "Checking leases, tickets & inbox.",
  "Tap the mic anytime to talk.",
];

function createRoofGeometry(): THREE.ExtrudeGeometry {
  const shape = new THREE.Shape();
  // Smooth rounded chevron roof cross-section matching the orange-roof mascot
  shape.moveTo(-1.42, 0.04);
  shape.quadraticCurveTo(-1.54, 0.16, -1.36, 0.31);
  shape.lineTo(-0.15, 1.15);
  shape.quadraticCurveTo(0, 1.26, 0.15, 1.15);
  shape.lineTo(1.36, 0.31);
  shape.quadraticCurveTo(1.54, 0.16, 1.42, 0.04);
  shape.quadraticCurveTo(1.30, -0.08, 1.16, 0.03);
  shape.lineTo(0.08, 0.80);
  shape.quadraticCurveTo(0, 0.86, -0.08, 0.80);
  shape.lineTo(-1.16, 0.03);
  shape.quadraticCurveTo(-1.30, -0.08, -1.42, 0.04);

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: 1.44,
    bevelEnabled: true,
    bevelSegments: 8,
    steps: 1,
    bevelSize: 0.09,
    bevelThickness: 0.10,
    curveSegments: 22,
  });
  geo.center();
  return geo;
}

function createGableCrownGeometry(): THREE.ExtrudeGeometry {
  const shape = new THREE.Shape();
  // Fills the house-gable peak between the rounded white head and the pitched orange roof
  shape.moveTo(-1.12, -0.08);
  shape.lineTo(-0.08, 0.70);
  shape.quadraticCurveTo(0, 0.76, 0.08, 0.70);
  shape.lineTo(1.12, -0.08);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: 1.18,
    bevelEnabled: true,
    bevelSegments: 6,
    steps: 1,
    bevelSize: 0.08,
    bevelThickness: 0.10,
    curveSegments: 16,
  });
  geo.center();
  return geo;
}

function createRoundedChimneyGeometry(): THREE.ExtrudeGeometry {
  const w = 0.34;
  const h = 0.62;
  const r = 0.07;
  const s = new THREE.Shape();
  s.moveTo(-w / 2 + r, -h / 2);
  s.lineTo(w / 2 - r, -h / 2);
  s.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r);
  s.lineTo(w / 2, h / 2 - r);
  s.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2);
  s.lineTo(-w / 2 + r, h / 2);
  s.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r);
  s.lineTo(-w / 2, -h / 2 + r);
  s.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2);

  const geo = new THREE.ExtrudeGeometry(s, {
    depth: 0.34,
    bevelEnabled: true,
    bevelSegments: 5,
    steps: 1,
    bevelSize: 0.04,
    bevelThickness: 0.04,
  });
  geo.center();
  return geo;
}

function createShadowTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext("2d")!;
  const grad = ctx.createRadialGradient(64, 64, 6, 64, 64, 58);
  grad.addColorStop(0, "rgba(15, 23, 42, 0.26)");
  grad.addColorStop(0.55, "rgba(15, 23, 42, 0.09)");
  grad.addColorStop(1, "rgba(15, 23, 42, 0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(canvas);
  tex.needsUpdate = true;
  return tex;
}

function drawVisorFace(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  opts: {
    mood: AstraCharacterMood;
    happyArc: number; // 0 = normal rounded eyes, 1 = ^ ^ happy crescents
    blink: number; // 0 = open, 1 = closed
    gazeX: number; // -1..1
    gazeY: number; // -1..1
    time: number;
  }
) {
  ctx.clearRect(0, 0, w, h);

  // Deep obsidian visor base with soft vignette
  const bgGrad = ctx.createRadialGradient(w * 0.5, h * 0.46, w * 0.04, w * 0.5, h * 0.5, w * 0.58);
  bgGrad.addColorStop(0, "#1B1F27");
  bgGrad.addColorStop(1, "#0B0D12");
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, w, h);

  // Top-right glossy glass reflection (signature look from mascot render)
  ctx.save();
  const gloss = ctx.createRadialGradient(w * 0.67, h * 0.19, 2, w * 0.67, h * 0.19, w * 0.18);
  gloss.addColorStop(0, "rgba(255,255,255,0.42)");
  gloss.addColorStop(0.45, "rgba(255,255,255,0.10)");
  gloss.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = gloss;
  ctx.beginPath();
  ctx.ellipse(w * 0.67, h * 0.2, w * 0.14, h * 0.065, -0.18, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();

  const shiftX = opts.gazeX * 26;
  const shiftY = -opts.gazeY * 16;
  const leftX = w * 0.33 + shiftX;
  const rightX = w * 0.67 + shiftX;
  const centerY = h * 0.54 + shiftY;

  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  if (opts.mood === "listening") {
    // Warm-orange & gold live equalizer bars across visor
    const bars = [-2, -1, 0, 1, 2];
    for (const eyeCenterX of [leftX, rightX]) {
      bars.forEach((b, idx) => {
        const wave = 0.35 + 0.65 * Math.abs(Math.sin(opts.time * 6.8 + idx * 0.95));
        const barH = 18 + wave * 48;
        const bx = eyeCenterX + b * 16;
        ctx.shadowColor = "#FF7B00";
        ctx.shadowBlur = 24;
        ctx.strokeStyle = idx === 2 ? "#FFF0A6" : "#FF9F1C";
        ctx.lineWidth = 9.5;
        ctx.beginPath();
        ctx.moveTo(bx, centerY - barH * 0.5);
        ctx.lineTo(bx, centerY + barH * 0.5);
        ctx.stroke();
      });
    }
    ctx.restore();
    return;
  }

  if (opts.mood === "thinking") {
    // Curious scanning eyes + subtle animated thinking dots
    const scanX = Math.sin(opts.time * 3.4) * 20;
    for (const ex of [w * 0.33 + scanX, w * 0.67 + scanX]) {
      ctx.shadowColor = "#FF7B00";
      ctx.shadowBlur = 32;
      ctx.fillStyle = "#FF9E1B";
      ctx.beginPath();
      ctx.roundRect(ex - 30, centerY - 24, 60, 46, 23);
      ctx.fill();

      ctx.shadowBlur = 10;
      ctx.fillStyle = "#FFF2B2";
      ctx.beginPath();
      ctx.roundRect(ex - 22, centerY - 17, 44, 32, 16);
      ctx.fill();
    }
    for (let i = 0; i < 3; i++) {
      const pulse = 0.35 + 0.65 * Math.max(0, Math.sin(opts.time * 5.5 - i * 0.85));
      ctx.globalAlpha = pulse;
      ctx.shadowBlur = 12;
      ctx.fillStyle = "#FFB703";
      ctx.beginPath();
      ctx.arc(w * 0.5 + (i - 1) * 20, h * 0.82, 5.5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
    return;
  }

  // Signature Cheerful `^ ^` Crescent Eyes from the Mascot (tracks gaze & blinks!)
  if (opts.blink > 0.55) {
    for (const ex of [leftX, rightX]) {
      ctx.shadowColor = "#FF7300";
      ctx.shadowBlur = 24;
      ctx.strokeStyle = "#FFE89A";
      ctx.lineWidth = 12;
      ctx.beginPath();
      ctx.moveTo(ex - 36, centerY + 4);
      ctx.quadraticCurveTo(ex, centerY + 12, ex + 36, centerY + 4);
      ctx.stroke();
    }
  } else {
    const arcRadius = 44;
    const arcCenterY = centerY + 24;
    for (const ex of [leftX, rightX]) {
      // Warm orange outer glow halo matching mascot render
      ctx.shadowColor = "#FF6D00";
      ctx.shadowBlur = 36;
      ctx.strokeStyle = "rgba(255, 132, 18, 0.92)";
      ctx.lineWidth = 24;
      ctx.beginPath();
      ctx.arc(ex, arcCenterY, arcRadius, Math.PI * 1.12, Math.PI * 1.88, false);
      ctx.stroke();

      // Bright warm cream-gold core
      ctx.shadowColor = "#FF9E00";
      ctx.shadowBlur = 14;
      ctx.strokeStyle = "#FFF1A8";
      ctx.lineWidth = 13;
      ctx.beginPath();
      ctx.arc(ex, arcCenterY, arcRadius, Math.PI * 1.12, Math.PI * 1.88, false);
      ctx.stroke();
    }
  }

  ctx.restore();
}

/**
 * Interactive real-time 3D Astra Robot Head built with Three.js WebGL.
 * Models the Orange-Roof Robot Mascot head with delta-time damped animations,
 * cursor gaze tracking, drag-to-orbit spin, tap nod/bounce/tilt reactions, and live mood states.
 */
export function AstraCharacter({
  mood = "idle",
  size = "sm",
  interactive = true,
  onClick,
  className,
}: AstraCharacterProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const moodRef = useRef<AstraCharacterMood>(mood);
  moodRef.current = mood;

  const [captionIdx, setCaptionIdx] = useState<number | null>(null);
  const captionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Triggers controlled from pointer events into the Three.js loop
  const interactionRef = useRef({
    pointerX: 0,
    pointerY: 0,
    isHovering: false,
    isDragging: false,
    dragStartX: 0,
    dragStartY: 0,
    dragMoved: false,
    userRotY: 0,
    userRotX: 0,
    nodUntil: 0,
    jumpUntil: 0,
    spinTargetY: 0,
    tiltUntil: 0,
    reactionCount: 0,
  });

  const dims =
    size === "lg"
      ? { w: 176, h: 168 }
      : size === "md"
        ? { w: 88, h: 88 }
        : { w: 42, h: 42 };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const prefersReducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: true,
        powerPreference: "high-performance",
      });
    } catch {
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(dims.w, dims.h, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;

    const scene = new THREE.Scene();

    // Soft studio environment reflections so white ceramic & orange roof look crisp
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = envTex;
    scene.environmentIntensity = 0.55;

    const camera = new THREE.PerspectiveCamera(32, dims.w / dims.h, 0.1, 30);
    if (size === "sm") {
      camera.position.set(0, 0.16, 4.9);
      camera.lookAt(0, 0.16, 0);
    } else {
      camera.position.set(0, 0.08, 5.45);
      camera.lookAt(0, 0.08, 0);
    }

    // Studio 3-point lighting
    const hemi = new THREE.HemisphereLight(0xffffff, 0xffedd5, 1.15);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xfffaf2, 1.65);
    keyLight.position.set(3.2, 4.8, 5.2);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0x60a5fa, 0.85);
    rimLight.position.set(-4.0, 2.5, -3.2);
    scene.add(rimLight);

    const warmBounce = new THREE.PointLight(0xff8a1f, 0.9, 8);
    warmBounce.position.set(1.8, -1.2, 2.6);
    scene.add(warmBounce);

    // Materials
    const whiteCeramic = new THREE.MeshPhysicalMaterial({
      color: 0xfaf8f5,
      roughness: 0.25,
      metalness: 0.02,
      clearcoat: 0.4,
      clearcoatRoughness: 0.2,
    });

    const charcoalMat = new THREE.MeshPhysicalMaterial({
      color: 0x32363f,
      roughness: 0.44,
      metalness: 0.06,
      clearcoat: 0.14,
    });

    const roofOrangeMat = new THREE.MeshPhysicalMaterial({
      color: 0xf46208,
      roughness: 0.26,
      metalness: 0.0,
      clearcoat: 0.45,
      clearcoatRoughness: 0.2,
      emissive: 0xd94800,
      emissiveIntensity: 0.18,
      envMapIntensity: 0.32,
    });

    const earOrangePadMat = new THREE.MeshBasicMaterial({
      color: 0xe8650a,
      toneMapped: false,
    });

    const glowRingMat = new THREE.MeshBasicMaterial({
      color: 0xffa61a,
      toneMapped: false,
    });

    const geometries: THREE.BufferGeometry[] = [];
    const trackGeo = <T extends THREE.BufferGeometry>(g: T): T => {
      geometries.push(g);
      return g;
    };

    // Soft floating contact shadow underneath the head
    const shadowTex = createShadowTexture();
    const shadowMat = new THREE.MeshBasicMaterial({
      map: shadowTex,
      transparent: true,
      depthWrite: false,
    });
    const shadowPlane = new THREE.Mesh(trackGeo(new THREE.PlaneGeometry(2.3, 0.95)), shadowMat);
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.set(0, -1.22, 0);
    if (size !== "sm") {
      scene.add(shadowPlane);
    }

    // Root character rig (head-only)
    const rig = new THREE.Group();
    scene.add(rig);

    const floatGroup = new THREE.Group();
    rig.add(floatGroup);

    const headGroup = new THREE.Group();
    headGroup.position.set(0, -0.05, 0);
    floatGroup.add(headGroup);

    // Rounded white helmet pod + house-gable crown nestled snugly into the roof
    const helmetGeo = trackGeo(new THREE.SphereGeometry(1.0, 44, 36));
    helmetGeo.scale(1.26, 0.95, 1.0);
    headGroup.add(new THREE.Mesh(helmetGeo, whiteCeramic));

    const gableCrown = new THREE.Mesh(trackGeo(createGableCrownGeometry()), whiteCeramic);
    gableCrown.position.set(0, 0.72, -0.02);
    gableCrown.rotation.z = -0.04;
    headGroup.add(gableCrown);

    // Visor dark rim bezel
    const visorRimGeo = trackGeo(new THREE.SphereGeometry(0.95, 40, 32));
    visorRimGeo.scale(1.13, 0.77, 0.63);
    const visorRim = new THREE.Mesh(visorRimGeo, charcoalMat);
    visorRim.position.set(0, -0.04, 0.42);
    headGroup.add(visorRim);

    // Dynamic Visor Face Canvas Texture
    const visorCanvas = document.createElement("canvas");
    visorCanvas.width = 512;
    visorCanvas.height = 288;
    const visorCtx = visorCanvas.getContext("2d")!;
    const visorTexture = new THREE.CanvasTexture(visorCanvas);
    visorTexture.colorSpace = THREE.SRGBColorSpace;
    visorTexture.anisotropy = 4;

    // Curved visor screen facing +Z
    const visorScreenGeo = trackGeo(
      new THREE.SphereGeometry(0.965, 44, 32, Math.PI * 0.5 - 0.86, 1.72, Math.PI * 0.5 - 0.56, 1.12)
    );
    visorScreenGeo.scale(1.13, 0.77, 0.65);
    const visorMat = new THREE.MeshBasicMaterial({
      map: visorTexture,
      toneMapped: false,
    });
    const visorScreen = new THREE.Mesh(visorScreenGeo, visorMat);
    visorScreen.position.set(0, -0.04, 0.435);
    headGroup.add(visorScreen);

    // Side Earpieces with glowing orange rings
    const podGeo = trackGeo(new THREE.CylinderGeometry(0.34, 0.34, 0.2, 32));
    const earDiskGeo = trackGeo(new THREE.CylinderGeometry(0.23, 0.23, 0.22, 28));
    const earGlowGeo = trackGeo(new THREE.TorusGeometry(0.265, 0.038, 16, 40));

    const makeEarpiece = (side: -1 | 1) => {
      const ear = new THREE.Group();
      ear.position.set(side * 1.22, -0.06, 0.02);
      ear.rotation.z = -side * 0.08;

      const pod = new THREE.Mesh(podGeo, charcoalMat);
      pod.rotation.z = Math.PI / 2;
      ear.add(pod);

      const innerDisk = new THREE.Mesh(earDiskGeo, earOrangePadMat);
      innerDisk.rotation.z = Math.PI / 2;
      innerDisk.position.x = side * 0.02;
      ear.add(innerDisk);

      const glowRing = new THREE.Mesh(earGlowGeo, glowRingMat);
      glowRing.rotation.y = Math.PI / 2;
      glowRing.position.x = side * 0.105;
      ear.add(glowRing);

      return ear;
    };
    headGroup.add(makeEarpiece(-1), makeEarpiece(1));

    // Pitched Orange House-Roof Hat + Dark Charcoal Chimney
    const roofGroup = new THREE.Group();
    roofGroup.position.set(0, 0.68, -0.02);
    roofGroup.rotation.z = -0.04;

    const roofMesh = new THREE.Mesh(trackGeo(createRoofGeometry()), roofOrangeMat);
    roofGroup.add(roofMesh);

    const chimneyGroup = new THREE.Group();
    chimneyGroup.position.set(-0.78, 0.44, -0.04);
    chimneyGroup.rotation.z = 0.14;
    chimneyGroup.add(new THREE.Mesh(trackGeo(createRoundedChimneyGeometry()), charcoalMat));
    roofGroup.add(chimneyGroup);

    headGroup.add(roofGroup);

    // Subtle welcome nod on mount
    const nowInit = performance.now();
    interactionRef.current.nodUntil = nowInit + (size === "lg" ? 1100 : 700);

    // Global pointer gaze tracking
    const handleGlobalMove = (e: PointerEvent) => {
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.5;
      const nx = Math.max(-1, Math.min(1, (e.clientX - cx) / 260));
      const ny = Math.max(-1, Math.min(1, -(e.clientY - cy) / 260));
      interactionRef.current.pointerX = nx;
      interactionRef.current.pointerY = ny;
    };
    window.addEventListener("pointermove", handleGlobalMove, { passive: true });

    let disposed = false;
    let rafId = 0;
    const startMs = performance.now();
    let lastMs = startMs;

    // Frame-rate independent smooth animation state
    let curHeadY = 0;
    let curHeadX = 0;
    let curHeadZ = 0;
    let curRigY = 0;
    let curRigX = 0;
    let curHappy = 1;
    let nextBlinkAt = startMs + 2400;
    let blinkEndAt = 0;

    const animate = (now: number) => {
      if (disposed || !renderer) return;
      if (typeof document !== "undefined" && document.hidden) {
        lastMs = now;
        rafId = requestAnimationFrame(animate);
        return;
      }

      const dt = Math.min(0.05, Math.max(0.001, (now - lastMs) * 0.001));
      lastMs = now;
      const damp = (rate: number) => 1 - Math.exp(-rate * dt);

      const t = (now - startMs) * 0.001;
      const inter = interactionRef.current;
      const curMood = moodRef.current;

      // Blink scheduler
      if (now > nextBlinkAt) {
        blinkEndAt = now + 150;
        nextBlinkAt = now + 2600 + Math.random() * 2400;
      }
      const blink =
        now < blinkEndAt ? Math.sin(((blinkEndAt - now) / 150) * Math.PI) : 0;

      const isNodding = now < inter.nodUntil;
      const isJumping = now < inter.jumpUntil;
      const isTilting = now < inter.tiltUntil;

      // Smooth happy expression blend
      const targetHappy = isNodding || isJumping || inter.isHovering ? 1 : 0;
      curHappy += (targetHappy - curHappy) * damp(10);

      // Update Visor 2D -> 3D CanvasTexture
      drawVisorFace(visorCtx, visorCanvas.width, visorCanvas.height, {
        mood: curMood,
        happyArc: curHappy,
        blink,
        gazeX: inter.pointerX,
        gazeY: inter.pointerY,
        time: t,
      });
      visorTexture.needsUpdate = true;

      // Gentle floating motion + tap bounce
      const motionScale = prefersReducedMotion ? 0.15 : 1.0;
      const floatY =
        curMood === "thinking"
          ? Math.sin(t * 4.4) * 0.08 * motionScale
          : Math.sin(t * 2.2) * 0.06 * motionScale;

      let jumpOffset = 0;
      if (isJumping && !prefersReducedMotion) {
        const p = 1 - (inter.jumpUntil - now) / 560;
        jumpOffset = Math.max(0, Math.sin(p * Math.PI)) * 0.32;
      }

      const nodPitch =
        isNodding && !prefersReducedMotion
          ? Math.sin(((inter.nodUntil - now) / 1100) * Math.PI * 4) * 0.14
          : 0;

      floatGroup.position.y = floatY + jumpOffset;
      shadowPlane.scale.setScalar(1 - (floatY + jumpOffset) * 0.28);

      // Drag orbit + spring return + twirl spin (frame-rate independent)
      if (!inter.isDragging) {
        inter.userRotY += (inter.spinTargetY - inter.userRotY) * damp(6.5);
        inter.userRotX += (0 - inter.userRotX) * damp(8.0);
      }
      curRigY += (inter.userRotY + inter.pointerX * 0.24 - curRigY) * damp(9.0);
      curRigX += (inter.userRotX - inter.pointerY * 0.1 - curRigX) * damp(9.0);
      rig.rotation.y = curRigY;
      rig.rotation.x = curRigX;

      // Head gaze + tilt + cheerful nod
      const targetHeadY = inter.pointerX * 0.4;
      const targetHeadX = -inter.pointerY * 0.26 + nodPitch + (curMood === "listening" ? 0.07 : 0);
      const targetHeadZ = isTilting ? 0.24 : -inter.pointerX * 0.09 + Math.sin(t * 1.5) * 0.025 * motionScale;
      curHeadY += (targetHeadY - curHeadY) * damp(11.0);
      curHeadX += (targetHeadX - curHeadX) * damp(11.0);
      curHeadZ += (targetHeadZ - curHeadZ) * damp(9.5);
      headGroup.rotation.y = curHeadY;
      headGroup.rotation.x = curHeadX;
      headGroup.rotation.z = curHeadZ;

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    };

    const handleVisibility = () => {
      lastMs = performance.now();
    };
    document.addEventListener("visibilitychange", handleVisibility);

    rafId = requestAnimationFrame(animate);

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      window.removeEventListener("pointermove", handleGlobalMove);
      document.removeEventListener("visibilitychange", handleVisibility);
      geometries.forEach((g) => g.dispose());
      visorTexture.dispose();
      shadowTex.dispose();
      envTex.dispose();
      pmrem.dispose();
      whiteCeramic.dispose();
      charcoalMat.dispose();
      roofOrangeMat.dispose();
      earOrangePadMat.dispose();
      glowRingMat.dispose();
      shadowMat.dispose();
      visorMat.dispose();
      renderer?.dispose();
    };
  }, [dims.w, dims.h, size]);

  useEffect(() => {
    return () => {
      if (captionTimerRef.current) clearTimeout(captionTimerRef.current);
    };
  }, []);

  const triggerPokeReaction = () => {
    const now = performance.now();
    const inter = interactionRef.current;
    const step = inter.reactionCount % 4;
    inter.reactionCount += 1;

    if (step === 0) {
      inter.nodUntil = now + 1000;
      inter.jumpUntil = now + 560;
    } else if (step === 1) {
      inter.spinTargetY += Math.PI * 2;
      inter.nodUntil = now + 900;
    } else if (step === 2) {
      inter.tiltUntil = now + 1200;
      inter.nodUntil = now + 900;
    } else {
      inter.jumpUntil = now + 560;
      inter.nodUntil = now + 1000;
    }

    if (size !== "sm") {
      setCaptionIdx((prev) => (prev === null ? 0 : (prev + 1) % REACTION_CAPTIONS.length));
      if (captionTimerRef.current) clearTimeout(captionTimerRef.current);
      captionTimerRef.current = setTimeout(() => setCaptionIdx(null), 2600);
    }
    onClick?.();
  };

  return (
    <div
      className={cn("relative inline-flex flex-col items-center justify-center select-none", className)}
      data-testid="astra-character"
      data-mood={mood}
    >
      {captionIdx !== null && size !== "sm" && (
        <div className="mb-1 px-3 py-1 rounded-full bg-slate-900 text-white dark:bg-white dark:text-slate-900 text-[11.5px] font-medium shadow-md animate-in fade-in zoom-in-95 duration-150 pointer-events-none">
          {REACTION_CAPTIONS[captionIdx]}
        </div>
      )}

      <div
        role={interactive ? "button" : undefined}
        tabIndex={interactive ? 0 : undefined}
        aria-label="Astra 3D assistant head"
        title={interactive ? "Drag to rotate · Tap to interact" : "Astra"}
        onKeyDown={(e) => {
          if (interactive && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            triggerPokeReaction();
          }
        }}
        onPointerEnter={() => {
          if (!interactive) return;
          interactionRef.current.isHovering = true;
        }}
        onPointerLeave={() => {
          interactionRef.current.isHovering = false;
          interactionRef.current.isDragging = false;
        }}
        onPointerDown={(e) => {
          if (!interactive) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          interactionRef.current.isDragging = true;
          interactionRef.current.dragStartX = e.clientX;
          interactionRef.current.dragStartY = e.clientY;
          interactionRef.current.dragMoved = false;
        }}
        onPointerMove={(e) => {
          const inter = interactionRef.current;
          if (!interactive || !inter.isDragging) return;
          const dx = e.clientX - inter.dragStartX;
          const dy = e.clientY - inter.dragStartY;
          if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
            inter.dragMoved = true;
          }
          inter.userRotY = inter.spinTargetY + dx * 0.018;
          inter.userRotX = Math.max(-0.45, Math.min(0.45, dy * 0.01));
        }}
        onPointerUp={(e) => {
          if (!interactive) return;
          if (e.currentTarget.hasPointerCapture(e.pointerId)) {
            e.currentTarget.releasePointerCapture(e.pointerId);
          }
          const moved = interactionRef.current.dragMoved;
          interactionRef.current.isDragging = false;
          if (!moved) {
            triggerPokeReaction();
          }
        }}
        className={cn(
          "relative flex items-center justify-center rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-orange-400/70",
          interactive ? "cursor-grab active:cursor-grabbing" : "cursor-default"
        )}
        style={{ width: dims.w, height: dims.h, touchAction: "none" }}
      >
        <canvas
          ref={canvasRef}
          width={dims.w}
          height={dims.h}
          className="block pointer-events-none"
          style={{ width: dims.w, height: dims.h }}
        />
      </div>
    </div>
  );
}
