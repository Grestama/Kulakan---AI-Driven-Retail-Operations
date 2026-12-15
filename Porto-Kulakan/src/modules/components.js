import navbarHTML from '../components/navbar.html?raw';
import footerHTML from '../components/footer.html?raw';
import { initCustomCursor } from './cursor.js';

export function injectComponents() {
  const navbarPlaceholder = document.getElementById('navbar-placeholder');
  const footerPlaceholder = document.getElementById('footer-placeholder');

  if (navbarPlaceholder) {
    navbarPlaceholder.outerHTML = navbarHTML;
  }
  if (footerPlaceholder) {
    footerPlaceholder.outerHTML = footerHTML;
  }

  // Initialize global custom cursor & lazy-loaded 3D Kula bunny mascot
  initCustomCursor();
  import('./kulakan-mascot.js').then(({ initKulakanMascot }) => initKulakanMascot());
}
