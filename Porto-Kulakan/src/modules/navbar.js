/**
 * Kulakan Showcase — Navbar Module
 * - Smooth dynamic capsule compression on scroll
 * - Active page & section scroll-spy highlight
 * - Accessible mobile menu drawer with aria-expanded & Escape close
 */

let scrollSpyCleanup = null;

export function initNavbar() {
  initNavbarScroll();
  initActiveNavLinks();
  initHamburgerMenu();
}

function initNavbarScroll() {
  const header = document.getElementById('main-header');
  const navbar = document.querySelector('.navbar');
  if (!navbar) return;

  const updateState = () => {
    const isScrolled = window.scrollY > 48;
    navbar.classList.toggle('scrolled', isScrolled);
    if (header) header.classList.toggle('is-scrolled', isScrolled);
  };

  updateState();

  if (navbar.dataset.scrollInitialized) return;
  navbar.dataset.scrollInitialized = 'true';
  window.addEventListener('scroll', updateState, { passive: true });
}

function initActiveNavLinks() {
  if (typeof scrollSpyCleanup === 'function') {
    scrollSpyCleanup();
    scrollSpyCleanup = null;
  }

  const currentPath = window.location.pathname.replace(/\/$/, '') || '/';
  const navLinks = Array.from(document.querySelectorAll('.navbar-nav a'));
  if (!navLinks.length) return;

  const setActiveNav = (navKey) => {
    navLinks.forEach((link) => {
      const isMatch = link.dataset.nav === navKey;
      link.classList.toggle('active', isMatch);
      if (isMatch) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  };

  const isFeatures = currentPath.endsWith('/features.html') || currentPath.endsWith('features.html');
  const isGallery = currentPath.endsWith('/gallery.html') || currentPath.endsWith('gallery.html');

  if (isFeatures) {
    setActiveNav('features');
    return;
  }
  if (isGallery) {
    setActiveNav('gallery');
    return;
  }

  // Homepage scroll-spy: dynamically track every section linked in the navbar
  const trackedPairs = navLinks
    .map((link) => {
      const navKey = link.dataset.nav;
      if (!navKey) return null;
      const href = link.getAttribute('href') || '';
      const hashIdx = href.indexOf('#');
      if (hashIdx === -1) return null;
      const targetId = href.slice(hashIdx + 1);
      const section = document.getElementById(targetId);
      if (!section) return null;
      return { navKey, section };
    })
    .filter(Boolean);

  if (!trackedPairs.length) {
    setActiveNav('home');
    return;
  }

  let rafId = null;

  const updateActiveSection = () => {
    rafId = null;
    const probeY = Math.min(280, Math.max(120, window.innerHeight * 0.34));
    const doc = document.documentElement;
    const atBottom =
      window.scrollY > 120 &&
      window.scrollY + window.innerHeight >= doc.scrollHeight - 24;

    if (atBottom) {
      setActiveNav(trackedPairs[trackedPairs.length - 1].navKey);
      return;
    }

    let activeKey = trackedPairs[0].navKey;
    for (const { navKey, section } of trackedPairs) {
      const rect = section.getBoundingClientRect();
      if (rect.top <= probeY) {
        activeKey = navKey;
      }
    }
    setActiveNav(activeKey);
  };

  const onScrollOrResize = () => {
    if (rafId !== null) return;
    rafId = window.requestAnimationFrame(updateActiveSection);
  };

  updateActiveSection();
  window.addEventListener('scroll', onScrollOrResize, { passive: true });
  window.addEventListener('resize', onScrollOrResize, { passive: true });

  scrollSpyCleanup = () => {
    if (rafId !== null) window.cancelAnimationFrame(rafId);
    window.removeEventListener('scroll', onScrollOrResize);
    window.removeEventListener('resize', onScrollOrResize);
  };
}

function initHamburgerMenu() {
  const navbarNav = document.querySelector('.navbar-nav');
  const hamburger = document.getElementById('hamburger-menu');
  if (!hamburger || !navbarNav) return;

  const closeMenu = () => {
    navbarNav.classList.remove('active');
    hamburger.setAttribute('aria-expanded', 'false');
    hamburger.setAttribute('aria-label', 'Buka menu navigasi');
  };

  if (hamburger.dataset.initialized) return;
  hamburger.dataset.initialized = 'true';

  hamburger.addEventListener('click', (e) => {
    e.preventDefault();
    const isOpen = navbarNav.classList.toggle('active');
    hamburger.setAttribute('aria-expanded', String(isOpen));
    hamburger.setAttribute(
      'aria-label',
      isOpen ? 'Tutup menu navigasi' : 'Buka menu navigasi'
    );
  });

  navbarNav.querySelectorAll('a').forEach((link) => {
    link.addEventListener('click', closeMenu);
  });

  document.addEventListener('click', (e) => {
    if (!hamburger.contains(e.target) && !navbarNav.contains(e.target)) {
      closeMenu();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && navbarNav.classList.contains('active')) {
      closeMenu();
      hamburger.focus();
    }
  });
}
