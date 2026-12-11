/**
 * Kulakan Showcase — Smooth Scroll Module (Lenis + GSAP ScrollTrigger)
 */

import Lenis from 'lenis';
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

gsap.registerPlugin(ScrollTrigger);

let lenis = null;

export function initSmoothScroll() {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    return;
  }

  lenis = new Lenis({
    lerp: 0.075,
    wheelMultiplier: 0.88,
    touchMultiplier: 1.35,
    orientation: 'vertical',
    gestureOrientation: 'vertical',
    smoothWheel: true,
    syncTouch: false,
    autoRaf: false,
  });

  lenis.on('scroll', ScrollTrigger.update);
  gsap.ticker.add((time) => {
    if (lenis) lenis.raf(time * 1000);
  });
  gsap.ticker.lagSmoothing(0);
}

export function bindAnchorScroll() {
  const offset = 86;

  document.querySelectorAll('a[href*="#"]').forEach((anchor) => {
    if (anchor.dataset.anchorBound) return;
    anchor.dataset.anchorBound = 'true';

    anchor.addEventListener('click', (e) => {
      const href = anchor.getAttribute('href');
      if (!href || href === '#') return;

      let url;
      try {
        url = new URL(anchor.href, window.location.href);
      } catch {
        return;
      }

      const currentPath = window.location.pathname.replace(/\/$/, '') || '/';
      const targetPath = url.pathname.replace(/\/$/, '') || '/';
      const isSamePage =
        currentPath === targetPath ||
        (currentPath === '/' && targetPath === '/index.html') ||
        (currentPath === '/index.html' && targetPath === '/');

      if (!isSamePage || !url.hash || url.hash === '#') return;

      const target = document.querySelector(url.hash);
      if (!target) return;

      e.preventDefault();
      document.querySelector('.navbar-nav.active')?.classList.remove('active');
      const hamburger = document.getElementById('hamburger-menu');
      if (hamburger) hamburger.setAttribute('aria-expanded', 'false');

      if (lenis) {
        lenis.scrollTo(target, {
          offset: -offset,
          duration: 1.25,
          easing: (t) => 1 - Math.pow(1 - t, 4),
        });
      } else {
        const top = target.getBoundingClientRect().top + window.scrollY - offset;
        window.scrollTo({ top, behavior: 'smooth' });
      }
      window.history.replaceState(null, '', url.hash);
    });
  });
}

export function getLenis() {
  return lenis;
}
