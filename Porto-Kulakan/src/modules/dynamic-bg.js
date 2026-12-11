/**
 * Kulakan Showcase — Interactive Dynamic Ambient Canvas
 * Preserves the signature interactive mouse-repulsion icon particles
 * from the base template, upgraded with Kulakan retail & UMKM motifs
 * (box/package, voice mic, QR frame, receipt, shopping bag, chart, layers).
 * Respects prefers-reduced-motion & pauses automatically when tab is hidden.
 */

export function initDynamicBackground() {
  const canvas = document.getElementById('dynamic-bg');
  if (!canvas || canvas.dataset.initialized) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    canvas.style.display = 'none';
    return;
  }

  canvas.dataset.initialized = 'true';
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  let width = 0;
  let height = 0;
  let rafId = null;

  const mouse = { x: -1000, y: -1000 };
  let isMouseMoving = false;
  let mouseTimeout;

  // Kulakan retail & UMKM vector icons (24x24 viewBox)
  const ICON_PATHS = [
    // Package / Consignment Box
    'M16.5 9.4l-9-5.19 M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z M3.27 6.96L12 12.01l8.73-5.05 M12 22.08V12',
    // Voice Mic (Voice POS)
    'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z M19 10v2a7 7 0 0 1-14 0v-2 M12 19v3 M8 22h8',
    // QR Code Corners (Supplier QR / QRIS)
    'M3 7V5a2 2 0 0 1 2-2h2 M17 3h2a2 2 0 0 1 2 2v2 M21 17v2a2 2 0 0 1-2 2h-2 M7 21H5a2 2 0 0 1-2-2v-2 M7 7h4v4H7z M13 13h4v4h-4z',
    // Receipt / Document (Vision OCR)
    'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z M14 2v6h6 M8 13h8 M8 17h5',
    // Shopping Bag (Retail Store)
    'M6 2L3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4z M3 6h18 M16 10a4 4 0 0 1-8 0',
    // Bar Chart (Financial Analytics)
    'M18 20V10 M12 20V4 M6 20v-6',
    // Layers (FEFO Batches)
    'M12 2L2 7l10 5 10-5-10-5z M2 17l10 5 10-5 M2 12l10 5 10-5',
  ];

  const compiledPaths = ICON_PATHS.map((d) => new Path2D(d));
  const numParticles = Math.min(Math.max(8, Math.floor(window.innerWidth / 95)), 16);
  const particles = [];

  let strokeColor = 'rgba(57, 69, 91, 0.085)';
  let accentColor = 'rgba(240, 143, 92, 0.11)';

  function updateThemeColors() {
    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    strokeColor = isDark ? 'rgba(154, 180, 207, 0.09)' : 'rgba(57, 69, 91, 0.08)';
    accentColor = isDark ? 'rgba(233, 150, 104, 0.11)' : 'rgba(240, 143, 92, 0.11)';
  }

  class Particle {
    constructor(idx) {
      this.path = compiledPaths[idx % compiledPaths.length];
      this.isAccent = idx % 3 === 0;
      this.size = 18 + Math.random() * 12;
      this.x = Math.random() * (width || 1200);
      this.y = Math.random() * (height || 800);
      this.vx = (Math.random() - 0.5) * 0.28;
      this.vy = (Math.random() - 0.5) * 0.28;
      this.baseVx = this.vx;
      this.baseVy = this.vy;
      this.rotation = Math.random() * Math.PI * 2;
      this.vRotation = (Math.random() - 0.5) * 0.006;
    }

    update(dtScale) {
      if (isMouseMoving) {
        const dx = this.x - mouse.x;
        const dy = this.y - mouse.y;
        const dist = Math.hypot(dx, dy);
        if (dist > 0 && dist < 135) {
          const force = (135 - dist) / 135;
          this.vx += (dx / dist) * force * 0.26 * dtScale;
          this.vy += (dy / dist) * force * 0.26 * dtScale;
        }
      }

      const damp = 1 - Math.pow(0.972, dtScale);
      this.vx += (this.baseVx - this.vx) * damp;
      this.vy += (this.baseVy - this.vy) * damp;
      this.x += this.vx * dtScale;
      this.y += this.vy * dtScale;
      this.rotation += this.vRotation * dtScale;

      if (this.x < -this.size) this.x = width + this.size;
      if (this.x > width + this.size) this.x = -this.size;
      if (this.y < -this.size) this.y = height + this.size;
      if (this.y > height + this.size) this.y = -this.size;
    }

    draw() {
      ctx.save();
      ctx.translate(this.x, this.y);
      ctx.rotate(this.rotation);
      const scale = this.size / 24;
      ctx.scale(scale, scale);
      ctx.translate(-12, -12);
      ctx.strokeStyle = this.isAccent ? accentColor : strokeColor;
      ctx.stroke(this.path);
      ctx.restore();
    }
  }

  let resizeRaf = null;
  function resize() {
    width = window.innerWidth;
    height = window.innerHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.lineWidth = 1.5;
  }

  function scheduleResize() {
    if (resizeRaf !== null) return;
    resizeRaf = window.requestAnimationFrame(() => {
      resizeRaf = null;
      resize();
    });
  }

  let lastFrame = 0;

  function animate(now) {
    if (document.hidden) {
      rafId = null;
      lastFrame = 0;
      return;
    }
    const dtMs = lastFrame ? Math.min(Math.max(now - lastFrame, 4), 48) : 16.6667;
    lastFrame = now;
    const dtScale = dtMs / 16.6667;

    ctx.clearRect(0, 0, width, height);
    for (let i = 0; i < particles.length; i += 1) {
      particles[i].update(dtScale);
      particles[i].draw();
    }
    rafId = window.requestAnimationFrame(animate);
  }

  resize();
  updateThemeColors();

  for (let i = 0; i < numParticles; i += 1) {
    particles.push(new Particle(i));
  }

  window.addEventListener('resize', scheduleResize, { passive: true });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && rafId === null) {
      rafId = window.requestAnimationFrame(animate);
    }
  });

  const themeObserver = new MutationObserver(updateThemeColors);
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme'],
  });

  let lastMove = 0;
  window.addEventListener(
    'mousemove',
    (e) => {
      const now = performance.now();
      if (now - lastMove < 20) return;
      mouse.x = e.clientX;
      mouse.y = e.clientY;
      isMouseMoving = true;
      lastMove = now;
      window.clearTimeout(mouseTimeout);
      mouseTimeout = window.setTimeout(() => {
        isMouseMoving = false;
      }, 120);
    },
    { passive: true }
  );

  rafId = window.requestAnimationFrame(animate);
}
