/**
 * Kulakan Showcase — Contact / Demo Inquiry Form Module
 * Validates input client-side and presents transparent static-showcase
 * confirmation without exposing dead endpoints or legacy third-party contacts.
 */

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

export function initContactForm() {
  const form = document.querySelector('.contact-form');
  if (!form || form.dataset.initialized) return;
  form.dataset.initialized = 'true';

  form.addEventListener('submit', (e) => {
    e.preventDefault();

    const nameEl = form.querySelector('input[name="name"]');
    const emailEl = form.querySelector('input[name="email"]');
    const roleEl = form.querySelector('select[name="role"]');
    const messageEl = form.querySelector('textarea[name="message"]');
    const submitBtn = form.querySelector('button[type="submit"]');

    const name = nameEl?.value.trim() || '';
    const email = emailEl?.value.trim() || '';
    const role = roleEl?.value || 'Lainnya';
    const message = messageEl?.value.trim() || '';

    const oldAlert = form.querySelector('.form-alert');
    if (oldAlert) oldAlert.remove();

    if (!name || !email || !email.includes('@') || message.length < 10) {
      const errBox = document.createElement('div');
      errBox.className = 'form-alert form-alert--error';
      errBox.setAttribute('role', 'alert');
      errBox.textContent =
        'Mohon lengkapi nama, alamat email valid, dan pesan minimal 10 karakter.';
      form.appendChild(errBox);
      return;
    }

    const originalLabel = submitBtn ? submitBtn.innerHTML : 'Kirim Pertanyaan';
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Memproses...';
    }

    window.setTimeout(() => {
      const alertBox = document.createElement('div');
      alertBox.className = 'form-alert';
      alertBox.setAttribute('role', 'status');
      alertBox.setAttribute('aria-live', 'polite');

      // TODO: Hubungkan formulir ini ke endpoint backend resmi atau layanan email Kulakan setelah tersedia.
      alertBox.innerHTML = `
        <strong>Formulir tervalidasi untuk ${escapeHtml(name)} (${escapeHtml(role)}).</strong><br/>
        Situs ini berjalan dalam mode <em>product showcase</em> statis sehingga pesan belum dikirim ke server eksternal.
        Silakan perbarui konfigurasi kanal kontak resmi Kulakan pada tahap deployment produksi.
      `;

      form.appendChild(alertBox);
      form.reset();

      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalLabel;
      }
    }, 320);
  });
}
