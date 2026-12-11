/**
 * Kulakan Showcase — Scroll-Driven Minimalist Exploded View Hero
 * Scrubs 6 core web-app feature fragments radially outward from the central
 * Kulakan Core frame using GSAP ScrollTrigger + Lenis on desktop, while
 * falling back to a crisp 2-column grid on mobile and reduced-motion devices.
 */

import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { getLenis } from './smooth-scroll.js';

gsap.registerPlugin(ScrollTrigger);

// Balanced radial explosion coordinates (px relative to stage center on desktop)
const FRAGMENT_VECTORS = {
  prioritas: { x: -378, y: -176, rot: -2.2 },
  ocr: { x: 378, y: -176, rot: 2.2 },
  voice: { x: -410, y: 2, rot: -1.2 },
  qris: { x: 410, y: 2, rot: 1.2 },
  fefo: { x: -368, y: 180, rot: -1.8 },
  supplier: { x: 368, y: 180, rot: 1.8 },
};

// SVG connector ray endpoints inside 1000x540 viewBox
const RAY_TARGETS = {
  prioritas: { x2: 205, y2: 112 },
  ocr: { x2: 795, y2: 112 },
  voice: { x2: 180, y2: 272 },
  qris: { x2: 820, y2: 272 },
  fefo: { x2: 215, y2: 432 },
  supplier: { x2: 785, y2: 432 },
};

export function initExplodedHero() {
  if (typeof window.__kulakanExplodedCleanup === 'function') {
    window.__kulakanExplodedCleanup();
  }

  const section = document.getElementById('home');
  const stageShell = document.getElementById('exploded-stage-shell');
  const core = document.getElementById('exploded-core');
  const hudFill = document.getElementById('exploded-hud-fill');
  const hudLabel = document.getElementById('exploded-hud-label');
  if (!section || !stageShell || !core) return;

  const fragments = Array.from(stageShell.querySelectorAll('.exploded-frag'));
  const rays = Array.from(stageShell.querySelectorAll('.exploded-ray'));

  // Map ray SVG coordinates deterministically
  rays.forEach((ray) => {
    const key = ray.dataset.ray;
    const tgt = key ? RAY_TARGETS[key] : null;
    if (tgt) {
      ray.setAttribute('x1', '500');
      ray.setAttribute('y1', '270');
      ray.setAttribute('x2', String(tgt.x2));
      ray.setAttribute('y2', String(tgt.y2));
    }
  });

  // Hover highlights matching connector ray + click jumps straight into 3D Laptop demo route
  const listeners = [];
  fragments.forEach((frag) => {
    const key = frag.dataset.frag;
    const matchingRay = rays.find((r) => r.dataset.ray === key);

    const onEnter = () => matchingRay?.classList.add('is-hot');
    const onLeave = () => matchingRay?.classList.remove('is-hot');
    const onClick = () => {
      const route = frag.dataset.demoRoute;
      if (route) {
        window.dispatchEvent(new CustomEvent('kulakan:navigate-demo', { detail: { route } }));
      }
      const target = document.getElementById('try-kulakan');
      if (!target) return;
      const lenis = getLenis();
      if (lenis && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        lenis.scrollTo(target, {
          offset: -76,
          duration: 1.15,
          easing: (t) => 1 - Math.pow(1 - t, 4),
        });
      } else {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    };

    frag.addEventListener('mouseenter', onEnter);
    frag.addEventListener('mouseleave', onLeave);
    frag.addEventListener('focus', onEnter);
    frag.addEventListener('blur', onLeave);
    frag.addEventListener('click', onClick);
    listeners.push({ el: frag, onEnter, onLeave, onClick });
  });

  const mm = gsap.matchMedia();

  // Desktop scroll-pinned radial exploded view
  mm.add('(min-width: 980px) and (prefers-reduced-motion: no-preference)', () => {
    // Initial assembled state: fragments tucked cleanly behind core
    fragments.forEach((frag) => {
      gsap.set(frag, {
        x: 0,
        y: 0,
        scale: 0.72,
        rotation: 0,
        opacity: 0,
        force3D: true,
      });
    });
    gsap.set(rays, { opacity: 0 });
    gsap.set(core, { scale: 1, rotateX: 0, force3D: true });

    const NATURAL_STAGE_H = 540;
    const HUD_RESERVE_H = 54;

    const getSafeTop = () => {
      const nav = document.querySelector('#main-header .navbar, .navbar, #main-header');
      const navBottom = nav ? Math.ceil(nav.getBoundingClientRect().bottom) : 80;
      return Math.max(88, navBottom + 14);
    };

    // Scale entire blueprint stage proportionally so all 6 cards + core + HUD fit below navbar
    const applyViewportFit = () => {
      const safeTop = getSafeTop();
      const availH = Math.max(300, window.innerHeight - safeTop - 16);
      const fitScale = Math.min(0.9, Math.max(0.58, (availH - HUD_RESERVE_H) / NATURAL_STAGE_H));
      stageShell.style.setProperty('--exploded-fit-scale', fitScale.toFixed(4));
      return { safeTop, availH, fitScale };
    };

    applyViewportFit();

    // Always pin by TOP edge guaranteed >= safeTop below the floating navbar
    const getPinStart = () => {
      const { safeTop, availH, fitScale } = applyViewportFit();
      const visualShellH = Math.round(NATURAL_STAGE_H * fitScale) + HUD_RESERVE_H;
      const extraSpace = Math.max(0, availH - visualShellH);
      const pinTop = Math.round(safeTop + extraSpace / 2);
      return `top ${pinTop}px`;
    };

    const onRefreshInit = () => {
      applyViewportFit();
    };
    ScrollTrigger.addEventListener('refreshInit', onRefreshInit);

    const tl = gsap.timeline({
      defaults: { ease: 'power2.out' },
      scrollTrigger: {
        id: 'kulakan-exploded-hero',
        trigger: stageShell,
        start: getPinStart,
        end: '+=960',
        pin: true,
        pinSpacing: true,
        scrub: 0.75,
        anticipatePin: 1,
        invalidateOnRefresh: true,
        onUpdate: (self) => {
          const p = self.progress;
          if (hudFill) {
            hudFill.style.width = `${Math.max(10, Math.round(p * 100))}%`;
          }
          if (hudLabel) {
            if (p < 0.16) hudLabel.textContent = 'Scroll untuk memecah fitur';
            else if (p < 0.78) hudLabel.textContent = 'Membedah 6 fitur utama...';
            else hudLabel.textContent = 'Klik kartu untuk coba di demo';
          }
        },
      },
    });

    // Core gently steps back in 3D to make room for exploded layers
    tl.to(
      core,
      {
        scale: 0.87,
        rotateX: 4,
        duration: 0.85,
        ease: 'power2.inOut',
      },
      0
    );

    // Connector rays fade in smoothly mid-explosion
    tl.to(
      rays,
      {
        opacity: 0.72,
        duration: 0.55,
        stagger: 0.04,
      },
      0.16
    );

    // Explode the 6 feature fragments radially outward from the core
    fragments.forEach((frag, idx) => {
      const key = frag.dataset.frag;
      const vec = (key && FRAGMENT_VECTORS[key]) || { x: 0, y: 0, rot: 0 };
      const startAt = 0.05 + idx * 0.045;

      // Scale horizontal spread slightly for narrower desktop viewports (980px-1160px)
      const getSpreadX = () => {
        const w = stageShell.clientWidth || 1100;
        const factor = Math.min(1, Math.max(0.76, (w - 80) / 1040));
        return Math.round(vec.x * factor);
      };

      tl.to(
        frag,
        {
          x: getSpreadX,
          y: vec.y,
          scale: 1,
          rotation: vec.rot,
          opacity: 1,
          duration: 0.65,
          ease: 'power3.out',
          force3D: true,
        },
        startAt
      );
    });

    // Brief hold at fully exploded state so user can read & hover before scrolling on
    tl.to({}, { duration: 0.28 });

    return () => {
      ScrollTrigger.removeEventListener('refreshInit', onRefreshInit);
      stageShell.style.removeProperty('--exploded-fit-scale');
      tl.scrollTrigger?.kill();
      tl.kill();
    };
  });

  // Refresh downstream ScrollTriggers cleanly after pinning registers
  ScrollTrigger.refresh();

  window.__kulakanExplodedCleanup = () => {
    mm.revert();
    listeners.forEach(({ el, onEnter, onLeave, onClick }) => {
      el.removeEventListener('mouseenter', onEnter);
      el.removeEventListener('mouseleave', onLeave);
      el.removeEventListener('focus', onEnter);
      el.removeEventListener('blur', onLeave);
      el.removeEventListener('click', onClick);
    });
  };
}
