import Swup from 'swup';
import { getLenis } from './smooth-scroll.js';

export function initTransitions(onPageView) {
  // Branded Kulakan preloader using official wordmark
  if (!document.getElementById('dynamic-preloader')) {
    const preloaderHTML = `
      <div id="dynamic-preloader" class="preloader" aria-hidden="true">
        <img
          src="/assets/Logo_Kulakan_wordmark.png"
          alt="Kulakan"
          class="preloader-logo brand-logo-light"
        />
        <img
          src="/assets/Logo_Kulakan_wordmark_darkbg.png"
          alt="Kulakan"
          class="preloader-logo brand-logo-dark"
        />
      </div>
    `;
    document.body.insertAdjacentHTML('beforeend', preloaderHTML);
  }

  const swup = new Swup({
    containers: ['#swup'],
    cache: true,
    ignoreVisit: (_url, { el } = {}) => {
      if (!el) return false;
      const href = el.getAttribute('href');
      if (!href || href === '#' || href.startsWith('javascript:') || href.startsWith('mailto:')) {
        return true;
      }
      if (el.hasAttribute('data-no-swup') || el.target === '_blank') return true;

      try {
        const targetUrl = new URL(el.href, window.location.href);
        const currentPath = window.location.pathname.replace(/\/$/, '') || '/';
        const targetPath = targetUrl.pathname.replace(/\/$/, '') || '/';
        const isSamePage =
          currentPath === targetPath ||
          (currentPath === '/' && targetPath === '/index.html') ||
          (currentPath === '/index.html' && targetPath === '/');
        if (isSamePage && targetUrl.hash) return true;
      } catch {
        return false;
      }
      return false;
    },
  });

  swup.hooks.on('content:replace', () => {
    if (typeof window.__kulakanLaptopCleanup === 'function') {
      window.__kulakanLaptopCleanup();
      window.__kulakanLaptopCleanup = null;
    }
    document.body.style.overflow = '';
    getLenis()?.start();
  });

  swup.hooks.on('page:view', () => {
    const lenis = getLenis();
    document.body.style.overflow = '';
    lenis?.start();
    if (window.location.hash) {
      const target = document.querySelector(window.location.hash);
      if (target) {
        if (lenis) {
          lenis.scrollTo(target, { immediate: true, offset: -94 });
        } else {
          const top = target.getBoundingClientRect().top + window.scrollY - 94;
          window.scrollTo({ top, behavior: 'auto' });
        }
      }
    } else if (lenis) {
      lenis.scrollTo(0, { immediate: true });
    } else {
      window.scrollTo(0, 0);
    }

    if (typeof onPageView === 'function') {
      onPageView();
    }
  });

  return swup;
}
