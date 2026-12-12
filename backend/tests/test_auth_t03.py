from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.connections import build_db_engine
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.models import Membership
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType


def _generate_rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key


class _FakeJWKClient:
    def __init__(self, public_key) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, _token: str):
        return SimpleNamespace(key=self._public_key)


def _make_jwt(
    private_key,
    *,
    sub: str,
    iss: str = "https://demo.supabase.co/auth/v1",
    aud: str = "authenticated",
    exp_delta: timedelta = timedelta(minutes=15),
    alg: str = "RS256",
    email: str = "staff@example.com",
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": sub,
        "iss": iss,
        "aud": aud,
        "exp": int((now + exp_delta).timestamp()),
        "iat": int(now.timestamp()),
        "email": email,
    }
    return jwt.encode(payload, private_key, algorithm=alg, headers={"kid": "test-kid"})


def test_jwt_verification_rejects_invalid_expired_wrong_issuer_audience_and_alg_confusion() -> (
    None
):
    priv, pub = _generate_rsa_keypair()
    other_priv, _ = _generate_rsa_keypair()
    fake_jwk = _FakeJWKClient(pub)
    settings = Settings(
        supabase_url="https://demo.supabase.co",
        supabase_jwt_audience="authenticated",
    )
    user_id = str(uuid.uuid4())

    valid = _make_jwt(priv, sub=user_id)
    user = decode_supabase_jwt(valid, settings, jwk_client=fake_jwk)
    assert user.user_id == uuid.UUID(user_id)
    assert user.email == "staff@example.com"

    from app.core.errors import AppError

    # Wrong signature
    with pytest.raises(AppError) as exc_sig:
        decode_supabase_jwt(
            _make_jwt(other_priv, sub=user_id), settings, jwk_client=fake_jwk
        )
    assert exc_sig.value.status_code == 401

    # Expired
    with pytest.raises(AppError) as exc_exp:
        decode_supabase_jwt(
            _make_jwt(priv, sub=user_id, exp_delta=timedelta(minutes=-5)),
            settings,
            jwk_client=fake_jwk,
        )
    assert exc_exp.value.status_code == 401

    # Wrong issuer
    with pytest.raises(AppError) as exc_iss:
        decode_supabase_jwt(
            _make_jwt(priv, sub=user_id, iss="https://evil.example.com/auth/v1"),
            settings,
            jwk_client=fake_jwk,
        )
    assert exc_iss.value.status_code == 401

    # Wrong audience
    with pytest.raises(AppError) as exc_aud:
        decode_supabase_jwt(
            _make_jwt(priv, sub=user_id, aud="service_role"),
            settings,
            jwk_client=fake_jwk,
        )
    assert exc_aud.value.status_code == 401

    # Algorithm confusion / unsupported HS256 or alg=none rejected when JWKS is configured
    confused = jwt.encode(
        {
            "sub": user_id,
            "iss": "https://demo.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        "attacker-secret-of-sufficient-length-32bytes",
        algorithm="HS256",
    )
    with pytest.raises(AppError) as exc_alg:
        decode_supabase_jwt(confused, settings, jwk_client=fake_jwk)
    assert exc_alg.value.status_code == 401

    none_alg = jwt.encode(
        {
            "sub": user_id,
            "iss": "https://demo.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        None,
        algorithm="none",
    )
    with pytest.raises(AppError) as exc_none:
        decode_supabase_jwt(none_alg, settings, jwk_client=fake_jwk)
    assert exc_none.value.status_code == 401


def test_unauthenticated_requests_return_401_with_error_envelope() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/me")
    assert res.status_code == 401
    body = res.json()
    assert body["code"] == "unauthenticated"
    assert body["request_id"]
    assert res.headers.get("X-Request-ID") == body["request_id"]

    res_bad = client.get(
        "/api/v1/hotels",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert res_bad.status_code == 401
    assert res_bad.json()["code"] == "unauthenticated"


def test_staff_permissions_owner_onboarding_and_cross_tenant_isolation(
    migrated_test_engine, monkeypatch
) -> None:
    t03_db_engine = migrated_test_engine
    priv, pub = _generate_rsa_keypair()
    fake_jwk = _FakeJWKClient(pub)
    test_settings = Settings(
        supabase_url="https://demo.supabase.co",
        supabase_jwt_audience="authenticated",
    )

    monkeypatch.setattr(
        "app.modules.auth.jwt.verify_jwt_token",
        lambda token: decode_supabase_jwt(token, test_settings, jwk_client=fake_jwk),
    )
    monkeypatch.setattr(
        "app.modules.auth.dependencies.verify_jwt_token",
        lambda token: decode_supabase_jwt(token, test_settings, jwk_client=fake_jwk),
    )

    SessionLocal = sessionmaker(
        bind=t03_db_engine, autoflush=False, expire_on_commit=False
    )

    owner_a_id = uuid.uuid4()
    reception_a_id = uuid.uuid4()
    kitchen_a_id = uuid.uuid4()
    inactive_a_id = uuid.uuid4()
    owner_b_id = uuid.uuid4()

    with SessionLocal() as session:
        session.execute(
            text("TRUNCATE TABLE memberships, rooms, room_types, hotels CASCADE")
        )
        session.commit()

        hotel_a = Hotel(name="Hotel A", slug="hotel-a-t03")
        hotel_b = Hotel(name="Hotel B", slug="hotel-b-t03")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_a = RoomType(
            hotel_id=hotel_a.id,
            name="Standard A",
            capacity=2,
            nightly_rate_paise=350000,
        )
        rt_b = RoomType(
            hotel_id=hotel_b.id,
            name="Standard B",
            capacity=2,
            nightly_rate_paise=450000,
        )
        session.add_all([rt_a, rt_b])
        session.flush()

        room_b = Room(hotel_id=hotel_b.id, type_id=rt_b.id, number="B101")
        session.add(room_b)
        session.commit()

        # Controlled owner onboarding (twice -> idempotent single row)
        onboard_hotel_member(
            session, hotel_slug="hotel-a-t03", auth_user_id=owner_a_id, role="owner"
        )
        onboard_hotel_member(
            session, hotel_slug="hotel-a-t03", auth_user_id=owner_a_id, role="owner"
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Membership)
                .where(
                    Membership.hotel_id == hotel_a.id,
                    Membership.auth_user_id == owner_a_id,
                )
            )
            == 1
        )

        onboard_hotel_member(
            session,
            hotel_slug="hotel-a-t03",
            auth_user_id=reception_a_id,
            role="reception",
        )
        onboard_hotel_member(
            session, hotel_slug="hotel-a-t03", auth_user_id=kitchen_a_id, role="kitchen"
        )
        inactive_m = onboard_hotel_member(
            session,
            hotel_slug="hotel-a-t03",
            auth_user_id=inactive_a_id,
            role="owner",
        )
        inactive_m.active = False
        session.commit()

        onboard_hotel_member(
            session, hotel_slug="hotel-b-t03", auth_user_id=owner_b_id, role="owner"
        )

        hotel_a_id = hotel_a.id
        hotel_b_id = hotel_b.id
        rt_a_id = rt_a.id
        rt_b_id = rt_b.id
        room_b_id = room_b.id

    def _override_get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        client = TestClient(app)

        def auth_hdr(uid: uuid.UUID) -> dict[str, str]:
            return {
                "Authorization": f"Bearer {_make_jwt(priv, sub=str(uid))}"
            }

        # 1. /me & /hotels return only Hotel A for Owner A
        me_res = client.get("/api/v1/me", headers=auth_hdr(owner_a_id))
        assert me_res.status_code == 200
        assert [m["hotel_id"] for m in me_res.json()["memberships"]] == [
            str(hotel_a_id)
        ]

        hotels_res = client.get("/api/v1/hotels", headers=auth_hdr(owner_a_id))
        assert hotels_res.status_code == 200
        assert [h["id"] for h in hotels_res.json()["items"]] == [str(hotel_a_id)]

        # 2. Owner A creates room -> 201; duplicate -> 409
        create_res = client.post(
            f"/api/v1/hotels/{hotel_a_id}/rooms",
            headers=auth_hdr(owner_a_id),
            json={"type_id": str(rt_a_id), "number": "101"},
        )
        assert create_res.status_code == 201
        room_a_id = create_res.json()["id"]

        dup_res = client.post(
            f"/api/v1/hotels/{hotel_a_id}/rooms",
            headers=auth_hdr(owner_a_id),
            json={"type_id": str(rt_a_id), "number": "101"},
        )
        assert dup_res.status_code == 409
        assert dup_res.json()["code"] == "conflict"

        # 3. Staff permissions:
        # Reception cannot create room (403) or rename room (403), CAN update operational_status (200)
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/rooms",
                headers=auth_hdr(reception_a_id),
                json={"type_id": str(rt_a_id), "number": "102"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_a_id}",
                headers=auth_hdr(reception_a_id),
                json={"number": "109"},
            ).status_code
            == 403
        )
        patch_status_res = client.patch(
            f"/api/v1/hotels/{hotel_a_id}/rooms/{room_a_id}",
            headers=auth_hdr(reception_a_id),
            json={"operational_status": "dirty"},
        )
        assert patch_status_res.status_code == 200
        assert patch_status_res.json()["operational_status"] == "dirty"

        # Kitchen can read rooms (200) but cannot create (403) or patch (403)
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_a_id}/rooms",
                headers=auth_hdr(kitchen_a_id),
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/rooms",
                headers=auth_hdr(kitchen_a_id),
                json={"type_id": str(rt_a_id), "number": "103"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_a_id}",
                headers=auth_hdr(kitchen_a_id),
                json={"operational_status": "ready"},
            ).status_code
            == 403
        )

        # Inactive member cannot access Hotel A
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_a_id}/rooms",
                headers=auth_hdr(inactive_a_id),
            ).status_code
            == 404
        )

        # 4. Cross-tenant isolation: Hotel A owner cannot read or write Hotel B
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_b_id}/rooms",
                headers=auth_hdr(owner_a_id),
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_b_id}/room-types",
                headers=auth_hdr(owner_a_id),
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_b_id}/rooms",
                headers=auth_hdr(owner_a_id),
                json={"type_id": str(rt_b_id), "number": "B102"},
            ).status_code
            == 404
        )
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_b_id}/rooms/{room_b_id}",
                headers=auth_hdr(owner_a_id),
                json={"operational_status": "out_of_service"},
            ).status_code
            == 404
        )
        # Cannot attach Hotel B room type to Hotel A room or patch Hotel B room via Hotel A path
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/rooms",
                headers=auth_hdr(owner_a_id),
                json={"type_id": str(rt_b_id), "number": "999"},
            ).status_code
            == 404
        )
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_b_id}",
                headers=auth_hdr(owner_a_id),
                json={"operational_status": "dirty"},
            ).status_code
            == 404
        )

        # Owner B still sees B101 unmodified as 'ready'
        b_rooms = client.get(
            f"/api/v1/hotels/{hotel_b_id}/rooms",
            headers=auth_hdr(owner_b_id),
        )
        assert b_rooms.status_code == 200
        assert b_rooms.json()["items"][0]["number"] == "B101"
        assert b_rooms.json()["items"][0]["operational_status"] == "ready"
    finally:
        app.dependency_overrides.clear()
