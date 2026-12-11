"""Unit tests for full UMKM registration (/auth/register) & enriched Google UMKM onboarding."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.tokens import hash_refresh_token
from app.db.models import AuditLog, Base, Store, Supplier, SupplierActivationInvitation, User
from app.db.session import DatabaseManager
from app.integrations.google_auth import verifier as google_verifier
from app.integrations.google_auth.verifier import GoogleJWKSClient
from app.main import create_app

TEST_CLIENT_ID = "987654321-regtest.apps.googleusercontent.com"


class _EphemeralRsaKeypair:
    def __init__(self, kid: str = "reg-kid-1") -> None:
        self.kid = kid
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk_raw = json.loads(RSAAlgorithm.to_jwk(self.private_key.public_key()))
        jwk_raw["kid"] = kid
        jwk_raw["use"] = "sig"
        jwk_raw["alg"] = "RS256"
        self.public_jwk: dict[str, Any] = jwk_raw

    def sign_id_token(self, *, sub: str, email: str, name: str, nonce: str) -> str:
        now = datetime.now(UTC)
        payload = {
            "iss": "https://accounts.google.com",
            "sub": sub,
            "aud": TEST_CLIENT_ID,
            "email": email,
            "email_verified": True,
            "name": name,
            "nonce": nonce,
            "iat": int((now - timedelta(seconds=5)).timestamp()),
            "exp": int((now + timedelta(seconds=3600)).timestamp()),
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(
            payload,
            self.private_key,
            algorithm="RS256",
            headers={"kid": self.kid, "typ": "JWT"},
        )


def _build_test_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    keypair: _EphemeralRsaKeypair | None = None,
) -> tuple[TestClient, DatabaseManager, Settings]:
    if keypair is not None:
        jwks_body = {"keys": [keypair.public_jwk]}

        def _fake_get(url: str, timeout: float) -> httpx.Response:
            return httpx.Response(
                200,
                json=jwks_body,
                headers={"cache-control": "public, max-age=3600"},
                request=httpx.Request("GET", url),
            )

        monkeypatch.setattr(
            google_verifier,
            "_DEFAULT_JWKS_CLIENT",
            GoogleJWKSClient(http_get=_fake_get),
        )

    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        app_base_url="http://localhost:3000",
        cors_origins=["http://localhost:3000"],
        database_url="sqlite:///:memory:",
        secret_key="phase-auth-registration-test-secret-key-32-bytes!",
        google_oauth_enabled=True,
        google_client_id=TEST_CLIENT_ID,
        rate_limit_enabled=True,
        auth_login_rate_limit_per_minute=20,
    )
    db_mgr = DatabaseManager(settings)
    Base.metadata.create_all(db_mgr.engine)
    app = create_app(settings=settings, db_manager=db_mgr)
    return TestClient(app), db_mgr, settings


@pytest.mark.unit
def test_register_umkm_happy_path_persists_store_profile_and_allows_subsequent_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, db_mgr, settings = _build_test_client(monkeypatch)
    with client:
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "  Budi Santoso  ",
                "email": "  Budi.Warung@Kulakan.ID ",
                "password": "StrongPassword2026",
                "store_name": "  Warung Soto Budi  ",
                "business_type": "hybrid",
                "timezone": "Asia/Makassar",
                "expiry_warning_days": 5,
                "expiry_usable_until_policy": "strict_before_expiry",
            },
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["token_type"] == "bearer"
        assert data["access_token"]
        assert data["user"]["email"] == "budi.warung@kulakan.id"
        assert data["user"]["full_name"] == "Budi Santoso"
        assert data["user"]["role"] == "store_owner"
        assert data["user"]["is_active"] is True
        assert data["user"]["auth_providers"] == ["local"]
        assert settings.refresh_cookie_name in client.cookies
        assert settings.csrf_cookie_name in client.cookies

        store_id = uuid.UUID(data["user"]["store_id"])
        user_id = uuid.UUID(data["user"]["id"])

        with db_mgr.session_factory() as db:
            store = db.get(Store, store_id)
            assert store is not None
            assert store.name == "Warung Soto Budi"
            assert store.business_type == "hybrid"
            assert store.timezone == "Asia/Makassar"
            assert store.consignment_enabled is True
            assert store.expiry_warning_days == 5
            assert store.expiry_usable_until_policy == "strict_before_expiry"

            user = db.get(User, user_id)
            assert user is not None
            assert user.role == "store_owner"
            assert user.password_hash is not None
            assert user.password_hash.startswith("$argon2id$")

            audits = db.scalars(
                select(AuditLog).where(
                    AuditLog.store_id == store_id,
                    AuditLog.action == "auth.umkm_registered",
                )
            ).all()
            assert len(audits) == 1

        # Subsequent email+password login works immediately
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": "budi.warung@kulakan.id", "password": "StrongPassword2026"},
        )
        assert login_resp.status_code == 200, login_resp.text
        assert login_resp.json()["user"]["id"] == str(user_id)


@pytest.mark.unit
def test_register_umkm_validates_duplicates_password_policy_timezone_and_forbids_role_injection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _db_mgr, _settings = _build_test_client(monkeypatch)
    with client:
        base_payload = {
            "full_name": "Sari Dewi",
            "email": "sari@kedaisari.id",
            "password": "ValidPass2026",
            "store_name": "Kedai Sari",
        }
        assert client.post("/api/v1/auth/register", json=base_payload).status_code == 201

        # Duplicate email rejected (409 EMAIL_ALREADY_REGISTERED)
        dup_resp = client.post(
            "/api/v1/auth/register",
            json={**base_payload, "email": "SARI@KEDAISARI.ID"},
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

        # Weak password (no digit) rejected
        weak_resp = client.post(
            "/api/v1/auth/register",
            json={**base_payload, "email": "lain@kedai.id", "password": "onlyletters"},
        )
        assert weak_resp.status_code == 422

        # Forbidden extra fields (role / system_admin / supplier escalation) rejected
        for bad_extra in (
            {"role": "supplier"},
            {"role": "system_admin"},
            {"store_id": str(uuid.uuid4())},
        ):
            inj_resp = client.post(
                "/api/v1/auth/register",
                json={**base_payload, "email": f"{uuid.uuid4()}@kedai.id", **bad_extra},
            )
            assert inj_resp.status_code == 422

        # Invalid IANA timezone rejected
        tz_resp = client.post(
            "/api/v1/auth/register",
            json={
                **base_payload,
                "email": "tz@kedai.id",
                "timezone": "Mars/Olympus_Mons",
            },
        )
        assert tz_resp.status_code == 422


@pytest.mark.unit
def test_google_umkm_onboarding_supports_enriched_profile_and_backwards_compatible_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _EphemeralRsaKeypair()
    client, db_mgr, _settings = _build_test_client(monkeypatch, keypair=kp)
    with client:
        # 1. Explicit enriched onboarding payload
        tok1 = kp.sign_id_token(
            sub="sub-enriched-1",
            email="enriched@gmail.com",
            name="Dina Pemilik",
            nonce="nonce-12345678",
        )
        ver1 = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": tok1, "nonce": "nonce-12345678"},
        )
        assert ver1.status_code == 200
        cont1 = ver1.json()["continuation_token"]

        onb1 = client.post(
            "/api/v1/auth/google/onboarding/umkm",
            json={
                "continuation_token": cont1,
                "full_name": "Dina Kartika",
                "store_name": "Dapur Nusantara",
                "timezone": "Asia/Jakarta",
                "business_type": "culinary",
                "consignment_enabled": False,
                "expiry_warning_days": 7,
                "expiry_usable_until_policy": "strict_before_expiry",
            },
        )
        assert onb1.status_code == 200, onb1.text
        body1 = onb1.json()
        assert body1["outcome"] == "authenticated"
        store1_id = uuid.UUID(body1["user"]["store_id"])

        with db_mgr.session_factory() as db:
            st1 = db.get(Store, store1_id)
            assert st1 is not None
            assert st1.business_type == "culinary"
            assert st1.consignment_enabled is False
            assert st1.expiry_warning_days == 7
            assert st1.expiry_usable_until_policy == "strict_before_expiry"

        # 2. Backwards-compatible minimal payload (only full_name + store_name + timezone)
        tok2 = kp.sign_id_token(
            sub="sub-compat-2",
            email="compat@gmail.com",
            name="Rani Lama",
            nonce="nonce-abcdefgh",
        )
        ver2 = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": tok2, "nonce": "nonce-abcdefgh"},
        )
        cont2 = ver2.json()["continuation_token"]

        onb2 = client.post(
            "/api/v1/auth/google/onboarding/umkm",
            json={
                "continuation_token": cont2,
                "full_name": "Rani Lama",
                "store_name": "Bakpia Rani",
                "timezone": "Asia/Jakarta",
            },
        )
        assert onb2.status_code == 200, onb2.text
        store2_id = uuid.UUID(onb2.json()["user"]["store_id"])
        with db_mgr.session_factory() as db:
            st2 = db.get(Store, store2_id)
            assert st2 is not None
            assert st2.business_type == "culinary"
            assert st2.consignment_enabled is False
            assert st2.expiry_warning_days == 3
            assert st2.expiry_usable_until_policy == "inclusive_expiry_date"


@pytest.mark.unit
def test_register_supplier_via_invitation_enforces_invite_email_and_pending_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, db_mgr, settings = _build_test_client(monkeypatch)
    with client:
        # Create an UMKM owner first so we have an active store
        reg_umkm = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Pemilik Toko",
                "email": "pemilik@tokosup.id",
                "password": "OwnerPass2026",
                "store_name": "Toko Oleh-Oleh Mitra",
                "business_type": "retail_consignment",
            },
        )
        assert reg_umkm.status_code == 201
        store_id = uuid.UUID(reg_umkm.json()["user"]["store_id"])
        owner_id = uuid.UUID(reg_umkm.json()["user"]["id"])

        token_matched = "ActSupMatchedToken1234567890abcdef"
        token_pending = "ActSupPendingToken1234567890abcdef"
        now = datetime.now(UTC)

        with db_mgr.session_factory() as db:
            sup_a = Supplier(
                store_id=store_id,
                supplier_code="SUP-A01",
                name="Bakpia Sari Mitra",
                normalized_name="bakpia sari mitra",
                email="mitra.a@supplier.id",
                cooperation_status="active",
            )
            sup_b = Supplier(
                store_id=store_id,
                supplier_code="SUP-B02",
                name="Keripik Jaya",
                normalized_name="keripik jaya",
                email=None,
                cooperation_status="active",
            )
            db.add_all([sup_a, sup_b])
            db.flush()

            db.add_all(
                [
                    SupplierActivationInvitation(
                        store_id=store_id,
                        supplier_id=sup_a.id,
                        token_hash=hash_refresh_token(token_matched),
                        token_preview="ActS...cdef",
                        invited_email="mitra.a@supplier.id",
                        status="pending",
                        expires_at=now + timedelta(hours=24),
                        created_by=owner_id,
                    ),
                    SupplierActivationInvitation(
                        store_id=store_id,
                        supplier_id=sup_b.id,
                        token_hash=hash_refresh_token(token_pending),
                        token_preview="ActS...cdef",
                        invited_email=None,
                        status="pending",
                        expires_at=now + timedelta(hours=24),
                        created_by=owner_id,
                    ),
                ]
            )
            db.commit()
            sup_a_id = sup_a.id
            sup_b_id = sup_b.id

        # 1. Mismatched email against invited_email is strictly rejected (403)
        bad_email_resp = client.post(
            "/api/v1/auth/register/supplier",
            json={
                "activation_token": f"KULAKAN:ACTIVATE:V1:{token_matched}",
                "full_name": "Penyusup",
                "email": "bukan@supplier.id",
                "password": "SupplierPass2026",
            },
        )
        assert bad_email_resp.status_code == 403
        assert bad_email_resp.json()["error"]["code"] == "SUPPLIER_EMAIL_VERIFICATION_REQUIRED"

        # 2. Matching email activates immediately, binds supplier.user_id, and sets cookies
        ok_resp = client.post(
            "/api/v1/auth/register/supplier",
            json={
                "activation_token": f"KULAKAN:ACTIVATE:V1:{token_matched}",
                "full_name": "Pak Joko Bakpia",
                "email": "Mitra.A@Supplier.ID",
                "password": "SupplierPass2026",
                "whatsapp_phone": "081234567890",
            },
        )
        assert ok_resp.status_code == 201, ok_resp.text
        ok_data = ok_resp.json()
        assert ok_data["outcome"] == "authenticated"
        assert ok_data["user"]["role"] == "supplier"
        assert ok_data["user"]["store_id"] == str(store_id)
        assert ok_data["supplier_code"] == "SUP-A01"
        assert settings.refresh_cookie_name in client.cookies

        with db_mgr.session_factory() as db:
            sup_a_db = db.get(Supplier, sup_a_id)
            assert sup_a_db is not None
            assert str(sup_a_db.user_id) == ok_data["user"]["id"]
            assert sup_a_db.whatsapp_phone_e164 == "+6281234567890"

        # Replaying the consumed single-use token fails (409 ACTIVATION_TOKEN_USED)
        replay_resp = client.post(
            "/api/v1/auth/register/supplier",
            json={
                "activation_token": token_matched,
                "full_name": "Ulang",
                "email": "lain2@supplier.id",
                "password": "SupplierPass2026",
            },
        )
        assert replay_resp.status_code == 409

        # 3. Invitation without pre-registered email creates pending account awaiting owner approval
        pend_resp = client.post(
            "/api/v1/auth/register/supplier",
            json={
                "activation_token": token_pending,
                "full_name": "Bu Ani Keripik",
                "email": "ani@keripik.id",
                "password": "SupplierPass2026",
            },
        )
        assert pend_resp.status_code == 201, pend_resp.text
        pend_data = pend_resp.json()
        assert pend_data["outcome"] == "account_pending"
        assert pend_data["access_token"] is None
        with db_mgr.session_factory() as db:
            sup_b_db = db.get(Supplier, sup_b_id)
            assert sup_b_db is not None
            assert sup_b_db.user_id is None

