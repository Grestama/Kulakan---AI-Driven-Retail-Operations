"use client";

import * as React from "react";
import { Store as StoreIcon } from "lucide-react";
import { Input, Select } from "@/components/ui";
import type { ExpiryUsablePolicy, StoreBusinessType } from "@/types/auth";

export const TIMEZONE_OPTIONS = [
  { value: "Asia/Jakarta", label: "WIB — Asia/Jakarta" },
  { value: "Asia/Makassar", label: "WITA — Asia/Makassar" },
  { value: "Asia/Jayapura", label: "WIT — Asia/Jayapura" },
];

export const BUSINESS_TYPE_OPTIONS: readonly {
  value: StoreBusinessType;
  label: string;
  defaultConsignment: boolean;
}[] = [
  { value: "culinary", label: "Kuliner / F&B", defaultConsignment: false },
  { value: "retail_consignment", label: "Ritel & Konsinyasi", defaultConsignment: true },
  { value: "hybrid", label: "Hybrid (Kuliner + Konsinyasi)", defaultConsignment: true },
];

export const EXPIRY_WARNING_OPTIONS = [
  { value: "3", label: "H-3 (3 hari sebelum expired)" },
  { value: "5", label: "H-5 (5 hari sebelum expired)" },
  { value: "7", label: "H-7 (7 hari sebelum expired)" },
  { value: "14", label: "H-14 (14 hari sebelum expired)" },
  { value: "30", label: "H-30 (30 hari sebelum expired)" },
];

export interface StoreProfileFieldsProps {
  storeName: string;
  onStoreNameChange: (value: string) => void;
  storeNameError?: string;
  businessType: StoreBusinessType;
  onBusinessTypeChange: (value: StoreBusinessType, defaultConsignment: boolean) => void;
  timezone: string;
  onTimezoneChange: (value: string) => void;
  expiryWarningDays: number;
  onExpiryWarningDaysChange: (value: number) => void;
  expiryPolicy: ExpiryUsablePolicy;
  onExpiryPolicyChange: (value: ExpiryUsablePolicy) => void;
  consignmentEnabled: boolean;
  onConsignmentEnabledChange: (value: boolean) => void;
  disabled?: boolean;
  idPrefix?: string;
}

/**
 * Clean, uncluttered UMKM Store Setup fields: only 3 primary controls visible,
 * with expiry thresholds, policy, and consignment toggle neatly tucked inside
 * one optional collapsible section (zero cramped pill buttons).
 */
export function StoreProfileFields({
  storeName,
  onStoreNameChange,
  storeNameError,
  businessType,
  onBusinessTypeChange,
  timezone,
  onTimezoneChange,
  expiryWarningDays,
  onExpiryWarningDaysChange,
  expiryPolicy,
  onExpiryPolicyChange,
  consignmentEnabled,
  onConsignmentEnabledChange,
  disabled = false,
  idPrefix = "store",
}: StoreProfileFieldsProps) {
  return (
    <div className="flex flex-col gap-3.5">
      <Input
        name={`${idPrefix}_name`}
        label="Nama Toko UMKM"
        placeholder="Contoh: Kedai Bakpia Sari"
        required
        disabled={disabled}
        value={storeName}
        error={storeNameError}
        leftAddon={<StoreIcon className="h-4 w-4" />}
        onChange={(e) => onStoreNameChange(e.target.value)}
      />

      <Select
        label="Tipe Usaha"
        value={businessType}
        disabled={disabled}
        onChange={(e) => {
          const val = e.target.value as StoreBusinessType;
          const match = BUSINESS_TYPE_OPTIONS.find((opt) => opt.value === val);
          onBusinessTypeChange(val, match?.defaultConsignment ?? false);
        }}
        options={BUSINESS_TYPE_OPTIONS.map((opt) => ({ value: opt.value, label: opt.label }))}
      />

      <Select
        label="Zona Waktu"
        value={timezone}
        disabled={disabled}
        onChange={(e) => onTimezoneChange(e.target.value)}
        options={[...TIMEZONE_OPTIONS]}
      />

      {/* Optional Advanced Store Preferences (collapsed by default for clean UX) */}
      <details className="rounded-xl border border-border-subtle bg-surface-subtle/35 px-3.5 py-2.5 text-xs">
        <summary className="cursor-pointer select-none font-semibold text-text-secondary hover:text-text-primary">
          Pengaturan tambahan (opsional)
        </summary>
        <div className="mt-3 flex flex-col gap-3">
          <Select
            label="Peringatan Kedaluwarsa"
            value={String(expiryWarningDays)}
            disabled={disabled}
            onChange={(e) => {
              const parsed = Number.parseInt(e.target.value, 10);
              if (!Number.isNaN(parsed)) {
                onExpiryWarningDaysChange(parsed);
              }
            }}
            options={[...EXPIRY_WARNING_OPTIONS]}
          />

          <Select
            label="Kebijakan Pakai Batch"
            value={expiryPolicy}
            disabled={disabled}
            onChange={(e) => onExpiryPolicyChange(e.target.value as ExpiryUsablePolicy)}
            options={[
              {
                value: "inclusive_expiry_date",
                label: "Inklusif (s/d hari tanggal expired)",
              },
              {
                value: "strict_before_expiry",
                label: "Ketat (wajib sebelum hari expired)",
              },
            ]}
          />

          <label className="flex cursor-pointer items-center gap-2.5 py-0.5 text-xs font-medium text-text-primary">
            <input
              type="checkbox"
              checked={consignmentEnabled}
              disabled={disabled}
              onChange={(e) => onConsignmentEnabledChange(e.target.checked)}
              className="h-4 w-4 rounded border-border accent-primary"
            />
            <span>Aktifkan Modul Konsinyasi &amp; Portal Pemasok</span>
          </label>
        </div>
      </details>
    </div>
  );
}
