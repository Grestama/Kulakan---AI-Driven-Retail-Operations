/**
 * Kulakan Showcase — Theme Toggle Module
 * Persists Light (default) / Dark preference and syncs aria-pressed.
 */

const STORAGE_KEY = 'kulakan-showcase-theme';

function syncButtonState(btn) {
  if (!btn) return;
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  btn.setAttribute('aria-pressed', String(isDark));
  btn.setAttribute(
    'aria-label',
    isDark ? 'Beralih ke mode terang' : 'Beralih ke mode gelap'
  );
}

function syncThemeColorMeta(theme) {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute('content', theme === 'dark' ? '#111720' : '#39455B');
  }
}

function applyInitialTheme() {
  const html = document.documentElement;
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === 'dark' || saved === 'light') {
      html.setAttribute('data-theme', saved);
      syncThemeColorMeta(saved);
      return;
    }
  } catch {
    // Ignore storage errors in private browsing modes
  }
  // Default to Light Mode matching Kulakan application baseline
  html.setAttribute('data-theme', 'light');
  syncThemeColorMeta('light');
}

export function initThemeToggle() {
  applyInitialTheme();
  const toggleBtn = document.getElementById('theme-toggle');
  if (!toggleBtn) return;

  syncButtonState(toggleBtn);

  if (toggleBtn.dataset.initialized) return;
  toggleBtn.dataset.initialized = 'true';

  toggleBtn.addEventListener('click', () => {
    const html = document.documentElement;
    const isDark = html.getAttribute('data-theme') === 'dark';
    const nextTheme = isDark ? 'light' : 'dark';

    html.classList.add('theme-transitioning');
    html.setAttribute('data-theme', nextTheme);
    syncThemeColorMeta(nextTheme);
    try {
      localStorage.setItem(STORAGE_KEY, nextTheme);
    } catch {
      // Ignore storage write failure
    }
    syncButtonState(toggleBtn);

    window.setTimeout(() => {
      html.classList.remove('theme-transitioning');
    }, 450);
  });
}

applyInitialTheme();
