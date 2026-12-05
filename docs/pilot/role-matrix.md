# User Role & Permission Matrix — Kulakan Pilot

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Sumber Kebenaran Kode:** `backend/app/core/security/permissions.py` & `frontend/src/lib/permissions/rbac.ts`.

---

## 1. Matriks Akses Modul per Peran (5 Canonical Roles)

| Modul / Rute | `store_owner` | `cashier` | `store_admin` | `supplier` | `system_admin` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Dashboard Operasional (`/dashboard`)** | Penuh | Tidak | Baca Operasional | **Diblokir (403)** | **Diblokir (403)** |
| **Point of Sale & QRIS (`/pos`)** | Penuh | Penuh | Tidak | **Diblokir (403)** | **Diblokir (403)** |
| **Katalog Produk & Alias (`/products`)** | Kelola Penuh | Baca Aktif Saja | Kelola Penuh | **Diblokir (403)** | **Diblokir (403)** |
| **Inventori Batch & FEFO (`/inventory`)** | Kelola Penuh | Baca Stok Saja | Kelola Penuh | **Diblokir (403)** | **Diblokir (403)** |
| **Mitra Pemasok & QR (`/suppliers`)** | Kelola Penuh + Buat Akun & Revoke QR | Tidak | Baca / Generate QR | **Diblokir (403)** | **Diblokir (403)** |
| **Penerimaan Konsinyasi (`/consignment`)** | Kelola + Approve Perjanjian | Tidak | Terima Barang & Draft Perjanjian | **Diblokir (403)** | **Diblokir (403)** |
| **Scan Nota OCR (`/ocr`)** | Upload, Proses, Verify, Approve, Reject | **Diblokir (403)** | Upload, Proses, Verify, Approve, Reject | **Diblokir (403)** | **Diblokir (403)** |
| **Pengeluaran & Laporan Keuangan (`/reports`)** | Kelola + **Approve Laporan & Settlement** + Ekspor | **Diblokir (403)** | Kelola Pengeluaran & Draft Laporan *(Tidak bisa Approve Laporan)* | **Diblokir (403)** | **Diblokir (403)** |
| **Portal Pemasok (`/supplier-portal`)** | Tidak | Tidak | Tidak | **Data Milik Sendiri Saja (Approved Settlements)** | **Diblokir (403)** |
| **Pengaturan Toko & Audit (`/settings`)** | Kelola Staf Toko, Ambang Alert, Audit Log Toko | Profil Sendiri | Baca Audit Toko *(Tidak bisa kelola akun user)* | **Diblokir (403)** | **Diblokir (403)** |
| **Platform Health & Provisioning (`/platform`)** | Tidak | Tidak | Tidak | **Diblokir (403)** | **Penuh (Health, Platform Accounts, Multi-tenant Isolation)** |

---

## 2. Aturan Pemisahan Wewenang Kritis (Segregation of Duties)

1. **Pemasok A vs Pemasok B (Zero Cross-Supplier Leakage):** Semua endpoint portal pemasok terikat pada `AuthContext.supplier_id`. Percobaan memanipulasi parameter `supplier_id` atau mengakses ID penerimaan/settlement pemasok lain otomatis ditolak `HTTP 403`.
2. **Store Admin vs Store Owner:** Store Admin tidak pernah memperoleh hak otomatis menyetujui Laporan Keuangan (`reports:approve`), menyetujui Perjanjian Konsinyasi, mencabut QR Pemasok, atau mengelola akun pengguna (`users:manage`).
3. **System Admin vs Tenant Data:** System Admin bertugas memantau kesiapan infrastruktur dan melakukan provisioning awal toko/owner, namun tidak diberi akses otomatis ke data operasional privat atau kasir toko.
4. **Tidak Ada Registrasi Publik:** Seluruh akun dibuat secara terkontrol oleh `system_admin` (untuk toko & owner baru) atau `store_owner` (untuk kasir, admin toko, dan akun pemasok).
