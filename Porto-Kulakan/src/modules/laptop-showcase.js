/**
 * Kulakan Showcase — Interactive 3D Laptop & Live Web App Simulator
 * Connects visitors directly to the real Kulakan Next.js web application while
 * allowing zero-login interactive exploration of 8 authentic Kulakan routes
 * inside a CSS 3D perspective aluminum laptop frame.
 */

import {
  buildAppUrl,
  formatAppHost,
  getAppBaseUrl,
  getDefaultAppBaseUrl,
  resetAppBaseUrl,
  setAppBaseUrl,
} from './app-config.js';
import { getLenis } from './smooth-scroll.js';

const ROUTES = {
  '/dashboard': {
    title: 'Dashboard Operasional',
    subtitle: 'Prioritas Hari Ini & ringkasan harian',
  },
  '/ocr': {
    title: 'Scan Nota (OCR)',
    subtitle: 'Ekstrak nota fisik + verifikasi manusia',
  },
  '/inventory': {
    title: 'Stok & Batch FEFO',
    subtitle: 'Batch FEFO, Resep BOM, Waste & Opname',
  },
  '/products': {
    title: 'Katalog Bahan & Produk',
    subtitle: 'Alias Voice/OCR, batas minimum & harga resmi',
  },
  '/suppliers': {
    title: 'Mitra Pemasok',
    subtitle: 'Direktori pemasok UMKM & undangan portal',
  },
  '/pos': {
    title: 'Kasir & Voice POS',
    subtitle: 'Suara ID/Jawa, katalog resmi & Dynamic QRIS',
  },
  '/consignment': {
    title: 'Konsinyasi & QR Pemasok',
    subtitle: 'Serah terima titipan & hitung bagi hasil',
  },
  '/reports': {
    title: 'Laporan Keuangan & BI',
    subtitle: 'Omzet, COGS, hak pemasok & estimasi laba',
  },
  '/settings': {
    title: 'Pengaturan Toko',
    subtitle: 'Batas peringatan ED, staf RBAC & tema',
  },
  '/supplier-portal': {
    title: 'Portal Pemasok UMKM',
    subtitle: '6 modul mandiri khusus mitra pemasok',
  },
  '/guide': {
    title: 'Panduan & FAQ',
    subtitle: 'Alur pakai, tanya jawab & persyaratan',
  },
  '/login': {
    title: 'Masuk Ruang Kerja',
    subtitle: 'Pilih akses Mitra UMKM atau Pemasok',
  },
};

const PRODUCT_CATALOG = [
  { name: 'Ayam Fillet Segar', kind: 'Bahan Dapur', alias: 'ayam, dada fillet', min: '10 kg', price: 37000, unit: 'kg' },
  { name: 'Susu UHT Barista', kind: 'Bahan Dapur', alias: 'susu, uht liter', min: '6 L', price: 19000, unit: 'L' },
  { name: 'Paket Sate Taichan', kind: 'Produk Jual', alias: 'taichan, sate', min: '15 porsi', price: 25000, unit: 'porsi' },
  { name: 'Bakpia Kacang Hijau', kind: 'Konsinyasi', alias: 'bakpia ijo, bakpia loro', min: '12 kotak', price: 38000, unit: 'kotak' },
  { name: 'Geplak Bantul Asli', kind: 'Konsinyasi', alias: 'geplak, geplak telu', min: '10 pak', price: 28000, unit: 'pak' },
  { name: 'Box Kemasan Takeaway', kind: 'Bahan Dapur', alias: 'kardus, box cup', min: '40 pcs', price: 1500, unit: 'pcs' },
];

const SUPPLIERS_DIR = [
  { id: 's1', code: 'SUP-YGY-01', name: 'UMKM Bu Sari', category: 'Bakpia & Oleh-Oleh', share: '80% / 20%', status: 'Aktif' },
  { id: 's2', code: 'SUP-YGY-02', name: 'Pak Harjo', category: 'Geplak & Camilan', share: '78% / 22%', status: 'Aktif' },
  { id: 's3', code: 'SUP-YGY-03', name: 'Dapur Merapi', category: 'Wedang & Minuman', share: '75% / 25%', status: 'Undangan Terkirim' },
];

const SHIPMENTS_TRACE = {
  'KNS-2026-041': {
    product: 'Bakpia Kacang Hijau (25 kotak)',
    steps: ['Diantar ke Toko (08:15)', 'Scan QR Pemasok SUP-YGY-01', 'Batch BCH-094 & BCH-102 Aktif FEFO', '14 kotak terjual — Siap Bagi Hasil'],
  },
  'KNS-2026-038': {
    product: 'Bakpia Cokelat (30 kotak)',
    steps: ['Diantar ke Toko (Kemarin)', 'Scan QR Pemasok SUP-YGY-01', 'Batch BCH-110 Aktif', '8 kotak terjual — Pantau Stok'],
  },
  'KNS-2026-036': {
    product: 'Bakpia Kacang Hijau (45 kotak)',
    steps: ['Diantar ke Toko (01 Des)', 'Scan QR Pemasok SUP-YGY-01', '45/45 kotak terjual habis', 'Settlement STL-2026-11 Lunas'],
  },
};

const CATALOG = [
  { id: 'bakpia-kh', name: 'Bakpia Kacang Hijau', price: 38000, type: 'Konsinyasi', supplier: 'UMKM Bu Sari', fefo: '2 hr', stock: 18 },
  { id: 'taichan-pk', name: 'Paket Sate Taichan', price: 25000, type: 'Kuliner', supplier: 'Dapur Internal', fefo: '2 hr', stock: 34 },
  { id: 'geplak-bt', name: 'Geplak Bantul Asli', price: 28000, type: 'Konsinyasi', supplier: 'Pak Harjo', fefo: '5 hr', stock: 14 },
  { id: 'keripik-tp', name: 'Keripik Tempe Sagu', price: 22000, type: 'Toko', supplier: 'Stok Toko', fefo: '30 hr', stock: 26 },
  { id: 'wedang-uw', name: 'Wedang Uwuh Imogiri', price: 18000, type: 'Konsinyasi', supplier: 'Dapur Merapi', fefo: '90 hr', stock: 40 },
  { id: 'kopi-mrp', name: 'Kopi Susu / Merapi', price: 24000, type: 'Kuliner', supplier: 'Stok Toko', fefo: '7 hr', stock: 22 },
];

const VOICE_PRESETS = [
  {
    text: '“Dua paket sate taichan sama satu bakpia kacang hijau.” (Bahasa Indonesia)',
    items: [
      { id: 'taichan-pk', qty: 2 },
      { id: 'bakpia-kh', qty: 1 },
    ],
  },
  {
    text: '“Bakpia loro, geplak telu, karo kopi susu siji ya.” (Bahasa Jawa)',
    items: [
      { id: 'bakpia-kh', qty: 2 },
      { id: 'geplak-bt', qty: 3 },
      { id: 'kopi-mrp', qty: 1 },
    ],
  },
  {
    text: '“Tiga keripik tempe sama dua wedang uwuh Imogiri.” (Bahasa Indonesia)',
    items: [
      { id: 'keripik-tp', qty: 3 },
      { id: 'wedang-uw', qty: 2 },
    ],
  },
];

const CONSIGNMENTS = [
  { id: 'c1', supplier: 'UMKM Bu Sari', product: 'Bakpia Kacang Hijau', price: 38000, share: 80, units: 25, code: 'KNS-2026-041', status: 'Menunggu QR' },
  { id: 'c2', supplier: 'Pak Harjo', product: 'Geplak Bantul Asli', price: 28000, share: 78, units: 20, code: 'KNS-2026-042', status: 'Terverifikasi' },
  { id: 'c3', supplier: 'Dapur Merapi', product: 'Wedang Uwuh Imogiri', price: 18000, share: 75, units: 40, code: 'KNS-2026-043', status: 'Menunggu QR' },
];

const REPORT_DATA = {
  daily: {
    label: 'Harian (Contoh)',
    gross: 1940000,
    net: 1860000,
    cogs: 820000,
    grossProfit: 1040000,
    opex: 340000,
    netProfit: 700000,
    qrisPct: 64,
    consignSales: 980000,
    supplierRight: 774000,
    storeComm: 206000,
    activeSuppliers: 6,
  },
  weekly: {
    label: 'Mingguan (Contoh)',
    gross: 13850000,
    net: 13220000,
    cogs: 5910000,
    grossProfit: 7310000,
    opex: 2280000,
    netProfit: 5030000,
    qrisPct: 68,
    consignSales: 7140000,
    supplierRight: 5640000,
    storeComm: 1500000,
    activeSuppliers: 11,
  },
  monthly: {
    label: 'Bulanan (Contoh)',
    gross: 56400000,
    net: 53900000,
    cogs: 24100000,
    grossProfit: 29800000,
    opex: 9600000,
    netProfit: 20200000,
    qrisPct: 71,
    consignSales: 29600000,
    supplierRight: 23380000,
    storeComm: 6220000,
    activeSuppliers: 15,
  },
};

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatRp(amount) {
  return 'Rp ' + Math.round(amount).toLocaleString('id-ID');
}

function formatCompactRp(amount) {
  const abs = Math.abs(amount);
  const trim = (s) => (s.includes('.') ? s.replace(/\.?0+$/, '') : s);
  if (abs >= 1_000_000) return `Rp ${trim((amount / 1_000_000).toFixed(1))} jt`;
  if (abs >= 1_000) return `Rp ${trim((amount / 1_000).toFixed(0))} rb`;
  return `Rp ${amount}`;
}

function renderMiniQrSvg(seed = 1, size = 112) {
  const cells = 11;
  const step = size / cells;
  let rects = '';
  for (let r = 0; r < cells; r += 1) {
    for (let c = 0; c < cells; c += 1) {
      const inTL = r < 3 && c < 3;
      const inTR = r < 3 && c >= cells - 3;
      const inBL = r >= cells - 3 && c < 3;
      const isFinder = inTL || inTR || inBL;
      const fill = isFinder || ((r * 7 + c * 13 + seed * 5) % 3 === 0);
      if (fill) {
        const color = isFinder ? '#253042' : (r === 5 && c === 5 ? '#f08f5c' : '#39455b');
        rects += `<rect x="${(c * step + 0.8).toFixed(1)}" y="${(r * step + 0.8).toFixed(1)}" width="${(step - 1.6).toFixed(1)}" height="${(step - 1.6).toFixed(1)}" rx="1.6" fill="${color}"/>`;
      }
    }
  }
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true">${rects}</svg>`;
}

export function initLaptopShowcase() {
  const section = document.getElementById('try-kulakan');
  if (!section || section.dataset.initialized) return;
  section.dataset.initialized = 'true';

  const stageWrap = section.querySelector('#laptop-stage-wrap');
  const scene = section.querySelector('#laptop-scene');
  const rig = section.querySelector('#laptop-rig');
  const glareEl = section.querySelector('#laptop-glare');
  const shadowEl = section.querySelector('#laptop-shadow');
  const appShell = section.querySelector('#laptop-app-shell');
  const viewport = section.querySelector('#kapp-viewport');
  const topTitle = section.querySelector('#kapp-top-title');
  const topSub = section.querySelector('#kapp-top-sub');
  const urlHostEl = section.querySelector('#laptop-url-host');
  const urlRouteEl = section.querySelector('#laptop-url-route');
  const liveLinkEl = section.querySelector('#laptop-live-link');
  const backBtn = section.querySelector('#laptop-back-btn');
  const fwdBtn = section.querySelector('#laptop-fwd-btn');
  const screenThemeBtn = section.querySelector('#laptop-screen-theme-btn');
  const expandBtn = section.querySelector('#laptop-expand-btn');
  const expandedCloseBtn = section.querySelector('#laptop-expanded-close');
  const angleSlider = section.querySelector('#laptop-angle-slider');
  const angleReadout = section.querySelector('#laptop-angle-readout');
  const modeBtns = Array.from(section.querySelectorAll('[data-laptop-mode]'));
  const roleSwitchBtns = Array.from(section.querySelectorAll('[data-try-workspace]'));
  const navBtns = Array.from(section.querySelectorAll('[data-kapp-route]'));
  const dockCards = Array.from(section.querySelectorAll('[data-dock-route]'));
  const toastEl = section.querySelector('#kapp-toast');
  const modalRoot = section.querySelector('#kapp-modal-root');

  // URL Configurator popover elements
  const urlPopover = section.querySelector('#try-url-popover');
  const urlTriggers = Array.from(section.querySelectorAll('[data-toggle-url-config]'));
  const urlCloseBtn = section.querySelector('#try-url-close');
  const urlForm = section.querySelector('#try-url-form');
  const urlInput = section.querySelector('#try-url-input');
  const urlResetBtn = section.querySelector('#try-url-reset');
  const urlStatus = section.querySelector('#try-url-status');

  if (!rig || !viewport || !appShell) return;

  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const finePointer = window.matchMedia('(pointer: fine)').matches;

  const state = {
    route: '/dashboard',
    history: ['/dashboard'],
    historyIndex: 0,
    mode: prefersReduced ? 'focus' : 'interactive',
    manualYaw: prefersReduced ? 0 : -5,
    screenTheme: document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light',
    // Dashboard & Settings state
    dashPeriod: 'today',
    productSearch: '',
    productFilter: 'all',
    edThresholdDays: 3,
    selectedShipment: 'KNS-2026-041',
    // POS live state
    paidCount: 18,
    paidRevenue: 1860000,
    pendingQris: 1,
    search: '',
    cart: [
      { id: 'taichan-pk', qty: 2 },
      { id: 'bakpia-kh', qty: 1 },
    ],
    payMethod: 'qris',
    voiceRecording: false,
    voicePresetIdx: 0,
    lastTranscript: '',
    // Consignment state
    selectedConsignId: 'c1',
    consignUnitsSold: 14,
    approvedConsign: new Set(['c2']),
    // Inventory FEFO & Kitchen state
    invFilter: 'all',
    invView: 'fefo',
    batches: [
      { code: 'BCH-091', name: 'Ayam Fillet Segar', days: 1, qty: 6, status: 'critical' },
      { code: 'BCH-094', name: 'Bakpia Kacang Hijau', days: 2, qty: 8, status: 'critical' },
      { code: 'BCH-097', name: 'Susu UHT Barista', days: 4, qty: 10, status: 'critical' },
      { code: 'BCH-102', name: 'Bakpia Kacang Hijau', days: 6, qty: 14, status: 'warn' },
      { code: 'BCH-108', name: 'Sambal Taichan', days: 12, qty: 18, status: 'safe' },
      { code: 'BCH-112', name: 'Kemasan Box & Cup', days: 90, qty: 120, status: 'safe' },
    ],
    // OCR state
    ocrStep: 1,
    ocrScanning: false,
    ocrApproved: false,
    // Reports state
    reportPeriod: 'monthly',
    // Supplier portal sub-tab state
    supplierTab: 'ringkasan',
    // Login role state
    loginRole: 'Mitra UMKM (Owner)',
  };

  let toastTimer = null;
  let voiceTimer = null;
  let ocrTimer = null;

  function showToast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toastEl.classList.remove('show');
    }, 2600);
  }

  // Frame-rate independent continuous exponential spring loop (60–240Hz smooth)
  const spring = {
    cur: { rx: prefersReduced ? 0 : 4.5, ry: prefersReduced ? 0 : -6, rz: 0, fy: 0, gx: -10, gy: -12 },
    tgt: { rx: prefersReduced ? 0 : 4.5, ry: prefersReduced ? 0 : -6, rz: 0, gx: -10, gy: -12 },
    speed: 4.8,
    pointerActive: false,
    isVisible: true,
    rafId: null,
    lastNow: 0,
    phase: 0,
  };

  function writeGpuTransforms() {
    const { rx, ry, rz, fy, gx, gy } = spring.cur;
    rig.style.transform = `translate3d(0, ${fy.toFixed(2)}px, 0) rotateX(${rx.toFixed(3)}deg) rotateY(${ry.toFixed(3)}deg) rotateZ(${rz.toFixed(3)}deg)`;
    if (glareEl) {
      glareEl.style.transform = `translate3d(${gx.toFixed(2)}%, ${gy.toFixed(2)}%, 0)`;
    }
    if (shadowEl) {
      const sx = Math.max(0.88, 1 - Math.abs(ry) * 0.004 - Math.max(0, -fy) * 0.006);
      shadowEl.style.transform = `translate3d(${(-ry * 1.65).toFixed(2)}px, 0, 0) scaleX(${sx.toFixed(4)})`;
    }
  }

  function stepSpring(now) {
    if (document.hidden || !spring.isVisible || !document.body.contains(rig)) {
      spring.rafId = null;
      spring.lastNow = 0;
      return;
    }

    const dt = spring.lastNow ? Math.min(Math.max((now - spring.lastNow) / 1000, 0.001), 0.05) : 0.0167;
    spring.lastNow = now;
    spring.phase += dt;

    const expanded = Boolean(stageWrap?.classList.contains('is-expanded'));
    const floatEnabled =
      !prefersReduced &&
      !expanded &&
      !spring.pointerActive &&
      (state.mode === 'interactive' || state.mode === 'studio');

    const breathRx = floatEnabled ? Math.cos(spring.phase * 0.85) * 0.45 : 0;
    const breathRy = floatEnabled ? Math.sin(spring.phase * 0.68) * 0.95 : 0;
    const breathFy = floatEnabled ? Math.sin(spring.phase * 1.05) * 3.2 : 0;

    const goalRx = expanded || prefersReduced ? 0 : spring.tgt.rx + breathRx;
    const goalRy = expanded || prefersReduced ? 0 : spring.tgt.ry + breathRy;
    const goalRz = expanded || prefersReduced ? 0 : spring.tgt.rz;
    const goalFy = breathFy;
    const goalGx = expanded || prefersReduced ? 0 : spring.tgt.gx;
    const goalGy = expanded || prefersReduced ? -12 : spring.tgt.gy;

    const k = 1 - Math.exp(-spring.speed * dt);
    spring.cur.rx += (goalRx - spring.cur.rx) * k;
    spring.cur.ry += (goalRy - spring.cur.ry) * k;
    spring.cur.rz += (goalRz - spring.cur.rz) * k;
    spring.cur.fy += (goalFy - spring.cur.fy) * k;
    spring.cur.gx += (goalGx - spring.cur.gx) * k;
    spring.cur.gy += (goalGy - spring.cur.gy) * k;

    writeGpuTransforms();

    const settled =
      !floatEnabled &&
      Math.abs(goalRx - spring.cur.rx) < 0.008 &&
      Math.abs(goalRy - spring.cur.ry) < 0.008 &&
      Math.abs(goalRz - spring.cur.rz) < 0.008 &&
      Math.abs(goalFy - spring.cur.fy) < 0.02 &&
      Math.abs(goalGx - spring.cur.gx) < 0.04 &&
      Math.abs(goalGy - spring.cur.gy) < 0.04;

    if (settled) {
      spring.cur.rx = goalRx;
      spring.cur.ry = goalRy;
      spring.cur.rz = goalRz;
      spring.cur.fy = goalFy;
      spring.cur.gx = goalGx;
      spring.cur.gy = goalGy;
      writeGpuTransforms();
      spring.rafId = null;
      spring.lastNow = 0;
      return;
    }

    spring.rafId = window.requestAnimationFrame(stepSpring);
  }

  function wakeSpring() {
    if (prefersReduced) {
      spring.cur = { rx: 0, ry: 0, rz: 0, fy: 0, gx: 0, gy: -14 };
      writeGpuTransforms();
      return;
    }
    if (spring.rafId === null && spring.isVisible && !document.hidden) {
      spring.lastNow = 0;
      spring.rafId = window.requestAnimationFrame(stepSpring);
    }
  }

  function setRigTarget(rx, ry, rz = 0, glareTx = -10, glareTy = -12, speed = 4.8) {
    spring.tgt.rx = rx;
    spring.tgt.ry = ry;
    spring.tgt.rz = rz;
    spring.tgt.gx = glareTx;
    spring.tgt.gy = glareTy;
    spring.speed = speed;
    wakeSpring();
  }

  function applyModePreset(mode) {
    state.mode = mode;
    spring.pointerActive = false;
    modeBtns.forEach((b) => {
      const isActive = b.dataset.laptopMode === mode;
      b.classList.toggle('active', isActive);
      b.setAttribute('aria-pressed', String(isActive));
    });

    if (prefersReduced || mode === 'focus') {
      state.manualYaw = 0;
      setRigTarget(0, 0, 0, 0, -14, 5.4);
    } else if (mode === 'studio') {
      state.manualYaw = -13;
      setRigTarget(7.5, -13, 0.65, -16, -15, 4.4);
    } else {
      state.manualYaw = -6;
      setRigTarget(4.2, -6, 0, -10, -12, 4.4);
    }

    if (angleSlider) angleSlider.value = String(state.manualYaw);
    if (angleReadout) angleReadout.textContent = `${state.manualYaw}°`;
  }

  function syncUrlChrome() {
    const baseUrl = getAppBaseUrl();
    const host = formatAppHost(baseUrl);
    if (urlHostEl) urlHostEl.textContent = host;
    if (urlRouteEl) urlRouteEl.textContent = state.route;
    if (liveLinkEl) {
      liveLinkEl.setAttribute('href', buildAppUrl(state.route));
      liveLinkEl.setAttribute('title', `Buka ${buildAppUrl(state.route)} di tab baru`);
    }
    if (backBtn) backBtn.disabled = state.historyIndex <= 0;
    if (fwdBtn) fwdBtn.disabled = state.historyIndex >= state.history.length - 1;
  }

  function syncScreenTheme() {
    appShell.setAttribute('data-screen-theme', state.screenTheme);
    if (screenThemeBtn) {
      const isDark = state.screenTheme === 'dark';
      screenThemeBtn.setAttribute(
        'title',
        isDark ? 'Ganti layar laptop ke mode terang' : 'Ganti layar laptop ke mode gelap'
      );
      screenThemeBtn.innerHTML = isDark
        ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/></svg>'
        : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
    }
  }

  function navigate(route, pushHistory = true) {
    if (!ROUTES[route]) return;
    state.route = route;
    if (pushHistory && state.history[state.historyIndex] !== route) {
      state.history = state.history.slice(0, state.historyIndex + 1);
      state.history.push(route);
      state.historyIndex = state.history.length - 1;
    }

    const meta = ROUTES[route];
    if (topTitle) topTitle.textContent = meta.title;
    if (topSub) topSub.textContent = meta.subtitle;

    const isSupplier = route === '/supplier-portal';
    appShell.classList.toggle('is-supplier-mode', isSupplier);

    navBtns.forEach((btn) => {
      const active = btn.dataset.kappRoute === route;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-current', active ? 'page' : 'false');
    });

    dockCards.forEach((card) => {
      card.classList.toggle('active', card.dataset.dockRoute === route);
    });

    roleSwitchBtns.forEach((btn) => {
      const active =
        (isSupplier && btn.dataset.tryWorkspace === 'supplier') ||
        (!isSupplier && btn.dataset.tryWorkspace === 'umkm');
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    });

    closeQrisModal();
    syncUrlChrome();
    renderActiveScreen();
    if (!prefersReduced && typeof viewport.animate === 'function') {
      viewport.animate(
        [
          { opacity: 0.35, transform: 'translate3d(0, 5px, 0)' },
          { opacity: 1, transform: 'translate3d(0, 0, 0)' },
        ],
        { duration: 240, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
      );
    }
  }

  function getCatalogHtml() {
    const q = state.search.trim().toLowerCase();
    const list = q
      ? CATALOG.filter(
          (p) => p.name.toLowerCase().includes(q) || p.type.toLowerCase().includes(q)
        )
      : CATALOG;

    if (!list.length) {
      return `
        <div class="kapp-empty" style="grid-column:1/-1;">
          <strong>Produk tidak ditemukan</strong>
          Coba kata kunci lain seperti &ldquo;bakpia&rdquo;, &ldquo;geplak&rdquo;, atau &ldquo;kopi&rdquo;.
        </div>
      `;
    }

    return list
      .map(
        (p) => `
          <button type="button" class="kapp-prod-item" data-pos-add="${p.id}">
            <div>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:0.25rem;margin-bottom:0.2rem;">
                <span class="kapp-pill ${p.type === 'Konsinyasi' ? 'kapp-pill--coral' : ''}">${p.type}</span>
                <span style="font-size:0.55rem;color:var(--kapp-muted);">FEFO ${p.fefo}</span>
              </div>
              <strong>${escapeHtml(p.name)}</strong>
            </div>
            <div class="kapp-prod-foot">
              <span>${formatRp(p.price)}</span>
              <span class="kapp-prod-add" aria-hidden="true">+</span>
            </div>
          </button>
        `
      )
      .join('');
  }

  function calcCartTotal() {
    return state.cart.reduce((sum, item) => {
      const prod = CATALOG.find((p) => p.id === item.id);
      return sum + (prod ? prod.price * item.qty : 0);
    }, 0);
  }

  function renderPosScreen() {
    const total = calcCartTotal();
    const cartHtml = state.cart.length
      ? `
        <div class="kapp-cart-list">
          ${state.cart
            .map((line) => {
              const p = CATALOG.find((x) => x.id === line.id);
              if (!p) return '';
              return `
                <div class="kapp-cart-row">
                  <div class="kapp-cart-name">
                    <strong>${escapeHtml(p.name)}</strong>
                    <small>${formatRp(p.price)} &times; ${line.qty}</small>
                  </div>
                  <div class="kapp-qty">
                    <button type="button" data-pos-dec="${p.id}" aria-label="Kurangi ${escapeHtml(p.name)}">&minus;</button>
                    <span>${line.qty}</span>
                    <button type="button" data-pos-inc="${p.id}" aria-label="Tambah ${escapeHtml(p.name)}">+</button>
                  </div>
                </div>
              `;
            })
            .join('')}
        </div>
        <div class="kapp-cart-total">
          <span>Total Katalog</span>
          <strong>${formatRp(total)}</strong>
        </div>
        <div class="kapp-pay-tabs">
          <button type="button" class="kapp-btn kapp-btn--chip ${state.payMethod === 'cash' ? 'active' : ''}" data-pos-pay="cash">Tunai</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.payMethod === 'qris' ? 'active' : ''}" data-pos-pay="qris">Dynamic QRIS</button>
        </div>
        <button type="button" class="kapp-btn kapp-btn--primary" id="kapp-checkout-btn" style="width:100%;">
          ${state.payMethod === 'qris' ? 'Buat QRIS &amp; Checkout' : 'Selesaikan Bayar Tunai'}
        </button>
      `
      : `
        <div class="kapp-empty">
          <strong>Keranjang masih kosong</strong>
          Klik &ldquo;Mulai Rekam&rdquo; untuk perintah suara atau pilih produk di sebelah kiri.
        </div>
      `;

    viewport.innerHTML = `
      <div class="kapp-grid-3">
        <div class="kapp-card">
          <div class="kapp-kpi">
            <small>Transaksi Lunas Hari Ini</small>
            <strong>${state.paidCount} transaksi</strong>
            <span>Diterima: ${formatRp(state.paidRevenue)}</span>
          </div>
        </div>
        <div class="kapp-card kapp-card--coral">
          <div class="kapp-kpi">
            <small>Menunggu Pembayaran QRIS</small>
            <strong>${state.pendingQris} order</strong>
            <span>Stok belum dipotong sebelum lunas</span>
          </div>
        </div>
        <div class="kapp-card">
          <div class="kapp-kpi">
            <small>Perlu Rekonsiliasi / Gagal</small>
            <strong>0</strong>
            <span>Status langsung dari payment gateway</span>
          </div>
        </div>
      </div>

      <div class="kapp-pos-layout">
        <div style="display:flex;flex-direction:column;gap:0.55rem;min-width:0;">
          <div class="kapp-card kapp-card--dark kapp-voice-banner">
            <div class="kapp-voice-copy">
              <span class="kapp-pill" style="background:#f08f5c;color:#2a160b;border-color:#f08f5c;">
                Kasir Suara Bahasa Indonesia
              </span>
              <strong>Rekam Pesanan Pelanggan</strong>
              <p>Coba klik tombol untuk simulasi parsing suara ke keranjang.</p>
              ${state.lastTranscript ? `<div class="kapp-voice-transcript">${escapeHtml(state.lastTranscript)}</div>` : ''}
            </div>
            <button type="button" class="kapp-btn kapp-btn--primary" id="kapp-voice-btn" ${state.voiceRecording ? 'disabled' : ''}>
              ${
                state.voiceRecording
                  ? '<span class="kapp-wave" aria-hidden="true"><span></span><span></span><span></span><span></span></span> Mendengarkan...'
                  : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg> Mulai Rekam'
              }
            </button>
          </div>

          <div class="kapp-card">
            <div class="kapp-card-head">
              <div>
                <h4>Katalog Produk Aktif (Input Manual)</h4>
                <p class="kapp-card-sub">Harga mengikuti katalog resmi backend.</p>
              </div>
              <input
                type="search"
                id="kapp-pos-search"
                class="kapp-search"
                value="${escapeHtml(state.search)}"
                placeholder="Cari produk..."
                aria-label="Cari produk katalog simulasi"
              />
            </div>
            <div class="kapp-prod-grid" id="kapp-prod-grid">
              ${getCatalogHtml()}
            </div>
          </div>
        </div>

        <div class="kapp-card">
          <div class="kapp-card-head">
            <div>
              <h4>Keranjang Belanja</h4>
              <p class="kapp-card-sub">Periksa kuantitas sebelum checkout.</p>
            </div>
            ${
              state.cart.length
                ? '<button type="button" class="kapp-btn kapp-btn--chip" id="kapp-clear-cart">Kosongkan</button>'
                : ''
            }
          </div>
          ${cartHtml}
        </div>
      </div>
    `;
  }

  function renderDashboardScreen() {
    const critCount = state.batches.filter((b) => b.days <= 4 && b.qty > 0).length;
    const activeUnits = state.batches.reduce((sum, b) => sum + b.qty, 0);
    const pendingOcr = state.ocrApproved ? 0 : 1;
    const periodLabel =
      state.dashPeriod === 'yesterday'
        ? '2026-12-09'
        : state.dashPeriod === '7d'
          ? '7 Hari Terakhir'
          : state.dashPeriod === 'month'
            ? 'Desember 2026'
            : '2026-12-10';

    viewport.innerHTML = `
      <div class="kapp-page-head">
        <div>
          <div class="kapp-breadcrumb">Kulakan &rsaquo; Dashboard</div>
          <div class="kapp-page-title-row">
            <h3>Dashboard Operasional</h3>
            <span class="kapp-pill">OCR: Siap</span>
          </div>
          <p class="kapp-page-sub">Periode ${periodLabel}</p>
        </div>
        <div style="display:flex;gap:0.24rem;flex-wrap:wrap;align-items:center;">
          <button type="button" class="kapp-btn kapp-btn--navy kapp-btn--chip" data-jump-route="/ocr">Catat Pembelian</button>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/inventory">Periksa Peringatan</button>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/guide">Panduan</button>
        </div>
      </div>

      <div class="kapp-period-bar">
        <div class="kapp-period-group" role="group" aria-label="Pilih periode dashboard">
          <button type="button" class="kapp-btn kapp-btn--chip ${state.dashPeriod === 'today' ? 'active' : ''}" data-dash-period="today">Hari Ini</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.dashPeriod === 'yesterday' ? 'active' : ''}" data-dash-period="yesterday">Kemarin</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.dashPeriod === '7d' ? 'active' : ''}" data-dash-period="7d">7 Hari</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.dashPeriod === 'month' ? 'active' : ''}" data-dash-period="month">Bulan Ini</button>
        </div>
        <div class="kapp-quick-group">
          <span class="kapp-quick-label">AKSES CEPAT</span>
          <button type="button" class="kapp-btn kapp-btn--chip" style="border-color:var(--kapp-coral-border);" data-jump-route="/ocr">Scan Nota</button>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/inventory">Stok &amp; Batch</button>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/suppliers">Pemasok</button>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/consignment">Konsinyasi</button>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/pos">Kasir POS</button>
        </div>
      </div>

      <div class="kapp-card">
        <div class="kapp-card-head" style="flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:0.38rem;flex-wrap:wrap;">
            <h4>Prioritas Hari Ini</h4>
            <span class="kapp-pill ${critCount > 0 ? 'kapp-pill--coral' : 'kapp-pill--green'}">
              ${critCount > 0 ? `${critCount} Perlu Aksi` : 'Terkendali'}
            </span>
          </div>
          <div style="display:flex;gap:0.25rem;flex-wrap:wrap;">
            <button type="button" class="kapp-btn kapp-btn--chip" id="kapp-daily-summary-btn">Ringkasan Harian</button>
            <button type="button" class="kapp-btn kapp-btn--navy kapp-btn--chip" data-open-procurement>Buka Belanja Besok &#8599;</button>
          </div>
        </div>
        <div class="kapp-grid-3">
          <div class="kapp-priority-tile" data-jump-route="/inventory">
            <div class="kapp-prio-head">
              <span class="kapp-prio-icon kapp-prio-icon--amber" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/></svg></span>
              <strong>Pakai Dulu</strong>
              <span class="kapp-prio-count">${critCount}</span>
            </div>
            <span class="kapp-prio-desc">Ayam Fillet (1 hr) &amp; Bakpia BCH-094 (2 hr) mendekati batas simpan.</span>
          </div>
          <div class="kapp-priority-tile" data-open-procurement>
            <div class="kapp-prio-head">
              <span class="kapp-prio-icon kapp-prio-icon--slate" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="20" r="1.2"/><circle cx="19" cy="20" r="1.2"/><path d="M2 3h3l2.4 11.4a2 2 0 0 0 2 1.6h8.9a2 2 0 0 0 2-1.5L22 7H6"/></svg></span>
              <strong>Beli Dulu (Besok)</strong>
              <span class="kapp-prio-count">2</span>
            </div>
            <span class="kapp-prio-desc">Susu UHT &amp; Box Kemasan mendekati batas minimum besok.</span>
          </div>
          <div class="kapp-priority-tile" data-jump-route="/suppliers">
            <div class="kapp-prio-head">
              <span class="kapp-prio-icon kapp-prio-icon--red" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg></span>
              <strong>Harga Naik</strong>
              <span class="kapp-prio-count">1</span>
            </div>
            <span class="kapp-prio-desc">Minyak Goreng dari Pemasok A naik +6,5% vs nota sebelumnya.</span>
          </div>
        </div>
      </div>

      <div class="kapp-grid-4">
        <div class="kapp-card">
          <div class="kapp-kpi">
            <div class="kapp-kpi-top">
              <small>Stok Layak Jual</small>
              <span class="kapp-kpi-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg></span>
            </div>
            <strong>${activeUnits}<em>unit</em></strong>
            <span>Toko 148 &bull; Titipan 28</span>
          </div>
        </div>
        <div class="kapp-card">
          <div class="kapp-kpi">
            <div class="kapp-kpi-top">
              <small>Pantauan Kedaluwarsa</small>
              <span class="kapp-kpi-icon kapp-kpi-icon--coral" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9.5"/><polyline points="12 7 12 12 15.5 14"/></svg></span>
            </div>
            <strong>${critCount}<em>dekat ED</em></strong>
            <span>Perlu cek: ${critCount} &bull; Lewat: 0</span>
          </div>
        </div>
        <div class="kapp-card">
          <div class="kapp-kpi">
            <div class="kapp-kpi-top">
              <small>Nota Perlu Diperiksa</small>
              <span class="kapp-kpi-icon kapp-kpi-icon--coral" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg></span>
            </div>
            <strong>${pendingOcr}<em>nota</em></strong>
            <span>Verifikasi HITL &bull; ${state.paidCount} trx</span>
          </div>
        </div>
        <div class="kapp-card">
          <div class="kapp-kpi">
            <div class="kapp-kpi-top">
              <small>Peringatan Aktif</small>
              <span class="kapp-kpi-icon kapp-kpi-icon--green" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg></span>
            </div>
            <strong>${critCount + pendingOcr}</strong>
            <span>${critCount} kritis &bull; Omzet ${formatCompactRp(state.paidRevenue)}</span>
          </div>
        </div>
      </div>

      <div class="kapp-card">
        <div class="kapp-card-head">
          <div>
            <h4>Antrean Batch FEFO Terdekat</h4>
            <p class="kapp-card-sub">Otomatis terurut dari sisa masa simpan paling pendek.</p>
          </div>
          <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/reports">Laporan BI &rarr;</button>
        </div>
        <div class="kapp-table-wrap">
          <table class="kapp-table">
            <thead><tr><th>Batch</th><th>Produk / Bahan</th><th>Sisa</th><th>Status</th></tr></thead>
            <tbody>
              ${state.batches
                .slice(0, 3)
                .map(
                  (b) => `
                  <tr>
                    <td class="kapp-mono"><strong>${b.code}</strong></td>
                    <td>${escapeHtml(b.name)}</td>
                    <td class="kapp-mono">${b.qty} unit</td>
                    <td><span class="kapp-pill kapp-pill--red">${b.days} hari lagi</span></td>
                  </tr>
                `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderConsignmentScreen() {
    const active = CONSIGNMENTS.find((c) => c.id === state.selectedConsignId) || CONSIGNMENTS[0];
    const isApproved = state.approvedConsign.has(active.id);
    const sold = Math.min(state.consignUnitsSold, active.units);
    const gross = sold * active.price;
    const supplierShare = Math.round(gross * (active.share / 100));
    const storeShare = gross - supplierShare;

    viewport.innerHTML = `
      <div class="kapp-card">
        <div class="kapp-card-head">
          <div>
            <h4>Pilih Antrean Titipan Pemasok UMKM</h4>
            <p class="kapp-card-sub">QR Pemasok khusus untuk serah terima &amp; verifikasi stok (bukan QRIS pembayaran).</p>
          </div>
          <span class="kapp-pill ${isApproved ? 'kapp-pill--green' : 'kapp-pill--coral'}">
            ${isApproved ? 'Terverifikasi' : 'Menunggu Scan QR'}
          </span>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:0.35rem;">
          ${CONSIGNMENTS.map(
            (c) => `
            <button type="button" class="kapp-btn kapp-btn--chip ${c.id === active.id ? 'active' : ''}" data-consign-id="${c.id}">
              ${escapeHtml(c.supplier)} &bull; ${c.code}
            </button>
          `
          ).join('')}
        </div>
      </div>

      <div class="kapp-grid-2">
        <div class="kapp-card" style="align-items:center;text-align:center;">
          <span class="kapp-pill">QR Identitas Titipan</span>
          <div class="kapp-qr-box">${renderMiniQrSvg(active.id.charCodeAt(1), 104)}</div>
          <strong style="font-size:0.78rem;">${escapeHtml(active.product)}</strong>
          <p class="kapp-card-sub">${escapeHtml(active.supplier)} &bull; ${active.units} unit dititipkan (${formatRp(active.price)}/unit)</p>
          <button type="button" class="kapp-btn ${isApproved ? 'kapp-btn--navy' : 'kapp-btn--primary'}" id="kapp-consign-approve">
            ${isApproved ? '&#10003; Penerimaan Disetujui' : 'Simulasikan Verifikasi QR'}
          </button>
        </div>

        <div class="kapp-card kapp-card--coral">
          <div class="kapp-card-head">
            <div>
              <h4>Kalkulator Bagi Hasil Transparan</h4>
              <p class="kapp-card-sub">Skema ${active.share}% pemasok / ${100 - active.share}% komisi toko</p>
            </div>
          </div>
          <label style="font-size:0.62rem;font-weight:700;display:flex;justify-content:space-between;">
            <span>Simulasi unit terjual:</span>
            <span class="kapp-mono">${sold} / ${active.units} unit</span>
          </label>
          <input type="range" id="kapp-consign-slider" min="0" max="${active.units}" value="${sold}" style="width:100%;accent-color:#f08f5c;" />
          <div class="kapp-grid-2" style="gap:0.4rem;margin-top:0.2rem;">
            <div class="kapp-mini-stat"><small>Total Penjualan</small><strong>${formatRp(gross)}</strong></div>
            <div class="kapp-mini-stat"><small>Hak Pemasok (${active.share}%)</small><strong style="color:var(--kapp-green);">${formatRp(supplierShare)}</strong></div>
            <div class="kapp-mini-stat"><small>Komisi Toko (${100 - active.share}%)</small><strong>${formatRp(storeShare)}</strong></div>
            <div class="kapp-mini-stat"><small>Sisa Retur / Stok</small><strong>${active.units - sold} unit</strong></div>
          </div>
        </div>
      </div>
    `;
  }

  function renderInventoryScreen() {
    const view = state.invView || 'fefo';
    const filtered = state.batches.filter((b) =>
      state.invFilter === 'all' ? true : b.status === state.invFilter
    );

    const viewSwitch = `
      <div style="display:flex;gap:0.28rem;flex-wrap:wrap;justify-content:space-between;align-items:center;">
        <div style="display:flex;gap:0.28rem;flex-wrap:wrap;">
          <button type="button" class="kapp-btn kapp-btn--chip ${view === 'fefo' ? 'active' : ''}" data-inv-view="fefo">Batch FEFO</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${view === 'kitchen' ? 'active' : ''}" data-inv-view="kitchen">Dapur &amp; Opname</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${view === 'procurement' ? 'active' : ''}" data-inv-view="procurement">Belanja Besok</button>
        </div>
        ${
          view === 'fefo'
            ? '<button type="button" class="kapp-btn kapp-btn--primary kapp-btn--chip" id="kapp-fefo-deduct">Potong 3 Bakpia (FEFO)</button>'
            : ''
        }
      </div>
    `;

    if (view === 'kitchen') {
      viewport.innerHTML = `
        <div class="kapp-card">${viewSwitch}</div>
        <div class="kapp-grid-3">
          <div class="kapp-card"><div class="kapp-kpi"><small>Resep (BOM)</small><strong>14 menu</strong><span>Potong bahan otomatis</span></div></div>
          <div class="kapp-card kapp-card--coral"><div class="kapp-kpi"><small>Waste Dapur</small><strong>0,4 kg</strong><span>Tercatat terpisah</span></div></div>
          <div class="kapp-card"><div class="kapp-kpi"><small>Stock Opname</small><strong>Sinkron</strong><span>Selisih 0 item</span></div></div>
        </div>
        <div class="kapp-card">
          <h4>Resep (BOM) &amp; Konsumsi Bahan</h4>
          <div class="kapp-table-wrap">
            <table class="kapp-table">
              <thead><tr><th>Menu</th><th>Bahan Utama</th><th>Takaran</th><th>Status</th></tr></thead>
              <tbody>
                <tr><td><strong>Sate Taichan</strong></td><td>Ayam Fillet + Sambal</td><td class="kapp-mono">150g + 25g</td><td><span class="kapp-pill kapp-pill--green">Aktif</span></td></tr>
                <tr><td><strong>Kopi Susu</strong></td><td>Espresso + Susu UHT</td><td class="kapp-mono">30ml + 120ml</td><td><span class="kapp-pill kapp-pill--green">Aktif</span></td></tr>
                <tr><td><strong>Roti Bakar</strong></td><td>Roti Tawar + Topping</td><td class="kapp-mono">2 lbr + 30g</td><td><span class="kapp-pill kapp-pill--coral">Cek ED</span></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      `;
      return;
    }

    if (view === 'procurement') {
      viewport.innerHTML = `
        <div class="kapp-card">${viewSwitch}</div>
        <div class="kapp-grid-2">
          <div class="kapp-card kapp-card--coral">
            <h4>Rekomendasi Belanja Besok</h4>
            <div class="kapp-table-wrap">
              <table class="kapp-table">
                <thead><tr><th>Bahan</th><th>Stok</th><th>Saran Beli</th></tr></thead>
                <tbody>
                  <tr><td>Susu UHT Barista</td><td class="kapp-mono">2 L</td><td><span class="kapp-pill kapp-pill--coral">+8 L</span></td></tr>
                  <tr><td>Box Kemasan</td><td class="kapp-mono">18 pcs</td><td><span class="kapp-pill kapp-pill--coral">+50 pcs</span></td></tr>
                </tbody>
              </table>
            </div>
          </div>
          <div class="kapp-card">
            <h4>Pantauan Kenaikan Harga</h4>
            <div class="kapp-table-wrap">
              <table class="kapp-table">
                <thead><tr><th>Bahan</th><th>Pemasok</th><th>Naik</th></tr></thead>
                <tbody>
                  <tr><td>Minyak Goreng</td><td>Pemasok A</td><td><span class="kapp-pill kapp-pill--red">+6,5%</span></td></tr>
                  <tr><td>Ayam Fillet</td><td>Pemasok B</td><td><span class="kapp-pill kapp-pill--green">Stabil</span></td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      `;
      return;
    }

    viewport.innerHTML = `
      <div class="kapp-card">
        ${viewSwitch}
        <div style="display:flex;gap:0.28rem;flex-wrap:wrap;padding-top:0.2rem;">
          <button type="button" class="kapp-btn kapp-btn--chip ${state.invFilter === 'all' ? 'active' : ''}" data-inv-filter="all">Semua</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.invFilter === 'critical' ? 'active' : ''}" data-inv-filter="critical">Kritis (&le;4 hr)</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.invFilter === 'warn' ? 'active' : ''}" data-inv-filter="warn">Perhatian</button>
          <button type="button" class="kapp-btn kapp-btn--chip ${state.invFilter === 'safe' ? 'active' : ''}" data-inv-filter="safe">Aman</button>
        </div>
      </div>

      <div class="kapp-card">
        <div class="kapp-card-head">
          <div>
            <h4>Antrean Batch FEFO (First Expired, First Out)</h4>
            <p class="kapp-card-sub">BCH-094 (2 hari) selalu dipotong sebelum BCH-102 (6 hari).</p>
          </div>
        </div>
        <div class="kapp-table-wrap">
          <table class="kapp-table">
            <thead>
              <tr><th>Batch</th><th>Produk / Bahan</th><th>Sisa Hari</th><th>Stok</th><th>Prioritas</th></tr>
            </thead>
            <tbody>
              ${filtered
                .map((b) => {
                  const pill =
                    b.qty === 0
                      ? '<span class="kapp-pill">Habis</span>'
                      : b.status === 'critical'
                        ? '<span class="kapp-pill kapp-pill--red">Pakai Dulu</span>'
                        : b.status === 'warn'
                          ? '<span class="kapp-pill kapp-pill--coral">Pantau</span>'
                          : '<span class="kapp-pill kapp-pill--green">Aman</span>';
                  return `
                    <tr>
                      <td class="kapp-mono"><strong>${b.code}</strong></td>
                      <td>${escapeHtml(b.name)}</td>
                      <td class="kapp-mono">${b.days} hr</td>
                      <td class="kapp-mono"><strong>${b.qty}</strong> unit</td>
                      <td>${pill}</td>
                    </tr>
                  `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderOcrScreen() {
    const steps = ['1. Upload Nota', '2. Scan OCR', '3. Ekstraksi Item', '4. Verifikasi'];
    const extracted = state.ocrStep >= 3;

    viewport.innerHTML = `
      <div class="kapp-card">
        <div class="kapp-card-head" style="flex-wrap:wrap;">
          <div style="display:flex;gap:0.28rem;flex-wrap:wrap;">
            ${steps
              .map(
                (label, idx) =>
                  `<span class="kapp-pill ${state.ocrStep >= idx + 1 ? 'kapp-pill--coral' : ''}">${label}</span>`
              )
              .join('')}
          </div>
          <button type="button" class="kapp-btn kapp-btn--primary" id="kapp-ocr-run" ${state.ocrScanning ? 'disabled' : ''}>
            ${state.ocrScanning ? 'Memindai Nota...' : 'Jalankan Simulasi Scan'}
          </button>
        </div>
      </div>

      <div class="kapp-grid-2">
        <div class="kapp-card">
          <h4>Dokumen Fisik Pemasok</h4>
          <div class="kapp-receipt ${state.ocrScanning ? 'is-scanning' : ''}">
            <div class="kapp-receipt-scanline"></div>
            <div><strong>NOTA TITIPAN UMKM BU SARI</strong></div>
            <div>Yogyakarta &bull; Tgl: <span class="${extracted ? 'kapp-receipt-hit' : ''}">06/12/2026</span></div>
            <div>--------------------------------</div>
            <div>1. <span class="${extracted ? 'kapp-receipt-hit' : ''}">Bakpia Kacang Hijau  20x  30.400</span></div>
            <div>2. <span class="${extracted ? 'kapp-receipt-hit' : ''}">Bakpia Cokelat       10x  31.200</span></div>
            <div>3. <span class="${extracted ? 'kapp-receipt-hit' : ''}">Kardus Kemasan       30x   1.500</span></div>
            <div>--------------------------------</div>
            <div>TOTAL: <strong class="${extracted ? 'kapp-receipt-hit' : ''}">Rp 965.000</strong></div>
          </div>
        </div>

        <div class="kapp-card">
          <div class="kapp-card-head">
            <h4>Hasil Ekstraksi Terstruktur</h4>
            ${state.ocrApproved ? '<span class="kapp-pill kapp-pill--green">Tercatat</span>' : ''}
          </div>
          ${
            extracted
              ? `
                <div class="kapp-table-wrap">
                  <table class="kapp-table">
                    <thead><tr><th>Item</th><th>Qty</th><th>Subtotal</th></tr></thead>
                    <tbody>
                      <tr><td>Bakpia Kacang Hijau</td><td class="kapp-mono">20</td><td class="kapp-mono">Rp 608.000</td></tr>
                      <tr><td>Bakpia Cokelat</td><td class="kapp-mono">10</td><td class="kapp-mono">Rp 312.000</td></tr>
                      <tr><td>Kardus Kemasan</td><td class="kapp-mono">30</td><td class="kapp-mono">Rp 45.000</td></tr>
                    </tbody>
                  </table>
                </div>
                <button type="button" class="kapp-btn kapp-btn--navy" id="kapp-ocr-approve" ${state.ocrApproved ? 'disabled' : ''}>
                  ${state.ocrApproved ? '&#10003; Disetujui ke Catatan Resmi' : 'Verifikasi &amp; Simpan Catatan'}
                </button>
              `
              : `
                <div class="kapp-empty">
                  <strong>Menunggu pemindaian OCR</strong>
                  Klik &ldquo;Jalankan Simulasi Scan&rdquo; untuk melihat ekstraksi baris nota otomatis.
                </div>
              `
          }
        </div>
      </div>
    `;
  }

  function renderReportsScreen() {
    const d = REPORT_DATA[state.reportPeriod] || REPORT_DATA.monthly;
    const cashPct = 100 - d.qrisPct;
    const circ = 2 * Math.PI * 30;
    const qrisDash = (d.qrisPct / 100) * circ;

    viewport.innerHTML = `
      <div class="kapp-card">
        <div class="kapp-card-head" style="flex-wrap:wrap;">
          <div>
            <h4>Business Intelligence &amp; Laporan Keuangan</h4>
            <p class="kapp-card-sub">Periode aktif: ${d.label} &bull; Rekapitulasi operasional manajemen</p>
          </div>
          <div style="display:flex;gap:0.28rem;">
            <button type="button" class="kapp-btn kapp-btn--chip ${state.reportPeriod === 'daily' ? 'active' : ''}" data-rep-period="daily">Harian</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${state.reportPeriod === 'weekly' ? 'active' : ''}" data-rep-period="weekly">Mingguan</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${state.reportPeriod === 'monthly' ? 'active' : ''}" data-rep-period="monthly">Bulanan</button>
          </div>
        </div>
      </div>

      <div class="kapp-grid-4">
        <div class="kapp-card"><div class="kapp-kpi"><small>Gross Sales</small><strong>${formatCompactRp(d.gross)}</strong></div></div>
        <div class="kapp-card"><div class="kapp-kpi"><small>Net Sales</small><strong>${formatCompactRp(d.net)}</strong></div></div>
        <div class="kapp-card"><div class="kapp-kpi"><small>Laba Kotor</small><strong style="color:var(--kapp-green);">${formatCompactRp(d.grossProfit)}</strong></div></div>
        <div class="kapp-card kapp-card--coral"><div class="kapp-kpi"><small>Est. Laba Bersih</small><strong>${formatCompactRp(d.netProfit)}</strong></div></div>
      </div>

      <div class="kapp-grid-2">
        <div class="kapp-card">
          <h4>Struktur Profitabilitas (Waterfall)</h4>
          <p class="kapp-card-sub">Hak pemasok dipisahkan sebelum laba kotor.</p>
          <div class="kapp-bars">
            <div class="kapp-bar-col"><span class="kapp-bar-val">${formatCompactRp(d.net)}</span><div class="kapp-bar-fill" style="height:96%;"></div><span class="kapp-bar-lbl">Net Sales</span></div>
            <div class="kapp-bar-col"><span class="kapp-bar-val">${formatCompactRp(d.cogs)}</span><div class="kapp-bar-fill kapp-bar-fill--red" style="height:${Math.round((d.cogs / d.net) * 96)}%;"></div><span class="kapp-bar-lbl">COGS</span></div>
            <div class="kapp-bar-col"><span class="kapp-bar-val">${formatCompactRp(d.grossProfit)}</span><div class="kapp-bar-fill kapp-bar-fill--green" style="height:${Math.round((d.grossProfit / d.net) * 96)}%;"></div><span class="kapp-bar-lbl">Laba Kotor</span></div>
            <div class="kapp-bar-col"><span class="kapp-bar-val">${formatCompactRp(d.opex)}</span><div class="kapp-bar-fill kapp-bar-fill--red" style="height:${Math.round((d.opex / d.net) * 96)}%;"></div><span class="kapp-bar-lbl">Beban Ops</span></div>
            <div class="kapp-bar-col"><span class="kapp-bar-val">${formatCompactRp(d.netProfit)}</span><div class="kapp-bar-fill kapp-bar-fill--coral" style="height:${Math.round((d.netProfit / d.net) * 96)}%;"></div><span class="kapp-bar-lbl">Est. Bersih</span></div>
          </div>
        </div>

        <div style="display:flex;flex-direction:column;gap:0.55rem;">
          <div class="kapp-card">
            <h4>Komposisi Pembayaran Terverifikasi</h4>
            <div class="kapp-donut-row">
              <svg width="78" height="78" viewBox="0 0 80 80" aria-hidden="true">
                <circle cx="40" cy="40" r="30" fill="none" stroke="var(--kapp-subtle)" stroke-width="11"/>
                <circle cx="40" cy="40" r="30" fill="none" stroke="#39455b" stroke-width="11" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="0" transform="rotate(-90 40 40)"/>
                <circle cx="40" cy="40" r="30" fill="none" stroke="#f08f5c" stroke-width="11" stroke-dasharray="${qrisDash.toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 40 40)"/>
                <text x="40" y="43" text-anchor="middle" font-size="11" font-weight="800" fill="var(--kapp-text)">${d.qrisPct}%</text>
              </svg>
              <div class="kapp-legend">
                <div class="kapp-legend-item"><span><span class="kapp-swatch" style="background:#f08f5c;"></span>Dynamic QRIS</span><strong class="kapp-mono">${d.qrisPct}%</strong></div>
                <div class="kapp-legend-item"><span><span class="kapp-swatch" style="background:#39455b;"></span>Tunai Kasir</span><strong class="kapp-mono">${cashPct}%</strong></div>
              </div>
            </div>
          </div>

          <div class="kapp-card kapp-card--coral">
            <h4>Ringkasan Konsinyasi UMKM</h4>
            <div class="kapp-grid-2" style="gap:0.35rem;">
              <div class="kapp-mini-stat"><small>Penjualan Konsinyasi</small><strong>${formatCompactRp(d.consignSales)}</strong></div>
              <div class="kapp-mini-stat"><small>Hak Pemasok</small><strong>${formatCompactRp(d.supplierRight)}</strong></div>
              <div class="kapp-mini-stat"><small>Komisi Toko</small><strong>${formatCompactRp(d.storeComm)}</strong></div>
              <div class="kapp-mini-stat"><small>Pemasok Aktif</small><strong>${d.activeSuppliers} UMKM</strong></div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderSupplierPortalScreen() {
    const tab = state.supplierTab || 'ringkasan';
    const trace = SHIPMENTS_TRACE[state.selectedShipment] || SHIPMENTS_TRACE['KNS-2026-041'];
    let bodyHtml = '';

    if (tab === 'produk') {
      bodyHtml = `
        <div class="kapp-card">
          <h4>Produk Saya (Katalog Titipan)</h4>
          <div class="kapp-table-wrap">
            <table class="kapp-table">
              <thead><tr><th>Produk</th><th>Harga Jual</th><th>Bagi Hasil</th><th>Stok Aktif</th></tr></thead>
              <tbody>
                <tr><td><strong>Bakpia Kacang Hijau</strong></td><td class="kapp-mono">Rp 38.000</td><td class="kapp-mono">80%</td><td class="kapp-mono">22 kotak</td></tr>
                <tr><td><strong>Bakpia Cokelat</strong></td><td class="kapp-mono">Rp 38.000</td><td class="kapp-mono">80%</td><td class="kapp-mono">22 kotak</td></tr>
                <tr><td><strong>Bakpia Keju</strong></td><td class="kapp-mono">Rp 40.000</td><td class="kapp-mono">78%</td><td class="kapp-mono">12 kotak</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (tab === 'titipan') {
      bodyHtml = `
        <div class="kapp-card">
          <h4>Riwayat Titipan &amp; Bukti Terima Digital</h4>
          <div class="kapp-table-wrap">
            <table class="kapp-table">
              <thead><tr><th>Kode</th><th>Produk</th><th>Masuk</th><th>Status</th><th>Aksi</th></tr></thead>
              <tbody>
                <tr>
                  <td class="kapp-mono"><strong>KNS-2026-041</strong></td>
                  <td>Bakpia Kacang Hijau</td>
                  <td class="kapp-mono">25 kotak</td>
                  <td><span class="kapp-pill kapp-pill--coral">Aktif Dijual</span></td>
                  <td><button type="button" class="kapp-btn kapp-btn--chip ${state.selectedShipment === 'KNS-2026-041' ? 'active' : ''}" data-ship-trace="KNS-2026-041">Lacak</button></td>
                </tr>
                <tr>
                  <td class="kapp-mono"><strong>KNS-2026-038</strong></td>
                  <td>Bakpia Cokelat</td>
                  <td class="kapp-mono">30 kotak</td>
                  <td><span class="kapp-pill kapp-pill--green">Terkonfirmasi</span></td>
                  <td><button type="button" class="kapp-btn kapp-btn--chip ${state.selectedShipment === 'KNS-2026-038' ? 'active' : ''}" data-ship-trace="KNS-2026-038">Lacak</button></td>
                </tr>
                <tr>
                  <td class="kapp-mono"><strong>KNS-2026-036</strong></td>
                  <td>Bakpia Kacang Hijau</td>
                  <td class="kapp-mono">45 kotak</td>
                  <td><span class="kapp-pill kapp-pill--green">Lunas</span></td>
                  <td><button type="button" class="kapp-btn kapp-btn--chip ${state.selectedShipment === 'KNS-2026-036' ? 'active' : ''}" data-ship-trace="KNS-2026-036">Lacak</button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="kapp-card kapp-card--coral">
          <div class="kapp-card-head">
            <h4>Jejak Kiriman &bull; <span class="kapp-mono">${escapeHtml(state.selectedShipment)}</span></h4>
            <span class="kapp-pill kapp-pill--green">Terverifikasi QR</span>
          </div>
          <p class="kapp-card-sub">${escapeHtml(trace.product)}</p>
          <div class="kapp-grid-4">
            ${trace.steps
              .map(
                (st, i) => `
                <div class="kapp-mini-stat">
                  <small>Tahap 0${i + 1}</small>
                  <strong style="font-family:var(--font-sans);font-size:0.57rem;">${escapeHtml(st)}</strong>
                </div>
              `
              )
              .join('')}
          </div>
        </div>
      `;
    } else if (tab === 'penjualan') {
      bodyHtml = `
        <div class="kapp-card">
          <div class="kapp-card-head">
            <h4>Penjualan &amp; Stok Batch FEFO</h4>
            <span class="kapp-pill kapp-pill--coral">FEFO Aktif</span>
          </div>
          <div class="kapp-table-wrap">
            <table class="kapp-table">
              <thead><tr><th>Batch</th><th>Produk</th><th>Terjual</th><th>Sisa</th><th>ED</th></tr></thead>
              <tbody>
                <tr><td class="kapp-mono"><strong>BCH-094</strong></td><td>Bakpia Kacang Hijau</td><td class="kapp-mono">17</td><td class="kapp-mono">8</td><td><span class="kapp-pill kapp-pill--red">2 hr</span></td></tr>
                <tr><td class="kapp-mono"><strong>BCH-102</strong></td><td>Bakpia Kacang Hijau</td><td class="kapp-mono">6</td><td class="kapp-mono">14</td><td><span class="kapp-pill kapp-pill--coral">6 hr</span></td></tr>
                <tr><td class="kapp-mono"><strong>BCH-110</strong></td><td>Bakpia Cokelat</td><td class="kapp-mono">8</td><td class="kapp-mono">22</td><td><span class="kapp-pill kapp-pill--green">8 hr</span></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (tab === 'bagi-hasil') {
      bodyHtml = `
        <div class="kapp-grid-2">
          <div class="kapp-card kapp-card--coral">
            <div class="kapp-kpi">
              <small>Siap Dibayar</small>
              <strong>Rp 4.316.800</strong>
              <span>80% &bull; 142 kotak terjual</span>
            </div>
          </div>
          <div class="kapp-card">
            <div class="kapp-kpi">
              <small>Sudah Dibayar</small>
              <strong style="color:var(--kapp-green);">Rp 3.840.000</strong>
              <span>Periode sebelumnya lunas</span>
            </div>
          </div>
        </div>
        <div class="kapp-card">
          <h4>Riwayat Bagi Hasil</h4>
          <div class="kapp-table-wrap">
            <table class="kapp-table">
              <thead><tr><th>Kode</th><th>Periode</th><th>Hak Pemasok</th><th>Status</th></tr></thead>
              <tbody>
                <tr><td class="kapp-mono">STL-2026-12</td><td>Des 2026</td><td class="kapp-mono">Rp 4.316.800</td><td><span class="kapp-pill kapp-pill--coral">Siap Dibayar</span></td></tr>
                <tr><td class="kapp-mono">STL-2026-11</td><td>Nov 2026</td><td class="kapp-mono">Rp 3.840.000</td><td><span class="kapp-pill kapp-pill--green">Lunas</span></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (tab === 'qr') {
      bodyHtml = `
        <div class="kapp-grid-2">
          <div class="kapp-card" style="align-items:center;text-align:center;">
            <span class="kapp-pill kapp-pill--coral">QR Identitas Pemasok</span>
            <div class="kapp-qr-box">${renderMiniQrSvg(7, 98)}</div>
            <strong style="font-size:0.78rem;">UMKM Bu Sari &bull; SUP-YGY-01</strong>
          </div>
          <div class="kapp-card" style="justify-content:center;">
            <h4>Serah Terima Cepat</h4>
            <p class="kapp-card-sub">1. Tunjukkan QR saat antar barang.</p>
            <p class="kapp-card-sub">2. Toko scan &amp; catat batch + ED.</p>
            <p class="kapp-card-sub">3. Bukti digital langsung muncul di sini.</p>
            <button type="button" class="kapp-btn kapp-btn--primary" data-jump-route="/consignment" style="margin-top:0.3rem;">
              Lihat Sisi Toko &rarr;
            </button>
          </div>
        </div>
      `;
    } else {
      bodyHtml = `
        <div class="kapp-grid-3">
          <div class="kapp-card"><div class="kapp-kpi"><small>Terjual Bulan Ini</small><strong>142<em>kotak</em></strong><span>Dari 160 dititipkan</span></div></div>
          <div class="kapp-card kapp-card--coral"><div class="kapp-kpi"><small>Hak Bagi Hasil</small><strong>Rp 4.316.800</strong><span>Skema 80% pemasok</span></div></div>
          <div class="kapp-card"><div class="kapp-kpi"><small>Sisa Stok Aktif</small><strong>56<em>kotak</em></strong><span>3 batch FEFO</span></div></div>
        </div>
        <div class="kapp-card">
          <h4>Aktivitas Terkini</h4>
          <div class="kapp-table-wrap">
            <table class="kapp-table">
              <thead><tr><th>Kode</th><th>Produk</th><th>Masuk</th><th>Terjual</th><th>Status</th></tr></thead>
              <tbody>
                <tr><td class="kapp-mono">KNS-2026-041</td><td>Bakpia Kacang Hijau</td><td class="kapp-mono">25</td><td class="kapp-mono">14</td><td><span class="kapp-pill kapp-pill--coral">Aktif</span></td></tr>
                <tr><td class="kapp-mono">KNS-2026-036</td><td>Bakpia Kacang Hijau</td><td class="kapp-mono">45</td><td class="kapp-mono">45</td><td><span class="kapp-pill kapp-pill--green">Lunas</span></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    viewport.innerHTML = `
      <div class="kapp-sup-shell">
        <header class="kapp-sup-header">
          <div class="kapp-sup-top">
            <div class="kapp-sup-brand">
              <img src="/assets/Logo_Kulakan_wordmark.png" alt="Kulakan" class="kapp-brand-logo--light" />
              <img src="/assets/Logo_Kulakan_wordmark_darkbg.png" alt="Kulakan" class="kapp-brand-logo--dark" />
              <span class="kapp-pill kapp-pill--coral">Portal Pemasok</span>
            </div>
            <div style="display:flex;align-items:center;gap:0.32rem;flex-wrap:wrap;">
              <span class="kapp-user-top-pill"><span>BS</span>UMKM Bu Sari</span>
              <button type="button" class="kapp-btn kapp-btn--chip" data-jump-route="/dashboard">&larr; Mode UMKM</button>
              <a href="${escapeHtml(buildAppUrl('/supplier-portal'))}" target="_blank" rel="noopener noreferrer" data-no-swup class="kapp-btn kapp-btn--primary kapp-btn--chip">
                Buka Portal &#8599;
              </a>
            </div>
          </div>

          <div class="kapp-sup-tabs" role="tablist" aria-label="Navigasi Portal Pemasok">
            <button type="button" class="kapp-btn kapp-btn--chip ${tab === 'ringkasan' ? 'active' : ''}" data-sup-tab="ringkasan">01 Ringkasan</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${tab === 'produk' ? 'active' : ''}" data-sup-tab="produk">02 Produk Saya</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${tab === 'titipan' ? 'active' : ''}" data-sup-tab="titipan">03 Riwayat Titipan</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${tab === 'penjualan' ? 'active' : ''}" data-sup-tab="penjualan">04 Penjualan &amp; Stok</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${tab === 'bagi-hasil' ? 'active' : ''}" data-sup-tab="bagi-hasil">05 Bagi Hasil</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${tab === 'qr' ? 'active' : ''}" data-sup-tab="qr">06 Profil &amp; QR</button>
          </div>
        </header>

        <div class="kapp-sup-body">
          ${bodyHtml}
        </div>
      </div>
    `;
  }

  function getProductsRowsHtml() {
    const q = state.productSearch.trim().toLowerCase();
    const list = PRODUCT_CATALOG.filter((item) => {
      const catOk = state.productFilter === 'all' || item.kind === state.productFilter;
      const qOk =
        !q ||
        item.name.toLowerCase().includes(q) ||
        item.alias.toLowerCase().includes(q) ||
        item.kind.toLowerCase().includes(q);
      return catOk && qOk;
    });
    if (!list.length) {
      return `<tr><td colspan="4" style="text-align:center;color:var(--kapp-muted);padding:0.9rem;">Tidak ada produk/bahan cocok.</td></tr>`;
    }
    return list
      .map(
        (item) => `
        <tr>
          <td><strong>${escapeHtml(item.name)}</strong><br/><span style="font-size:0.53rem;color:var(--kapp-muted);">Alias AI: ${escapeHtml(item.alias)}</span></td>
          <td><span class="kapp-pill ${item.kind === 'Konsinyasi' ? 'kapp-pill--coral' : item.kind === 'Produk Jual' ? 'kapp-pill--green' : ''}">${escapeHtml(item.kind)}</span></td>
          <td class="kapp-mono">${escapeHtml(item.min)}</td>
          <td class="kapp-mono"><strong>${formatRp(item.price)}</strong>/${escapeHtml(item.unit)}</td>
        </tr>
      `
      )
      .join('');
  }

  function renderProductsScreen() {
    viewport.innerHTML = `
      <div class="kapp-page-head">
        <div>
          <div class="kapp-breadcrumb">Kulakan &rsaquo; Katalog Bahan &amp; Produk</div>
          <div class="kapp-page-title-row">
            <h3>Katalog Bahan &amp; Produk</h3>
          </div>
        </div>
        <a href="${escapeHtml(buildAppUrl('/products'))}" target="_blank" rel="noopener noreferrer" data-no-swup class="kapp-btn kapp-btn--primary kapp-btn--chip">Buka /products &#8599;</a>
      </div>

      <div class="kapp-card">
        <div class="kapp-card-head" style="flex-wrap:wrap;">
          <div style="display:flex;gap:0.24rem;flex-wrap:wrap;">
            <button type="button" class="kapp-btn kapp-btn--chip ${state.productFilter === 'all' ? 'active' : ''}" data-prod-filter="all">Semua (${PRODUCT_CATALOG.length})</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${state.productFilter === 'Bahan Dapur' ? 'active' : ''}" data-prod-filter="Bahan Dapur">Bahan Dapur</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${state.productFilter === 'Produk Jual' ? 'active' : ''}" data-prod-filter="Produk Jual">Produk Jual</button>
            <button type="button" class="kapp-btn kapp-btn--chip ${state.productFilter === 'Konsinyasi' ? 'active' : ''}" data-prod-filter="Konsinyasi">Konsinyasi</button>
          </div>
          <input type="search" id="kapp-cat-search" class="kapp-search" value="${escapeHtml(state.productSearch)}" placeholder="Cari bahan / alias..." aria-label="Cari katalog bahan" />
        </div>
        <div class="kapp-table-wrap">
          <table class="kapp-table">
            <thead><tr><th>Item &amp; Alias Suara/OCR</th><th>Jenis</th><th>Batas Min</th><th>Harga Resmi</th></tr></thead>
            <tbody id="kapp-cat-tbody">
              ${getProductsRowsHtml()}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderSuppliersScreen() {
    viewport.innerHTML = `
      <div class="kapp-page-head">
        <div>
          <div class="kapp-breadcrumb">Kulakan &rsaquo; Mitra Pemasok</div>
          <div class="kapp-page-title-row">
            <h3>Mitra Pemasok UMKM</h3>
          </div>
        </div>
        <div style="display:flex;gap:0.25rem;flex-wrap:wrap;">
          <button type="button" class="kapp-btn kapp-btn--navy kapp-btn--chip" data-jump-route="/consignment">Terima Titipan QR</button>
          <button type="button" class="kapp-btn kapp-btn--primary kapp-btn--chip" data-jump-route="/supplier-portal">Lihat Portal Pemasok &rarr;</button>
        </div>
      </div>

      <div class="kapp-card">
        <h4>Daftar Mitra &amp; Tautan Aktivasi Portal</h4>
        <div class="kapp-table-wrap">
          <table class="kapp-table">
            <thead><tr><th>Mitra</th><th>Kategori</th><th>Skema</th><th>Status</th><th>Aksi</th></tr></thead>
            <tbody>
              ${SUPPLIERS_DIR.map(
                (s) => `
                <tr>
                  <td><strong>${escapeHtml(s.name)}</strong><br/><span class="kapp-mono" style="font-size:0.53rem;color:var(--kapp-muted);">${s.code}</span></td>
                  <td>${escapeHtml(s.category)}</td>
                  <td class="kapp-mono">${s.share}</td>
                  <td><span class="kapp-pill ${s.status === 'Aktif' ? 'kapp-pill--green' : 'kapp-pill--coral'}">${escapeHtml(s.status)}</span></td>
                  <td><button type="button" class="kapp-btn kapp-btn--chip" data-invite-sup="${escapeHtml(s.name)}">Salin Undangan</button></td>
                </tr>
              `
              ).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderSettingsScreen() {
    viewport.innerHTML = `
      <div class="kapp-page-head">
        <div>
          <div class="kapp-breadcrumb">Kulakan &rsaquo; Pengaturan</div>
          <div class="kapp-page-title-row">
            <h3>Pengaturan Toko &amp; RBAC</h3>
          </div>
        </div>
        <a href="${escapeHtml(buildAppUrl('/settings'))}" target="_blank" rel="noopener noreferrer" data-no-swup class="kapp-btn kapp-btn--primary kapp-btn--chip">Buka /settings &#8599;</a>
      </div>

      <div class="kapp-grid-2">
        <div class="kapp-card">
          <h4>Batas Peringatan Kedaluwarsa</h4>
          <p class="kapp-card-sub">Atur berapa hari sebelum ED batch masuk daftar Pakai Dulu.</p>
          <div style="display:flex;gap:0.28rem;flex-wrap:wrap;">
            ${[3, 5, 7]
              .map(
                (d) => `<button type="button" class="kapp-btn kapp-btn--chip ${state.edThresholdDays === d ? 'active' : ''}" data-ed-days="${d}">${d} Hari</button>`
              )
              .join('')}
          </div>
        </div>

        <div class="kapp-card">
          <h4>Tampilan &amp; Tema Aplikasi</h4>
          <p class="kapp-card-sub">Mode aktif layar simulasi: <strong>${state.screenTheme === 'dark' ? 'Gelap (Dark)' : 'Terang (Light)'}</strong></p>
          <button type="button" class="kapp-btn kapp-btn--navy kapp-btn--chip" id="kapp-toggle-theme-inside">
            Ganti ke ${state.screenTheme === 'dark' ? 'Light Mode' : 'Dark Mode'}
          </button>
        </div>
      </div>

      <div class="kapp-card">
        <h4>Kontrol Akses Peran (RBAC)</h4>
        <div class="kapp-table-wrap">
          <table class="kapp-table">
            <thead><tr><th>Peran</th><th>Akses Utama</th><th>Status</th></tr></thead>
            <tbody>
              <tr><td><strong>Pemilik Toko</strong></td><td>Semua modul, persetujuan laporan &amp; RBAC staf</td><td><span class="kapp-pill kapp-pill--green">Aktif</span></td></tr>
              <tr><td><strong>Kasir POS</strong></td><td>Voice POS, QRIS, pantau batch &amp; Panduan</td><td><span class="kapp-pill kapp-pill--green">Aktif</span></td></tr>
              <tr><td><strong>Pemasok UMKM</strong></td><td>Portal Pemasok 6 tab &amp; Kartu QR terisolasi</td><td><span class="kapp-pill kapp-pill--coral">Terpisah</span></td></tr>
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderGuideScreen() {
    viewport.innerHTML = `
      <div class="kapp-grid-3">
        <div class="kapp-card">
          <h4>1. Tata Cara Pakai</h4>
          <p class="kapp-card-sub">Alur singkat: Scan Nota OCR &rarr; Batch FEFO &rarr; Voice POS &rarr; Laporan BI.</p>
        </div>
        <div class="kapp-card kapp-card--coral">
          <h4>2. Tanya Jawab (FAQ)</h4>
          <p class="kapp-card-sub">Pencarian cepat soal HITL, QR Pemasok, Dynamic QRIS &amp; stok kritis.</p>
        </div>
        <div class="kapp-card">
          <h4>3. Persyaratan &amp; Akses</h4>
          <p class="kapp-card-sub">Batasan RBAC (Owner, Admin, Kasir, Pemasok) &amp; transparansi data.</p>
        </div>
      </div>
      <div class="kapp-card">
        <div class="kapp-card-head">
          <h4>Akses Cepat Halaman Panduan</h4>
          <a href="${escapeHtml(buildAppUrl('/guide'))}" target="_blank" rel="noopener noreferrer" data-no-swup class="kapp-btn kapp-btn--primary kapp-btn--chip">Buka /guide &#8599;</a>
        </div>
        <p class="kapp-card-sub">Tersedia langsung di sidebar &amp; menu profil agar dashboard utama tetap bersih dari teks panjang.</p>
      </div>
    `;
  }

  function renderLoginScreen() {
    const roles = ['Mitra UMKM (Owner)', 'Kasir POS', 'Admin Stok', 'Pemasok UMKM'];
    viewport.innerHTML = `
      <div class="kapp-login-wrap">
        <div class="kapp-login-hero">
          <div>
            <span class="kapp-pill" style="background:#f08f5c;color:#2a160b;border-color:#f08f5c;">Kulakan Platform</span>
            <h3>Operasional Toko Oleh-Oleh Lebih Rapi &amp; Transparan.</h3>
            <p>Login ke web utama Kulakan untuk mengakses sesi kasir suara, konsinyasi QR, OCR nota, dan dashboard BI secara real-time.</p>
          </div>
          <svg viewBox="0 0 200 130" width="146" style="margin:0.4rem auto 0;display:block;" aria-hidden="true">
            <ellipse cx="100" cy="112" rx="58" ry="11" fill="#0f172a" fill-opacity="0.38"/>
            <polygon points="74,46 112,64 74,82 36,64" fill="#DEB083"/>
            <polygon points="36,64 74,82 74,108 36,90" fill="#C48F5E"/>
            <polygon points="112,64 74,82 74,108 112,90" fill="#99683F"/>
            <polygon points="126,52 162,69 126,86 90,69" fill="#D9A879"/>
            <polygon points="90,69 126,86 126,110 90,93" fill="#BA8555"/>
            <polygon points="162,69 126,86 126,110 162,93" fill="#8C5D36"/>
            <polygon points="98,16 134,33 98,50 62,33" fill="#E8BE94"/>
            <polygon points="62,33 98,50 98,74 62,57" fill="#CE9A6A"/>
            <polygon points="134,33 98,50 98,74 134,57" fill="#A06E44"/>
            <polygon points="93,18 103,23 86,44 76,39" fill="#F2E8D6"/>
          </svg>
        </div>

        <div class="kapp-card" style="justify-content:center;padding:1rem;">
          <h4>Masuk ke Ruang Kerja</h4>
          <p class="kapp-card-sub">Pilih peran untuk pratinjau cepat, atau buka halaman login web utama.</p>
          <div style="display:flex;flex-wrap:wrap;gap:0.28rem;margin:0.35rem 0;">
            ${roles
              .map(
                (r) =>
                  `<button type="button" class="kapp-btn kapp-btn--chip ${state.loginRole === r ? 'active' : ''}" data-login-role="${r}">${r}</button>`
              )
              .join('')}
          </div>
          <div style="font-size:0.62rem;padding:0.45rem 0.55rem;border-radius:10px;background:var(--kapp-bg);border:1px solid var(--kapp-border-soft);">
            Peran dipilih: <strong>${escapeHtml(state.loginRole)}</strong><br/>
            <span style="color:var(--kapp-muted);">Tujuan live: <span class="kapp-mono">${escapeHtml(formatAppHost())}/login</span></span>
          </div>
          <button type="button" class="kapp-btn kapp-btn--navy" id="kapp-preview-enter" style="width:100%;margin-top:0.25rem;">
            Lanjut Pratinjau sebagai ${escapeHtml(state.loginRole)}
          </button>
          <a href="${escapeHtml(buildAppUrl('/login'))}" target="_blank" rel="noopener noreferrer" data-no-swup class="kapp-btn kapp-btn--primary" style="width:100%;">
            Buka Halaman Login Asli &#8599;
          </a>
        </div>
      </div>
    `;
  }

  function renderActiveScreen() {
    switch (state.route) {
      case '/dashboard':
        renderDashboardScreen();
        break;
      case '/consignment':
        renderConsignmentScreen();
        break;
      case '/inventory':
        renderInventoryScreen();
        break;
      case '/products':
        renderProductsScreen();
        break;
      case '/suppliers':
        renderSuppliersScreen();
        break;
      case '/settings':
        renderSettingsScreen();
        break;
      case '/ocr':
        renderOcrScreen();
        break;
      case '/reports':
        renderReportsScreen();
        break;
      case '/supplier-portal':
        renderSupplierPortalScreen();
        break;
      case '/guide':
        renderGuideScreen();
        break;
      case '/login':
        renderLoginScreen();
        break;
      default:
        renderPosScreen();
        break;
    }
  }

  function openQrisModal(total) {
    if (!modalRoot) return;
    const orderId = `KLK-SIM-${String(100 + state.paidCount).padStart(3, '0')}`;
    state.pendingQris += 1;
    renderPosScreen();

    modalRoot.innerHTML = `
      <div class="kapp-modal-backdrop" id="kapp-qris-backdrop">
        <div class="kapp-modal" role="dialog" aria-modal="true" aria-label="Simulasi Dynamic QRIS">
          <span class="kapp-pill kapp-pill--coral">Midtrans Dynamic QRIS (Simulasi)</span>
          <h4>${formatRp(total)}</h4>
          <p>Order <span class="kapp-mono">${orderId}</span> &bull; Stok dipotong setelah terverifikasi lunas.</p>
          <div class="kapp-qr-box">${renderMiniQrSvg(state.paidCount + 3, 126)}</div>
          <div style="display:flex;gap:0.4rem;justify-content:center;">
            <button type="button" class="kapp-btn" id="kapp-qris-cancel">Tutup</button>
            <button type="button" class="kapp-btn kapp-btn--primary" id="kapp-qris-paid">Simulasikan Lunas &#10003;</button>
          </div>
        </div>
      </div>
    `;

    modalRoot.querySelector('#kapp-qris-cancel')?.addEventListener('click', () => {
      state.pendingQris = Math.max(0, state.pendingQris - 1);
      closeQrisModal();
      renderPosScreen();
    });

    modalRoot.querySelector('#kapp-qris-paid')?.addEventListener('click', () => {
      state.pendingQris = Math.max(0, state.pendingQris - 1);
      state.paidCount += 1;
      state.paidRevenue += total;
      state.cart = [];
      state.lastTranscript = '';
      closeQrisModal();
      renderPosScreen();
      showToast(`QRIS lunas (${formatRp(total)}) — stok FEFO & omzet diperbarui!`);
    });
  }

  function closeQrisModal() {
    if (modalRoot) modalRoot.innerHTML = '';
  }

  // Event delegation inside interactive mini-app viewport
  viewport.addEventListener('click', (e) => {
    const addBtn = e.target.closest('[data-pos-add]');
    if (addBtn) {
      const id = addBtn.dataset.posAdd;
      const existing = state.cart.find((c) => c.id === id);
      if (existing) existing.qty += 1;
      else state.cart.push({ id, qty: 1 });
      renderPosScreen();
      return;
    }

    const incBtn = e.target.closest('[data-pos-inc]');
    if (incBtn) {
      const existing = state.cart.find((c) => c.id === incBtn.dataset.posInc);
      if (existing) existing.qty += 1;
      renderPosScreen();
      return;
    }

    const decBtn = e.target.closest('[data-pos-dec]');
    if (decBtn) {
      const idx = state.cart.findIndex((c) => c.id === decBtn.dataset.posDec);
      if (idx !== -1) {
        state.cart[idx].qty -= 1;
        if (state.cart[idx].qty <= 0) state.cart.splice(idx, 1);
      }
      renderPosScreen();
      return;
    }

    const payBtn = e.target.closest('[data-pos-pay]');
    if (payBtn) {
      state.payMethod = payBtn.dataset.posPay;
      renderPosScreen();
      return;
    }

    if (e.target.closest('#kapp-clear-cart')) {
      state.cart = [];
      state.lastTranscript = '';
      renderPosScreen();
      showToast('Keranjang simulasi dikosongkan.');
      return;
    }

    if (e.target.closest('#kapp-voice-btn')) {
      state.voiceRecording = true;
      renderPosScreen();
      window.clearTimeout(voiceTimer);
      voiceTimer = window.setTimeout(() => {
        const preset = VOICE_PRESETS[state.voicePresetIdx % VOICE_PRESETS.length];
        state.voicePresetIdx += 1;
        state.voiceRecording = false;
        state.lastTranscript = preset.text;
        state.cart = preset.items.map((item) => ({ ...item }));
        renderPosScreen();
        showToast('Perintah suara dipetakan ke katalog resmi!');
      }, 900);
      return;
    }

    if (e.target.closest('#kapp-checkout-btn')) {
      const total = calcCartTotal();
      if (total <= 0) return;
      if (state.payMethod === 'qris') {
        openQrisModal(total);
      } else {
        state.paidCount += 1;
        state.paidRevenue += total;
        state.cart = [];
        state.lastTranscript = '';
        renderPosScreen();
        showToast(`Pembayaran tunai ${formatRp(total)} tercatat!`);
      }
      return;
    }

    const jumpBtn = e.target.closest('[data-jump-route]');
    if (jumpBtn) {
      navigate(jumpBtn.dataset.jumpRoute);
      return;
    }

    const dashPerBtn = e.target.closest('[data-dash-period]');
    if (dashPerBtn) {
      state.dashPeriod = dashPerBtn.dataset.dashPeriod;
      renderDashboardScreen();
      return;
    }

    if (e.target.closest('[data-open-procurement]')) {
      state.invView = 'procurement';
      navigate('/inventory');
      return;
    }

    if (e.target.closest('#kapp-daily-summary-btn')) {
      showToast('Ringkasan Harian: 3 batch pakai dulu, 2 bahan restock besok.');
      return;
    }

    const prodFilterBtn = e.target.closest('[data-prod-filter]');
    if (prodFilterBtn) {
      state.productFilter = prodFilterBtn.dataset.prodFilter;
      renderProductsScreen();
      return;
    }

    const inviteBtn = e.target.closest('[data-invite-sup]');
    if (inviteBtn) {
      showToast(`Tautan undangan Portal disalin untuk ${inviteBtn.dataset.inviteSup}`);
      return;
    }

    const edBtn = e.target.closest('[data-ed-days]');
    if (edBtn) {
      state.edThresholdDays = Number(edBtn.dataset.edDays) || 3;
      renderSettingsScreen();
      showToast(`Batas peringatan kedaluwarsa diatur ke ${state.edThresholdDays} hari`);
      return;
    }

    if (e.target.closest('#kapp-toggle-theme-inside')) {
      state.screenTheme = state.screenTheme === 'dark' ? 'light' : 'dark';
      syncScreenTheme();
      renderSettingsScreen();
      return;
    }

    const shipBtn = e.target.closest('[data-ship-trace]');
    if (shipBtn) {
      state.selectedShipment = shipBtn.dataset.shipTrace;
      renderSupplierPortalScreen();
      return;
    }

    const consignBtn = e.target.closest('[data-consign-id]');
    if (consignBtn) {
      state.selectedConsignId = consignBtn.dataset.consignId;
      const found = CONSIGNMENTS.find((c) => c.id === state.selectedConsignId);
      if (found) state.consignUnitsSold = Math.min(state.consignUnitsSold, found.units);
      renderConsignmentScreen();
      return;
    }

    if (e.target.closest('#kapp-consign-approve')) {
      state.approvedConsign.add(state.selectedConsignId);
      renderConsignmentScreen();
      showToast('QR titipan pemasok terverifikasi — batch FEFO aktif!');
      return;
    }

    const invViewBtn = e.target.closest('[data-inv-view]');
    if (invViewBtn) {
      state.invView = invViewBtn.dataset.invView;
      renderInventoryScreen();
      return;
    }

    const invBtn = e.target.closest('[data-inv-filter]');
    if (invBtn) {
      state.invFilter = invBtn.dataset.invFilter;
      renderInventoryScreen();
      return;
    }

    if (e.target.closest('#kapp-fefo-deduct')) {
      let need = 3;
      const targets = state.batches.filter((b) => b.name === 'Bakpia Kacang Hijau' && b.qty > 0);
      if (!targets.length) {
        state.batches[1].qty = 8;
        state.batches[3].qty = 14;
        renderInventoryScreen();
        showToast('Stok simulasi Bakpia diisi ulang.');
        return;
      }
      const log = [];
      for (const b of targets) {
        if (need <= 0) break;
        const take = Math.min(b.qty, need);
        b.qty -= take;
        need -= take;
        log.push(`${b.code} (-${take})`);
      }
      renderInventoryScreen();
      showToast(`Alokasi FEFO: ${log.join(', ')}`);
      return;
    }

    if (e.target.closest('#kapp-ocr-run')) {
      state.ocrScanning = true;
      state.ocrApproved = false;
      state.ocrStep = 2;
      renderOcrScreen();
      window.clearTimeout(ocrTimer);
      ocrTimer = window.setTimeout(() => {
        state.ocrScanning = false;
        state.ocrStep = 3;
        renderOcrScreen();
        showToast('3 baris nota diekstrak — siap diverifikasi!');
      }, 1150);
      return;
    }

    if (e.target.closest('#kapp-ocr-approve')) {
      state.ocrStep = 4;
      state.ocrApproved = true;
      renderOcrScreen();
      showToast('Nota disetujui & masuk catatan resmi toko!');
      return;
    }

    const supTabBtn = e.target.closest('[data-sup-tab]');
    if (supTabBtn) {
      state.supplierTab = supTabBtn.dataset.supTab;
      renderSupplierPortalScreen();
      return;
    }

    const repBtn = e.target.closest('[data-rep-period]');
    if (repBtn) {
      state.reportPeriod = repBtn.dataset.repPeriod;
      renderReportsScreen();
      return;
    }

    const roleBtn = e.target.closest('[data-login-role]');
    if (roleBtn) {
      state.loginRole = roleBtn.dataset.loginRole;
      renderLoginScreen();
      return;
    }

    if (e.target.closest('#kapp-preview-enter')) {
      const dest =
        state.loginRole === 'Pemasok UMKM'
          ? '/supplier-portal'
          : state.loginRole === 'Kasir POS'
            ? '/pos'
            : state.loginRole === 'Admin Stok'
              ? '/inventory'
              : '/dashboard';
      showToast(`Masuk mode pratinjau: ${state.loginRole}`);
      navigate(dest);
    }
  });

  // Live search & consignment slider without losing input focus
  viewport.addEventListener('input', (e) => {
    if (e.target.id === 'kapp-pos-search') {
      state.search = e.target.value;
      const grid = viewport.querySelector('#kapp-prod-grid');
      if (grid) grid.innerHTML = getCatalogHtml();
      return;
    }
    if (e.target.id === 'kapp-cat-search') {
      state.productSearch = e.target.value;
      const tbody = viewport.querySelector('#kapp-cat-tbody');
      if (tbody) tbody.innerHTML = getProductsRowsHtml();
      return;
    }
    if (e.target.id === 'kapp-consign-slider') {
      state.consignUnitsSold = Number(e.target.value) || 0;
      renderConsignmentScreen();
    }
  });

  // Sidebar, Role Switcher & Quick Route Dock navigation
  roleSwitchBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetRoute = btn.dataset.tryWorkspace === 'supplier' ? '/supplier-portal' : '/dashboard';
      navigate(targetRoute);
    });
  });

  navBtns.forEach((btn) => {
    btn.addEventListener('click', () => navigate(btn.dataset.kappRoute));
  });

  dockCards.forEach((card) => {
    const selectBtn = card.querySelector('.try-dock-select');
    selectBtn?.addEventListener('click', () => {
      navigate(card.dataset.dockRoute);
      const lenis = getLenis();
      if (lenis && scene && !prefersReduced) {
        lenis.scrollTo(scene, { offset: -96, duration: 1.05, easing: (t) => 1 - Math.pow(1 - t, 4) });
      } else {
        scene?.scrollIntoView({ behavior: prefersReduced ? 'auto' : 'smooth', block: 'center' });
      }
    });
  });

  // Browser chrome controls
  backBtn?.addEventListener('click', () => {
    if (state.historyIndex > 0) {
      state.historyIndex -= 1;
      navigate(state.history[state.historyIndex], false);
    }
  });

  fwdBtn?.addEventListener('click', () => {
    if (state.historyIndex < state.history.length - 1) {
      state.historyIndex += 1;
      navigate(state.history[state.historyIndex], false);
    }
  });

  screenThemeBtn?.addEventListener('click', () => {
    state.screenTheme = state.screenTheme === 'dark' ? 'light' : 'dark';
    syncScreenTheme();
  });

  // 3D Mode buttons & manual yaw slider
  modeBtns.forEach((btn) => {
    btn.addEventListener('click', () => applyModePreset(btn.dataset.laptopMode));
  });

  angleSlider?.addEventListener('input', () => {
    if (prefersReduced) return;
    const yaw = Number(angleSlider.value) || 0;
    state.manualYaw = yaw;
    if (angleReadout) angleReadout.textContent = `${yaw}°`;
    const pitch = yaw === 0 ? 0 : Math.min(8.5, 2.8 + Math.abs(yaw) * 0.24);
    setRigTarget(pitch, yaw, yaw * -0.035, yaw * 0.9, -12, 10.5);
  });

  // Silky pointer-tracked 3D spring physics (cached rect -> 0 layout queries per mousemove)
  let cachedSceneRect = null;
  const invalidateSceneRect = () => {
    cachedSceneRect = null;
  };
  window.addEventListener('resize', invalidateSceneRect, { passive: true });
  window.addEventListener('scroll', invalidateSceneRect, { passive: true });

  if (scene && finePointer && !prefersReduced) {
    scene.addEventListener(
      'mouseenter',
      () => {
        cachedSceneRect = scene.getBoundingClientRect();
      },
      { passive: true }
    );

    scene.addEventListener(
      'mousemove',
      (e) => {
        if (state.mode !== 'interactive' || stageWrap?.classList.contains('is-expanded')) return;
        const rect = cachedSceneRect || (cachedSceneRect = scene.getBoundingClientRect());
        if (!rect.width || !rect.height) return;
        const nx = (e.clientX - rect.left) / rect.width - 0.5;
        const ny = (e.clientY - rect.top) / rect.height - 0.5;
        const insideApp = Boolean(e.target.closest('.laptop-app-shell'));
        spring.pointerActive = true;
        const strengthY = insideApp ? 3.8 : 11.5;
        const strengthX = insideApp ? 2.1 : 6.8;
        const ry = nx * strengthY * 2;
        const rx = -ny * strengthX * 2 + (insideApp ? 1.0 : 3.2);
        setRigTarget(rx, ry, 0, nx * 28, ny * 26, insideApp ? 5.6 : 7.2);
      },
      { passive: true }
    );

    scene.addEventListener('mouseleave', () => {
      spring.pointerActive = false;
      cachedSceneRect = null;
      if (state.mode !== 'interactive' || stageWrap?.classList.contains('is-expanded')) return;
      setRigTarget(4.2, state.manualYaw, 0, -10, -12, 3.8);
    });
  }

  // Pause 3D spring rAF when section scrolls off-screen or browser tab hides
  let visObserver = null;
  if (typeof window.IntersectionObserver === 'function') {
    visObserver = new IntersectionObserver(
      (entries) => {
        spring.isVisible = entries.some((en) => en.isIntersecting);
        if (spring.isVisible) wakeSpring();
      },
      { rootMargin: '120px 0px' }
    );
    visObserver.observe(section);
  }

  const onVisibilityChange = () => {
    if (!document.hidden && spring.isVisible) wakeSpring();
  };
  document.addEventListener('visibilitychange', onVisibilityChange);

  let themeObserver = null;
  if (typeof window.__kulakanLaptopCleanup === 'function') {
    window.__kulakanLaptopCleanup();
  }
  window.__kulakanLaptopCleanup = () => {
    if (spring.rafId !== null) window.cancelAnimationFrame(spring.rafId);
    window.clearTimeout(toastTimer);
    window.clearTimeout(voiceTimer);
    window.clearTimeout(ocrTimer);
    visObserver?.disconnect();
    themeObserver?.disconnect();
    document.removeEventListener('visibilitychange', onVisibilityChange);
    window.removeEventListener('kulakan:app-url-changed', syncUrlChrome);
    window.removeEventListener('kulakan:navigate-demo', onExternalRoute);
    window.removeEventListener('resize', invalidateSceneRect);
    window.removeEventListener('scroll', invalidateSceneRect);
    if (window.__kulakanLaptopKeyHandler) {
      document.removeEventListener('keydown', window.__kulakanLaptopKeyHandler);
      window.__kulakanLaptopKeyHandler = null;
    }
    if (stageWrap?.classList.contains('is-expanded')) {
      stageWrap.classList.remove('is-expanded');
      document.body.style.overflow = '';
      getLenis()?.start();
    }
  };

  // Fullscreen expand toggle (pauses Lenis page scroll while expanded)
  const setExpanded = (expanded) => {
    if (!stageWrap) return;
    stageWrap.classList.toggle('is-expanded', expanded);
    document.body.style.overflow = expanded ? 'hidden' : '';
    const lenis = getLenis();
    if (expanded) lenis?.stop();
    else lenis?.start();
    if (expandBtn) {
      expandBtn.setAttribute('aria-expanded', String(expanded));
    }
    wakeSpring();
  };

  expandBtn?.addEventListener('click', () => {
    const next = !stageWrap?.classList.contains('is-expanded');
    setExpanded(next);
  });

  expandedCloseBtn?.addEventListener('click', () => setExpanded(false));

  if (window.__kulakanLaptopKeyHandler) {
    document.removeEventListener('keydown', window.__kulakanLaptopKeyHandler);
  }
  window.__kulakanLaptopKeyHandler = (e) => {
    if (e.key === 'Escape' && stageWrap?.classList.contains('is-expanded')) {
      setExpanded(false);
    }
  };
  document.addEventListener('keydown', window.__kulakanLaptopKeyHandler);

  // URL Configurator popover interactions
  const togglePopover = (forceOpen) => {
    if (!urlPopover) return;
    const isHidden = urlPopover.hasAttribute('hidden');
    const shouldOpen = typeof forceOpen === 'boolean' ? forceOpen : isHidden;
    if (shouldOpen) {
      urlPopover.removeAttribute('hidden');
      if (urlInput) {
        urlInput.value = getAppBaseUrl();
        urlInput.focus();
      }
      if (urlStatus) {
        urlStatus.textContent = '';
        urlStatus.classList.remove('try-url-status--error');
      }
    } else {
      urlPopover.setAttribute('hidden', '');
    }
  };

  urlTriggers.forEach((btn) => btn.addEventListener('click', () => togglePopover()));
  urlCloseBtn?.addEventListener('click', () => togglePopover(false));

  urlForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    const saved = setAppBaseUrl(urlInput?.value || '');
    if (!saved) {
      if (urlStatus) {
        urlStatus.textContent = 'Format URL tidak valid. Gunakan awalan http:// atau https://.';
        urlStatus.classList.add('try-url-status--error');
      }
      return;
    }
    if (urlStatus) {
      urlStatus.textContent = `Tersambung! Semua tautan kini mengarah ke ${saved}`;
      urlStatus.classList.remove('try-url-status--error');
    }
    syncUrlChrome();
    renderActiveScreen();
    showToast(`URL web utama diperbarui ke ${formatAppHost(saved)}`);
  });

  urlResetBtn?.addEventListener('click', () => {
    const def = resetAppBaseUrl();
    if (urlInput) urlInput.value = def;
    if (urlStatus) {
      urlStatus.textContent = `Dikembalikan ke default (${getDefaultAppBaseUrl()}).`;
      urlStatus.classList.remove('try-url-status--error');
    }
    syncUrlChrome();
    renderActiveScreen();
  });

  // Sync if URL changes elsewhere or an exploded hero fragment requests a specific demo route
  const onExternalRoute = (e) => {
    const nextRoute = e?.detail?.route;
    if (nextRoute && ROUTES[nextRoute]) {
      navigate(nextRoute);
    }
  };
  window.addEventListener('kulakan:app-url-changed', syncUrlChrome);
  window.addEventListener('kulakan:navigate-demo', onExternalRoute);

  // Sync showcase Light/Dark toggle smoothly into laptop screen
  themeObserver = new MutationObserver(() => {
    state.screenTheme =
      document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
    syncScreenTheme();
  });
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme'],
  });

  // Initial boot — open directly on the refreshed UMKM Operational Dashboard
  applyModePreset(state.mode);
  syncScreenTheme();
  navigate('/dashboard', false);
}
