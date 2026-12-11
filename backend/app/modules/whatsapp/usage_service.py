"""Phase 8 WhatsApp Usage Tracking, Meta Indonesia Cost Estimator, Quotas & Templates."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.whatsapp_ops import (
    WhatsAppMessageTemplate,
    WhatsAppStoreQuota,
    WhatsAppUsageRecord,
)
from app.modules.audit.service import AuditService
from app.modules.whatsapp.ops_schemas import (
    BuildSupplierWhatsAppLinkRequest,
    BuildSupplierWhatsAppLinkResponse,
    CreateWhatsAppTemplateRequest,
    SupplierWhatsAppTemplateItem,
    SupplierWhatsAppTemplateKey,
    SupplierWhatsAppTemplatesResponse,
    UpdateSupplierWhatsAppTemplatesRequest,
    UpdateWhatsAppQuotaRequest,
    UpdateWhatsAppTemplateRequest,
    WhatsAppQuotaResponse,
    WhatsAppRateCardResponse,
    WhatsAppTemplateApprovalStatus,
    WhatsAppTemplateCategory,
    WhatsAppTemplateListResponse,
    WhatsAppTemplateResponse,
    WhatsAppUsageSummaryResponse,
)
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)

_TWO_DEC = Decimal("0.01")

# Verified Indonesia (+62) Meta WhatsApp Cloud API rate card (2025/2026)
META_ID_RATE_INBOUND_IDR = Decimal("0.00")
META_ID_RATE_SERVICE_IDR = Decimal("356.65")
META_ID_RATE_UTILITY_IDR = Decimal("356.65")
META_ID_RATE_AUTH_IDR = Decimal("356.65")
META_ID_RATE_MARKETING_IDR = Decimal("586.33")
META_ID_FREE_SERVICE_MONTHLY = 1000
INDONESIA_PPN_RATE_PCT = Decimal("11.00")

_CATEGORY_RATE_MAP: dict[str, Decimal] = {
    "inbound_free": META_ID_RATE_INBOUND_IDR,
    "service": META_ID_RATE_SERVICE_IDR,
    "utility": META_ID_RATE_UTILITY_IDR,
    "authentication": META_ID_RATE_AUTH_IDR,
    "marketing": META_ID_RATE_MARKETING_IDR,
}

SUPPLIER_WA_PLACEHOLDERS: tuple[str, ...] = (
    "{nama_pemasok}",
    "{kode_pemasok}",
    "{nama_toko}",
    "{tanggal}",
    "{detail}",
    "{link}",
)

DEFAULT_SUPPLIER_WA_TEMPLATES: tuple[tuple[SupplierWhatsAppTemplateKey, str, str], ...] = (
    (
        SupplierWhatsAppTemplateKey.CONFIRM,
        "Konfirmasi Mitra",
        (
            "Halo {nama_pemasok}, ini {nama_toko}. Nomor WhatsApp ini terdaftar untuk "
            "koordinasi pasokan ({kode_pemasok}). Mohon konfirmasi jika sudah sesuai."
        ),
    ),
    (
        SupplierWhatsAppTemplateKey.RECEIPT,
        "Terima Barang",
        (
            "Halo {nama_pemasok}, barang kiriman untuk {nama_toko} sudah kami terima pada "
            "{tanggal}. Detail: {detail}. Terima kasih."
        ),
    ),
    (
        SupplierWhatsAppTemplateKey.RESTOCK,
        "Order / Restok",
        (
            "Halo {nama_pemasok}, {nama_toko} ingin memesan restok pada {tanggal}. "
            "Detail: {detail}. Mohon info ketersediaannya."
        ),
    ),
    (
        SupplierWhatsAppTemplateKey.ACTIVATION,
        "Undangan Portal",
        (
            "Halo {nama_pemasok}, silakan aktifkan Portal Pemasok {nama_toko} melalui "
            "tautan berikut: {link} (Kode: {kode_pemasok})."
        ),
    ),
)

_DEFAULT_SUPPLIER_WA_MAP: dict[SupplierWhatsAppTemplateKey, tuple[str, str]] = {
    key: (label, body) for key, label, body in DEFAULT_SUPPLIER_WA_TEMPLATES
}


def render_supplier_wa_template(body: str, variables: dict[str, str]) -> str:
    """Safely substitute `{token}` placeholders without risking format-string injection."""
    rendered = body
    for token, value in variables.items():
        rendered = rendered.replace(token, value)
    return rendered.strip()


class WhatsAppUsageAndTemplateService:
    """Manages per-store WhatsApp quotas, cost telemetry, delivery status updates & templates."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def get_rate_card() -> WhatsAppRateCardResponse:
        return WhatsAppRateCardResponse(
            region="Indonesia (+62)",
            source_note=(
                "Referensi tarif Meta WhatsApp Cloud API Indonesia (per pesan terkirim, "
                "termasuk 1.000 pesan Service gratis/bulan/nomor bisnis; belum termasuk "
                "PPN 11% apabila ditagihkan lokal)."
            ),
            inbound_idr=META_ID_RATE_INBOUND_IDR,
            service_idr=META_ID_RATE_SERVICE_IDR,
            utility_idr=META_ID_RATE_UTILITY_IDR,
            authentication_idr=META_ID_RATE_AUTH_IDR,
            marketing_idr=META_ID_RATE_MARKETING_IDR,
            free_service_monthly_allowance=META_ID_FREE_SERVICE_MONTHLY,
            ppn_rate_pct=INDONESIA_PPN_RATE_PCT,
        )

    def get_or_create_quota(self, store_id: uuid.UUID) -> WhatsAppStoreQuota:
        quota = self._session.scalar(
            select(WhatsAppStoreQuota).where(WhatsAppStoreQuota.store_id == store_id)
        )
        if quota is None:
            quota = WhatsAppStoreQuota(
                store_id=store_id,
                monthly_outbound_limit=1000,
                monthly_utility_limit=300,
                monthly_budget_cap_idr=Decimal("150000.00"),
                free_service_monthly_allowance=META_ID_FREE_SERVICE_MONTHLY,
                allow_proactive_alerts=True,
                alert_on_quota_pct=80,
            )
            self._session.add(quota)
            self._session.flush()
        return quota

    def update_quota(
        self,
        store_id: uuid.UUID,
        payload: UpdateWhatsAppQuotaRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> WhatsAppQuotaResponse:
        quota = self.get_or_create_quota(store_id)
        if payload.monthly_outbound_limit is not None:
            quota.monthly_outbound_limit = payload.monthly_outbound_limit
        if payload.monthly_utility_limit is not None:
            quota.monthly_utility_limit = payload.monthly_utility_limit
        if payload.monthly_budget_cap_idr is not None:
            quota.monthly_budget_cap_idr = payload.monthly_budget_cap_idr
        if payload.allow_proactive_alerts is not None:
            quota.allow_proactive_alerts = payload.allow_proactive_alerts
        if payload.alert_on_quota_pct is not None:
            quota.alert_on_quota_pct = payload.alert_on_quota_pct
        quota.updated_by = actor_user_id
        self._session.commit()
        self._session.expire_all()
        return self._serialize_quota(self.get_or_create_quota(store_id))

    def check_outbound_quota(
        self,
        store_id: uuid.UUID,
        *,
        category: str,
        channel_mode: str,
    ) -> tuple[Decimal, bool]:
        """Validate store monthly quota/budget and return cost + free-tier status."""
        quota = self.get_or_create_quota(store_id)
        summary = self.get_monthly_usage_summary(store_id)

        if category == "service":
            within_free = summary.service_count < quota.free_service_monthly_allowance
            est_cost = Decimal("0.00") if within_free else META_ID_RATE_SERVICE_IDR
        else:
            within_free = category == "inbound_free"
            est_cost = _CATEGORY_RATE_MAP.get(category, META_ID_RATE_UTILITY_IDR)

        if channel_mode == "demo":
            return Decimal("0.00"), True

        if (
            quota.monthly_outbound_limit > 0
            and summary.outbound_production_count >= quota.monthly_outbound_limit
        ):
            raise ForbiddenError(
                "Kuota pesan keluar WhatsApp bulanan toko telah tercapai. "
                "Gunakan aplikasi web Kulakan atau tingkatkan batas kuota di Pengaturan."
            )
        if (
            category == "utility"
            and quota.monthly_utility_limit > 0
            and summary.utility_count >= quota.monthly_utility_limit
        ):
            raise ForbiddenError(
                "Kuota pesan notifikasi Utility bulanan telah tercapai. "
                "Pantau peringatan operasional melalui dashboard web Kulakan."
            )
        projected_cost = summary.estimated_cost_before_tax_idr + est_cost
        if quota.monthly_budget_cap_idr > 0 and projected_cost > quota.monthly_budget_cap_idr:
            raise ForbiddenError(
                "Batas anggaran WhatsApp bulanan toko telah tercapai. "
                "Gunakan dashboard web Kulakan untuk operasional tanpa biaya pesan."
            )
        return est_cost, within_free

    def record_usage(
        self,
        *,
        store_id: uuid.UUID,
        user_link_id: uuid.UUID | None,
        direction: str,
        channel_mode: str,
        message_category: str,
        delivery_status: str,
        estimated_cost_idr: Decimal,
        within_free_tier: bool,
        wamid: str | None = None,
        template_name: str | None = None,
        command_name: str | None = None,
        failure_reason: str | None = None,
    ) -> WhatsAppUsageRecord:
        now = datetime.now(UTC)
        rec = WhatsAppUsageRecord(
            store_id=store_id,
            user_link_id=user_link_id,
            wamid=wamid,
            direction=direction,
            channel_mode=channel_mode,
            message_category=message_category,
            template_name=template_name,
            command_name=command_name,
            delivery_status=delivery_status,
            failure_reason=failure_reason,
            estimated_cost_idr=estimated_cost_idr.quantize(_TWO_DEC, rounding=ROUND_HALF_UP),
            billable=(estimated_cost_idr > 0 and channel_mode == "production"),
            within_free_tier=within_free_tier,
            sent_at=now if direction == "outbound" and delivery_status == "sent" else None,
        )
        self._session.add(rec)
        self._session.flush()
        return rec

    def apply_delivery_status_update(
        self,
        *,
        wamid: str,
        status: str,
        failure_reason: str | None = None,
    ) -> bool:
        """Apply Meta Cloud API delivery webhook (`sent`/`delivered`/`read`/`failed`)."""
        rec = self._session.scalar(
            select(WhatsAppUsageRecord).where(WhatsAppUsageRecord.wamid == wamid)
        )
        if rec is None:
            return False
        if status not in ("sent", "delivered", "read", "failed"):
            return False

        now = datetime.now(UTC)
        rec.delivery_status = status
        if status == "sent" and rec.sent_at is None:
            rec.sent_at = now
        elif status == "delivered":
            rec.delivered_at = now
        elif status == "read":
            rec.read_at = now
        elif status == "failed":
            rec.failure_reason = failure_reason or "Meta Cloud API delivery failed"
            rec.billable = False
            rec.estimated_cost_idr = Decimal("0.00")
        self._session.flush()
        return True

    def get_monthly_usage_summary(
        self,
        store_id: uuid.UUID,
        *,
        now: datetime | None = None,
    ) -> WhatsAppUsageSummaryResponse:
        ref = now or datetime.now(UTC)
        month_start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        period_month = ref.strftime("%Y-%m")

        quota = self.get_or_create_quota(store_id)
        records = list(
            self._session.scalars(
                select(WhatsAppUsageRecord).where(
                    WhatsAppUsageRecord.store_id == store_id,
                    WhatsAppUsageRecord.created_at >= month_start,
                )
            ).all()
        )

        inbound_count = 0
        outbound_prod = 0
        outbound_demo = 0
        service_count = 0
        utility_count = 0
        failed_count = 0
        cost_before_tax = Decimal("0.00")

        for r in records:
            if r.direction == "inbound":
                inbound_count += 1
            else:
                if r.channel_mode == "production":
                    outbound_prod += 1
                else:
                    outbound_demo += 1
            if r.message_category == "service" and r.channel_mode == "production":
                service_count += 1
            if r.message_category == "utility" and r.channel_mode == "production":
                utility_count += 1
            if r.delivery_status == "failed":
                failed_count += 1
            if r.channel_mode == "production":
                cost_before_tax += r.estimated_cost_idr

        cost_before_tax = cost_before_tax.quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
        ppn = (cost_before_tax * INDONESIA_PPN_RATE_PCT / Decimal("100")).quantize(
            _TWO_DEC, rounding=ROUND_HALF_UP
        )
        total_with_tax = (cost_before_tax + ppn).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)

        free_remaining = max(0, quota.free_service_monthly_allowance - service_count)
        util_pct = (
            (
                Decimal(outbound_prod) / Decimal(quota.monthly_outbound_limit) * Decimal("100")
            ).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
            if quota.monthly_outbound_limit > 0
            else Decimal("0.00")
        )
        warning_triggered = util_pct >= Decimal(quota.alert_on_quota_pct)

        return WhatsAppUsageSummaryResponse(
            store_id=store_id,
            period_month=period_month,
            inbound_count=inbound_count,
            outbound_production_count=outbound_prod,
            outbound_demo_count=outbound_demo,
            service_count=service_count,
            utility_count=utility_count,
            failed_count=failed_count,
            free_service_remaining=free_remaining,
            estimated_cost_before_tax_idr=cost_before_tax,
            estimated_ppn_idr=ppn,
            estimated_total_cost_idr=total_with_tax,
            quota=self._serialize_quota(quota),
            quota_utilization_pct=util_pct,
            quota_warning_triggered=warning_triggered,
            rate_card=self.get_rate_card(),
        )

    def list_templates(self, store_id: uuid.UUID) -> WhatsAppTemplateListResponse:
        rows = list(
            self._session.scalars(
                select(WhatsAppMessageTemplate)
                .where(WhatsAppMessageTemplate.store_id == store_id)
                .order_by(WhatsAppMessageTemplate.created_at.desc())
            ).all()
        )
        return WhatsAppTemplateListResponse(
            items=[self._serialize_template(r) for r in rows],
            total=len(rows),
        )

    def create_template(
        self,
        store_id: uuid.UUID,
        payload: CreateWhatsAppTemplateRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> WhatsAppTemplateResponse:
        name_clean = payload.template_name.strip().lower().replace(" ", "_")
        lang_clean = payload.language_code.strip().lower()
        existing = self._session.scalar(
            select(WhatsAppMessageTemplate).where(
                WhatsAppMessageTemplate.store_id == store_id,
                WhatsAppMessageTemplate.template_name == name_clean,
                WhatsAppMessageTemplate.language_code == lang_clean,
            )
        )
        if existing is not None:
            raise ConflictError(
                f"Template WhatsApp '{name_clean}' ({lang_clean}) sudah terdaftar pada toko ini."
            )
        tpl = WhatsAppMessageTemplate(
            store_id=store_id,
            template_name=name_clean,
            purpose_code=payload.purpose_code.strip().lower(),
            category=payload.category.value,
            language_code=lang_clean,
            body_preview=payload.body_preview.strip(),
            meta_approval_status=payload.meta_approval_status.value,
            is_active=True,
            created_by=actor_user_id,
        )
        self._session.add(tpl)
        self._session.commit()
        self._session.expire_all()
        refreshed = self._session.get(WhatsAppMessageTemplate, tpl.id)
        assert refreshed is not None
        return self._serialize_template(refreshed)

    def update_template(
        self,
        store_id: uuid.UUID,
        template_id: uuid.UUID,
        payload: UpdateWhatsAppTemplateRequest,
    ) -> WhatsAppTemplateResponse:
        tpl = self._session.scalar(
            select(WhatsAppMessageTemplate).where(
                WhatsAppMessageTemplate.store_id == store_id,
                WhatsAppMessageTemplate.id == template_id,
            )
        )
        if tpl is None:
            raise NotFoundError("Template pesan WhatsApp tidak ditemukan.")
        if payload.body_preview is not None:
            tpl.body_preview = payload.body_preview.strip()
        if payload.meta_approval_status is not None:
            tpl.meta_approval_status = payload.meta_approval_status.value
        if payload.is_active is not None:
            tpl.is_active = payload.is_active
        self._session.commit()
        self._session.expire_all()
        refreshed = self._session.get(WhatsAppMessageTemplate, template_id)
        assert refreshed is not None
        return self._serialize_template(refreshed)

    @staticmethod
    def _serialize_quota(q: WhatsAppStoreQuota) -> WhatsAppQuotaResponse:
        return WhatsAppQuotaResponse(
            store_id=q.store_id,
            monthly_outbound_limit=q.monthly_outbound_limit,
            monthly_utility_limit=q.monthly_utility_limit,
            monthly_budget_cap_idr=q.monthly_budget_cap_idr,
            free_service_monthly_allowance=q.free_service_monthly_allowance,
            allow_proactive_alerts=q.allow_proactive_alerts,
            alert_on_quota_pct=q.alert_on_quota_pct,
        )

    @staticmethod
    def _serialize_template(t: WhatsAppMessageTemplate) -> WhatsAppTemplateResponse:
        return WhatsAppTemplateResponse(
            id=t.id,
            store_id=t.store_id,
            template_name=t.template_name,
            purpose_code=t.purpose_code,
            category=WhatsAppTemplateCategory(t.category),
            language_code=t.language_code,
            body_preview=t.body_preview,
            meta_approval_status=WhatsAppTemplateApprovalStatus(t.meta_approval_status),
            is_active=t.is_active,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )

    # ---- Customizable Supplier WhatsApp Web Chat Templates & Link Builder ----

    def get_supplier_web_templates(
        self, store_id: uuid.UUID
    ) -> SupplierWhatsAppTemplatesResponse:
        """Return store-customized supplier WhatsApp Web formats merged with defaults."""
        store = self._session.get(Store, store_id)
        if store is None:
            raise NotFoundError("Toko tidak ditemukan.")

        allowed_names = [key.value for key, _, _ in DEFAULT_SUPPLIER_WA_TEMPLATES]
        saved_rows = list(
            self._session.scalars(
                select(WhatsAppMessageTemplate).where(
                    WhatsAppMessageTemplate.store_id == store_id,
                    WhatsAppMessageTemplate.template_name.in_(allowed_names),
                    WhatsAppMessageTemplate.is_active.is_(True),
                )
            ).all()
        )
        saved_by_key = {row.template_name: row for row in saved_rows}

        items: list[SupplierWhatsAppTemplateItem] = []
        for key, label, default_body in DEFAULT_SUPPLIER_WA_TEMPLATES:
            custom_row = saved_by_key.get(key.value)
            items.append(
                SupplierWhatsAppTemplateItem(
                    key=key,
                    label=label,
                    body=custom_row.body_preview if custom_row is not None else default_body,
                    is_custom=custom_row is not None,
                    updated_at=custom_row.updated_at if custom_row is not None else None,
                )
            )
        return SupplierWhatsAppTemplatesResponse(
            store_id=store.id,
            store_name=store.name,
            placeholders=list(SUPPLIER_WA_PLACEHOLDERS),
            items=items,
        )

    def upsert_supplier_web_templates(
        self,
        store_id: uuid.UUID,
        payload: UpdateSupplierWhatsAppTemplatesRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> SupplierWhatsAppTemplatesResponse:
        """Save or update store-customized supplier WhatsApp Web message templates."""
        store = self._session.get(Store, store_id)
        if store is None:
            raise NotFoundError("Toko tidak ditemukan.")

        updated_keys: list[str] = []
        for entry in payload.templates:
            cleaned_body = entry.body.strip()
            if len(cleaned_body) < 5:
                raise ValidationAppError("Isi format pesan WhatsApp minimal 5 karakter.")
            existing = self._session.scalar(
                select(WhatsAppMessageTemplate).where(
                    WhatsAppMessageTemplate.store_id == store_id,
                    WhatsAppMessageTemplate.template_name == entry.key.value,
                    WhatsAppMessageTemplate.language_code == "id",
                )
            )
            if existing is not None:
                existing.body_preview = cleaned_body
                existing.is_active = True
            else:
                self._session.add(
                    WhatsAppMessageTemplate(
                        store_id=store_id,
                        template_name=entry.key.value,
                        purpose_code=entry.key.value,
                        category=WhatsAppTemplateCategory.UTILITY.value,
                        language_code="id",
                        body_preview=cleaned_body,
                        meta_approval_status=WhatsAppTemplateApprovalStatus.APPROVED.value,
                        is_active=True,
                        created_by=actor_user_id,
                    )
                )
            updated_keys.append(entry.key.value)

        audit = AuditService(self._session)
        audit.record_event(
            store_id=store_id,
            actor_id=actor_user_id,
            action="whatsapp_supplier_templates.updated",
            entity_type="store",
            entity_id=store_id,
            metadata={"template_keys": sorted(set(updated_keys))},
        )
        self._session.commit()
        audit.emit_committed_events()
        self._session.expire_all()
        return self.get_supplier_web_templates(store_id)

    def reset_supplier_web_templates(
        self,
        store_id: uuid.UUID,
        *,
        key: SupplierWhatsAppTemplateKey | None = None,
        actor_user_id: uuid.UUID,
    ) -> SupplierWhatsAppTemplatesResponse:
        """Reset one or all supplier WhatsApp Web templates back to default Kulakan text."""
        target_keys = (
            [key.value]
            if key is not None
            else [k.value for k, _, _ in DEFAULT_SUPPLIER_WA_TEMPLATES]
        )
        rows = list(
            self._session.scalars(
                select(WhatsAppMessageTemplate).where(
                    WhatsAppMessageTemplate.store_id == store_id,
                    WhatsAppMessageTemplate.template_name.in_(target_keys),
                )
            ).all()
        )
        for row in rows:
            self._session.delete(row)

        audit = AuditService(self._session)
        audit.record_event(
            store_id=store_id,
            actor_id=actor_user_id,
            action="whatsapp_supplier_templates.reset",
            entity_type="store",
            entity_id=store_id,
            metadata={"template_keys": target_keys},
        )
        self._session.commit()
        audit.emit_committed_events()
        self._session.expire_all()
        return self.get_supplier_web_templates(store_id)

    def build_supplier_whatsapp_link(
        self,
        store_id: uuid.UUID,
        payload: BuildSupplierWhatsAppLinkRequest,
    ) -> BuildSupplierWhatsAppLinkResponse:
        """Build a tenant-scoped WhatsApp Web confirmation URL for a store supplier."""
        supplier = self._session.scalar(
            select(Supplier).where(
                Supplier.id == payload.supplier_id,
                Supplier.store_id == store_id,
            )
        )
        if supplier is None:
            raise NotFoundError("Mitra pemasok tidak ditemukan di toko ini.")

        phone_e164 = supplier.whatsapp_phone_e164
        if not phone_e164:
            raise ValidationAppError(
                "Nomor WhatsApp pemasok belum dikonfirmasi. "
                "Lengkapi nomor WhatsApp terlebih dahulu."
            )

        digits = "".join(ch for ch in phone_e164 if ch.isdigit())
        if not digits:
            raise ValidationAppError("Nomor WhatsApp pemasok tidak valid.")

        templates_res = self.get_supplier_web_templates(store_id)
        selected_body = next(
            (item.body for item in templates_res.items if item.key == payload.template_key),
            _DEFAULT_SUPPLIER_WA_MAP[payload.template_key][1],
        )
        today_str = datetime.now(UTC).strftime("%d/%m/%Y")
        raw_message = (
            payload.message_override.strip()
            if payload.message_override and payload.message_override.strip()
            else selected_body
        )
        rendered = render_supplier_wa_template(
            raw_message,
            {
                "{nama_pemasok}": supplier.name,
                "{kode_pemasok}": supplier.supplier_code,
                "{nama_toko}": templates_res.store_name,
                "{tanggal}": today_str,
                "{detail}": (payload.detail or "-").strip() or "-",
                "{link}": (payload.link or "-").strip() or "-",
            },
        )
        wa_url = f"https://wa.me/{digits}?text={quote(rendered, safe='')}"
        return BuildSupplierWhatsAppLinkResponse(
            supplier_id=supplier.id,
            supplier_name=supplier.name,
            phone_e164=phone_e164,
            whatsapp_phone_verified=supplier.whatsapp_phone_verified,
            template_key=payload.template_key,
            rendered_message=rendered,
            whatsapp_web_url=wa_url,
        )
