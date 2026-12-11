/**
 * Kulakan Showcase — Interactive Product Experience Module
 * Powers:
 *  - Interactive Ecosystem Workflow Tabs (index.html)
 *  - Interactive Target User Role Spotlight (index.html)
 *  - Accessible FAQ Accordion (index.html)
 *  - Interactive Voice-to-Transaction Demo Simulator (features.html)
 *  - Interactive Vision OCR Pipeline Stepper (features.html)
 *  - Interactive Financial Period Preview Switcher (features.html)
 *  - Sticky Feature Jump-Bar Scroll Spy (features.html)
 *  - Product Preview Gallery Filter & Accessible Lightbox Modal (gallery.html)
 */

import { gsap } from 'gsap';
import { getLenis } from './smooth-scroll.js';

let featureJumpObserver = null;

export function initShowcaseInteractions() {
  initTabGroup('[data-workflow-tab]', '[data-workflow-panel]', 'workflowTab', 'workflowPanel');
  initTabGroup('[data-role-tab]', '[data-role-panel]', 'roleTab', 'rolePanel');
  initAccessibleFaq();
  initInstagramDmCopy();
  initFeatureScopeFilter();
  initVoiceDemoSimulator();
  initOcrStepper();
  initFinancePeriodDemo();
  initFeatureJumpSpy();
  initPreviewGalleryModal();
}

/* Role View Switcher on features.html (Semua / Mitra UMKM / Pemasok) */
function initFeatureScopeFilter() {
  const buttons = Array.from(document.querySelectorAll('[data-feature-scope]'));
  const blocks = Array.from(document.querySelectorAll('[data-scope]'));
  const jumpLinks = Array.from(document.querySelectorAll('.feature-jump-list a[data-jump-scope]'));
  if (!buttons.length || !blocks.length) return;

  const applyScope = (scope) => {
    buttons.forEach((btn) => {
      const active = btn.dataset.featureScope === scope;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    });

    blocks.forEach((el) => {
      const itemScope = el.dataset.scope;
      const show = scope === 'all' || itemScope === scope || itemScope === 'both';
      el.hidden = !show;
      el.style.display = show ? '' : 'none';
    });

    jumpLinks.forEach((link) => {
      const jScope = link.dataset.jumpScope;
      const show = scope === 'all' || jScope === scope || jScope === 'both';
      link.style.display = show ? '' : 'none';
    });

    window.dispatchEvent(new Event('resize'));
    window.dispatchEvent(new Event('scroll'));
  };

  buttons.forEach((btn) => {
    if (btn.dataset.scopeBound) return;
    btn.dataset.scopeBound = 'true';
    btn.addEventListener('click', () => applyScope(btn.dataset.featureScope));
  });
}

/* Instagram DM Quick Copy & Auto-Copy on Send */
function initInstagramDmCopy() {
  const copyBtn = document.getElementById('ig-dm-copy-btn');
  const sendBtn = document.getElementById('ig-dm-send-btn');
  const input = document.getElementById('ig-dm-input');
  if (!input) return;

  const copyMessage = async () => {
    const text = input.value.trim();
    if (!text) return;
    try {
      await navigator.clipboard?.writeText(text);
    } catch {
      input.select();
      document.execCommand?.('copy');
    }
  };

  if (copyBtn && !copyBtn.dataset.igBound) {
    copyBtn.dataset.igBound = 'true';
    let resetTimer = null;
    copyBtn.addEventListener('click', async () => {
      await copyMessage();
      copyBtn.textContent = 'Tersalin ✓';
      window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(() => {
        copyBtn.textContent = 'Salin Pesan';
      }, 2200);
    });
  }

  if (sendBtn && !sendBtn.dataset.igBound) {
    sendBtn.dataset.igBound = 'true';
    sendBtn.addEventListener('click', () => {
      void copyMessage();
    });
  }
}

function initTabGroup(btnSel, panelSel, btnDataKey, panelDataKey) {
  const buttons = Array.from(document.querySelectorAll(btnSel));
  const panels = Array.from(document.querySelectorAll(panelSel));
  if (!buttons.length || !panels.length) return;

  const activate = (key) => {
    buttons.forEach((btn) => {
      const active = btn.dataset[btnDataKey] === key;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', String(active));
      btn.setAttribute('tabindex', active ? '0' : '-1');
    });
    panels.forEach((panel) => {
      const active = panel.dataset[panelDataKey] === key;
      panel.classList.toggle('active', active);
      panel.hidden = !active;
    });
  };

  buttons.forEach((btn, idx) => {
    if (btn.dataset.tabBound) return;
    btn.dataset.tabBound = 'true';

    btn.addEventListener('click', () => activate(btn.dataset[btnDataKey]));
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
        e.preventDefault();
        const next = buttons[(idx + 1) % buttons.length];
        activate(next.dataset[btnDataKey]);
        next.focus();
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        e.preventDefault();
        const prev = buttons[(idx - 1 + buttons.length) % buttons.length];
        activate(prev.dataset[btnDataKey]);
        prev.focus();
      }
    });
  });
}

function initAccessibleFaq() {
  const items = Array.from(document.querySelectorAll('.faq-item'));
  if (!items.length) return;

  items.forEach((item) => {
    const btn = item.querySelector('.faq-question');
    const answer = item.querySelector('.faq-answer');
    if (!btn || !answer) return;

    if (item.classList.contains('active')) {
      answer.style.maxHeight = `${answer.scrollHeight}px`;
      btn.setAttribute('aria-expanded', 'true');
    } else {
      answer.style.maxHeight = '0px';
      btn.setAttribute('aria-expanded', 'false');
    }

    if (btn.dataset.faqBound) return;
    btn.dataset.faqBound = 'true';

    btn.addEventListener('click', () => {
      const willOpen = !item.classList.contains('active');
      items.forEach((other) => {
        const otherBtn = other.querySelector('.faq-question');
        const otherAns = other.querySelector('.faq-answer');
        other.classList.remove('active');
        if (otherBtn) otherBtn.setAttribute('aria-expanded', 'false');
        if (otherAns) otherAns.style.maxHeight = '0px';
      });

      if (willOpen) {
        item.classList.add('active');
        btn.setAttribute('aria-expanded', 'true');
        answer.style.maxHeight = `${answer.scrollHeight}px`;
      }
    });
  });
}

/* Interactive Voice POS Conceptual Demo (PRD-aligned: prices strictly from catalog!) */
const VOICE_SCENARIOS = {
  bakpia: {
    transcript: '"Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak."',
    intent: 'ADD_ITEMS • 3 produk • Bahasa Indonesia',
    items: [
      { name: 'Bakpia Original', qty: '2 kotak', price: 'Rp 30.000', sub: 'Rp 60.000' },
      { name: 'Bakpia Cokelat', qty: '1 kotak', price: 'Rp 32.000', sub: 'Rp 32.000' },
      { name: 'Geplak Bantul', qty: '3 pak', price: 'Rp 18.000', sub: 'Rp 54.000' },
    ],
    total: 'Rp 146.000',
  },
  camilan: {
    transcript: '"Bakpia loro, geplak telu, karo kopi susu siji ya."',
    intent: 'ADD_ITEMS • 3 produk • Bahasa Jawa',
    items: [
      { name: 'Bakpia Kacang Hijau', qty: '2 kotak', price: 'Rp 38.000', sub: 'Rp 76.000' },
      { name: 'Geplak Bantul', qty: '3 pak', price: 'Rp 28.000', sub: 'Rp 84.000' },
      { name: 'Kopi Susu', qty: '1 cup', price: 'Rp 24.000', sub: 'Rp 24.000' },
    ],
    total: 'Rp 184.000',
  },
  minuman: {
    transcript: '"Satu wedang uwuh isi sepuluh sama dua kopi merapi."',
    intent: 'ADD_ITEMS • 2 produk • Katalog Resmi',
    items: [
      { name: 'Wedang Uwuh 10 Sachet', qty: '1 pak', price: 'Rp 28.000', sub: 'Rp 28.000' },
      { name: 'Kopi Merapi 150g', qty: '2 bks', price: 'Rp 35.000', sub: 'Rp 70.000' },
    ],
    total: 'Rp 98.000',
  },
};

function initVoiceDemoSimulator() {
  const buttons = Array.from(document.querySelectorAll('[data-voice-preset]'));
  const transcriptEl = document.getElementById('voice-demo-transcript');
  const intentEl = document.getElementById('voice-demo-intent');
  const cartEl = document.getElementById('voice-demo-cart');
  const totalEl = document.getElementById('voice-demo-total');

  if (!buttons.length || !transcriptEl || !cartEl || !totalEl) return;

  const renderPreset = (key) => {
    const sc = VOICE_SCENARIOS[key];
    if (!sc) return;
    buttons.forEach((b) => b.classList.toggle('active', b.dataset.voicePreset === key));
    transcriptEl.textContent = sc.transcript;
    if (intentEl) intentEl.textContent = sc.intent;
    cartEl.innerHTML = sc.items
      .map(
        (it) => `
          <li>
            <span>${it.name} &middot; <em>${it.qty} &times; ${it.price}</em></span>
            <strong>${it.sub}</strong>
          </li>
        `
      )
      .join('');
    totalEl.textContent = sc.total;
  };

  buttons.forEach((btn) => {
    if (btn.dataset.voiceBound) return;
    btn.dataset.voiceBound = 'true';
    btn.addEventListener('click', () => renderPreset(btn.dataset.voicePreset));
  });
}

/* Interactive Vision OCR Stepper */
const OCR_STEPS = {
  '1': {
    badge: 'Tahap 1/5 — Unggah Dokumen',
    title: 'Foto / Unggah Nota Fisik',
    detail: 'Pengguna memotret nota pembelian pemasok atau struk pengeluaran operasional dalam format gambar.',
    preview: 'Berkas: nota-kemasan-contoh.jpg • Status: Siap diproses pra-pengolahan gambar.',
  },
  '2': {
    badge: 'Tahap 2/5 — Proses OCR',
    title: 'Pengenalan Teks Visual',
    detail: 'Engine Vision OCR membaca area teks tercetak pada dokumen. Kualitas pencahayaan dan kejelasan huruf memengaruhi hasil.',
    preview: 'Menemukan blok: tanggal dokumen, nama pemasok, baris item, harga satuan, dan total.',
  },
  '3': {
    badge: 'Tahap 3/5 — Ekstraksi Terstruktur',
    title: 'Draft Data & Confidence Score',
    detail: 'Sistem menyusun teks menjadi field terstruktur beserta indikator keyakinan (confidence) jika didukung implementasi.',
    preview: 'Tanggal: Contoh • Vendor: Pemasok Kemasan • Item: Kardus Oleh-Oleh (50 pcs) • Total: [Perlu Cek]',
  },
  '4': {
    badge: 'Tahap 4/5 — Verifikasi Manusia (Wajib)',
    title: 'Pemeriksaan & Koreksi Operator',
    detail: 'Admin/pemilik toko memeriksa setiap angka dan nama produk, lalu memperbaiki field yang kurang akurat sebelum menyetujui.',
    preview: 'Status: Menunggu Review Manusia — data belum masuk ke laporan keuangan resmi.',
  },
  '5': {
    badge: 'Tahap 5/5 — Tercatat Resmi',
    title: 'Konversi ke Catatan Pengeluaran / Dokumen',
    detail: 'Hanya setelah disetujui pengguna, data berubah menjadi catatan resmi yang terhubung dengan riwayat audit dokumen.',
    preview: 'Status: Disetujui & Terhubung ke Modul Pengeluaran Operasional.',
  },
};

function initOcrStepper() {
  const buttons = Array.from(document.querySelectorAll('[data-ocr-step]'));
  const badgeEl = document.getElementById('ocr-step-badge');
  const titleEl = document.getElementById('ocr-step-title');
  const detailEl = document.getElementById('ocr-step-detail');
  const previewEl = document.getElementById('ocr-step-preview');
  if (!buttons.length || !titleEl) return;

  buttons.forEach((btn) => {
    if (btn.dataset.ocrBound) return;
    btn.dataset.ocrBound = 'true';
    btn.addEventListener('click', () => {
      const data = OCR_STEPS[btn.dataset.ocrStep];
      if (!data) return;
      buttons.forEach((b) => b.classList.toggle('active', b === btn));
      if (badgeEl) badgeEl.textContent = data.badge;
      titleEl.textContent = data.title;
      if (detailEl) detailEl.textContent = data.detail;
      if (previewEl) previewEl.textContent = data.preview;
    });
  });
}

/* Interactive Financial Reporting Period Switcher (Conceptual Labels — No Fake Claims!) */
const FIN_PERIODS = {
  daily: {
    label: 'Harian (Granularitas per Jam)',
    focus: 'Rekap penutupan kasir harian: transaksi terverifikasi, komposisi tunai vs QRIS, dan pengeluaran hari berjalan.',
    bars: [28, 45, 72, 90, 64, 52],
    ticks: ['09:00', '11:00', '13:00', '15:00', '17:00', '19:00'],
  },
  weekly: {
    label: 'Mingguan (7 Hari Operasional)',
    focus: 'Evaluasi pola keramaian akhir pekan, produk terlaris mingguan, serta persiapan rekonsiliasi pemasok berkala.',
    bars: [42, 38, 51, 59, 76, 94],
    ticks: ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab-Min'],
  },
  monthly: {
    label: 'Bulanan (Per Tanggal / Per Minggu)',
    focus: 'Pemantauan tren Net Sales, COGS milik toko, beban operasional, Gross Profit, estimasi laba bersih, dan hak pemasok.',
    bars: [58, 66, 74, 84, 71, 88],
    ticks: ['M1', 'M2', 'M3', 'M4', 'Komisi', 'Net'],
  },
  yearly: {
    label: 'Tahunan (12 Bulan)',
    focus: 'Gambaran musiman toko oleh-oleh sepanjang tahun untuk membantu perencanaan stok dan kemitraan UMKM.',
    bars: [48, 55, 86, 62, 70, 92],
    ticks: ['Q1', 'Ramadan', 'Q2', 'Liburan', 'Q3', 'Q4'],
  },
};

function initFinancePeriodDemo() {
  const buttons = Array.from(document.querySelectorAll('[data-fin-period]'));
  const labelEl = document.getElementById('fin-period-label');
  const focusEl = document.getElementById('fin-period-focus');
  const barsEl = document.getElementById('fin-period-bars');
  if (!buttons.length || !barsEl) return;

  const renderPeriod = (key) => {
    const info = FIN_PERIODS[key];
    if (!info) return;
    buttons.forEach((b) => b.classList.toggle('active', b.dataset.finPeriod === key));
    if (labelEl) labelEl.textContent = info.label;
    if (focusEl) focusEl.textContent = info.focus;
    barsEl.innerHTML = info.bars
      .map(
        (h, i) => `
          <div style="display:flex;flex-direction:column;align-items:center;gap:0.25rem;flex:1;">
            <div style="width:100%;height:78px;display:flex;align-items:flex-end;background:var(--surface-subtle);border-radius:0.4rem;padding:3px;">
              <div style="width:100%;height:${h}%;background:${i % 2 === 0 ? '#39455b' : 'var(--primary)'};border-radius:0.3rem;transition:height 0.35s ease;"></div>
            </div>
            <span style="font-size:0.64rem;color:var(--text-muted);font-family:var(--font-mono);">${info.ticks[i]}</span>
          </div>
        `
      )
      .join('');
  };

  renderPeriod('monthly');
  buttons.forEach((btn) => {
    if (btn.dataset.finBound) return;
    btn.dataset.finBound = 'true';
    btn.addEventListener('click', () => renderPeriod(btn.dataset.finPeriod));
  });
}

/* Sticky Floating Capsule Feature Jump Bar (features.html) */
function initFeatureJumpSpy() {
  if (typeof featureJumpObserver === 'function') {
    featureJumpObserver();
    featureJumpObserver = null;
  }

  const dock = document.getElementById('feature-jump-dock');
  const list = document.getElementById('feature-jump-list');
  const indicator = document.getElementById('feature-jump-indicator');
  const progressBar = document.getElementById('feature-jump-progress');
  const mobileBtn = document.getElementById('feature-jump-mobile-trigger');
  const counterEl = document.getElementById('feature-jump-counter');
  const currentEl = document.getElementById('feature-jump-current');
  const links = Array.from(document.querySelectorAll('.feature-jump-list a'));
  if (!dock || !list || !links.length) return;

  const pairs = links
    .map((link) => {
      const target = document.querySelector(link.getAttribute('href'));
      return target ? { link, target } : null;
    })
    .filter(Boolean);

  if (!pairs.length) return;

  const moveIndicator = (activeLink) => {
    if (!indicator || !activeLink || window.innerWidth <= 720) return;
    const x = activeLink.offsetLeft;
    const w = activeLink.offsetWidth;
    indicator.style.transform = `translate3d(${x}px, 0, 0)`;
    indicator.style.width = `${w}px`;
    indicator.classList.add('is-ready');

    // Keep active link centered if tablet width scrolls horizontally
    if (list.scrollWidth > list.clientWidth + 4) {
      const targetScroll = x - (list.clientWidth - w) / 2;
      list.scrollTo({ left: Math.max(0, targetScroll), behavior: 'smooth' });
    }
  };

  let currentLink = links.find((l) => l.classList.contains('active')) || pairs[0].link;

  const setActive = (link) => {
    if (!link) return;
    currentLink = link;
    links.forEach((l) => {
      const isMatch = l === link;
      l.classList.toggle('active', isMatch);
      if (isMatch) l.setAttribute('aria-current', 'true');
      else l.removeAttribute('aria-current');
    });
    if (counterEl && link.dataset.jumpIdx) {
      counterEl.textContent = `${link.dataset.jumpIdx}/${links.length}`;
    }
    if (currentEl && link.dataset.jumpLabel) {
      currentEl.textContent = link.dataset.jumpLabel;
    }
    moveIndicator(link);
  };

  const closeMobileMenu = () => {
    dock.classList.remove('is-open');
    mobileBtn?.setAttribute('aria-expanded', 'false');
  };

  const onMobileToggle = () => {
    const next = !dock.classList.contains('is-open');
    dock.classList.toggle('is-open', next);
    mobileBtn?.setAttribute('aria-expanded', String(next));
  };

  const onDocClick = (e) => {
    if (dock.classList.contains('is-open') && !dock.contains(e.target)) {
      closeMobileMenu();
    }
  };

  const onLinkClick = (e) => {
    const link = e.currentTarget;
    setActive(link);
    closeMobileMenu();
  };

  mobileBtn?.addEventListener('click', onMobileToggle);
  document.addEventListener('click', onDocClick);
  links.forEach((l) => l.addEventListener('click', onLinkClick));

  let rafId = null;
  const syncOnScroll = () => {
    rafId = null;
    const visiblePairs = pairs.filter((p) => !p.target.hidden && p.target.style.display !== 'none');
    if (!visiblePairs.length) return;
    const probeY = Math.min(270, Math.max(150, window.innerHeight * 0.3));
    let activePair = visiblePairs[0];
    for (const pair of visiblePairs) {
      if (pair.target.getBoundingClientRect().top <= probeY) {
        activePair = pair;
      }
    }
    if (activePair.link !== currentLink) {
      setActive(activePair.link);
    }

    if (progressBar) {
      const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const ratio = Math.min(1, Math.max(0, window.scrollY / maxScroll));
      progressBar.style.transform = `scaleX(${ratio.toFixed(4)})`;
    }
  };

  const onScroll = () => {
    if (rafId !== null) return;
    rafId = window.requestAnimationFrame(syncOnScroll);
  };

  const onResize = () => {
    moveIndicator(currentLink);
  };

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onResize, { passive: true });

  // Initial sync after layout/fonts settle
  setActive(currentLink);
  window.requestAnimationFrame(() => moveIndicator(currentLink));
  document.fonts?.ready?.then(() => moveIndicator(currentLink));

  featureJumpObserver = () => {
    if (rafId !== null) window.cancelAnimationFrame(rafId);
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', onResize);
    mobileBtn?.removeEventListener('click', onMobileToggle);
    document.removeEventListener('click', onDocClick);
    links.forEach((l) => l.removeEventListener('click', onLinkClick));
  };
}

/* Product Preview Gallery Accessible Lightbox Modal (gallery.html) */
function initPreviewGalleryModal() {
  const modal = document.getElementById('previewModal');
  const openBtns = Array.from(document.querySelectorAll('[data-preview-open]'));
  if (!modal || !openBtns.length) return;

  const titleEl = document.getElementById('previewModalTitle');
  const descEl = document.getElementById('previewModalDesc');
  const stageEl = document.getElementById('previewModalStage');
  const linkEl = document.getElementById('previewModalLink');
  const counterEl = document.getElementById('previewModalCounter');
  const closeBtn = modal.querySelector('.preview-modal-close');
  const prevBtn = document.getElementById('previewModalPrev');
  const nextBtn = document.getElementById('previewModalNext');

  const cards = Array.from(document.querySelectorAll('.gallery-card'));
  let activeIdx = 0;

  const getVisibleCards = () => cards.filter((c) => c.style.display !== 'none');

  const renderAt = (idx) => {
    const visible = getVisibleCards();
    if (!visible.length) return;
    activeIdx = (idx + visible.length) % visible.length;
    const card = visible[activeIdx];
    const thumb = card.querySelector('.gallery-thumb');
    if (titleEl) titleEl.textContent = card.dataset.title || '';
    if (descEl) descEl.textContent = card.dataset.desc || '';
    if (stageEl && thumb) stageEl.innerHTML = thumb.innerHTML;
    if (linkEl && card.dataset.href) linkEl.setAttribute('href', card.dataset.href);
    if (counterEl) counterEl.textContent = `${activeIdx + 1} / ${visible.length}`;
  };

  const open = (card) => {
    const visible = getVisibleCards();
    const idx = Math.max(0, visible.indexOf(card));
    renderAt(idx);
    modal.classList.add('open');
    document.body.style.overflow = 'hidden';
    getLenis()?.stop();
    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      gsap.fromTo(
        modal.querySelector('.preview-modal-dialog'),
        { opacity: 0, scale: 0.96, y: 12, force3D: true },
        { opacity: 1, scale: 1, y: 0, duration: 0.34, ease: 'expo.out', force3D: true, clearProps: 'transform' }
      );
    }
    closeBtn?.focus();
  };

  const close = () => {
    modal.classList.remove('open');
    document.body.style.overflow = '';
    getLenis()?.start();
  };

  openBtns.forEach((btn) => {
    if (btn.dataset.modalBound) return;
    btn.dataset.modalBound = 'true';
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const card = btn.closest('.gallery-card');
      if (card) open(card);
    });
  });

  if (!modal.dataset.bound) {
    modal.dataset.bound = 'true';
    closeBtn?.addEventListener('click', close);
    prevBtn?.addEventListener('click', () => renderAt(activeIdx - 1));
    nextBtn?.addEventListener('click', () => renderAt(activeIdx + 1));
    modal.addEventListener('click', (e) => {
      if (e.target === modal) close();
    });
    if (window.__kulakanModalKeyHandler) {
      document.removeEventListener('keydown', window.__kulakanModalKeyHandler);
    }
    window.__kulakanModalKeyHandler = (e) => {
      if (!modal.isConnected || !modal.classList.contains('open')) return;
      if (e.key === 'Escape') close();
      if (e.key === 'ArrowLeft') renderAt(activeIdx - 1);
      if (e.key === 'ArrowRight') renderAt(activeIdx + 1);
    };
    document.addEventListener('keydown', window.__kulakanModalKeyHandler);
  }
}
