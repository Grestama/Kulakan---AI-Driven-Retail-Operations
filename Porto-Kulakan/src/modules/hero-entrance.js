/**
 * Kulakan Showcase — Hero Entrance Animation (GSAP)
 * Subtle, crisp sequential reveal; honors prefers-reduced-motion.
 */

import { gsap } from 'gsap';

export function initHeroEntrance({ isTransition = false } = {}) {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  const hero =
    document.querySelector('.exploded-hero') ||
    document.querySelector('.hero') ||
    document.querySelector('.page-hero');
  if (!hero) return;

  const items = hero.querySelectorAll('[data-hero-item]');
  if (!items.length) return;

  gsap.killTweensOf(items);

  // On initial hard load, never snap painted hero elements to opacity: 0 (avoids 1->0->1 blink & keeps instant LCP)
  const startOpacity = isTransition ? 0 : 0.94;
  const startY = isTransition ? 14 : 10;

  gsap.fromTo(
    items,
    { opacity: startOpacity, y: startY, force3D: true },
    {
      opacity: 1,
      y: 0,
      duration: isTransition ? 0.68 : 0.56,
      stagger: 0.045,
      ease: 'expo.out',
      force3D: true,
      clearProps: 'transform,opacity,willChange',
    }
  );
}
