/**
 * Magnetic Buttons Module
 * Creates a "magnetic" effect where buttons subtly pull toward the cursor
 * when the cursor is nearby, creating a tactile, physical feeling.
 *
 * Usage: Add class "magnetic" to any button or link element.
 */

import { gsap } from 'gsap';

const MAGNETIC_STRENGTH = 0.22;
const MAX_PULL = 12;

export function initMagneticButtons() {
  // Disable on touch devices and when user prefers reduced motion
  if (!window.matchMedia("(pointer: fine)").matches) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const buttons = document.querySelectorAll('.magnetic');
  buttons.forEach((btn) => setupMagnetic(btn));
}

function setupMagnetic(element) {
  if (element.dataset.magneticInit) return;
  element.dataset.magneticInit = 'true';

  const xTo = gsap.quickTo(element, 'x', {
    duration: 0.52,
    ease: 'expo.out',
    force3D: true,
  });

  const yTo = gsap.quickTo(element, 'y', {
    duration: 0.52,
    ease: 'expo.out',
    force3D: true,
  });

  const scaleTo = gsap.quickTo(element, 'scale', {
    duration: 0.42,
    ease: 'expo.out',
    force3D: true,
  });

  let cachedRect = null;

  element.addEventListener(
    'mouseenter',
    () => {
      cachedRect = element.getBoundingClientRect();
      scaleTo(1.03);
    },
    { passive: true }
  );

  element.addEventListener(
    'mousemove',
    (e) => {
      const rect = cachedRect || (cachedRect = element.getBoundingClientRect());
      const centerX = rect.left + rect.width / 2;
      const centerY = rect.top + rect.height / 2;
      const pullX = Math.max(-MAX_PULL, Math.min(MAX_PULL, (e.clientX - centerX) * MAGNETIC_STRENGTH));
      const pullY = Math.max(-MAX_PULL, Math.min(MAX_PULL, (e.clientY - centerY) * MAGNETIC_STRENGTH));

      xTo(pullX);
      yTo(pullY);
    },
    { passive: true }
  );

  element.addEventListener('mouseleave', () => {
    cachedRect = null;
    xTo(0);
    yTo(0);
    scaleTo(1);
  });
}
