import { gsap } from 'gsap';

/**
 * Product Preview Gallery Filter (gallery.html)
 * Accessible category filtering with crisp GSAP transitions.
 */
export function initGalleryFilter() {
  const filterBtns = Array.from(document.querySelectorAll('.filter-btn'));
  const cards = Array.from(document.querySelectorAll('.gallery-card'));
  if (!filterBtns.length || !cards.length) return;

  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  filterBtns.forEach((btn) => {
    if (btn.dataset.filterBound) return;
    btn.dataset.filterBound = 'true';

    btn.addEventListener('click', () => {
      const value = btn.dataset.filter || 'all';
      filterBtns.forEach((b) => {
        const active = b === btn;
        b.classList.toggle('active', active);
        b.setAttribute('aria-pressed', String(active));
      });

      const applyVisibility = () => {
        const shown = [];
        cards.forEach((card) => {
          const match = value === 'all' || card.dataset.category === value;
          card.style.display = match ? 'flex' : 'none';
          if (match) shown.push(card);
        });
        if (!prefersReduced && shown.length) {
          gsap.fromTo(
            shown,
            { opacity: 0, y: 12, scale: 0.975, force3D: true },
            {
              opacity: 1,
              y: 0,
              scale: 1,
              duration: 0.44,
              stagger: 0.04,
              ease: 'expo.out',
              force3D: true,
              clearProps: 'transform',
            }
          );
        }
      };

      if (prefersReduced) {
        applyVisibility();
        return;
      }

      gsap.to(cards, {
        opacity: 0,
        duration: 0.16,
        ease: 'power1.in',
        onComplete: applyVisibility,
      });
    });
  });
}
