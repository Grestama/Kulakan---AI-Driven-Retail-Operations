"""Integration tests for Phase 7 Voice AI REST API, RBAC, Tenant Isolation & Zero Side Effects."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.exceptions import (
    ASRProviderUnavailableError,
    ASRTimeoutError,
    ASRTranscriptionError,
    NLUInvalidOutputError,
)
from app.ai.nlu import NLUProvider, NLUResult
from app.api.v1.endpoints.voice import (
    get_asr_provider_dependency,
    get_nlu_provider_dependency,
)
from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    ProductAlias,
    StockMovement,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.speech_provider import MockASRProvider
from app.main import create_app
from app.modules.inventory.policy import get_business_today
from app.modules.products.validators import ProductStatus, normalize_catalog_text
from tests.unit.test_voice_speech import make_test_wav

PASSWORD = "Phase7VoicePass123!"
Env = tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID], object]


class _BrokenNLUProvider(NLUProvider):
    @property
    def provider_name(self) -> str:
        return "llm"

    def parse_transcript(self, transcript: str, *, language: str = "id") -> NLUResult:
        raise NLUInvalidOutputError("Malformed JSON returned by upstream LLM.")


@pytest.fixture
def voice_api_env() -> Generator[Env, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase7-voice-api-test-signing-key-with-entropy",
        speech_provider="mock",
        speech_api_key="sk-secret-never-expose-me-in-responses",
        voice_max_audio_bytes=200_000,
        voice_rate_limit_per_minute=25,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    ids: dict[str, uuid.UUID] = {}
    emails: dict[str, str] = {}
    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Oleh-Oleh Malioboro", status="active")
        store_b = Store(name="Toko Oleh-Oleh Solo", status="active")
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"], ids["store_b"] = store_a.id, store_b.id

        users_spec = {
            "owner_a": (UserRole.STORE_OWNER, store_a.id),
            "cashier_a": (UserRole.CASHIER, store_a.id),
            "admin_a": (UserRole.STORE_ADMIN, store_a.id),
            "owner_b": (UserRole.STORE_OWNER, store_b.id),
            "cashier_b": (UserRole.CASHIER, store_b.id),
            "supplier_user": (UserRole.SUPPLIER, None),
            "sysadmin": (UserRole.SYSTEM_ADMIN, None),
        }
        for key, (role, s_id) in users_spec.items():
            emails[key] = f"{key}@voice7.id"
            u = User(
                store_id=s_id,
                email=emails[key],
                full_name=key,
                password_hash=hash_password(PASSWORD),
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[key] = u.id

        sup = Supplier(
            store_id=store_a.id,
            user_id=ids["supplier_user"],
            supplier_code="SUP-V7",
            name="UMKM Bakpia V7",
            normalized_name="umkm bakpia v7",
            cooperation_status="active",
        )
        p_ori = Product(
            store_id=store_a.id,
            name="Bakpia Original",
            normalized_name=normalize_catalog_text("Bakpia Original"),
            category="Bakpia",
            unit="kotak",
            sale_price=35000,
            status=ProductStatus.ACTIVE.value,
        )
        p_cok = Product(
            store_id=store_a.id,
            name="Bakpia Cokelat",
            normalized_name=normalize_catalog_text("Bakpia Cokelat"),
            category="Bakpia",
            unit="kotak",
            sale_price=38000,
            status=ProductStatus.ACTIVE.value,
        )
        p_gep = Product(
            store_id=store_a.id,
            name="Geplak",
            normalized_name=normalize_catalog_text("Geplak"),
            category="Oleh-Oleh Manis",
            unit="besek",
            sale_price=25000,
            status=ProductStatus.ACTIVE.value,
        )
        p_inactive = Product(
            store_id=store_a.id,
            name="Yangko Nonaktif",
            normalized_name=normalize_catalog_text("Yangko Nonaktif"),
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=22000,
            status=ProductStatus.INACTIVE.value,
        )
        p_store_b = Product(
            store_id=store_b.id,
            name="Serabi Solo Eksklusif",
            normalized_name=normalize_catalog_text("Serabi Solo Eksklusif"),
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=30000,
            status=ProductStatus.ACTIVE.value,
        )
        db.add_all([sup, p_ori, p_cok, p_gep, p_inactive, p_store_b])
        db.flush()

        db.add_all(
            [
                ProductAlias(
                    product_id=p_ori.id,
                    alias="Bakpia ori",
                    normalized_alias="bakpia ori",
                    is_active=True,
                ),
                ProductAlias(
                    product_id=p_cok.id,
                    alias="Bakpia coklat",
                    normalized_alias="bakpia coklat",
                    is_active=True,
                ),
                ProductAlias(
                    product_id=p_gep.id,
                    alias="Geplak gula",
                    normalized_alias="geplak gula",
                    is_active=True,
                ),
            ]
        )

        # Seed a real Phase 6 InventoryBatch to verify Voice AI NEVER mutates stock
        batch = InventoryBatch(
            store_id=store_a.id,
            product_id=p_ori.id,
            supplier_id=None,
            batch_code="VOICE-INV-CHK-1",
            source_type="store_owned",
            product_name_snapshot=p_ori.name,
            unit_snapshot=p_ori.unit,
            received_at=datetime.now(UTC) - timedelta(hours=1),
            initial_quantity=50,
            remaining_quantity=50,
            expiry_date=get_business_today() + timedelta(days=5),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        db.add(batch)
        db.flush()
        db.add(
            StockMovement(
                store_id=store_a.id,
                batch_id=batch.id,
                product_id=p_ori.id,
                supplier_id=None,
                movement_type="stock_in",
                quantity_change=50,
                quantity_before=0,
                quantity_after=50,
                reference_type="manual_intake",
                reference_id=str(batch.id),
                reason="seed_test",
                actor_id=ids["owner_a"],
            )
        )
        ids.update(
            p_ori=p_ori.id,
            p_cok=p_cok.id,
            p_gep=p_gep.id,
            p_inactive=p_inactive.id,
            p_store_b=p_store_b.id,
            batch_a=batch.id,
        )
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in emails.items():
            resp = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]
        yield client, db_manager, tokens, ids, app


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


@pytest.mark.integration
def test_voice_api_end_to_end_prd_scenario_and_zero_inventory_side_effects(
    voice_api_env: Env,
) -> None:
    client, db_manager, tokens, ids, app = voice_api_env
    wav_bytes = make_test_wav(duration_seconds=1.0)

    # 1. Capabilities endpoint works for cashier & owner without leaking API keys
    cap = client.get("/api/v1/voice/capabilities", headers=_auth(tokens, "cashier_a"))
    assert cap.status_code == 200
    cap_body = cap.json()
    assert cap_body["raw_audio_retained"] is False
    assert cap_body["requires_human_confirmation"] is True
    assert "sk-secret" not in cap.text

    # 2. PRD exact multi-item utterance via cashier_a -> COMPLETED, human confirmation required
    app.dependency_overrides[get_asr_provider_dependency] = lambda: MockASRProvider(
        default_transcript=("Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak.")
    )
    resp = client.post(
        "/api/v1/voice/process",
        headers=_auth(tokens, "cashier_a"),
        files={"audio": ("order.wav", wav_bytes, "audio/wav")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "COMPLETED"
    assert body["requires_human_confirmation"] is True
    assert body["intent"] == "ADD_TO_CART"
    assert body["metadata"]["raw_audio_retained"] is False
    assert "sk-secret" not in resp.text

    items = body["evaluation"]["items"]
    assert [(i["matched_product_id"], i["quantity"], i["match_status"]) for i in items] == [
        (str(ids["p_ori"]), 2, "MATCHED"),
        (str(ids["p_cok"]), 1, "MATCHED"),
        (str(ids["p_gep"]), 3, "MATCHED"),
    ]
    # Phase 7 boundary: NO price/subtotal/total fields returned
    for item in items:
        assert "sale_price" not in item
        assert "subtotal" not in item
        assert "total" not in item

    # 3. Ambiguous + Not Found + Inactive + Missing Quantity -> NEEDS_CONFIRMATION
    app.dependency_overrides[get_asr_provider_dependency] = lambda: MockASRProvider(
        default_transcript=(
            "Masukkan bakpia, dua yangko nonaktif, satu serabi solo eksklusif, sama bakpia ori"
        )
    )
    resp_mixed = client.post(
        "/api/v1/voice/process",
        headers=_auth(tokens, "cashier_a"),
        files={"audio": ("mixed.wav", wav_bytes, "audio/wav")},
    )
    assert resp_mixed.status_code == 200
    mixed = resp_mixed.json()
    assert mixed["status"] == "NEEDS_CONFIRMATION"
    mixed_items = mixed["evaluation"]["items"]
    assert mixed_items[0]["match_status"] == "AMBIGUOUS"
    assert mixed_items[0]["quantity"] is None
    assert mixed_items[1]["match_status"] == "NOT_FOUND"  # inactive product excluded!
    assert mixed_items[2]["match_status"] == "NOT_FOUND"  # Store B product isolated!
    assert mixed_items[3]["match_status"] == "MATCHED"
    assert mixed_items[3]["quantity_status"] == "missing"

    # 4. Unrecognized intent -> FAILED (200 with structured retry/manual actions)
    app.dependency_overrides[get_asr_provider_dependency] = lambda: MockASRProvider(
        default_transcript="Halo selamat pagi"
    )
    resp_unk = client.post(
        "/api/v1/voice/process",
        headers=_auth(tokens, "owner_a"),
        files={"audio": ("hi.wav", wav_bytes, "audio/wav")},
    )
    assert resp_unk.status_code == 200
    assert resp_unk.json()["status"] == "FAILED"
    assert "use_manual_input" in resp_unk.json()["evaluation"]["next_actions"]

    # 5. Verify Phase 4 Catalog & Phase 6 Inventory experienced ZERO side effects!
    with db_manager.session_factory() as db:
        batch = db.get(InventoryBatch, ids["batch_a"])
        assert batch is not None
        assert batch.remaining_quantity == 50  # strictly unchanged!
        assert len(db.scalars(select(StockMovement)).all()) == 1
        assert len(db.scalars(select(Product)).all()) == 5
        assert len(db.scalars(select(ProductAlias)).all()) == 3


@pytest.mark.integration
def test_voice_api_rbac_audio_validation_provider_errors_and_rate_limit(
    voice_api_env: Env,
) -> None:
    client, _db, tokens, _ids, app = voice_api_env
    wav_bytes = make_test_wav(duration_seconds=1.0)

    # 1. Unauthenticated blocked (401)
    assert client.get("/api/v1/voice/capabilities").status_code == 401
    assert (
        client.post(
            "/api/v1/voice/process",
            files={"audio": ("order.wav", wav_bytes, "audio/wav")},
        ).status_code
        == 401
    )

    # 2. Store Admin has POS access; Supplier and System Admin lack POS_ACCESS (403)
    cap_admin = client.get("/api/v1/voice/capabilities", headers=_auth(tokens, "admin_a"))
    assert cap_admin.status_code == 200
    for denied in ("supplier_user", "sysadmin"):
        assert (
            client.get("/api/v1/voice/capabilities", headers=_auth(tokens, denied)).status_code
            == 403
        ), denied
        assert (
            client.post(
                "/api/v1/voice/process",
                headers=_auth(tokens, denied),
                files={"audio": ("order.wav", wav_bytes, "audio/wav")},
            ).status_code
            == 403
        ), denied

    # 3. Audio error handling: empty (422), spoofed format (415), corrupted (422), oversized (413)
    assert (
        client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("empty.wav", b"", "audio/wav")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("spoof.wav", b"\x89PNG\r\n\x1a\n" + bytes(40), "audio/wav")},
        ).status_code
        == 415
    )
    assert (
        client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("corrupt.wav", wav_bytes[:80], "audio/wav")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("huge.wav", b"RIFF" + bytes(210_000), "audio/wav")},
        ).status_code
        == 413
    )

    # 4. Upstream provider failure modes: timeout (504), unavailable (503), ASR fail (502),
    #    invalid NLU structured output (502)
    for exc, expected_code in [
        (ASRTimeoutError("timeout"), 504),
        (ASRProviderUnavailableError("unavailable"), 503),
        (ASRTranscriptionError("failed"), 502),
    ]:
        app.dependency_overrides[get_asr_provider_dependency] = lambda e=exc: MockASRProvider(
            simulate_error=e
        )
        r = client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("order.wav", wav_bytes, "audio/wav")},
        )
        assert r.status_code == expected_code

    app.dependency_overrides[get_asr_provider_dependency] = lambda: MockASRProvider()
    app.dependency_overrides[get_nlu_provider_dependency] = lambda: _BrokenNLUProvider()
    r_bad_nlu = client.post(
        "/api/v1/voice/process",
        headers=_auth(tokens, "cashier_a"),
        files={"audio": ("order.wav", wav_bytes, "audio/wav")},
    )
    assert r_bad_nlu.status_code == 502
    app.dependency_overrides.clear()

    # 5. Rate limiting returns 429 once limit is exceeded
    app.state.rate_limiter.reset()
    app.state.settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase7-voice-api-test-signing-key-with-entropy",
        speech_provider="mock",
        voice_rate_limit_per_minute=2,
    )
    assert (
        client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("o1.wav", wav_bytes, "audio/wav")},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/voice/process",
            headers=_auth(tokens, "cashier_a"),
            files={"audio": ("o2.wav", wav_bytes, "audio/wav")},
        ).status_code
        == 200
    )
    r_limited = client.post(
        "/api/v1/voice/process",
        headers=_auth(tokens, "cashier_a"),
        files={"audio": ("o3.wav", wav_bytes, "audio/wav")},
    )
    assert r_limited.status_code == 429
    assert "voice processing requests" in r_limited.json()["error"]["message"].lower()
