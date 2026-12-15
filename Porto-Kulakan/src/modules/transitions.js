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

  let curtain = document.getElementById('fx-page-curtain');
  if (!curtain) {
    curtain = document.createElement('div');
    curtain.id = 'fx-page-curtain';
    curtain.className = 'fx-page-curtain';
    curtain.setAttribute('aria-hidden', 'true');
    document.body.appendChild(curtain);
  }
  let curtainTimer = null;
  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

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

  swup.hooks.on('visit:start', () => {
    if (prefersReduced || !curtain) return;
    window.clearTimeout(curtainTimer);
    curtain.classList.remove('is-leaving');
    curtain.classList.add('is-entering');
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
    if (!prefersReduced && curtain) {
      curtain.classList.remove('is-entering');
      curtain.classList.add('is-leaving');
      window.clearTimeout(curtainTimer);
      curtainTimer = window.setTimeout(() => {
        curtain.classList.remove('is-leaving');
      }, 360);
    }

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
