"""Phase 14 tests: Recipe POS Consumption, WA Receipt Intake & Daily Expiry Scheduler."""

from __future__ import annotations

import hashlib
import hmac
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.api.v1.endpoints.ocr import get_object_storage_dependency, get_ocr_provider_dependency
from app.core.config.settings import Settings, get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.base import Base
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.notification import Notification
from app.db.models.product import Product
from app.db.models.store import Store
from app.db.models.user import User
from app.db.models.whatsapp_ops import WhatsAppReceiptIntake, WhatsAppUserLink
from app.db.session import DatabaseManager
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import MockOCRProvider, OCRProviderResult
from app.main import create_app
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date
from app.modules.notifications.daily_expiry_scheduler import DailyExpiryMonitoringScheduler
from app.modules.whatsapp.service import WhatsAppBotService


def _make_receipt_png(seed: int = 1) -> bytes:
    img = Image.new("RGB", (900, 1200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for idx in range(16):
        y = 40 + idx * 60
        draw.rectangle([40, y, 860, y + 18], fill=(15, 15, 15))
        draw.text((60, y + 2), f"NOTA WA KULAKAN #{seed}-{idx}", fill=(245, 245, 245))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _sign_meta(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _login(client: TestClient, email: str, password: str = "Phase14Pass!123") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.unit
def test_phase14_whatsapp_receipt_intake_and_daily_expiry_scheduler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "phase14.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", db_url)
    get_settings.cache_clear()

    app_secret = "meta-test-secret-12345"
    settings = Settings(
        _env_file=None,
        app_env="test",
        app_base_url="https://app.kulakan.id",
        database_url=db_url,
        database_direct_url=db_url,
        storage_provider="local",
        storage_local_root=str(tmp_path / "wa_ocr_storage"),
        ocr_provider="mock",
        whatsapp_mode="production",
        whatsapp_app_secret=app_secret,
        whatsapp_access_token="meta-server-only-token",
        whatsapp_phone_number_id="100200300",
        whatsapp_verify_token="verify-tok",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(bind=db_manager.engine)
    storage = LocalPrivateObjectStorage(tmp_path / "wa_ocr_storage")
    mock_ocr = MockOCRProvider()

    app = create_app(settings=settings, db_manager=db_manager)
    app.dependency_overrides[get_object_storage_dependency] = lambda: storage
    app.dependency_overrides[get_ocr_provider_dependency] = lambda: mock_ocr

    now = datetime.now(UTC)
    today = to_business_date(now, DEFAULT_BUSINESS_TIMEZONE)

    with db_manager.session_factory() as db:
        store_a = Store(name="Warung Sate Phase14", status="active", expiry_warning_days=5)
        store_b = Store(name="Warung Lain Phase14", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        owner_a = User(
            store_id=store_a.id,
            email="owner.a@phase14.kulakan.id",
            full_name="Pemilik A",
            password_hash=hash_password("Phase14Pass!123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner.b@phase14.kulakan.id",
            full_name="Pemilik B",
            password_hash=hash_password("Phase14Pass!123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        supplier_user = User(
            store_id=store_a.id,
            email="supplier@phase14.kulakan.id",
            full_name="Akun Pemasok",
            password_hash=hash_password("Phase14Pass!123"),
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        db.add_all([owner_a, owner_b, supplier_user])
        db.flush()

        # Verified WhatsApp link for UMKM owner A & (forbidden) supplier user
        db.add_all(
            [
                WhatsAppUserLink(
                    store_id=store_a.id,
                    user_id=owner_a.id,
                    phone_e164="+628111111111",
                    status="verified",
                    verified_at=now,
                ),
                WhatsAppUserLink(
                    store_id=store_a.id,
                    user_id=supplier_user.id,
                    phone_e164="+628222222222",
                    status="verified",
                    verified_at=now,
                ),
            ]
        )

        # Products & Batches for Daily Expiry Monitoring Scheduler test
        ayam = Product(
            store_id=store_a.id,
            name="Daging Ayam",
            normalized_name="daging ayam",
            category="Protein",
            catalog_type="ingredient",
            unit="gram",
            sale_price=Decimal("0.00"),
            status="active",
        )
        db.add(ayam)
        db.flush()
        db.add_all(
            [
                InventoryBatch(
                    store_id=store_a.id,
                    product_id=ayam.id,
                    batch_code="SCH-CONF",
                    source_type="store_owned",
                    origin_classification="verified_purchase",
                    product_name_snapshot="Daging Ayam",
                    unit_snapshot="gram",
                    received_at=now,
                    initial_quantity=1000,
                    remaining_quantity=1000,
                    expiry_date=today + timedelta(days=2),
                    expiration_status="known",
                    expiry_source="manual",
                    expiry_confirmed=True,
                    status="active",
                ),
                InventoryBatch(
                    store_id=store_a.id,
                    product_id=ayam.id,
                    batch_code="SCH-EST",
                    source_type="store_owned",
                    origin_classification="verified_purchase",
                    product_name_snapshot="Daging Ayam",
                    unit_snapshot="gram",
                    received_at=now,
                    initial_quantity=800,
                    remaining_quantity=800,
                    expiry_date=today + timedelta(days=3),
                    expiration_status="known",
                    expiry_source="default_shelf_life_estimated",
                    expiry_confirmed=False,
                    status="active",
                ),
                InventoryBatch(
                    store_id=store_a.id,
                    product_id=ayam.id,
                    batch_code="SCH-MISS",
                    source_type="store_owned",
                    origin_classification="manual_intake",
                    product_name_snapshot="Daging Ayam",
                    unit_snapshot="gram",
                    received_at=now,
                    initial_quantity=500,
                    remaining_quantity=500,
                    expiry_date=None,
                    expiration_status="unknown_needs_inspection",
                    expiry_source="none",
                    expiry_confirmed=False,
                    requires_expiry_inspection=True,
                    status="pending_inspection",
                ),
            ]
        )
        db.commit()
        store_a_id = store_a.id

    # ------------------------------------------------------------------
    # PART 1: Official Meta Cloud API Webhook -> Existing OCRService
    # ------------------------------------------------------------------
    png_bytes = _make_receipt_png(14)
    sent_replies: list[tuple[str, str]] = []
    fail_meta_reply = {"flag": False}
    fail_media_download = {"flag": False}

    def fake_http_get(url: str, headers: dict[str, str], _timeout: float) -> httpx.Response:
        assert headers.get("Authorization") == "Bearer meta-server-only-token"
        if fail_media_download["flag"]:
            return httpx.Response(502, request=httpx.Request("GET", url))
        if "media-ok" in url and not url.startswith("https://cdn.meta.example"):
            return httpx.Response(
                200,
                json={"url": "https://cdn.meta.example/dl/media-ok", "mime_type": "image/png"},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, content=png_bytes, request=httpx.Request("GET", url))

    def fake_http_post(
        url: str, payload: dict[str, Any], _headers: dict[str, str], _timeout: float
    ) -> httpx.Response:
        sent_replies.append((payload["to"], payload["text"]["body"]))
        if fail_meta_reply["flag"]:
            return httpx.Response(500, request=httpx.Request("POST", url))
        return httpx.Response(
            200,
            json={"messages": [{"id": f"wamid.reply.{len(sent_replies)}"}]},
            request=httpx.Request("POST", url),
        )

    def _run_webhook(payload: dict[str, Any]) -> Any:
        raw = json.dumps(payload).encode("utf-8")
        sig = _sign_meta(raw, app_secret)
        with db_manager.session_factory() as db:
            svc = WhatsAppBotService(
                db,
                settings,
                http_post=fake_http_post,
                http_get=fake_http_get,
                storage_provider=storage,
                ocr_provider=mock_ocr,
            )
            return svc.handle_production_webhook(
                raw_body=raw, signature_header=sig, payload=payload
            )

    # 1a. Verified UMKM owner sends image -> OCR succeeds -> review URL returned, NO auto-stock!
    mock_ocr.enqueue_result(
        OCRProviderResult(
            provider_name="mock",
            raw_text="NOTA PASAR\nAyam 2 x 35.000 = 70.000\nTotal: 70.000",
            regions=[],
            overall_confidence=0.85,
        )
    )
    img_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.img.001",
                                    "from": "628111111111",
                                    "type": "image",
                                    "image": {
                                        "id": "media-ok-1",
                                        "mime_type": "image/png",
                                        "caption": "Nota belanja pagi",
                                    },
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    ack1 = _run_webhook(img_payload)
    assert ack1.processed_count == 1
    assert ack1.duplicate_count == 0
    assert "/ocr?document_id=" in sent_replies[-1][1]
    assert "Stok BELUM berubah" in sent_replies[-1][1]

    # 1b. Duplicate webhook with same wamid -> idempotent!
    ack_dup = _run_webhook(img_payload)
    assert ack_dup.duplicate_count == 1
    assert ack_dup.processed_count == 0

    # 1c. Unlinked phone & supplier account rejected cleanly
    unlinked_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.img.unlinked",
                                    "from": "628999999999",
                                    "type": "image",
                                    "image": {"id": "media-ok-x", "mime_type": "image/png"},
                                },
                                {
                                    "id": "wamid.img.supplier",
                                    "from": "628222222222",
                                    "type": "image",
                                    "image": {"id": "media-ok-y", "mime_type": "image/png"},
                                },
                            ]
                        }
                    }
                ]
            }
        ]
    }
    ack_unv = _run_webhook(unlinked_payload)
    assert ack_unv.unverified_count == 2

    # 1d. Unsupported file (video) -> polite rejection
    vid_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.vid.001",
                                    "from": "628111111111",
                                    "type": "video",
                                    "video": {"mime_type": "video/mp4"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    ack_vid = _run_webhook(vid_payload)
    assert ack_vid.processed_count == 1
    assert "FOTO nota" in sent_replies[-1][1]

    # 1e. Media download failure -> graceful Web fallback reply
    fail_media_download["flag"] = True
    dl_fail_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.img.dlfail",
                                    "from": "628111111111",
                                    "type": "image",
                                    "image": {"id": "media-ok-fail", "mime_type": "image/png"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    _run_webhook(dl_fail_payload)
    assert "gagal diunduh" in sent_replies[-1][1]
    fail_media_download["flag"] = False

    # 1f. Meta reply API failure -> receipt STILL preserved in DB!
    fail_meta_reply["flag"] = True
    mock_ocr.enqueue_result(
        OCRProviderResult(
            provider_name="mock",
            raw_text="NOTA 2\nBumbu 1 x 20.000 = 20.000\nTotal: 20.000",
            regions=[],
            overall_confidence=0.9,
        )
    )
    reply_fail_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.img.replyfail",
                                    "from": "628111111111",
                                    "type": "image",
                                    "image": {"id": "media-ok-2", "mime_type": "image/png"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    _run_webhook(reply_fail_payload)
    fail_meta_reply["flag"] = False

    with db_manager.session_factory() as db:
        saved_fail = db.scalars(
            select(WhatsAppReceiptIntake).where(
                WhatsAppReceiptIntake.wamid == "wamid.img.replyfail"
            )
        ).first()
        assert saved_fail is not None
        assert saved_fail.ocr_document_id is not None
        assert saved_fail.intake_status == "ocr_ready_for_review"
        assert saved_fail.reply_delivery_status == "failed"
        assert saved_fail.error_message == "meta_http_500"
        first_doc_id = (
            db.scalars(
                select(WhatsAppReceiptIntake).where(WhatsAppReceiptIntake.wamid == "wamid.img.001")
            )
            .first()
            .ocr_document_id  # type: ignore[union-attr]
        )

    # 1g. Review link strictly requires auth & tenant scope (NO public bearer bypass!)
    with TestClient(app) as client:
        assert client.get(f"/api/v1/ocr/documents/{first_doc_id}").status_code == 401
        h_a = _login(client, "owner.a@phase14.kulakan.id")
        h_b = _login(client, "owner.b@phase14.kulakan.id")
        assert client.get(f"/api/v1/ocr/documents/{first_doc_id}", headers=h_a).status_code == 200
        assert client.get(f"/api/v1/ocr/documents/{first_doc_id}", headers=h_b).status_code == 403

        # Authenticated demo intake endpoint works end-to-end
        mock_ocr.enqueue_result(
            OCRProviderResult(
                provider_name="mock",
                raw_text="NOTA DEMO\nSawi 3 x 5.000 = 15.000\nTotal: 15.000",
                regions=[],
                overall_confidence=0.88,
            )
        )
        demo_resp = client.post(
            "/api/v1/whatsapp/ops/intake-receipt-demo",
            headers=h_a,
            files={"file": ("demo.png", _make_receipt_png(99), "image/png")},
            data={"caption": "Uji coba demo WA"},
        )
        assert demo_resp.status_code == 201, demo_resp.text
        assert demo_resp.json()["requires_web_login_to_review"] is True
        assert demo_resp.json()["auto_approved"] is False

        # ------------------------------------------------------------------
        # PART 2: Additional Requirement — Daily Expiry Monitoring Scheduler
        # ------------------------------------------------------------------
        scheduler = DailyExpiryMonitoringScheduler(db_manager, enabled=True)
        run1 = scheduler.run_once(as_of_date=today)
        assert run1["status"] == "ok"
        assert run1["confirmed_batches"] == 1
        assert run1["estimated_batches"] == 1
        assert run1["missing_expiry_batches"] == 1
        assert run1["created"] == 2  # SCH-CONF + SCH-EST (SCH-MISS never gets fabricated date!)

        # Idempotent re-run -> ZERO duplicate notifications!
        run2 = scheduler.run_once(as_of_date=today)
        assert run2["created"] == 0
        assert run2["deduplicated"] == 2

        # Verify provenance wording: estimated clearly labeled [Perkiraan], NOT verified fact!
        with db_manager.session_factory() as db:
            notifs = list(
                db.scalars(select(Notification).where(Notification.store_id == store_a_id)).all()
            )
            assert len(notifs) == 2
            by_code = {n.metadata_json["batch_code"]: n for n in notifs if n.metadata_json}
            assert by_code["SCH-CONF"].metadata_json["expiry_provenance"] == "confirmed"
            assert "[Perkiraan]" not in by_code["SCH-CONF"].title
            assert by_code["SCH-EST"].metadata_json["expiry_provenance"] == "estimated"
            assert "[Perkiraan]" in by_code["SCH-EST"].title
            est_notif_id = by_code["SCH-EST"].id

        # Manual "Periksa Peringatan" endpoint stays 100% synced & deduplicated!
        manual_eval = client.post("/api/v1/notifications/evaluate", headers=h_a, json={})
        assert manual_eval.status_code == 200, manual_eval.text
        assert manual_eval.json()["created_count"] == 0
        assert manual_eval.json()["deduplicated_existing_count"] == 2
        assert manual_eval.json()["expiry_alerts_active"] == 2

        # Scheduler status endpoint returns clean health & manual fallback info
        st_resp = client.get("/api/v1/notifications/scheduler-status", headers=h_a)
        assert st_resp.status_code == 200, st_resp.text
        assert st_resp.json()["manual_fallback_endpoint"] == "/api/v1/notifications/evaluate"

        # Expiry notification traces cleanly through Jejak Nota
        notif_trace = client.get(f"/api/v1/traceability/notifications/{est_notif_id}", headers=h_a)
        assert notif_trace.status_code == 200, notif_trace.text
        assert notif_trace.json()["batch"]["batch_code"] == "SCH-EST"
        assert notif_trace.json()["batch"]["expiry_confirmed"] is False

    db_manager.dispose()
