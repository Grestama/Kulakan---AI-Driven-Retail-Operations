/**
 * Kulakan Showcase — Real-Time WebGL 3D Liquid Distortion Transition
 * Renders a glossy, domain-warped 3D fluid boundary with specular rim lighting,
 * scroll-velocity momentum surge, and pointer ripple physics between #founder and #faq.
 * Automatically syncs Light/Dark CSS tokens, pauses offscreen, and provides a crisp
 * Canvas2D fallback when WebGL is unavailable.
 */

const VERT_SRC = `
  attribute vec2 a_pos;
  varying vec2 v_uv;
  void main() {
    v_uv = a_pos * 0.5 + 0.5;
    gl_Position = vec4(a_pos, 0.0, 1.0);
  }
`;

const FRAG_SRC = `
  precision highp float;

  varying vec2 v_uv;
  uniform vec2 u_res;
  uniform float u_time;
  uniform float u_surge;
  uniform vec2 u_mouse;
  uniform float u_mouseAmp;
  uniform vec3 u_topColor;
  uniform vec3 u_botColor;
  uniform vec3 u_accent;
  uniform float u_isDark;

  float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
  }

  float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(hash(i + vec2(0.0, 0.0)), hash(i + vec2(1.0, 0.0)), u.x),
      mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
      u.y
    );
  }

  float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
    for (int i = 0; i < 4; i++) {
      v += a * noise(p);
      p = rot * p * 2.04 + vec2(1.7, 9.2);
      a *= 0.5;
    }
    return v;
  }

  // 3D liquid surface height profile across horizontal x
  float surfaceY(float x, float t, float surge) {
    float w1 = sin(x * 4.2 + t * 1.15) * (0.075 + surge * 0.055);
    float w2 = sin(x * 8.6 - t * 1.65 + 1.4) * (0.036 + surge * 0.038);
    float w3 = cos(x * 14.2 + t * 2.3) * (0.014 + surge * 0.018);
    float warp = (fbm(vec2(x * 3.1 + t * 0.32, t * 0.24)) - 0.5) * (0.14 + surge * 0.08);
    float md = abs(x - u_mouse.x);
    float ripple = exp(-md * 9.0) * sin(md * 28.0 - t * 6.5) * 0.055 * u_mouseAmp;
    return 0.54 + w1 + w2 + w3 + warp + ripple;
  }

  // 3D fluid elevation field inside the liquid body for normals & specular caustics
  float fluidField(vec2 p, float t, float surge) {
    vec2 q = vec2(
      fbm(p * vec2(3.6, 2.4) + vec2(t * 0.36, -t * 0.22)),
      fbm(p * vec2(3.6, 2.4) + vec2(-t * 0.28 + 4.1, t * 0.31 + 2.3))
    );
    float f = fbm(p * vec2(4.8, 3.2) + q * (1.55 + surge * 0.85) + vec2(t * 0.18, 0.0));
    float md = length((p - u_mouse) * vec2(u_res.x / max(u_res.y, 1.0), 1.0));
    float pointerBump = exp(-md * 3.4) * sin(md * 18.0 - t * 6.2) * 0.24 * u_mouseAmp;
    return f + pointerBump;
  }

  void main() {
    vec2 uv = v_uv;
    float t = u_time;
    float px = 1.8 / max(u_res.y, 1.0);

    // Primary and back-layer translucent meniscus surfaces
    float syMain = surfaceY(uv.x, t, u_surge);
    float syBack = surfaceY(uv.x + 0.11, t * 0.82 + 1.1, u_surge * 0.85) + 0.075;

    // Anti-aliased masks (1 = inside liquid, 0 = above)
    float maskMain = smoothstep(syMain + px, syMain - px, uv.y);
    float maskBack = smoothstep(syBack + px * 1.4, syBack - px * 1.4, uv.y);

    // 3D normal estimation via finite differences on fluid elevation
    vec2 eps = vec2(0.008, 0.012);
    float hC = fluidField(uv, t, u_surge);
    float hX = fluidField(uv + vec2(eps.x, 0.0), t, u_surge);
    float hY = fluidField(uv + vec2(0.0, eps.y), t, u_surge);
    vec3 N = normalize(vec3((hC - hX) * 5.2, (hC - hY) * 3.8, 1.0));

    // Dual studio 3D lighting (cool top-left key + warm terracotta rim)
    vec3 L1 = normalize(vec3(-0.45, 0.72, 0.85));
    vec3 L2 = normalize(vec3(0.55, 0.45, 0.7));
    vec3 V  = vec3(0.0, 0.0, 1.0);
    vec3 H1 = normalize(L1 + V);
    vec3 H2 = normalize(L2 + V);

    float diff = max(dot(N, L1), 0.0);
    float specCool = pow(max(dot(N, H1), 0.0), 34.0);
    float specWarm = pow(max(dot(N, H2), 0.0), 18.0);
    float fresnel  = pow(1.0 - max(dot(N, V), 0.0), 2.6);

    // Depth fade: glossy 3D shading near crest -> exact seamless u_botColor at bottom
    float distFromCrest = max(0.0, syMain - uv.y);
    float crestBand = exp(-distFromCrest * 9.5);
    float bottomSeal = smoothstep(0.03, 0.24, uv.y);

    vec3 slateHi = mix(u_botColor, vec3(0.45, 0.56, 0.69), 0.34);
    vec3 liquidCol = mix(u_botColor, slateHi, (diff * 0.48 + hC * 0.28) * bottomSeal);

    // Subsurface terracotta caustic glow + crisp 3D glossy specular highlights
    liquidCol += u_accent * (specWarm * 0.42 + fresnel * 0.28 + crestBand * 0.24) * bottomSeal;
    liquidCol += vec3(0.95, 0.97, 1.0) * specCool * (0.58 - u_isDark * 0.12) * bottomSeal;

    // Bright glossy meniscus lip directly on top edge of liquid
    float lip = smoothstep(0.032, 0.0, abs(uv.y - syMain));
    liquidCol = mix(liquidCol, mix(u_accent, vec3(1.0, 0.94, 0.89), 0.38), lip * 0.68);

    // Translucent refractive coral-glass back wave peeking behind crest
    vec3 backWaveCol = mix(u_topColor, u_accent, 0.44 + specWarm * 0.25);
    vec3 col = mix(u_topColor, backWaveCol, maskBack * 0.72);
    col = mix(col, liquidCol, maskMain);

    gl_FragColor = vec4(col, 1.0);
  }
`;

function parseCssColorToRgb01(raw, fallback) {
  if (!raw) return fallback;
  const s = raw.trim();
  if (s.startsWith('#')) {
    const hex = s.slice(1);
    const full = hex.length === 3 ? hex.split('').map((c) => c + c).join('') : hex;
    const n = parseInt(full, 16);
    if (!Number.isNaN(n)) {
      return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
    }
  }
  const m = s.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
  if (m) {
    return [Number(m[1]) / 255, Number(m[2]) / 255, Number(m[3]) / 255];
  }
  return fallback;
}

function readThemePalette() {
  const styles = getComputedStyle(document.documentElement);
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  return {
    isDark: isDark ? 1 : 0,
    topCss: styles.getPropertyValue('--bg').trim() || (isDark ? '#111720' : '#f3f4f7'),
    botCss: styles.getPropertyValue('--band-dark-bg').trim() || (isDark ? '#151d28' : '#2d384b'),
    accCss: styles.getPropertyValue('--primary').trim() || '#f08f5c',
    topRgb: parseCssColorToRgb01(
      styles.getPropertyValue('--bg'),
      isDark ? [0.067, 0.09, 0.125] : [0.953, 0.957, 0.969]
    ),
    botRgb: parseCssColorToRgb01(
      styles.getPropertyValue('--band-dark-bg'),
      isDark ? [0.082, 0.114, 0.157] : [0.176, 0.22, 0.294]
    ),
    accRgb: parseCssColorToRgb01(
      styles.getPropertyValue('--primary'),
      [0.941, 0.561, 0.361]
    ),
  };
}

function compileShader(gl, type, source) {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

export function initLiquidTransition() {
  if (typeof window.__kulakanLiquidCleanup === 'function') {
    window.__kulakanLiquidCleanup();
  }

  const bridge = document.getElementById('liquid-faq-bridge');
  const canvas = document.getElementById('liquid-faq-canvas');
  if (!bridge || !canvas) return;

  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  let palette = readThemePalette();
  let width = 1;
  let height = 1;
  let dpr = 1;
  let rafId = null;
  let isVisible = true;
  let lastNow = 0;
  let elapsed = 0;
  let lastScrollY = window.scrollY;
  let surge = 0;
  let mouseX = 0.5;
  let mouseY = 0.5;
  let mouseAmp = 0;
  let mouseTargetAmp = 0;

  // Try WebGL first; gracefully fall back to Canvas2D glossy multi-layer liquid
  let gl = null;
  let program = null;
  let uniforms = null;
  let ctx2d = null;

  try {
    gl = canvas.getContext('webgl', { alpha: false, antialias: true, powerPreference: 'low-power' });
  } catch {
    gl = null;
  }

  if (gl) {
    const vs = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC);
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
    if (vs && fs) {
      program = gl.createProgram();
      gl.attachShader(program, vs);
      gl.attachShader(program, fs);
      gl.linkProgram(program);
      if (gl.getProgramParameter(program, gl.LINK_STATUS)) {
        gl.useProgram(program);
        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(
          gl.ARRAY_BUFFER,
          new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
          gl.STATIC_DRAW
        );
        const posLoc = gl.getAttribLocation(program, 'a_pos');
        gl.enableVertexAttribArray(posLoc);
        gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0);

        uniforms = {
          res: gl.getUniformLocation(program, 'u_res'),
          time: gl.getUniformLocation(program, 'u_time'),
          surge: gl.getUniformLocation(program, 'u_surge'),
          mouse: gl.getUniformLocation(program, 'u_mouse'),
          mouseAmp: gl.getUniformLocation(program, 'u_mouseAmp'),
          topColor: gl.getUniformLocation(program, 'u_topColor'),
          botColor: gl.getUniformLocation(program, 'u_botColor'),
          accent: gl.getUniformLocation(program, 'u_accent'),
          isDark: gl.getUniformLocation(program, 'u_isDark'),
        };
      } else {
        gl = null;
      }
    } else {
      gl = null;
    }
  }

  if (!gl) {
    ctx2d = canvas.getContext('2d');
  }

  const resize = () => {
    const rect = bridge.getBoundingClientRect();
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = Math.max(1, Math.round(rect.width * dpr));
    height = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    if (gl) {
      gl.viewport(0, 0, width, height);
    }
  };

  const renderCanvas2D = (t) => {
    if (!ctx2d) return;
    ctx2d.clearRect(0, 0, width, height);
    ctx2d.fillStyle = palette.topCss;
    ctx2d.fillRect(0, 0, width, height);

    const drawWave = (ampScale, phase, yBase, fillStyle) => {
      ctx2d.beginPath();
      ctx2d.moveTo(0, height);
      const steps = 64;
      for (let i = 0; i <= steps; i += 1) {
        const u = i / steps;
        const x = u * width;
        const yNorm =
          yBase +
          Math.sin(u * Math.PI * 2.2 + t * 1.1 + phase) * 0.09 * ampScale +
          Math.sin(u * Math.PI * 4.6 - t * 1.5 + phase) * 0.04 * ampScale;
        ctx2d.lineTo(x, (1 - yNorm) * height);
      }
      ctx2d.lineTo(width, height);
      ctx2d.closePath();
      ctx2d.fillStyle = fillStyle;
      ctx2d.fill();
    };

    const gradCoral = ctx2d.createLinearGradient(0, 0, 0, height);
    gradCoral.addColorStop(0, palette.accCss);
    gradCoral.addColorStop(1, palette.botCss);
    drawWave(1 + surge * 0.5, 0.9, 0.56, gradCoral);
    drawWave(1 + surge * 0.6, 0, 0.48, palette.botCss);
  };

  const renderFrame = (now) => {
    if (!document.body.contains(canvas)) {
      rafId = null;
      return;
    }

    const dt = lastNow ? Math.min(Math.max((now - lastNow) / 1000, 0.001), 0.05) : 0.0167;
    lastNow = now;
    if (!prefersReduced) {
      elapsed += dt;
    }

    // Smoothly decay scroll momentum & pointer ripple
    surge *= Math.exp(-3.4 * dt);
    mouseAmp += (mouseTargetAmp - mouseAmp) * (1 - Math.exp(-6.0 * dt));

    if (gl && uniforms) {
      gl.uniform2f(uniforms.res, width, height);
      gl.uniform1f(uniforms.time, elapsed);
      gl.uniform1f(uniforms.surge, surge);
      gl.uniform2f(uniforms.mouse, mouseX, mouseY);
      gl.uniform1f(uniforms.mouseAmp, mouseAmp);
      gl.uniform3f(uniforms.topColor, palette.topRgb[0], palette.topRgb[1], palette.topRgb[2]);
      gl.uniform3f(uniforms.botColor, palette.botRgb[0], palette.botRgb[1], palette.botRgb[2]);
      gl.uniform3f(uniforms.accent, palette.accRgb[0], palette.accRgb[1], palette.accRgb[2]);
      gl.uniform1f(uniforms.isDark, palette.isDark);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    } else {
      renderCanvas2D(elapsed);
    }

    if (!prefersReduced && isVisible && !document.hidden) {
      rafId = window.requestAnimationFrame(renderFrame);
    } else {
      rafId = null;
      lastNow = 0;
    }
  };

  const startLoop = () => {
    if (rafId === null && isVisible && !document.hidden) {
      lastNow = 0;
      rafId = window.requestAnimationFrame(renderFrame);
    }
  };

  const onScroll = () => {
    const dy = Math.abs(window.scrollY - lastScrollY);
    lastScrollY = window.scrollY;
    surge = Math.min(1.35, surge + dy * 0.012);
    if (prefersReduced) {
      renderFrame(performance.now());
    }
  };

  const onPointerMove = (e) => {
    if (prefersReduced) return;
    const rect = bridge.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    mouseX = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    mouseY = 1 - Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));
    mouseTargetAmp = 1;
  };

  const onPointerLeave = () => {
    mouseTargetAmp = 0;
  };

  const onResize = () => {
    resize();
    if (prefersReduced || !rafId) renderFrame(performance.now());
  };

  const onVisibility = () => {
    if (!document.hidden && isVisible) startLoop();
  };

  let visObserver = null;
  if (typeof window.IntersectionObserver === 'function') {
    visObserver = new IntersectionObserver(
      (entries) => {
        isVisible = entries.some((en) => en.isIntersecting);
        if (isVisible) startLoop();
      },
      { rootMargin: '160px 0px' }
    );
    visObserver.observe(bridge);
  }

  const themeObserver = new MutationObserver(() => {
    palette = readThemePalette();
    if (prefersReduced || !rafId) renderFrame(performance.now());
  });
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme'],
  });

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onResize, { passive: true });
  document.addEventListener('visibilitychange', onVisibility);
  bridge.addEventListener('pointermove', onPointerMove, { passive: true });
  bridge.addEventListener('pointerleave', onPointerLeave, { passive: true });

  resize();
  if (prefersReduced) {
    renderFrame(performance.now());
  } else {
    startLoop();
  }

  window.__kulakanLiquidCleanup = () => {
    if (rafId !== null) window.cancelAnimationFrame(rafId);
    visObserver?.disconnect();
    themeObserver.disconnect();
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', onResize);
    document.removeEventListener('visibilitychange', onVisibility);
    bridge.removeEventListener('pointermove', onPointerMove);
    bridge.removeEventListener('pointerleave', onPointerLeave);
  };
}
