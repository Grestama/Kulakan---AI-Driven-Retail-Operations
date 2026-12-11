import { gsap } from 'gsap';

export function initCustomCursor() {
  if (!window.matchMedia('(pointer: fine)').matches) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  if (document.querySelector('.cursor-dot')) return;

  const cursorDot = document.createElement('div');
  const cursorOutline = document.createElement('div');
  cursorDot.className = 'cursor-dot';
  cursorOutline.className = 'cursor-outline';
  cursorDot.setAttribute('aria-hidden', 'true');
  cursorOutline.setAttribute('aria-hidden', 'true');

  document.body.appendChild(cursorDot);
  document.body.appendChild(cursorOutline);

  const dotX = gsap.quickTo(cursorDot, 'x', { duration: 0.09, ease: 'expo.out', force3D: true });
  const dotY = gsap.quickTo(cursorDot, 'y', { duration: 0.09, ease: 'expo.out', force3D: true });
  const outX = gsap.quickTo(cursorOutline, 'x', { duration: 0.34, ease: 'expo.out', force3D: true });
  const outY = gsap.quickTo(cursorOutline, 'y', { duration: 0.34, ease: 'expo.out', force3D: true });
  const outScale = gsap.quickTo(cursorOutline, 'scale', { duration: 0.28, ease: 'expo.out', force3D: true });

  window.addEventListener(
    'mousemove',
    (e) => {
      cursorDot.classList.add('visible');
      cursorOutline.classList.add('visible');
      dotX(e.clientX);
      dotY(e.clientY);
      outX(e.clientX);
      outY(e.clientY);
    },
    { passive: true }
  );

  document.addEventListener('mouseleave', () => {
    cursorDot.classList.remove('visible');
    cursorOutline.classList.remove('visible');
  });

  const selector = 'a, button, input, select, textarea, .magnetic, [role="tab"]';
  document.addEventListener('mouseover', (e) => {
    const target = e.target.closest(selector);
    const from = e.relatedTarget ? e.relatedTarget.closest(selector) : null;
    if (target && target !== from) {
      cursorOutline.classList.add('hover');
      outScale(1.48);
    }
  });

  document.addEventListener('mouseout', (e) => {
    const target = e.target.closest(selector);
    const to = e.relatedTarget ? e.relatedTarget.closest(selector) : null;
    if (target && target !== to) {
      cursorOutline.classList.remove('hover');
      outScale(1);
    }
  });
}
