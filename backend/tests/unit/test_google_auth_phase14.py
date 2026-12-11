"""Comprehensive Phase 14 security & authentication tests for Google OIDC and account lifecycle.

Uses REAL 2048-bit RSA keys (RS256) via `cryptography` + `PyJWT` verified through
`GoogleJWKSClient` — zero Base64-decode shortcuts or fake token bypasses.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    Product,
    Store,
    Supplier,
    SupplierProduct,
    SupplierQRIdentity,
    User,
    UserAuthIdentity,
)
from app.db.session import DatabaseManager
from app.integrations.google_auth import verifier as google_verifier
from app.integrations.google_auth.verifier import GoogleJWKSClient, verify_google_id_token
from app.integrations.supplier_qr.validator import build_supplier_qr_payload
from app.main import create_app
from app.shared.exceptions.base import UnauthorizedError

TEST_CLIENT_ID = "1234567890-kulakantest.apps.googleusercontent.com"
TEST_CLIENT_SECRET = "GOCSPX-unit-test-only-never-used-in-prod-987654"
TEST_REDIRECT_URI = "http://localhost:8000/api/v1/auth/google/callback"


class _RsaTestKeypair:
    """In-memory ephemeral RSA-2048 keypair generating real RS256 OIDC ID tokens."""

    def __init__(self, kid: str = "google-test-kid-1") -> None:
        self.kid = kid
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk_raw = json.loads(RSAAlgorithm.to_jwk(self.private_key.public_key()))
        jwk_raw["kid"] = kid
        jwk_raw["use"] = "sig"
        jwk_raw["alg"] = "RS256"
        self.public_jwk: dict[str, Any] = jwk_raw

    def sign_id_token(
        self,
        *,
        sub: str = "108888888888888888881",
        email: str | None = "sari@gmail.com",
        email_verified: Any = True,
        name: str | None = "Sari Kusuma",
        picture: str | None = "https://lh3.googleusercontent.com/a/test-avatar=s96-c",
        iss: str = "https://accounts.google.com",
        aud: str = TEST_CLIENT_ID,
        azp: str | None = None,
        nonce: str | None = None,
        jti: str | None = None,
        iat_offset_seconds: int = -10,
        exp_offset_seconds: int = 3600,
        kid: str | None = None,
    ) -> str:
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "iss": iss,
            "sub": sub,
            "aud": aud,
            "iat": int((now + timedelta(seconds=iat_offset_seconds)).timestamp()),
            "exp": int((now + timedelta(seconds=exp_offset_seconds)).timestamp()),
            "jti": jti or str(uuid.uuid4()),
        }
        if email is not None:
            payload["email"] = email
        if email_verified is not None:
            payload["email_verified"] = email_verified
        if name is not None:
            payload["name"] = name
        if picture is not None:
            payload["picture"] = picture
        if azp is not None:
            payload["azp"] = azp
        if nonce is not None:
            payload["nonce"] = nonce
        return jwt.encode(
            payload,
            self.private_key,
            algorithm="RS256",
            headers={"kid": kid or self.kid, "typ": "JWT"},
        )


def _make_jwks_client(*keypairs: _RsaTestKeypair) -> GoogleJWKSClient:
    jwks_body = {"keys": [kp.public_jwk for kp in keypairs]}

    def _fake_get(url: str, timeout: float) -> httpx.Response:
        return httpx.Response(
            200,
            json=jwks_body,
            headers={"cache-control": "public, max-age=3600"},
            request=httpx.Request("GET", url),
        )

    return GoogleJWKSClient(http_get=_fake_get)


def _build_google_test_app(
    monkeypatch: pytest.MonkeyPatch,
    *keypairs: _RsaTestKeypair,
    google_client_id: str | None = TEST_CLIENT_ID,
    google_client_secret: str | None = TEST_CLIENT_SECRET,
    google_redirect_uri: str | None = TEST_REDIRECT_URI,
    umkm_signup_status: str = "active",
    csrf_enabled: bool = True,
) -> tuple[TestClient, DatabaseManager, Settings]:
    if keypairs:
        monkeypatch.setattr(google_verifier, "_DEFAULT_JWKS_CLIENT", _make_jwks_client(*keypairs))

    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        app_base_url="http://localhost:3000",
        cors_origins=["http://localhost:3000"],
        database_url="sqlite:///:memory:",
        secret_key="phase14-google-auth-test-signing-key-strong-entropy-value-32",
        google_oauth_enabled=True,
        google_client_id=google_client_id,
        google_client_secret=google_client_secret,
        google_redirect_uri=google_redirect_uri,
        google_umkm_self_signup_status=umkm_signup_status,
        rate_limit_enabled=False,
        csrf_enabled=csrf_enabled,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)
    return TestClient(app), db_manager, settings


@pytest.mark.unit
def test_google_config_endpoint_exposes_only_public_fields_and_minimum_scopes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client_unconf, _, _ = _build_google_test_app(
        monkeypatch,
        kp,
        google_client_id=None,
        google_client_secret=None,
        google_redirect_uri=None,
    )
    with client_unconf:
        r = client_unconf.get("/api/v1/auth/google/config")
        assert r.status_code == 200
        assert r.json() == {
            "enabled": False,
            "client_id": None,
            "redirect_flow_enabled": False,
            "scopes": ["openid", "email", "profile"],
        }
        # Attempting verification while unconfigured returns clean 503
        r_ver = client_unconf.post(
            "/api/v1/auth/google/verify",
            json={"id_token": "x" * 30},
        )
        assert r_ver.status_code == 503

    client_conf, _, _ = _build_google_test_app(monkeypatch, kp)
    with client_conf:
        r = client_conf.get("/api/v1/auth/google/config")
        assert r.status_code == 200
        body = r.json()
        assert body["enabled"] is True
        assert body["client_id"] == TEST_CLIENT_ID
        assert body["redirect_flow_enabled"] is True
        assert body["scopes"] == ["openid", "email", "profile"]
        # Secret MUST NEVER appear in config response!
        assert TEST_CLIENT_SECRET not in r.text
        assert "secret" not in r.text.lower()


@pytest.mark.unit
def test_google_id_token_verifier_validates_rs256_claims_and_rejects_tampering() -> None:
    kp = _RsaTestKeypair("kid-valid")
    other_kp = _RsaTestKeypair("kid-valid")  # Different key claiming same kid -> bad signature
    jwks = _make_jwks_client(kp)
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        secret_key="phase14-google-verifier-test-signing-key-strong-entropy-32",
        google_client_id=TEST_CLIENT_ID,
    )

    # Valid token (plus unsafe javascript: picture stripped safely)
    valid_tok = kp.sign_id_token(
        email="  SARI@Gmail.COM ",
        nonce="nonce-abc-12345",
        picture="javascript:alert(1)",
    )
    claims = verify_google_id_token(
        valid_tok,
        settings=settings,
        expected_nonce="nonce-abc-12345",
        jwks_client=jwks,
    )
    assert claims.sub == "108888888888888888881"
    assert claims.email == "sari@gmail.com"
    assert claims.email_verified is True
    assert claims.avatar_url is None

    # Wrong signature
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(other_kp.sign_id_token(), settings=settings, jwks_client=jwks)
    assert exc.value.error_code == "GOOGLE_TOKEN_INVALID_SIGNATURE"

    # alg=none unsigned token rejected
    unsigned = jwt.encode(
        {"iss": "https://accounts.google.com", "sub": "1", "aud": TEST_CLIENT_ID},
        key="",
        algorithm="none",
    )
    with pytest.raises(UnauthorizedError):
        verify_google_id_token(unsigned, settings=settings, jwks_client=jwks)

    # Wrong algorithm HS256 rejected
    hs_tok = jwt.encode(
        {"iss": "https://accounts.google.com", "sub": "1", "aud": TEST_CLIENT_ID},
        key="secret",
        algorithm="HS256",
        headers={"kid": "kid-valid"},
    )
    with pytest.raises(UnauthorizedError):
        verify_google_id_token(hs_tok, settings=settings, jwks_client=jwks)

    # Expired token
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(
            kp.sign_id_token(iat_offset_seconds=-7200, exp_offset_seconds=-120),
            settings=settings,
            jwks_client=jwks,
        )
    assert exc.value.error_code == "GOOGLE_TOKEN_EXPIRED"

    # Future iat
    with pytest.raises(UnauthorizedError):
        verify_google_id_token(
            kp.sign_id_token(iat_offset_seconds=600, exp_offset_seconds=3600),
            settings=settings,
            jwks_client=jwks,
        )

    # Wrong audience
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(
            kp.sign_id_token(aud="other-app.apps.googleusercontent.com"),
            settings=settings,
            jwks_client=jwks,
        )
    assert exc.value.error_code == "GOOGLE_TOKEN_INVALID_AUDIENCE"

    # Wrong azp
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(
            kp.sign_id_token(azp="attacker.apps.googleusercontent.com"),
            settings=settings,
            jwks_client=jwks,
        )
    assert exc.value.error_code == "GOOGLE_TOKEN_INVALID_AUDIENCE"

    # Wrong issuer
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(
            kp.sign_id_token(iss="https://evil.example.com"),
            settings=settings,
            jwks_client=jwks,
        )
    assert exc.value.error_code == "GOOGLE_TOKEN_INVALID_ISSUER"

    # Nonce mismatch
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(
            kp.sign_id_token(nonce="wrong-nonce"),
            settings=settings,
            expected_nonce="expected-nonce",
            jwks_client=jwks,
        )
    assert exc.value.error_code == "GOOGLE_NONCE_MISMATCH"

    # Missing email
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(kp.sign_id_token(email=None), settings=settings, jwks_client=jwks)
    assert exc.value.error_code == "GOOGLE_EMAIL_MISSING"

    # Unverified email
    with pytest.raises(UnauthorizedError) as exc:
        verify_google_id_token(
            kp.sign_id_token(email_verified=False), settings=settings, jwks_client=jwks
        )
    assert exc.value.error_code == "GOOGLE_EMAIL_UNVERIFIED"


@pytest.mark.unit
def test_google_umkm_onboarding_replay_guard_email_change_stability_and_role_injection_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, db_manager, settings = _build_google_test_app(monkeypatch, kp)

    with client:
        tok_1 = kp.sign_id_token(
            sub="google-sub-owner-001",
            email="owner.baru@gmail.com",
            name="Bu Sari",
            jti="jti-owner-1",
        )
        r_verify = client.post("/api/v1/auth/google/verify", json={"id_token": tok_1})
        assert r_verify.status_code == 200
        body = r_verify.json()
        assert body["outcome"] == "onboarding_required"
        assert body["google_email"] == "owner.baru@gmail.com"
        assert body["allowed_onboarding_flows"] == ["umkm_owner"]
        cont_token = body["continuation_token"]

        # Replaying the exact same Google ID token MUST be rejected!
        r_replay = client.post("/api/v1/auth/google/verify", json={"id_token": tok_1})
        assert r_replay.status_code == 401
        assert r_replay.json()["error"]["code"] == "GOOGLE_TOKEN_REPLAYED"

        # Client attempting to inject `role: system_admin` MUST fail validation (422)
        r_inject = client.post(
            "/api/v1/auth/google/onboarding/umkm",
            json={
                "continuation_token": cont_token,
                "full_name": "Bu Sari",
                "store_name": "Toko Oleh-Oleh Sari",
                "role": "system_admin",
            },
        )
        assert r_inject.status_code == 422

        # Legitimate UMKM onboarding creates Store + active store_owner + HttpOnly cookie
        r_onboard = client.post(
            "/api/v1/auth/google/onboarding/umkm",
            json={
                "continuation_token": cont_token,
                "full_name": "Bu Sari Kusuma",
                "store_name": "Toko Oleh-Oleh Sari",
                "timezone": "Asia/Jakarta",
            },
        )
        assert r_onboard.status_code == 200
        ob = r_onboard.json()
        assert ob["outcome"] == "authenticated"
        assert ob["user"]["role"] == "store_owner"
        assert ob["user"]["account_status"] == "active"
        assert ob["user"]["auth_providers"] == ["google"]
        assert "password" not in r_onboard.text.lower()
        assert client.cookies.get(settings.csrf_cookie_name)
        created_user_id = ob["user"]["id"]

        # Single-use continuation token cannot be replayed
        r_cont_replay = client.post(
            "/api/v1/auth/google/onboarding/umkm",
            json={
                "continuation_token": cont_token,
                "full_name": "Duplicate",
                "store_name": "Duplicate Store",
            },
        )
        assert r_cont_replay.status_code == 401

        # Password login against Google-only user (password_hash=None) fails safely
        r_pw = client.post(
            "/api/v1/auth/login",
            json={"email": "owner.baru@gmail.com", "password": "AnyPassword123"},
        )
        assert r_pw.status_code == 401

        # Same Google `sub` returning with a CHANGED Google email MUST sign into SAME account!
        tok_renamed = kp.sign_id_token(
            sub="google-sub-owner-001",
            email="sari.renamed@gmail.com",
            name="Sari Baru",
            jti="jti-owner-2",
        )
        r_relogin = client.post("/api/v1/auth/google/verify", json={"id_token": tok_renamed})
        assert r_relogin.status_code == 200
        rl = r_relogin.json()
        assert rl["outcome"] == "authenticated"
        assert rl["user"]["id"] == created_user_id
        # Customized internal name preserved!
        assert rl["user"]["full_name"] == "Bu Sari Kusuma"

        with db_manager.session_factory() as db:
            users = list(db.scalars(select(User)).all())
            assert len(users) == 1
            ident = db.scalars(select(UserAuthIdentity)).one()
            assert ident.provider_email == "sari.renamed@gmail.com"


@pytest.mark.unit
def test_google_no_silent_account_merge_and_password_verified_linking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, db_manager, _ = _build_google_test_app(monkeypatch, kp)

    with db_manager.session_factory() as db:
        store = Store(name="Toko Lama", status="active")
        db.add(store)
        db.flush()
        existing = User(
            store_id=store.id,
            email="lama@toko.id",
            full_name="Pemilik Lama",
            password_hash=hash_password("Rahasia123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
            account_status="active",
        )
        db.add(existing)
        db.commit()
        existing_id = str(existing.id)

    with client:
        tok = kp.sign_id_token(sub="google-sub-lama", email="lama@toko.id")
        r = client.post("/api/v1/auth/google/verify", json={"id_token": tok})
        assert r.status_code == 200
        body = r.json()
        # MUST NOT silently authenticate or auto-merge!
        assert body["outcome"] == "link_required"
        assert body["access_token"] is None
        cont = body["continuation_token"]

        # Wrong password rejected without linking
        r_bad = client.post(
            "/api/v1/auth/google/link-existing",
            json={"continuation_token": cont, "password": "SalahPassword1"},
        )
        assert r_bad.status_code == 401
        assert r_bad.json()["error"]["code"] == "INVALID_LINK_PASSWORD"

        # Correct password verifies ownership & links Google identity + records audit log
        r_ok = client.post(
            "/api/v1/auth/google/link-existing",
            json={"continuation_token": cont, "password": "Rahasia123"},
        )
        assert r_ok.status_code == 200
        ok_body = r_ok.json()
        assert ok_body["outcome"] == "authenticated"
        assert ok_body["user"]["id"] == existing_id
        assert ok_body["user"]["auth_providers"] == ["google", "local"]

        # A DIFFERENT Google `sub` presenting the same email is rejected with 409 conflict
        tok_attacker = kp.sign_id_token(sub="google-sub-attacker", email="lama@toko.id")
        r_conflict = client.post("/api/v1/auth/google/verify", json={"id_token": tok_attacker})
        assert r_conflict.status_code == 409
        assert r_conflict.json()["error"]["code"] == "GOOGLE_IDENTITY_CONFLICT"

        with db_manager.session_factory() as db:
            logs = list(
                db.scalars(select(AuditLog).where(AuditLog.action == "auth.google_account_linked"))
            )
            assert len(logs) == 1


@pytest.mark.unit
def test_google_supplier_qr_linking_approval_and_strict_cross_supplier_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, db_manager, _ = _build_google_test_app(monkeypatch, kp)

    qr_code_a = "SUPA_ACTIVE_QR_TOKEN_1234567890ABCD"
    qr_code_a_revoked = "SUPA_REVOKED_QR_TOKEN_1234567890XYZ"
    qr_code_b = "SUPB_NOEMAIL_QR_TOKEN_1234567890EFG"

    with db_manager.session_factory() as db:
        store = Store(name="Toko Oleh-Oleh Malioboro", status="active")
        db.add(store)
        db.flush()
        owner = User(
            store_id=store.id,
            email="owner@malioboro.id",
            full_name="Owner Malioboro",
            password_hash=hash_password("OwnerPass123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        db.add(owner)
        db.flush()

        # Supplier A has pre-registered email -> instant activation on match, blocked on mismatch!
        sup_a = Supplier(
            store_id=store.id,
            supplier_code="SUP-A",
            name="Bakpia A",
            normalized_name="bakpia a",
            email="bakpia.a@gmail.com",
            cooperation_status="active",
            qr_code_id=qr_code_a,
            qr_is_active=True,
        )
        # Supplier B has NO pre-registered email -> requires Store Owner approval (`pending`)!
        sup_b = Supplier(
            store_id=store.id,
            supplier_code="SUP-B",
            name="Gudeg B",
            normalized_name="gudeg b",
            email=None,
            cooperation_status="active",
            qr_code_id=qr_code_b,
            qr_is_active=True,
        )
        db.add_all([sup_a, sup_b])
        db.flush()

        db.add_all(
            [
                SupplierQRIdentity(
                    store_id=store.id,
                    supplier_id=sup_a.id,
                    qr_code_id=qr_code_a,
                    is_active=True,
                ),
                SupplierQRIdentity(
                    store_id=store.id,
                    supplier_id=sup_a.id,
                    qr_code_id=qr_code_a_revoked,
                    is_active=False,
                    revoked_at=datetime.now(UTC),
                    revoked_reason="rotated",
                ),
                SupplierQRIdentity(
                    store_id=store.id,
                    supplier_id=sup_b.id,
                    qr_code_id=qr_code_b,
                    is_active=True,
                ),
            ]
        )
        prod_b = Product(
            store_id=store.id,
            name="Gudeg Kaleng B",
            normalized_name="gudeg kaleng b",
            category="Makanan",
            unit="kaleng",
            sale_price=50000,
            status="active",
        )
        db.add(prod_b)
        db.flush()
        db.add(
            SupplierProduct(
                store_id=store.id,
                supplier_id=sup_b.id,
                product_id=prod_b.id,
                relationship_status="active",
            )
        )
        db.commit()
        sup_a_id = str(sup_a.id)
        prod_b_id = str(prod_b.id)
        sup_b_id = str(sup_b.id)

    payload_a = build_supplier_qr_payload(qr_code_a)
    payload_a_revoked = build_supplier_qr_payload(qr_code_a_revoked)
    payload_b = build_supplier_qr_payload(qr_code_b)

    with client:
        r_owner_login = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@malioboro.id", "password": "OwnerPass123"},
        )
        owner_headers = {"Authorization": f"Bearer {r_owner_login.json()['access_token']}"}

        # Issue official invite-only Activation QR payloads for Supplier A and Supplier B
        inv_a = client.post(
            f"/api/v1/suppliers/{sup_a_id}/activation-invitations",
            headers=owner_headers,
            json={"invited_email": "bakpia.a@gmail.com", "expires_in_hours": 48},
        )
        assert inv_a.status_code == 201
        act_payload_a = inv_a.json()["activation_payload"]

        inv_b = client.post(
            f"/api/v1/suppliers/{sup_b_id}/activation-invitations",
            headers=owner_headers,
            json={"expires_in_hours": 48},
        )
        assert inv_b.status_code == 201
        act_payload_b = inv_b.json()["activation_payload"]

        # 1. Payment QRIS payload & Identity QR rejected for new supplier activation
        r_qris = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-a", email="bakpia.a@gmail.com"),
                "supplier_qr_payload": "00020101021226660014ID.CO.QRIS.WWW0215ID102030",
            },
        )
        assert r_qris.status_code == 403

        r_id_signup = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-a", email="bakpia.a@gmail.com"),
                "supplier_qr_payload": payload_a,
            },
        )
        assert r_id_signup.status_code == 403
        assert r_id_signup.json()["error"]["code"] == "SUPPLIER_IDENTITY_QR_NOT_ACTIVATION"

        # 2. Legacy open self-signup endpoint blocked
        r_legacy = client.post(
            "/api/v1/auth/google/onboarding/supplier",
            json={"continuation_token": "x" * 24, "supplier_qr_payload": payload_a},
        )
        assert r_legacy.status_code == 403
        assert r_legacy.json()["error"]["code"] == "SUPPLIER_INVITATION_REQUIRED"

        # 3. Stranger with mismatched Google email CANNOT claim Supplier A's Activation QR!
        r_mismatch = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-stranger", email="stranger@gmail.com"),
                "activation_token": act_payload_a,
            },
        )
        assert r_mismatch.status_code == 403
        assert r_mismatch.json()["error"]["code"] == "SUPPLIER_EMAIL_VERIFICATION_REQUIRED"

        # 4. Legitimate Supplier A matching email -> invite activation -> active portal access
        r_va = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-a", email="bakpia.a@gmail.com"),
                "activation_token": act_payload_a,
            },
        )
        assert r_va.status_code == 200
        assert r_va.json()["activation_context"]["email_matched"] is True
        cont_a = r_va.json()["continuation_token"]

        r_oba = client.post(
            "/api/v1/auth/google/activate-supplier",
            json={"continuation_token": cont_a, "activation_token": act_payload_a},
        )
        assert r_oba.status_code == 200
        assert r_oba.json()["outcome"] == "authenticated"
        assert r_oba.json()["user"]["role"] == "supplier"
        assert r_oba.json()["qr_verified"] is True
        token_a = r_oba.json()["access_token"]

        # 5. Another user trying to reuse consumed Activation QR -> 409
        r_dup = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-hijack", email="hijack@gmail.com"),
                "activation_token": act_payload_a,
            },
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] in {
            "ACTIVATION_TOKEN_USED",
            "SUPPLIER_ALREADY_LINKED",
        }

        # 6. Supplier A returning with Identity QR verifies ownership cleanly
        r_direct = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-a", email="bakpia.a@gmail.com"),
                "supplier_qr_payload": payload_a,
            },
        )
        assert r_direct.status_code == 200
        assert r_direct.json()["outcome"] == "authenticated"
        assert r_direct.json()["user"]["role"] == "supplier"
        assert r_direct.json()["qr_verified"] is True

        # 6b. Revoked Identity QR rejected when Supplier A verifies
        r_rev = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-a", email="bakpia.a@gmail.com"),
                "supplier_qr_payload": payload_a_revoked,
            },
        )
        assert r_rev.status_code == 409

        # 7. Supplier A scanning Supplier B's Identity QR -> 403 SUPPLIER_QR_MISMATCH
        r_cross_qr = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-a", email="bakpia.a@gmail.com"),
                "supplier_qr_payload": payload_b,
            },
        )
        assert r_cross_qr.status_code == 403
        assert r_cross_qr.json()["error"]["code"] == "SUPPLIER_QR_MISMATCH"

        # 8. Strict backend RBAC & cross-supplier isolation for Supplier A
        headers_a = {"Authorization": f"Bearer {token_a}"}
        assert client.get("/api/v1/suppliers/me/portal", headers=headers_a).status_code == 200
        assert client.get(
            f"/api/v1/suppliers/me/products/{prod_b_id}", headers=headers_a
        ).status_code in {403, 404}
        for umkm_path in (
            "/api/v1/dashboard/overview",
            "/api/v1/suppliers",
            "/api/v1/financial/reports",
            "/api/v1/financial/expenses",
            "/api/v1/ocr/documents",
            "/api/v1/users",
            "/api/v1/audit-logs",
        ):
            resp = client.get(umkm_path, headers=headers_a)
            assert resp.status_code == 403, f"Expected 403 on {umkm_path}, got {resp.status_code}"

        # 9. Supplier B (no pre-registered email) -> created as `pending`, NOT auto-linked!
        r_vb = client.post(
            "/api/v1/auth/google/verify",
            json={
                "id_token": kp.sign_id_token(sub="sub-b", email="gudeg.b@gmail.com"),
                "activation_token": act_payload_b,
            },
        )
        assert r_vb.status_code == 200
        assert r_vb.json()["activation_context"]["requires_owner_approval"] is True
        r_obb = client.post(
            "/api/v1/auth/google/activate-supplier",
            json={
                "continuation_token": r_vb.json()["continuation_token"],
                "activation_token": act_payload_b,
            },
        )
        assert r_obb.status_code == 200
        assert r_obb.json()["outcome"] == "account_pending"
        assert r_obb.json()["access_token"] is None

        # Pending supplier cannot log in yet (403 ACCOUNT_PENDING_APPROVAL)
        r_pend = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": kp.sign_id_token(sub="sub-b", email="gudeg.b@gmail.com")},
        )
        assert r_pend.status_code == 403
        assert r_pend.json()["error"]["code"] == "ACCOUNT_PENDING_APPROVAL"
        # Store Owner approves pending supplier -> atomically links supplier.user_id!
        with db_manager.session_factory() as db:
            user_b = db.scalars(select(User).where(User.email == "gudeg.b@gmail.com")).one()
            assert user_b.pending_supplier_id == uuid.UUID(sup_b_id)
            sup_b_row = db.get(Supplier, uuid.UUID(sup_b_id))
            assert sup_b_row is not None and sup_b_row.user_id is None
            user_b_id = str(user_b.id)

        r_approve = client.patch(
            f"/api/v1/users/{user_b_id}/status",
            headers=owner_headers,
            json={"account_status": "active"},
        )
        assert r_approve.status_code == 200
        assert r_approve.json()["account_status"] == "active"
        assert r_approve.json()["pending_supplier_id"] is None

        # Now Supplier B signs in seamlessly with Google and accesses own portal!
        r_b_ok = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": kp.sign_id_token(sub="sub-b", email="gudeg.b@gmail.com")},
        )
        assert r_b_ok.status_code == 200
        assert r_b_ok.json()["outcome"] == "authenticated"


@pytest.mark.unit
def test_oauth_redirect_flow_pkce_state_csrf_cancelled_and_httponly_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, db_manager, settings = _build_google_test_app(monkeypatch, kp)

    with db_manager.session_factory() as db:
        store = Store(name="Toko Redirect", status="active")
        db.add(store)
        db.flush()
        user = User(
            store_id=store.id,
            email="redir@gmail.com",
            full_name="Redir User",
            role=UserRole.STORE_OWNER.value,
            is_active=True,
            email_verified=True,
        )
        db.add(user)
        db.flush()
        db.add(
            UserAuthIdentity(
                user_id=user.id,
                provider="google",
                provider_subject="sub-redir-01",
                provider_email="redir@gmail.com",
                provider_email_verified=True,
            )
        )
        db.commit()

    captured_nonce: list[str] = []

    def _fake_exchange(
        *,
        code: str,
        code_verifier: str,
        settings: Settings,
        http_post: Any = None,
    ) -> str:
        assert code == "auth-code-xyz"
        assert len(code_verifier) >= 43
        return kp.sign_id_token(
            sub="sub-redir-01",
            email="redir@gmail.com",
            nonce=captured_nonce[0],
        )

    monkeypatch.setattr(
        "app.modules.auth.google_service.exchange_google_authorization_code",
        _fake_exchange,
    )

    with client:
        # 1. Start redirect flow sets HttpOnly state cookie + PKCE S256 + minimum scopes
        r_start = client.get(
            "/api/v1/auth/google/start?next=/dashboard",
            follow_redirects=False,
        )
        assert r_start.status_code == 302
        location = urlsplit(r_start.headers["location"])
        assert location.netloc == "accounts.google.com"
        q = parse_qs(location.query)
        assert q["scope"] == ["openid email profile"]
        assert q["code_challenge_method"] == ["S256"]
        assert q["response_type"] == ["code"]
        state = q["state"][0]
        captured_nonce.append(q["nonce"][0])

        # 2. User cancelled at Google consent screen
        r_cancel = client.get(
            "/api/v1/auth/google/callback?error=access_denied",
            follow_redirects=False,
        )
        assert r_cancel.status_code == 302
        assert "google_error=cancelled" in r_cancel.headers["location"]

        # 3. Missing / forged state cookie rejected (CSRF protection)
        r_bad_state = client.get(
            f"/api/v1/auth/google/callback?code=auth-code-xyz&state={state}",
            follow_redirects=False,
        )
        assert r_bad_state.status_code == 302
        assert "google_error=invalid_state" in r_bad_state.headers["location"]

        # 4. Re-start cleanly and complete valid callback -> sets HttpOnly cookies, NO token in URL!
        r_start2 = client.get("/api/v1/auth/google/start?next=/dashboard", follow_redirects=False)
        q2 = parse_qs(urlsplit(r_start2.headers["location"]).query)
        state2 = q2["state"][0]
        captured_nonce[0] = q2["nonce"][0]

        r_cb = client.get(
            f"/api/v1/auth/google/callback?code=auth-code-xyz&state={state2}",
            follow_redirects=False,
        )
        assert r_cb.status_code == 302
        cb_loc = r_cb.headers["location"]
        assert cb_loc.startswith("http://localhost:3000/auth/google/callback?")
        assert "status=authenticated" in cb_loc
        assert "access_token" not in cb_loc

        csrf_val = client.cookies.get(settings.csrf_cookie_name)
        assert csrf_val
        r_ref = client.post(
            "/api/v1/auth/refresh",
            headers={settings.csrf_header_name: csrf_val, "Origin": "http://localhost:3000"},
        )
        assert r_ref.status_code == 200
        assert r_ref.json()["user"]["email"] == "redir@gmail.com"


@pytest.mark.unit
def test_account_statuses_profile_separation_google_link_and_session_revocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, db_manager, settings = _build_google_test_app(monkeypatch, kp)

    with db_manager.session_factory() as db:
        store = Store(name="Toko Profil", status="active")
        db.add(store)
        db.flush()
        cashier = User(
            store_id=store.id,
            email="kasir@toko.id",
            full_name="Kasir Satu",
            password_hash=hash_password("KasirPass123"),
            role=UserRole.CASHIER.value,
            is_active=True,
            account_status="active",
        )
        suspended = User(
            store_id=store.id,
            email="susp@gmail.com",
            full_name="Suspended User",
            role=UserRole.STORE_ADMIN.value,
            is_active=False,
            account_status="suspended",
        )
        disabled = User(
            store_id=store.id,
            email="dis@gmail.com",
            full_name="Disabled User",
            role=UserRole.STORE_ADMIN.value,
            is_active=False,
            account_status="disabled",
        )
        db.add_all([cashier, suspended, disabled])
        db.flush()
        db.add_all(
            [
                UserAuthIdentity(
                    user_id=suspended.id,
                    provider="google",
                    provider_subject="sub-susp",
                    provider_email="susp@gmail.com",
                    provider_email_verified=True,
                ),
                UserAuthIdentity(
                    user_id=disabled.id,
                    provider="google",
                    provider_subject="sub-dis",
                    provider_email="dis@gmail.com",
                    provider_email_verified=True,
                ),
            ]
        )
        db.commit()

    with client:
        # Suspended & disabled rejected with explicit 403 codes
        r_susp = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": kp.sign_id_token(sub="sub-susp", email="susp@gmail.com")},
        )
        assert r_susp.status_code == 403
        assert r_susp.json()["error"]["code"] == "ACCOUNT_SUSPENDED"

        r_dis = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": kp.sign_id_token(sub="sub-dis", email="dis@gmail.com")},
        )
        assert r_dis.status_code == 403
        assert r_dis.json()["error"]["code"] == "ACCOUNT_DISABLED"

        # Cashier logs in with password, then links Google identity safely inside session
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "kasir@toko.id", "password": "KasirPass123"},
        )
        assert r_login.status_code == 200
        tok = r_login.json()["access_token"]
        csrf_val = client.cookies.get(settings.csrf_cookie_name)
        assert csrf_val
        headers = {"Authorization": f"Bearer {tok}"}

        r_link = client.post(
            "/api/v1/auth/me/identities/google",
            headers=headers,
            json={
                "id_token": kp.sign_id_token(
                    sub="sub-kasir",
                    email="kasir.pribadi@gmail.com",
                    name="Nama Google Kasir",
                )
            },
        )
        assert r_link.status_code == 200
        prof = r_link.json()
        # Internal Kulakan vs Google data clearly separated!
        assert prof["email"] == "kasir@toko.id"
        assert prof["full_name"] == "Kasir Satu"
        assert prof["google_identity"]["provider_email"] == "kasir.pribadi@gmail.com"
        assert prof["google_identity"]["provider_display_name"] == "Nama Google Kasir"
        assert prof["auth_providers"] == ["google", "local"]
        assert prof["can_edit_email"] is False

        # Permitted self-service name edit succeeds; email/role edits blocked (422)
        assert (
            client.patch(
                "/api/v1/auth/me/profile",
                headers=headers,
                json={"full_name": "Kasir Budi"},
            ).json()["full_name"]
            == "Kasir Budi"
        )
        assert (
            client.patch(
                "/api/v1/auth/me/profile",
                headers=headers,
                json={"full_name": "Kasir Budi", "email": "hack@evil.id"},
            ).status_code
            == 422
        )
        assert (
            client.patch(
                "/api/v1/auth/me/profile",
                headers=headers,
                json={"full_name": "Kasir Budi", "role": "store_owner"},
            ).status_code
            == 422
        )

        # Session listing & logout revocation (CSRF enforced)
        sess_list = client.get("/api/v1/auth/me/sessions", headers=headers).json()["items"]
        assert len(sess_list) == 1
        assert sess_list[0]["is_current"] is True

        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 403
        r_out = client.post(
            "/api/v1/auth/logout",
            headers={
                **headers,
                settings.csrf_header_name: csrf_val,
                "Origin": "http://localhost:3000",
            },
        )
        assert r_out.status_code == 200
        # Access after logout is rejected immediately!
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


@pytest.mark.unit
def test_alembic_phase14_migration_upgrade_and_downgrade_on_isolated_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "phase14_migration_test.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", sqlite_url)
    from app.core.config.settings import get_settings

    get_settings.cache_clear()
    try:
        backend_root = Path(__file__).resolve().parents[2]
        alembic_cfg = AlembicConfig(str(backend_root / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_root / "migrations"))
        alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

        alembic_command.upgrade(alembic_cfg, "20261207_0011")

        from sqlalchemy import create_engine

        engine = create_engine(sqlite_url)
        try:
            insp = sa_inspect(engine)
            tables = set(insp.get_table_names())
            assert "user_auth_identities" in tables
            assert "oauth_auth_challenges" in tables
            user_cols = {c["name"]: c for c in insp.get_columns("users")}
            assert user_cols["password_hash"]["nullable"] is True
            assert "account_status" in user_cols
            assert "email_verified" in user_cols
            assert "avatar_url" in user_cols
            assert "pending_supplier_id" in user_cols
        finally:
            engine.dispose()

        alembic_command.downgrade(alembic_cfg, "20261205_0010")

        engine2 = create_engine(sqlite_url)
        try:
            insp2 = sa_inspect(engine2)
            tables2 = set(insp2.get_table_names())
            assert "user_auth_identities" not in tables2
            assert "oauth_auth_challenges" not in tables2
        finally:
            engine2.dispose()

        alembic_command.upgrade(alembic_cfg, "20261207_0011")
    finally:
        get_settings.cache_clear()
