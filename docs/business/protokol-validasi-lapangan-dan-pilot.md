# Protokol Validasi Lapangan, Benchmark 30 Nota & Mini-Pilot 14 Hari Kulakan (Phase R2–R3)

Dokumen ini disiapkan sebagai panduan praktis tim di lapangan untuk menutup celah pembuktian bisnis dan akurasi AI sebelum dan selama inkubasi **KlikStart BTP – Telkom University**.  
**Aturan Utama:** Jangan mengisi perkiraan sebagai hasil pengukuran; pisahkan antara pernyataan wawancara dan angka hasil pengukuran langsung.

---

## 1. Checklist Persetujuan & Dokumentasi Narasumber
Sebelum mencantumkan nama usaha, foto lokasi, atau foto nota ke dalam proposal atau pitch deck:
- [ ] Isi **nama usaha, nama narasumber, peran, dan alamat lengkap/kecamatan** (termasuk melengkapi lokasi *Kedai Smart* dan *Sate Taichan Juang*).
- [ ] Minta **persetujuan tertulis/chat WhatsApp** atas izin pencantuman nama usaha, foto dokumentasi (tanpa mengekspos nomor HP pribadi/data sensitif pelanggan), dan penggunaan contoh nota yang telah disamarkan (*masking*) bila perlu.
- [ ] Simpan bukti izin & tanggal wawancara di folder dokumentasi tim.

---

## 2. Panduan Wawancara Tambahan (Target: ≥3–5 UMKM Kuliner & ≥1–2 Pemasok)

### A. Untuk Pemilik UMKM Kuliner (Warung, Kedai Minum, Katering, Sate/Ayam)
1. **Profil & Frekuensi Belanja:** Berapa kali belanja bahan baku per minggu? Dari berapa pemasok/pasar/toko grosir?
2. **Bentuk Bukti Pembelian:** Apakah pemasok selalu memberi nota cetak, nota tulis tangan, struk termal, atau tanpa nota? *(Minta izin memfoto 5–10 nota lama).*
3. **Proses Rekap Saat Ini:** Siapa yang merekap nota (pemilik/admin)? Kapan direkap (langsung/malam hari)? Bagaimana memantau stok bahan cepat rusak (ayam, susu, santan, sambal)?
4. **Masalah Terbesar Nyata:** Dalam 1 bulan terakhir, seberapa sering terjadi bahan basi/terbuang, kehabisan bahan mendadak saat ramai, atau harga bahan naik tanpa disadari?
5. **Kesediaan Membayar (*Willingness-to-Pay*):** Setelah menunjukkan demo 3 menit alur *Nota Pintar → Pakai Dulu → Belanja Besok*:
   - *"Jika fitur web lengkap ini (tanpa harus minta pemasok instal aplikasi) menghemat rekap nota dan membantu pantau bahan hampir basi, berapa biaya bulanan yang terasa wajar? Apakah Rp49.000/bulan (Web) atau Rp99.000/bulan (dengan notifikasi WhatsApp otomatis) masuk akal dibanding biaya bahan yang terbuang?"*

### B. Untuk Pemasok / Mitra Konsinyasi (Minimal 1–2 Narasumber)
1. Bagaimana mekanisme penitipan barang saat ini (jumlah titip, pengecekan barang rusak/retur, jadwal penagihan/bagi hasil)?
2. Masalah apa yang paling sering memicu selisih hitungan atau sengketa dengan toko mitra?
3. Tunjukkan demo **Portal Pemasok** (*Ajukan Pengiriman Baru → Batch QR*, *Lacak Stok*, dan *Ajukan Sanggahan*): apakah alur ini mempermudah atau justru menyulitkan kebiasaan kerja mereka?

---

## 3. Protokol Koleksi & Pengujian 30 Nota Belanja Asli UMKM (Phase R2)

### Komposisi Target Sampel (30 Nota Fisik Asli)
Usahakan komposisi nota mencerminkan realitas belanja bahan baku UMKM kuliner:
- **10 nota cetak / faktur grosir / agen** (pola multi-kolom atau bertabel).
- **10 struk termal kasir minimarket / toko bahan kue** (pola 2–3 kolom rapat, beberapa pudar).
- **5 foto kondisi kurang ideal** (pencahayaan redup/malam, miring, latar meja gelap).
- **5 nota tulis tangan pasar tradisional** (untuk menguji batas ketahanan OCR secara jujur dan membuktikan perlunya *HITL*).

### Format `manifest.json` untuk Menjalankan Harness Otomatis
Simpan seluruh foto di satu folder (mis. `backend/data/real_umkm_30/`) bersama berkas `manifest.json`:

```json
{
  "dataset_name": "kulakan-umkm-kuliner-30",
  "records": [
    {
      "receipt_id": "UMKM-001",
      "image_filename": "nota_001.jpg",
      "document_type": "purchase_receipt",
      "transaction_date": "2026-12-08",
      "supplier_name": "Toko Daging Segar Jaya",
      "grand_total": "210000.00",
      "items": [
        {
          "item_name": "Ayam Fillet",
          "quantity": 5,
          "unit": "kg",
          "unit_price": "42000.00",
          "subtotal": "210000.00"
        }
      ]
    }
  ]
}
```

Jalankan evaluasi dari direktori `backend/`:
```powershell
# Menggunakan provider OCR produksi yang dikonfigurasi pada .env (mis. paddleocr_http / tesseract):
.\.venv\Scripts\python.exe scripts/evaluate_ocr_phase4.py --custom-dataset-dir data/real_umkm_30 --output-json ../docs/qa/datasets/real_umkm_30_metrics.json

# Atau menggunakan mesin lokal Windows sebagai baseline pembanding:
.\.venv\Scripts\python.exe scripts/evaluate_ocr_phase4.py --custom-dataset-dir data/real_umkm_30 --use-winrt --output-json ../docs/qa/datasets/real_umkm_30_winrt_metrics.json
```

Catat dan laporkan seluruh hasil apa adanya:
1. Akurasi per kolom (`item_name`, `quantity`, `unit_price`, `subtotal`, `grand_total`).
2. Persentase field yang butuh koreksi HITL.
3. Katalog contoh kasus gagal (nota buram, lipatan, tulisan tangan) sebagai bukti empiris kalibrasi threshold.

---

## 4. Protokol Mini-Pilot Terukur (7–14 Hari pada 2–3 UMKM Kuliner)

### A. Uji Waktu Administrasi (*Stopwatch Time Study*)
Ukur minimal **10 siklus pencatatan nota** pada masing-masing metode di hari yang sama:
- **Baseline Manual:** Mulai stopwatch saat pemilik mengambil tumpukan nota harian → berhenti saat seluruh item pembelian, total belanja, dan update stok selesai dicatat di buku/spreadsheet.
- **Alur Kulakan:** Mulai stopwatch saat membuka halaman Scan Nota → foto/unggah nota → review & koreksi HITL → konfirmasi masuk Batch Inventory & terbarui di Prioritas Hari Ini.
- Catat: `[Tanggal | Usaha | Jumlah Item Nota | Waktu Manual (detik) | Waktu Kulakan (detik) | Selisih]`.

### B. Validasi 3–5 Resep Nyata (*BOM*)
Untuk tiap usaha pilot, pilih **3–5 menu paling laku**, timbang/konfirmasi takaran nyata bersama pemilik dapur (contoh: `1 porsi Sate Ayam = Ayam Fillet 150 g + Bumbu Kacang 50 g + Minyak 10 ml`), aktifkan resep di menu **Resep (BOM)**, lalu uji 1–2 hari penjualan POS untuk memastikan pengurangan batch FEFO cocok dengan sisa bahan fisik di dapur.

### C. Pengukuran *Kitchen Waste* & *Stock Opname*
- Catat setiap bahan yang terbuang (basi, kedaluwarsa, rusak) melalui fitur **Waste Dapur** selama 14 hari (satuan `kg/gram/liter` dan estimasi rupiah dari harga batch aktual).
- Lakukan **Stock Opname** pada Hari ke-1, ke-7, dan ke-14 untuk mencatat selisih fisik vs sistem.
