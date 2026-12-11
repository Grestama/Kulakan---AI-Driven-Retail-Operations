"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";
import { Alert } from "@/components/feedback";
import { Badge } from "@/components/ui";
import type {
  ConfidenceGranularity,
  OCRStructuredExtractionResponse,
  ThreeAxisFieldAssessment,
} from "@/types/ocr";

export const FAILURE_CATEGORY_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "Pilih kategori kesalahan (opsional)" },
  { value: "incorrect_character_recognition", label: "Salah baca karakter/teks" },
  { value: "numeric_recognition_error", label: "Salah baca angka/harga" },
  { value: "table_structure_parsing_error", label: "Gagal parsing struktur tabel" },
  { value: "item_mapping_error", label: "Salah/belum cocok pemetaan katalog" },
  { value: "missing_information", label: "Informasi tidak tersedia di nota" },
  { value: "blurry_image", label: "Gambar buram" },
  { value: "cropped_receipt", label: "Nota terpotong" },
  { value: "invalid_extraction", label: "Hasil ekstraksi tidak valid" },
  { value: "provider_failure", label: "Gangguan layanan OCR" },
];

const GRANULARITY_LABELS: Record<ConfidenceGranularity, string> = {
  character: "Per Karakter",
  word: "Per Kata",
  line: "Per Baris",
  block: "Per Blok",
  none: "Tidak Tersedia",
};

function toPct(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const num = Number(value);
  if (!Number.isFinite(num)) return null;
  return Math.round((num <= 1 ? num * 100 : num) * 10) / 10;
}

export interface ReviewQualitySummaryProps {
  extraction: OCRStructuredExtractionResponse;
}

export function ReviewQualitySummary({ extraction }: ReviewQualitySummaryProps) {
  const overallPct = toPct(extraction.overall_ocr_confidence);
  const summary = extraction.review_summary ?? null;
  const policy = extraction.confidence_policy ?? null;
  const granularity: ConfidenceGranularity =
    policy?.provider_confidence_granularity ?? extraction.confidence_granularity ?? "none";

  const headerEntries: ThreeAxisFieldAssessment[] = Object.values(
    extraction.header_assessments ?? {},
  );
  const findings = extraction.business_rule_findings ?? [];
  const blockingOrWarnFindings = findings.filter(
    (f) => f.severity === "error" || f.severity === "warning",
  );

  // Fallback display for legacy API fixtures that only populate `fields[]` without Phase 4 fields
  const detVal = extraction.deterministic_validation ?? null;
  const legacyFields = extraction.fields ?? [];
  const showComponent =
    overallPct !== null ||
    summary !== null ||
    detVal !== null ||
    headerEntries.length > 0 ||
    legacyFields.length > 0 ||
    blockingOrWarnFindings.length > 0;

  if (!showComponent) return null;

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-border bg-surface-subtle/70 p-3.5">
      <div className="flex flex-wrap items-start justify-between gap-2 text-xs">
        <div>
          <span className="font-semibold text-text-primary">
            Evaluasi Tiga Sumbu &amp; Kesiapan Verifikasi
          </span>
          <p className="text-[11px] text-text-muted">
            Memisahkan skor provider OCR, kualitas parsing (heuristik), dan validasi aturan bisnis
            Kulakan.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {overallPct !== null ? (
            <Badge tone={overallPct >= 80 ? "success" : overallPct >= 60 ? "warning" : "danger"}>
              Skor keseluruhan: {overallPct}%
            </Badge>
          ) : (
            <Badge tone="neutral">Skor OCR: Tidak tersedia dari provider</Badge>
          )}
          <Badge tone="info">Granularitas: {GRANULARITY_LABELS[granularity]}</Badge>
          <Badge tone={policy?.thresholds_calibrated ? "success" : "warning"}>
            {policy?.thresholds_calibrated
              ? "Threshold Terkalibrasi"
              : "Threshold Belum Dikalibrasi"}
          </Badge>
        </div>
      </div>

      {detVal ? (
        <div className="rounded-xl border border-border bg-surface p-2.5 text-xs space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-text-primary">
              Validasi Otomatis Nota
            </span>
            <Badge
              tone={
                detVal.overall_status === "valid"
                  ? "success"
                  : detVal.overall_status === "potential_duplicate"
                    ? "danger"
                    : "warning"
              }
            >
              {detVal.overall_status === "valid"
                ? "Siap Disetujui"
                : detVal.overall_status === "potential_duplicate"
                  ? "Potensi Duplikat"
                  : detVal.overall_status === "missing_information"
                    ? "Data Belum Lengkap"
                    : "Perlu Diperiksa"}
            </Badge>
          </div>
          <p className="text-[11px] text-text-muted">{detVal.rule_engine_note}</p>
          {detVal.issues.length > 0 && (
            <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-text-secondary">
              {detVal.issues.slice(0, 6).map((iss, idx) => (
                <li key={`${iss.rule_code}-${idx}`}>
                  <strong className="font-mono">{iss.rule_code}</strong>: {iss.explanation}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}

      {/* Five explicit HITL indicator counts (Section G) */}
      {summary ? (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <Badge tone={summary.unreviewed_count > 0 ? "warning" : "neutral"}>
            Belum Diperiksa: {summary.unreviewed_count}
          </Badge>
          <Badge tone={summary.low_confidence_count > 0 ? "danger" : "neutral"}>
            Confidence Rendah: {summary.low_confidence_count}
          </Badge>
          <Badge tone={summary.missing_count > 0 ? "warning" : "neutral"}>
            Tidak Ditemukan: {summary.missing_count}
          </Badge>
          <Badge tone={summary.user_corrected_count > 0 ? "info" : "neutral"}>
            Dikoreksi: {summary.user_corrected_count}
          </Badge>
          <Badge tone={summary.approved_count > 0 ? "success" : "neutral"}>
            Disetujui: {summary.approved_count}
          </Badge>
        </div>
      ) : null}

      {/* Header 3-axis breakdown (never merges ocr_confidence with extraction_confidence) */}
      {headerEntries.length > 0 ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {headerEntries.map((item) => {
            const ocrPct = item.ocr_confidence.provider_supplied
              ? toPct(item.ocr_confidence.raw_provider_score)
              : null;
            const extPct =
              item.extraction_quality.heuristic_score !== null
                ? toPct(item.extraction_quality.heuristic_score)
                : null;
            return (
              <div
                key={item.field_name}
                className="rounded-xl border border-border-subtle bg-surface p-2.5 text-[11px]"
              >
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="font-semibold text-text-primary">{item.label}</span>
                  <Badge
                    tone={
                      item.review.hitl_status === "approved"
                        ? "success"
                        : item.review.hitl_status === "user_corrected"
                          ? "info"
                          : item.review.confidence_level === "low" ||
                              item.business_validation.status === "failed"
                            ? "danger"
                            : item.review.confidence_level === "missing" ||
                                item.review.requires_review
                              ? "warning"
                              : "neutral"
                    }
                  >
                    {item.review.hitl_status === "approved"
                      ? "Disetujui"
                      : item.review.hitl_status === "user_corrected"
                        ? "Dikoreksi"
                        : item.review.confidence_level === "missing"
                          ? "Tidak Ditemukan"
                          : item.review.confidence_level === "low"
                            ? "Confidence Rendah"
                            : "Belum Diperiksa"}
                  </Badge>
                </div>
                <div className="space-y-0.5 text-text-secondary">
                  <div className="flex justify-between gap-2">
                    <span>OCR Confidence (Provider):</span>
                    <span className="font-medium tabular-nums text-text-primary">
                      {ocrPct !== null ? `${ocrPct}%` : "Tidak tersedia dari provider"}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span>Kualitas Ekstraksi (Heuristik):</span>
                    <span className="font-medium tabular-nums text-text-primary">
                      {item.extraction_quality.basis === "user_manual_entry"
                        ? "Input manual"
                        : extPct !== null
                          ? `${extPct}% (${item.extraction_quality.status})`
                          : item.extraction_quality.status}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span>Validasi Bisnis:</span>
                    <span
                      className={`font-semibold ${
                        item.business_validation.status === "failed"
                          ? "text-danger"
                          : item.business_validation.status === "warning" ||
                              item.business_validation.status === "pending_mapping"
                            ? "text-warning"
                            : "text-success"
                      }`}
                    >
                      {item.business_validation.status === "failed"
                        ? "Gagal Aturan"
                        : item.business_validation.status === "warning"
                          ? "Perlu Cek"
                          : item.business_validation.status === "pending_mapping"
                            ? "Perlu Pemetaan"
                            : "Lolos"}
                    </span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      ) : legacyFields.length > 0 ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {legacyFields.map((field) => {
            const ocrPct = toPct(field.ocr_confidence);
            return (
              <div
                key={field.id}
                className="flex items-center justify-between rounded-xl border border-border-subtle bg-surface px-2.5 py-2 text-[11px]"
              >
                <span className="font-medium text-text-secondary">{field.field_name}</span>
                <span className="font-semibold tabular-nums text-text-primary">
                  {ocrPct !== null ? `${ocrPct}%` : "Tidak tersedia dari provider"}
                </span>
              </div>
            );
          })}
        </div>
      ) : null}

      {blockingOrWarnFindings.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          {blockingOrWarnFindings.map((finding, idx) => (
            <div
              key={`${finding.rule_code}-${finding.line_item_id ?? idx}`}
              className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
                finding.severity === "error"
                  ? "border-danger-border bg-danger-soft/50 text-danger"
                  : "border-warning-border bg-warning-soft/50 text-warning"
              }`}
            >
              {finding.severity === "error" ? (
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              )}
              <span>{finding.message}</span>
            </div>
          ))}
        </div>
      ) : summary && !summary.blocking_rules_present ? (
        <div className="flex items-center gap-2 text-[11px] text-success">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>Tidak ada pelanggaran aturan bisnis kritikal pada isian saat ini.</span>
        </div>
      ) : null}

      {policy?.calibration_note ? (
        <Alert
          tone="info"
          title="Catatan Kalibrasi"
          message={policy.calibration_note}
        />
      ) : null}
    </div>
  );
}
