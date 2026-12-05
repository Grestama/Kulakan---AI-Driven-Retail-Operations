# DESIGN.md — Kulakan

Panduan desain antarmuka web Kulakan untuk UMKM kuliner.

**Asumsi:** dokumen ini mengikuti proposal revisi (kuliner, Web + WhatsApp, batch FEFO) dengan fokus alur "Nota Pintar": foto nota → periksa → stok per batch → pakai yang lebih dulu kedaluwarsa. Alur Nota Pintar adalah usulan, sesuaikan bila tim memilih arah lain. Seluruh nama, angka, dan tanggal di wireframe adalah **data contoh**.

## 1. Arah

- **Produk:** membantu pemilik warung mengubah nota belanja menjadi stok yang jelas urutan pakainya.
- **Karakter:** teliti, tenang, akrab dengan dapur.
- **Dunia:** nota belanja, tinta karbon, dan selotip kertas bertanggal di wadah bahan.
- **Momen:** layar periksa nota, saat foto asli berdampingan dengan hasil bacaan.
- **Ciri khas:** **Label Tanggal**, penanda berbentuk potongan selotip kertas untuk tiap batch.

### Prinsip

1. **Satu layar, satu keputusan.** Foto, periksa, atau pakai.
2. **Yang mendesak di atas.** Urutan mengikuti tanggal, bukan abjad.
3. **AI mengusulkan, pemilik memutuskan.** Tidak ada data tersimpan tanpa persetujuan.
4. **Terbaca sambil bekerja.** Teks besar, target sentuh lega, satu tangan cukup.
5. **Jujur soal ketidakpastian.** Hasil ragu dan tanggal perkiraan selalu diberi tanda.

## 2. Referensi

Ambil kualitasnya, jangan salin tampilannya.

| Referensi | Yang diambil | Yang tidak diambil |
|---|---|---|
| [GOV.UK: Check answers](https://design-system.service.gov.uk/patterns/check-answers) | Periksa ulang sebelum kirim, tiap isian bisa diubah | Gaya visual pemerintahan |
| [Shopify: desain sistem POS](https://www.shopify.com/blog/pos-system-design) | Pertimbangan antarmuka kasir | Kepadatan fitur ritel besar |
| [Label harian dapur](https://www.cooksmill.co.uk/blog/daily-dot-labels-in-your-catering-business-what-you-need-to-know) | Tanda tanggal pada wadah untuk rotasi stok | Warna per hari (warna di sini berarti status) |
| Nota belanja warung (difoto tim) | Baris item rapi, angka rata kanan | Tekstur kertas tiruan |

Langkah lanjut: foto 5–10 nota dan rak bahan narasumber (dengan izin). Itu referensi paling asli.

## 3. Warna

Permukaan netral. Warna hanya untuk aksi dan status. Tema terang saja untuk MVP.

```css
:root {
  --bg: #fafafa;
  --surface: #ffffff;
  --raised: #f4f4f5;
  --line: rgba(23,23,23,.09);
  --control-line: #8a8a8f;

  --text: #171717;
  --text-2: #525252;
  --text-3: #6b6b6b;

  --ink: #1f4e8c;        /* tinta karbon: aksi utama, pilihan, fokus */
  --ink-press: #183d6e;

  --expired: #b42318;
  --soon: #8a5300;
  --ok: #1e6b45;
  --tape: #f3e7bf;       /* hanya untuk Label Tanggal */
}
```

Aturan:
- `--ink` hanya untuk satu aksi utama per layar, tautan, pilihan, dan fokus.
- Status selalu disertai teks ("Lewat", "Hari ini", "2 hari lagi"), tidak warna saja.
- Tanpa gradasi, glow, atau latar bergambar.

## 4. Tipografi

- **IBM Plex Sans** untuk antarmuka, bobot 400 dan 500.
- **IBM Plex Mono** hanya untuk Label Tanggal dan kode batch.
- Angka memakai `font-variant-numeric: tabular-nums`.

| Peran | Ukuran / tinggi baris | Bobot |
|---|---|---|
| Judul halaman | 28 / 32 | 500 |
| Judul bagian | 18 / 24 | 500 |
| Isi dan input | 16 / 24 | 400 |
| Keterangan | 14 / 20 | 400 |
| Label Tanggal | 13 / 16 mono | 500 |

Sentence case. Tanpa huruf kapital berjarak lebar dan tanpa miring.

## 5. Ruang, bentuk, ikon

- Skala: 4, 8, 12, 16, 24, 32, 48.
- Tepi halaman 16 (HP), 32 (desktop). Antarbagian 32.
- Baris daftar minimal 64. Tombol dan input tinggi 48.
- Radius: input dan tombol 8, panel 12, Label Tanggal 2.
- Daftar memakai garis pemisah tipis, bukan kartu per item.
- Bayangan hanya untuk lembar bawah dan menu: `0 8px 24px rgba(0,0,0,.08)`.
- Ikon: Lucide, 18 px, stroke 1.5. Tanpa emoji dan ikon "sparkle" untuk AI.

## 6. Ciri khas: Label Tanggal

```
 ┌──────────────┐
 │ SEL 08/12    │   latar --tape, teks --text
 └──────────────┘   2 hari lagi  ← teks status berwarna di luar label
```

- Tinggi 24, padding 0 8, radius 2, sisi kiri-kanan boleh sedikit bergerigi (`clip-path`).
- Tidak diputar, tanpa tekstur.
- Tanggal perkiraan: garis tepi putus-putus dan kata "perkiraan".
- Hanya untuk batch. Jangan dipakai untuk tombol, judul, atau hiasan.
- Nama hari di label boleh kapital karena meniru tulisan label.

## 7. Struktur

HP lebih dulu. Navigasi bawah 3 item: **Hari ini**, **Stok**, **Nota**. Tombol utama "Foto nota" menempel di atas navigasi. Di desktop (≥1024) navigasi menjadi sidebar 240, konten maksimal 1120.

### 7.1 Hari ini

```
Hari ini
Sabtu, 5 Desember

Pakai dulu
─────────────────────────────────
Sambal merah      0,5 kg
[SAB 05/12]  Hari ini
─────────────────────────────────
Ayam fillet       2 kg
[SEN 07/12]  2 hari lagi
─────────────────────────────────
Perlu dibeli
Cabai rawit       sisa 200 g
─────────────────────────────────
Harga naik
Ayam fillet   Rp38.000 → Rp41.000 per kg
dibanding nota 3 Desember

[          Foto nota          ]
 Hari ini        Stok       Nota
```

Tanpa kartu statistik dan grafik. Pemilik butuh daftar tindakan.

### 7.2 Periksa nota (layar andalan demo)

```
HP                              Desktop
┌───────────────────┐           ┌────────────┬──────────────────┐
│ foto nota (zoom)  │           │            │ Periksa nota     │
├───────────────────┤           │ foto nota  │ baris item       │
│ Periksa nota      │           │            │ ...              │
│ 1 isian perlu dicek│          │            │ [Simpan ke stok] │
│ Ayam fillet       │           └────────────┴──────────────────┘
│ 2 kg   Rp82.000   │
│ Pakai sebelum [ ] │
│───────────────────│
│ Cabai rawit       │
│ [ 1? ] kg  Cek    │
│───────────────────│
│ [Simpan ke stok]  │
└───────────────────┘
```

- Pilih baris → area asal di foto disorot garis `--ink` (bila model memberi koordinat).
- Isian ragu: garis tepi `--soon` dan kata "Cek". Jangan tampilkan persentase keyakinan.
- Tombol simpan aktif setelah semua isian "Cek" dikonfirmasi.
- Total item dibandingkan total nota; selisih ditampilkan.

### 7.3 Stok

Daftar per bahan, urut batch terdekat. Buka bahan → daftar batch (Label Tanggal, sisa, pemasok, harga beli). Aksi: "Pakai", "Buang" (dengan alasan), "Koreksi sisa".

### 7.4 Nota

Riwayat per tanggal: pemasok, total, status ("Tersimpan" atau "Belum diperiksa").

### 7.5 Landing (satu halaman)

Teks di kiri, pratinjau layar "Periksa nota" asli di kanan.

- Judul: **Foto nota belanja, tahu bahan mana yang dipakai dulu**
- Subjudul: Untuk warung yang mencatat stok dari nota
- Tombol: Coba dengan nota contoh

Urutan: hero, tiga langkah, cerita narasumber (dengan izin), batasan prototipe. Tanpa logo mitra, testimoni, atau angka yang belum nyata.

### 7.6 Balasan WhatsApp

```
Nota dari Toko Sari terbaca: 6 item.
1 isian perlu dicek: jumlah cabai rawit.
Periksa di sini: [tautan]
```

Satu pesan, satu tindakan.

## 8. Komponen dan keadaan

| Keadaan | Tampilan dan teks |
|---|---|
| Kosong | "Belum ada stok. Foto nota pertama" + tombol |
| Membaca nota | Foto tetap terlihat, "Membaca nota", bisa dibatalkan |
| Foto buram | "Nota sulit dibaca. Foto ulang atau isi manual" |
| Luring | "Tidak ada internet. Foto belum terkirim" |
| Berhasil | "6 item masuk stok" + "Urungkan" |
| Bahan lewat tanggal | Teks "Lewat", aksi "Periksa" atau "Buang" |

Keadaan luring hanya boleh menjanjikan antrean bila antrean benar-benar dibuat.

Tombol: utama (`--ink`, teks putih), sekunder (putih, garis `--control-line`), teks. Fokus: outline 2 px `--ink`, offset 2.

## 9. Bahasa

- Pakai kata dapur: "pakai dulu", "sisa", "beli", "buang".
- Hindari "batch", "FEFO", "OCR" di antarmuka. Gunakan "kiriman" atau "belanja tanggal".
- Format: `Rp41.000`, `0,5 kg`, `Sen, 7 Des`.
- Tanpa tanda seru, sapaan basa-basi, atau "didukung AI".

## 10. Gerak

- Kurva `cubic-bezier(.22,1,.36,1)`; tekan 120 ms, lembar bawah 300 ms.
- Satu momen: setelah disimpan, Label Tanggal muncul berurutan (jeda 40 ms, maksimal 6).
- Hormati `prefers-reduced-motion`.

## 11. Aksesibilitas

- Kontras teks minimal 4,5:1, target sentuh minimal 44 px.
- Input punya label tetap, bukan hanya placeholder.
- Semua alur bisa dipakai dengan keyboard; tanpa bergantung pada suara.

## 12. Urutan bangun

1. Token, tombol, input, Label Tanggal.
2. Periksa nota.
3. Hari ini.
4. Stok.
5. Landing dan Nota, bila waktu cukup.

## 13. Cek anti AI slop

- [ ] Tidak ada gradasi ungu-biru, glow, glass, atau blob
- [ ] Tidak ada emoji, sparkle, atau badge "New"
- [ ] Tidak ada deretan kartu seragam sebagai isi utama
- [ ] Satu aksi utama per layar
- [ ] Semua angka berasal dari data, atau ditandai contoh
- [ ] Layar tetap terbaca di lebar 360 px
- [ ] Bila nama "Kulakan" diganti, desainnya terasa tidak cocok untuk produk lain

---
Pendekatan anti-slop diadaptasi dari *unslop* karya Damir Sokolovsky (@heydamir), CC BY 4.0.
