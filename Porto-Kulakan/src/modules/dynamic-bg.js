/**
 * Kulakan Showcase — Soft Scenic Garden Backdrop & Living Butterfly Canvas
 * Combines:
 *   - Soft-opacity pastel garden scenery (meadow hills, foliage, wildflowers, hanging vines)
 *   - 60fps fluttering 3D-foreshortened butterflies that react playfully to cursor proximity
 *   - Drifting blossom petals & garden leaves
 *   - Sunlit pollen motes (Light Mode) / Luminous twilight fireflies (Dark Mode)
 * Automatically adapts to Light/Dark theme and respects prefers-reduced-motion.
 */

function mountGardenBackdrop(targetCanvas) {
  if (document.getElementById('garden-backdrop')) return;

  const backdrop = document.createElement('div');
  backdrop.id = 'garden-backdrop';
  backdrop.className = 'garden-backdrop';
  backdrop.setAttribute('aria-hidden', 'true');

  backdrop.innerHTML = `
    <div class="garden-sky-glow"></div>
    <svg
      class="garden-scene-svg"
      viewBox="0 0 1440 900"
      preserveAspectRatio="xMidYMax slice"
    >
      <defs>
        <radialGradient id="garden-sun-orb" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stop-color="var(--garden-sun)" />
          <stop offset="100%" stop-color="transparent" />
        </radialGradient>
        <linearGradient id="garden-beam-grad" x1="88%" y1="8%" x2="36%" y2="88%">
          <stop offset="0%" stop-color="var(--garden-ray)" />
          <stop offset="100%" stop-color="transparent" />
        </linearGradient>
      </defs>

      <!-- Soft Sun / Moon Orb & Diagonal Light Rays -->
      <circle cx="1245" cy="145" r="240" fill="url(#garden-sun-orb)" />
      <polygon points="1260,80 1440,210 1040,900 780,900" fill="url(#garden-beam-grad)" />
      <polygon points="1220,90 1320,145 720,900 540,900" fill="url(#garden-beam-grad)" opacity="0.65" />

      <!-- Far Misty Rolling Hills -->
      <path
        d="M0 735 Q210 645 455 710 T960 705 Q1210 635 1440 705 L1440 900 L0 900 Z"
        fill="var(--garden-hill-far)"
      />

      <!-- Mid Meadow Hills -->
      <path
        d="M0 785 Q260 715 540 775 T1080 765 Q1280 725 1440 770 L1440 900 L0 900 Z"
        fill="var(--garden-hill-mid)"
      />

      <!-- Near Foreground Meadow Floor -->
      <path
        d="M0 830 Q340 785 690 828 T1440 818 L1440 900 L0 900 Z"
        fill="var(--garden-hill-near)"
      />

      <!-- Left Botanical Bush & Grass Cluster -->
      <g class="garden-sway-a">
        <path
          d="M-15 865 C10 785, 75 765, 118 815 C148 765, 220 775, 238 838 C265 815, 298 830, 305 875 L-15 875 Z"
          fill="var(--garden-leaf-soft)"
        />
        <path
          d="M12 872 Q-2 795 26 742 Q26 802 36 868 Z M54 872 Q46 785 78 730 Q74 795 76 868 Z M118 872 Q128 798 158 752 Q142 815 138 870 Z"
          fill="var(--garden-leaf)"
        />
        <!-- Wildflowers Left -->
        <g>
          <path d="M88 855 Q78 785 84 740" fill="none" stroke="var(--garden-leaf)" stroke-width="4" stroke-linecap="round" />
          <circle cx="84" cy="738" r="11" fill="var(--garden-blossom-a)" />
          <circle cx="74" cy="732" r="8" fill="var(--garden-blossom-a)" />
          <circle cx="94" cy="732" r="8" fill="var(--garden-blossom-a)" />
          <circle cx="84" cy="726" r="8" fill="var(--garden-blossom-a)" />
          <circle cx="84" cy="736" r="5" fill="var(--garden-blossom-b)" />
        </g>
        <g>
          <path d="M188 860 Q198 805 192 768" fill="none" stroke="var(--garden-leaf)" stroke-width="3.5" stroke-linecap="round" />
          <circle cx="192" cy="766" r="9.5" fill="var(--garden-blossom-c)" />
          <circle cx="183" cy="760" r="7" fill="var(--garden-blossom-c)" />
          <circle cx="201" cy="760" r="7" fill="var(--garden-blossom-c)" />
          <circle cx="192" cy="764" r="4.5" fill="#fff7e2" />
        </g>
      </g>

      <!-- Right Botanical Bush & Wildflowers -->
      <g class="garden-sway-b">
        <path
          d="M1135 875 C1150 818, 1192 806, 1222 835 C1248 770, 1326 762, 1365 812 C1402 775, 1435 795, 1455 865 L1135 875 Z"
          fill="var(--garden-leaf-soft)"
        />
        <path
          d="M1268 872 Q1254 795 1236 746 Q1264 798 1286 868 Z M1338 872 Q1346 786 1324 734 Q1360 792 1362 870 Z M1396 872 Q1416 802 1404 756 Q1426 810 1418 870 Z"
          fill="var(--garden-leaf)"
        />
        <g>
          <path d="M1248 855 Q1238 795 1244 748" fill="none" stroke="var(--garden-leaf)" stroke-width="4" stroke-linecap="round" />
          <circle cx="1244" cy="746" r="10.5" fill="var(--garden-blossom-b)" />
          <circle cx="1234" cy="740" r="7.5" fill="var(--garden-blossom-b)" />
          <circle cx="1254" cy="740" r="7.5" fill="var(--garden-blossom-b)" />
          <circle cx="1244" cy="744" r="4.5" fill="var(--garden-blossom-a)" />
        </g>
        <g>
          <path d="M1352 855 Q1364 800 1356 760" fill="none" stroke="var(--garden-leaf)" stroke-width="3.5" stroke-linecap="round" />
          <circle cx="1356" cy="758" r="9.5" fill="var(--garden-blossom-a)" />
          <circle cx="1347" cy="752" r="7" fill="var(--garden-blossom-a)" />
          <circle cx="1365" cy="752" r="7" fill="var(--garden-blossom-a)" />
          <circle cx="1356" cy="756" r="4.5" fill="#fff7e2" />
        </g>
      </g>

      <!-- Delicate Hanging Vines in Upper Corners -->
      <g class="garden-vine-l">
        <path d="M36 -10 Q56 95 28 195" fill="none" stroke="var(--garden-leaf)" stroke-width="3" stroke-linecap="round" />
        <ellipse cx="52" cy="52" rx="14" ry="7" transform="rotate(28 52 52)" fill="var(--garden-leaf-soft)" />
        <ellipse cx="32" cy="108" rx="13" ry="6.5" transform="rotate(-24 32 108)" fill="var(--garden-leaf)" />
        <ellipse cx="42" cy="158" rx="11" ry="5.8" transform="rotate(22 42 158)" fill="var(--garden-leaf-soft)" />
        <circle cx="28" cy="196" r="6" fill="var(--garden-blossom-c)" />
      </g>

      <g class="garden-vine-r">
        <path d="M1402 -10 Q1380 88 1408 182" fill="none" stroke="var(--garden-leaf)" stroke-width="3" stroke-linecap="round" />
        <ellipse cx="1384" cy="48" rx="14" ry="7" transform="rotate(-26 1384 48)" fill="var(--garden-leaf-soft)" />
        <ellipse cx="1404" cy="104" rx="13" ry="6.5" transform="rotate(24 1404 104)" fill="var(--garden-leaf)" />
        <ellipse cx="1392" cy="150" rx="11" ry="5.8" transform="rotate(-22 1392 150)" fill="var(--garden-leaf-soft)" />
        <circle cx="1408" cy="184" r="6" fill="var(--garden-blossom-a)" />
      </g>
    </svg>
  `;

  if (targetCanvas?.parentNode) {
    targetCanvas.parentNode.insertBefore(backdrop, targetCanvas);
  } else {
    document.body.prepend(backdrop);
  }
}

export function initDynamicBackground() {
  const canvas = document.getElementById('dynamic-bg');
  mountGardenBackdrop(canvas);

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
  let isDark = document.documentElement.getAttribute('data-theme') === 'dark';

  const mouse = { x: -1000, y: -1000 };
  let isMouseMoving = false;
  let mouseTimeout = null;

  const BUTTERFLY_THEMES = [
    { main: '#f08f5c', accent: '#fdebe0' }, // Terracotta coral
    { main: '#f4be41', accent: '#fff4cf' }, // Buttercup gold
    { main: '#7aa2cf', accent: '#e5f0fc' }, // Soft sky blue
    { main: '#f497a8', accent: '#ffe6eb' }, // Blossom pink
    { main: '#73b593', accent: '#e4f6ec' }, // Garden sage
  ];

  const PETAL_COLORS = [
    'rgba(240, 143, 92, 0.36)',
    'rgba(244, 151, 168, 0.36)',
    'rgba(255, 224, 160, 0.38)',
    'rgba(128, 178, 146, 0.34)',
  ];

  function updateThemeState() {
    isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  }

  class Butterfly {
    constructor(idx) {
      this.palette = BUTTERFLY_THEMES[idx % BUTTERFLY_THEMES.length];
      this.size = 11 + Math.random() * 7;
      this.x = Math.random() * (width || 1200);
      this.y = (0.14 + Math.random() * 0.72) * (height || 800);
      const angle = Math.random() * Math.PI * 2;
      const speed = 0.62 + Math.random() * 0.45;
      this.vx = Math.cos(angle) * speed;
      this.vy = Math.sin(angle) * speed * 0.65;
      this.wingPhase = Math.random() * Math.PI * 2;
      this.wingSpeed = 0.22 + Math.random() * 0.08;
      this.wanderAngle = angle;
      this.boostTimer = 0;
    }

    update(dtScale, time) {
      // Gentle organic steering
      this.wanderAngle += (Math.sin(time * 0.0014 + this.size) * 0.032 + (Math.random() - 0.5) * 0.05) * dtScale;
      const targetSpeed = this.boostTimer > 0 ? 2.15 : 0.78;
      this.vx += (Math.cos(this.wanderAngle) * targetSpeed - this.vx) * 0.035 * dtScale;
      this.vy += (Math.sin(this.wanderAngle) * targetSpeed * 0.62 + Math.sin(time * 0.003 + this.wingPhase) * 0.14 - this.vy) * 0.04 * dtScale;

      if (isMouseMoving) {
        const dx = this.x - mouse.x;
        const dy = this.y - mouse.y;
        const dist = Math.hypot(dx, dy);
        if (dist > 0 && dist < 150) {
          const force = (150 - dist) / 150;
          this.vx += (dx / dist) * force * 0.42 * dtScale;
          this.vy += (dy / dist) * force * 0.42 * dtScale;
          this.wanderAngle = Math.atan2(this.vy, this.vx);
          this.boostTimer = 36;
        }
      }

      if (this.boostTimer > 0) this.boostTimer -= dtScale;

      this.x += this.vx * dtScale;
      this.y += this.vy * dtScale;

      // Soft vertical bounds so butterflies flutter across middle & lower garden sky
      const minY = height * 0.1;
      const maxY = height * 0.92;
      if (this.y < minY) {
        this.vy += 0.06 * dtScale;
        this.wanderAngle = Math.abs(this.wanderAngle);
      } else if (this.y > maxY) {
        this.vy -= 0.06 * dtScale;
        this.wanderAngle = -Math.abs(this.wanderAngle);
      }

      if (this.x < -30) this.x = width + 30;
      if (this.x > width + 30) this.x = -30;

      const flapRate = this.boostTimer > 0 ? this.wingSpeed * 1.9 : this.wingSpeed;
      this.wingPhase += flapRate * dtScale;
    }

    draw() {
      const heading = Math.atan2(this.vy, this.vx) + Math.PI * 0.5;
      const wingScale = 0.24 + 0.76 * Math.abs(Math.sin(this.wingPhase));
      const alpha = isDark ? 0.78 : 0.68;
      const s = this.size;

      ctx.save();
      ctx.translate(this.x, this.y);
      ctx.rotate(heading);
      ctx.globalAlpha = alpha;

      // Paired Flapping Wings (Left + Right symmetric)
      for (const side of [-1, 1]) {
        ctx.save();
        ctx.scale(side * wingScale, 1);

        // Forewing
        ctx.beginPath();
        ctx.moveTo(0, -s * 0.08);
        ctx.bezierCurveTo(s * 0.68, -s * 0.95, s * 1.18, -s * 0.28, s * 0.85, s * 0.22);
        ctx.bezierCurveTo(s * 0.55, s * 0.42, s * 0.18, s * 0.18, 0, s * 0.08);
        ctx.fillStyle = this.palette.main;
        ctx.fill();

        // Hindwing
        ctx.beginPath();
        ctx.moveTo(0, s * 0.06);
        ctx.bezierCurveTo(s * 0.58, s * 0.12, s * 0.68, s * 0.78, s * 0.28, s * 0.86);
        ctx.bezierCurveTo(s * 0.06, s * 0.88, s * 0.04, s * 0.42, 0, s * 0.24);
        ctx.fillStyle = this.palette.main;
        ctx.fill();

        // Delicate Translucent Accent Spot
        ctx.beginPath();
        ctx.arc(s * 0.55, -s * 0.26, s * 0.18, 0, Math.PI * 2);
        ctx.fillStyle = this.palette.accent;
        ctx.fill();

        ctx.restore();
      }

      // Slender Body & Curled Antennae
      ctx.fillStyle = isDark ? '#e6edf6' : '#39455b';
      ctx.beginPath();
      ctx.ellipse(0, 0.06 * s, s * 0.11, s * 0.44, 0, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = isDark ? '#e6edf6' : '#39455b';
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(-s * 0.04, -s * 0.34);
      ctx.quadraticCurveTo(-s * 0.22, -s * 0.64, -s * 0.3, -s * 0.56);
      ctx.moveTo(s * 0.04, -s * 0.34);
      ctx.quadraticCurveTo(s * 0.22, -s * 0.64, s * 0.3, -s * 0.56);
      ctx.stroke();

      ctx.restore();
    }
  }

  class Petal {
    constructor(idx) {
      this.color = PETAL_COLORS[idx % PETAL_COLORS.length];
      this.size = 4.5 + Math.random() * 4.5;
      this.x = Math.random() * (width || 1200);
      this.y = Math.random() * (height || 800);
      this.vy = 0.22 + Math.random() * 0.26;
      this.vx = -0.15 + Math.random() * 0.35;
      this.swayPhase = Math.random() * Math.PI * 2;
      this.tumblePhase = Math.random() * Math.PI * 2;
      this.rot = Math.random() * Math.PI * 2;
    }

    update(dtScale) {
      this.swayPhase += 0.025 * dtScale;
      this.tumblePhase += 0.032 * dtScale;
      this.x += (this.vx + Math.sin(this.swayPhase) * 0.28) * dtScale;
      this.y += this.vy * dtScale;
      this.rot += 0.012 * dtScale;

      if (this.y > height + 20) {
        this.y = -20;
        this.x = Math.random() * width;
      }
      if (this.x < -20) this.x = width + 20;
      if (this.x > width + 20) this.x = -20;
    }

    draw() {
      const flip = 0.35 + 0.65 * Math.abs(Math.cos(this.tumblePhase));
      ctx.save();
      ctx.translate(this.x, this.y);
      ctx.rotate(this.rot);
      ctx.scale(1, flip);
      ctx.fillStyle = this.color;
      ctx.beginPath();
      ctx.moveTo(0, -this.size);
      ctx.bezierCurveTo(this.size * 0.8, -this.size * 0.35, this.size * 0.72, this.size * 0.85, 0, this.size);
      ctx.bezierCurveTo(-this.size * 0.72, this.size * 0.85, -this.size * 0.8, -this.size * 0.35, 0, -this.size);
      ctx.fill();
      ctx.restore();
    }
  }

  class GlowMote {
    constructor() {
      this.x = Math.random() * (width || 1200);
      this.y = Math.random() * (height || 800);
      this.r = 1.6 + Math.random() * 2.2;
      this.vy = -(0.12 + Math.random() * 0.22);
      this.vx = (Math.random() - 0.5) * 0.22;
      this.phase = Math.random() * Math.PI * 2;
    }

    update(dtScale) {
      this.phase += 0.04 * dtScale;
      this.x += (this.vx + Math.sin(this.phase * 0.7) * 0.14) * dtScale;
      this.y += this.vy * dtScale;

      if (this.y < -16) {
        this.y = height + 16;
        this.x = Math.random() * width;
      }
      if (this.x < -16) this.x = width + 16;
      if (this.x > width + 16) this.x = -16;
    }

    draw() {
      const shimmer = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(this.phase));
      ctx.save();
      ctx.translate(this.x, this.y);
      if (isDark) {
        // Luminous Twilight Firefly
        ctx.fillStyle = `rgba(244, 190, 65, ${(0.18 * shimmer).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(0, 0, this.r * 3.8, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = `rgba(255, 226, 138, ${(0.72 * shimmer).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(0, 0, this.r, 0, Math.PI * 2);
        ctx.fill();
      } else {
        // Soft Sunlit Pollen Speck
        ctx.fillStyle = `rgba(240, 175, 85, ${(0.34 * shimmer).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(0, 0, this.r * 1.1, 0, Math.PI * 2);
        ctx.fill();
      }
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
  }

  function scheduleResize() {
    if (resizeRaf !== null) return;
    resizeRaf = window.requestAnimationFrame(() => {
      resizeRaf = null;
      resize();
    });
  }

  resize();
  updateThemeState();

  const isSmallScreen = window.innerWidth < 720;
  const butterflyCount = isSmallScreen ? 4 : 8;
  const petalCount = isSmallScreen ? 7 : 14;
  const moteCount = isSmallScreen ? 9 : 18;

  const butterflies = Array.from({ length: butterflyCount }, (_, i) => new Butterfly(i));
  const petals = Array.from({ length: petalCount }, (_, i) => new Petal(i));
  const motes = Array.from({ length: moteCount }, () => new GlowMote());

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

    for (let i = 0; i < motes.length; i += 1) {
      motes[i].update(dtScale);
      motes[i].draw();
    }
    for (let i = 0; i < petals.length; i += 1) {
      petals[i].update(dtScale);
      petals[i].draw();
    }
    for (let i = 0; i < butterflies.length; i += 1) {
      butterflies[i].update(dtScale, now);
      butterflies[i].draw();
    }

    rafId = window.requestAnimationFrame(animate);
  }

  window.addEventListener('resize', scheduleResize, { passive: true });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && rafId === null) {
      rafId = window.requestAnimationFrame(animate);
    }
  });

  const themeObserver = new MutationObserver(updateThemeState);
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
