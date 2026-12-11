/**
 * Kulakan Showcase — Live Web App URL Bridge
 * Connects Porto-Kulakan CTAs and the 3D Interactive Laptop directly to the
 * main Kulakan Next.js web application (defaults to VITE_KULAKAN_APP_URL or
 * http://localhost:3000, with optional localStorage override for demos).
 */

const STORAGE_KEY = 'kulakan-showcase-app-url';
const FALLBACK_APP_URL = 'http://localhost:3000';

/**
 * Normalize and validate an http(s) base URL without trailing slash.
 * Returns null if the URL is empty or uses a disallowed scheme.
 */
function normalizeAppBaseUrl(raw) {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;

  const candidate = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null;
    }
    const basePath = parsed.pathname.replace(/\/+$/, '');
    return `${parsed.origin}${basePath}`;
  } catch {
    return null;
  }
}

export function getDefaultAppBaseUrl() {
  const fromEnv =
    typeof import.meta !== 'undefined' && import.meta.env
      ? import.meta.env.VITE_KULAKAN_APP_URL
      : '';
  return normalizeAppBaseUrl(fromEnv) || FALLBACK_APP_URL;
}

export function getAppBaseUrl() {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    const valid = normalizeAppBaseUrl(saved || '');
    if (valid) return valid;
  } catch {
    // Ignore storage errors in private browsing modes
  }
  return getDefaultAppBaseUrl();
}

export function setAppBaseUrl(raw) {
  const normalized = normalizeAppBaseUrl(raw);
  if (!normalized) return null;
  try {
    window.localStorage.setItem(STORAGE_KEY, normalized);
  } catch {
    // Ignore storage errors
  }
  bindAppLaunchLinks();
  window.dispatchEvent(
    new CustomEvent('kulakan:app-url-changed', { detail: { baseUrl: normalized } })
  );
  return normalized;
}

export function resetAppBaseUrl() {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
  const baseUrl = getDefaultAppBaseUrl();
  bindAppLaunchLinks();
  window.dispatchEvent(
    new CustomEvent('kulakan:app-url-changed', { detail: { baseUrl } })
  );
  return baseUrl;
}

export function buildAppUrl(routePath = '/login') {
  const base = getAppBaseUrl();
  const cleanRoute = routePath.startsWith('/') ? routePath : `/${routePath}`;
  return `${base}${cleanRoute}`;
}

export function formatAppHost(baseUrl = getAppBaseUrl()) {
  try {
    const parsed = new URL(baseUrl);
    return parsed.host + (parsed.pathname !== '/' ? parsed.pathname.replace(/\/+$/, '') : '');
  } catch {
    return baseUrl.replace(/^https?:\/\//i, '');
  }
}

/**
 * Sync all `<a data-kulakan-launch="/path">` elements & host badges with the active base URL.
 */
export function bindAppLaunchLinks(root = document) {
  const baseUrl = getAppBaseUrl();
  const hostText = formatAppHost(baseUrl);

  root.querySelectorAll('a[data-kulakan-launch]').forEach((anchor) => {
    const route = anchor.getAttribute('data-kulakan-launch') || '/login';
    anchor.setAttribute('href', buildAppUrl(route));
    anchor.setAttribute('target', '_blank');
    anchor.setAttribute('rel', 'noopener noreferrer');
    anchor.setAttribute('data-no-swup', '');
  });

  root.querySelectorAll('[data-kulakan-host]').forEach((el) => {
    el.textContent = hostText;
  });
}
