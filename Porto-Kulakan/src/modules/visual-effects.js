/**
 * Kulakan Showcase — Lightweight Visual Effects Suite
 * 1. Scroll Reading Progress Bar
 * 2. Aurora Mesh Background Orbs
 * 3. Desktop-Only Card Spotlight Sheen & 3D Holographic Tilt
 * 4. Kinetic Typography Marquee Direction Sync
 * 5. KPI Tabular Count-Up
 * 6. Minimalist Before / After Slider + Gliding Tab Indicator
 * 7. Material Click Ripple & Micro Spark Burst
 */

let scrollBarBound = false;
let marqueeDirBound = false;
let rippleBound = false;

function updateScrollProgressBar() {
  const bar = document.getElementById('scroll-progress-bar');
  if (!bar) return;
  const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
  const ratio = maxScroll > 0 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0;
  bar.style.transform = `scaleX(${ratio.toFixed(4)})`;
}

function initScrollProgressBar(prefersReduced) {
  if (prefersReduced) return;

  let bar = document.getElementById('scroll-progress-bar');
  if (!bar) {
    bar = document.createElement('div');
    bar.id = 'scroll-progress-bar';
    bar.className = 'scroll-progress-bar';
    bar.setAttribute('aria-hidden', 'true');
    document.body.prepend(bar);
  }

  updateScrollProgressBar();

  if (scrollBarBound) return;
  scrollBarBound = true;

  let rafId = null;
  const scheduleUpdate = () => {
    if (rafId !== null) return;
    rafId = window.requestAnimationFrame(() => {
      rafId = null;
      updateScrollProgressBar();
    });
  };

  window.addEventListener('scroll', scheduleUpdate, { passive: true });
  window.addEventListener('resize', scheduleUpdate, { passive: true });
}

function initAuroraOrbs(prefersReduced) {
  if (prefersReduced) return;
  const hosts = document.querySelectorAll('.exploded-hero, .try-section');
  hosts.forEach((host) => {
    if (host.querySelector('.fx-aurora')) return;
    const aurora = document.createElement('div');
    aurora.className = 'fx-aurora';
    aurora.setAttribute('aria-hidden', 'true');
    aurora.innerHTML =
      '<span class="fx-aurora-blob fx-aurora-blob--a"></span>' +
      '<span class="fx-aurora-blob fx-aurora-blob--b"></span>';
    host.prepend(aurora);
  });
}

function initCardSpotlights(prefersReduced) {
  if (prefersReduced) return;
  const isFinePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (!isFinePointer) return;

  const targets = document.querySelectorAll(
    '.problem-card, .validation-card, .sdg-card, .dual-exp-card, .leader-card, .explainer-card, .gallery-card, .try-dock-card'
  );

  targets.forEach((card) => {
    card.classList.add('fx-spotlight');
    if (card.dataset.spotBound) return;
    card.dataset.spotBound = 'true';

    let rafId = null;
    card.addEventListener('pointermove', (e) => {
      if (rafId !== null) return;
      const clientX = e.clientX;
      const clientY = e.clientY;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        const rect = card.getBoundingClientRect();
        card.style.setProperty('--spot-x', `${Math.round(clientX - rect.left)}px`);
        card.style.setProperty('--spot-y', `${Math.round(clientY - rect.top)}px`);
      });
    });
  });
}

function initHoloTiltCards(prefersReduced) {
  if (prefersReduced) return;
  const isFinePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (!isFinePointer) return;

  const cards = document.querySelectorAll('.leader-card, .dual-exp-card, .gallery-card');
  cards.forEach((card) => {
    card.classList.add('fx-holo-card');
    if (!card.querySelector('.fx-holo-glare')) {
      const glare = document.createElement('span');
      glare.className = 'fx-holo-glare';
      glare.setAttribute('aria-hidden', 'true');
      card.appendChild(glare);
    }

    if (card.dataset.holoBound) return;
    card.dataset.holoBound = 'true';

    let rafId = null;
    card.addEventListener('pointermove', (e) => {
      if (rafId !== null) return;
      const clientX = e.clientX;
      const clientY = e.clientY;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        const rect = card.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const px = (clientX - rect.left) / rect.width;
        const py = (clientY - rect.top) / rect.height;
        const rx = ((0.5 - py) * 7.5).toFixed(2);
        const ry = ((px - 0.5) * 7.5).toFixed(2);
        card.style.transform = `perspective(920px) rotateX(${rx}deg) rotateY(${ry}deg) translateY(-4px)`;
        card.style.setProperty('--holo-x', `${Math.round(px * 100)}%`);
        card.style.setProperty('--holo-y', `${Math.round(py * 100)}%`);
      });
    });

    card.addEventListener('pointerleave', () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      card.style.transform = '';
    });
  });
}

function initKineticMarquee(prefersReduced) {
  if (prefersReduced || marqueeDirBound) return;
  if (!document.querySelector('.fx-marquee-track')) return;
  marqueeDirBound = true;

  let lastY = window.scrollY;
  window.addEventListener(
    'scroll',
    () => {
      const currY = window.scrollY;
      const track = document.querySelector('.fx-marquee-track');
      if (track && Math.abs(currY - lastY) > 6) {
        track.classList.toggle('is-reverse', currY < lastY);
      }
      lastY = currY;
    },
    { passive: true }
  );
}

function animateCountElement(el) {
  if (el.dataset.counted === 'true') return;
  el.dataset.counted = 'true';

  const target = Number(el.dataset.countTo);
  if (!Number.isFinite(target)) return;

  const prefix = el.dataset.countPrefix || '';
  const suffix = el.dataset.countSuffix || '';
  const decimals = Number.isFinite(Number(el.dataset.countDecimals))
    ? Number(el.dataset.countDecimals)
    : 0;
  const duration = 720;
  const startTime = performance.now();

  const renderValue = (val) => {
    const formatted = decimals > 0 ? val.toFixed(decimals).replace('.', ',') : String(Math.round(val));
    el.textContent = `${prefix}${formatted}${suffix}`;
  };

  const step = (now) => {
    const elapsed = Math.min(1, (now - startTime) / duration);
    const eased = 1 - Math.pow(1 - elapsed, 3);
    renderValue(target * eased);
    if (elapsed < 1) {
      window.requestAnimationFrame(step);
    } else {
      renderValue(target);
    }
  };

  renderValue(0);
  window.requestAnimationFrame(step);
}

function initKpiCountUps(prefersReduced) {
  const nodes = Array.from(document.querySelectorAll('[data-count-to]'));
  if (!nodes.length || prefersReduced) return;

  if (!('IntersectionObserver' in window)) {
    nodes.forEach(animateCountElement);
    return;
  }

  const observer = new IntersectionObserver(
    (entries, obs) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        animateCountElement(entry.target);
        obs.unobserve(entry.target);
      });
    },
    { threshold: 0.35 }
  );

  nodes.forEach((el) => {
    if (el.dataset.counted === 'true') return;
    observer.observe(el);
  });
}

function syncGlidePill(container, activeBtn) {
  const pill = container?.querySelector('.fx-glide-pill');
  if (!pill || !activeBtn) return;
  pill.style.width = `${activeBtn.offsetWidth}px`;
  pill.style.transform = `translate3d(${activeBtn.offsetLeft}px, 0, 0)`;
  pill.classList.add('is-ready');
}

function spawnSparkBurst(x, y) {
  if (typeof Element === 'undefined' || !Element.prototype.animate) return;
  const colors = ['#f08f5c', '#2e694c', '#f5a67b', '#6f829b'];
  const count = 10;

  for (let i = 0; i < count; i += 1) {
    const spark = document.createElement('span');
    spark.className = 'fx-spark';
    spark.style.left = `${x}px`;
    spark.style.top = `${y}px`;
    spark.style.background = colors[i % colors.length];
    document.body.appendChild(spark);

    const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.4;
    const dist = 22 + Math.random() * 26;
    const dx = Math.cos(angle) * dist;
    const dy = Math.sin(angle) * dist - 8;

    const anim = spark.animate(
      [
        { transform: 'translate(-50%, -50%) scale(1) rotate(0deg)', opacity: 1 },
        { transform: `translate(calc(-50% + ${dx.toFixed(1)}px), calc(-50% + ${dy.toFixed(1)}px)) scale(0.15) rotate(${i * 36}deg)`, opacity: 0 },
      ],
      { duration: 520, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards' }
    );
    anim.onfinish = () => spark.remove();
  }
}

function initMaterialRipples(prefersReduced) {
  if (prefersReduced || rippleBound) return;
  rippleBound = true;

  document.addEventListener(
    'pointerdown',
    (e) => {
      const target = e.target.closest(
        '.btn, .try-role-btn, .feature-scope-btn, .filter-btn, .ba-preset-btn'
      );
      if (!target) return;
      target.classList.add('fx-ripple-host');

      const rect = target.getBoundingClientRect();
      const size = Math.max(rect.width, rect.height) * 1.9;
      const wave = document.createElement('span');
      wave.className = 'fx-ripple-wave';
      wave.style.width = `${size}px`;
      wave.style.height = `${size}px`;
      wave.style.left = `${e.clientX - rect.left}px`;
      wave.style.top = `${e.clientY - rect.top}px`;
      target.appendChild(wave);

      window.setTimeout(() => wave.remove(), 580);
    },
    { passive: true }
  );
}

function initBeforeAfterSlider(prefersReduced) {
  const root = document.getElementById('ba-compare');
  if (!root || root.dataset.baBound) return;
  const stage = document.getElementById('ba-stage');
  const range = document.getElementById('ba-range');
  const pillsWrap = root.querySelector('.ba-mode-pills');
  const presetBtns = Array.from(root.querySelectorAll('[data-ba-preset]'));
  if (!stage || !range) return;

  root.dataset.baBound = 'true';

  if (pillsWrap && !pillsWrap.querySelector('.fx-glide-pill')) {
    const glide = document.createElement('span');
    glide.className = 'fx-glide-pill';
    glide.setAttribute('aria-hidden', 'true');
    pillsWrap.prepend(glide);
    pillsWrap.classList.add('has-glide');
  }

  const applyPos = (val, { animate = false } = {}) => {
    const clamped = Math.min(100, Math.max(0, Number(val) || 0));
    stage.classList.toggle('is-animating', animate);
    stage.dataset.baEdge = String(clamped === 0 || clamped === 100);
    stage.style.setProperty('--ba-pos', `${clamped}%`);
    range.value = String(clamped);

    let activeBtn = presetBtns[0];
    presetBtns.forEach((btn) => {
      const target = Number(btn.dataset.baPreset);
      const isBeforePreset = target > 50;
      const active = isBeforePreset ? clamped >= 65 : clamped <= 35;
      btn.setAttribute('aria-pressed', String(active));
      if (active) activeBtn = btn;
    });

    if (pillsWrap && activeBtn) {
      window.requestAnimationFrame(() => syncGlidePill(pillsWrap, activeBtn));
    }
  };

  range.addEventListener('input', () => {
    applyPos(range.value, { animate: false });
  });

  presetBtns.forEach((btn) => {
    btn.addEventListener('click', (e) => {
      applyPos(btn.dataset.baPreset, { animate: !prefersReduced });
      if (!prefersReduced) {
        const r = btn.getBoundingClientRect();
        spawnSparkBurst(e.clientX || r.left + r.width / 2, e.clientY || r.top + r.height / 2);
      }
    });
  });

  window.addEventListener(
    'resize',
    () => {
      const activeBtn = pillsWrap?.querySelector('.ba-preset-btn[aria-pressed="true"]');
      if (pillsWrap && activeBtn) syncGlidePill(pillsWrap, activeBtn);
    },
    { passive: true }
  );

  applyPos(range.value || 0, { animate: false });
}

function initTryRoleGlideAndSparks(prefersReduced) {
  const roleSwitch = document.querySelector('.try-role-switch');
  if (roleSwitch && !roleSwitch.dataset.glideBound) {
    roleSwitch.dataset.glideBound = 'true';
    const roleBtns = Array.from(roleSwitch.querySelectorAll('.try-role-btn'));
    const glide = document.createElement('span');
    glide.className = 'fx-glide-pill';
    glide.setAttribute('aria-hidden', 'true');
    roleSwitch.prepend(glide);
    roleSwitch.classList.add('has-glide');

    const updateRoleGlide = () => {
      const activeBtn = roleSwitch.querySelector('.try-role-btn.active') || roleBtns[0];
      if (!activeBtn) return;
      glide.classList.toggle(
        'fx-glide-pill--supplier',
        activeBtn.classList.contains('try-role-btn--supplier')
      );
      syncGlidePill(roleSwitch, activeBtn);
    };

    roleBtns.forEach((btn) => {
      btn.addEventListener('click', (e) => {
        window.requestAnimationFrame(updateRoleGlide);
        if (!prefersReduced) {
          const r = btn.getBoundingClientRect();
          spawnSparkBurst(e.clientX || r.left + r.width / 2, e.clientY || r.top + r.height / 2);
        }
      });
    });

    window.addEventListener('resize', updateRoleGlide, { passive: true });
    window.requestAnimationFrame(updateRoleGlide);
  }

  const igCopyBtn = document.getElementById('ig-dm-copy-btn');
  if (igCopyBtn && !igCopyBtn.dataset.sparkBound) {
    igCopyBtn.dataset.sparkBound = 'true';
    igCopyBtn.addEventListener('click', (e) => {
      if (prefersReduced) return;
      const r = igCopyBtn.getBoundingClientRect();
      spawnSparkBurst(e.clientX || r.left + r.width / 2, e.clientY || r.top + r.height / 2);
    });
  }
}

export function initVisualEffects() {
  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  initScrollProgressBar(prefersReduced);
  initAuroraOrbs(prefersReduced);
  initCardSpotlights(prefersReduced);
  initHoloTiltCards(prefersReduced);
  initKineticMarquee(prefersReduced);
  initKpiCountUps(prefersReduced);
  initMaterialRipples(prefersReduced);
  initBeforeAfterSlider(prefersReduced);
  initTryRoleGlideAndSparks(prefersReduced);
}
