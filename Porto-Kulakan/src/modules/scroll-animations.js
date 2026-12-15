/**
 * Kulakan Showcase — Scroll Reveal Animations (GSAP ScrollTrigger)
 * Safe progressive enhancement: content remains visible without JS or under reduced motion.
 */

import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

gsap.registerPlugin(ScrollTrigger);

let fontsRefreshBound = false;

export function initScrollAnimations() {
  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (prefersReduced) {
    document.documentElement.classList.remove('js-gsap-ready');
    document.querySelectorAll('[data-reveal]').forEach((el) => {
      el.style.opacity = '1';
      el.classList.add('revealed');
    });
    return;
  }

  document.documentElement.classList.add('js-gsap-ready');

  ScrollTrigger.getAll().forEach((trigger) => {
    if (trigger.vars?.id?.startsWith('kulakan-reveal-')) {
      trigger.kill();
    }
  });

  const targets = Array.from(
    document.querySelectorAll(
      '[data-reveal]:not(.hero [data-reveal]):not(.page-hero [data-reveal]):not(.revealed)'
    )
  );

  const pendingGroups = new WeakMap();

  const revealImmediate = (el) => {
    el.classList.add('revealed');
    gsap.set(el, { opacity: 1, x: 0, y: 0, scale: 1, clearProps: 'transform,willChange,filter' });
  };

  targets.forEach((el, idx) => {
    const rect = el.getBoundingClientRect();
    // Already above, inside, or scrolled past viewport -> reveal cleanly without hiding
    if (rect.top < window.innerHeight * 0.98 || rect.bottom <= 0) {
      revealImmediate(el);
      return;
    }

    const parent = el.parentElement;
    const siblingIndex = parent ? pendingGroups.get(parent) || 0 : 0;
    if (parent) pendingGroups.set(parent, siblingIndex + 1);
    const delay = Math.min(siblingIndex * 0.045, 0.22);

    const isDesktop = window.innerWidth > 720;
    const mode = el.dataset.reveal || 'fade-up';
    const baseFrom =
      mode === 'scale'
        ? { opacity: 0, scale: 0.975, y: 14, force3D: true }
        : mode === 'fade-right'
          ? { opacity: 0, x: -18, force3D: true }
          : mode === 'fade-left'
            ? { opacity: 0, x: 18, force3D: true }
            : { opacity: 0, y: 18, force3D: true };
    const fromVars = isDesktop ? { ...baseFrom, filter: 'blur(5px)' } : baseFrom;

    el.style.willChange = isDesktop ? 'transform, opacity, filter' : 'transform, opacity';

    gsap.fromTo(el, fromVars, {
      opacity: 1,
      x: 0,
      y: 0,
      scale: 1,
      ...(isDesktop ? { filter: 'blur(0px)' } : {}),
      duration: 0.78,
      delay,
      ease: 'expo.out',
      force3D: true,
      clearProps: 'transform,willChange,filter',
      scrollTrigger: {
        id: `kulakan-reveal-${idx}`,
        trigger: el,
        start: 'top 93%',
        once: true,
        fastScrollEnd: true,
        onRefresh: (self) => {
          if (self.progress >= 1 || el.getBoundingClientRect().top < window.innerHeight * 0.98) {
            revealImmediate(el);
          }
        },
      },
      onComplete: () => revealImmediate(el),
    });
  });

  ScrollTrigger.refresh();

  if (!fontsRefreshBound && document.fonts?.ready) {
    fontsRefreshBound = true;
    document.fonts.ready.then(() => ScrollTrigger.refresh());
  }
}
