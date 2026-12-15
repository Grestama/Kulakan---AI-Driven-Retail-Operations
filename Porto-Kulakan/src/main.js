/**
 * Kulakan Official Product Showcase — Main Entry Point
 * Bundles Kulakan design tokens, global styles, and interactive modules.
 */

// ===== Styles loaded render-blocking via <link rel="stylesheet" href="/src/styles/bundle.css"> in HTML <head> =====

// ===== Tree-Shaken Icons =====
import { replaceIcons } from './modules/icons.js';

// ===== Core Modules =====
import { injectComponents } from './modules/components.js';
import { bindAppLaunchLinks } from './modules/app-config.js';
import { initThemeToggle } from './modules/theme-toggle.js';
import { initSmoothScroll, bindAnchorScroll } from './modules/smooth-scroll.js';
import { initNavbar } from './modules/navbar.js';
import { initDynamicBackground } from './modules/dynamic-bg.js';
import { initTransitions } from './modules/transitions.js';

// ===== Always-Small Interaction & Motion Modules =====
import { initShowcaseInteractions } from './modules/showcase-interactions.js';
import { initHeroEntrance } from './modules/hero-entrance.js';
import { initExplodedHero } from './modules/exploded-hero.js';
import { initLiquidTransition } from './modules/liquid-transition.js';
import { initScrollAnimations } from './modules/scroll-animations.js';
import { initMagneticButtons } from './modules/magnetic-buttons.js';
import { initVisualEffects } from './modules/visual-effects.js';

let hasInitialBooted = false;

function bootPageModules({ isTransition = false } = {}) {
  bindAppLaunchLinks();
  replaceIcons(document, 2);
  initNavbar();
  bindAnchorScroll();
  initShowcaseInteractions();
  initHeroEntrance({ isTransition });
  initExplodedHero();
  initLiquidTransition();
  initScrollAnimations();
  initMagneticButtons();
  initVisualEffects();
  import('./modules/kulakan-mascot.js').then(({ syncKulakanMascotPage }) => syncKulakanMascotPage());

  // Route-level dynamic code splitting: heavy modules load only on pages that use them
  if (document.querySelector('.feature-carousel-wrap .swiper')) {
    import('./modules/carousel.js').then(({ initCarousel }) => initCarousel());
  }
  if (document.getElementById('try-kulakan')) {
    import('./modules/laptop-showcase.js').then(({ initLaptopShowcase }) => initLaptopShowcase());
  }
  if (document.querySelector('.filter-btn')) {
    import('./modules/gallery-filter.js').then(({ initGalleryFilter }) => initGalleryFilter());
  }
  if (document.querySelector('.contact-form')) {
    import('./modules/contact-form.js').then(({ initContactForm }) => initContactForm());
  }
}

function startApp() {
  if (hasInitialBooted) return;
  hasInitialBooted = true;
  injectComponents();
  initThemeToggle();
  initSmoothScroll();
  initDynamicBackground();
  initTransitions(() => bootPageModules({ isTransition: true }));
  bootPageModules({ isTransition: false });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', startApp, { once: true });
} else {
  startApp();
}
