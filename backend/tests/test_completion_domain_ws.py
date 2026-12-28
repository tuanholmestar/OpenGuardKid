"""Completion verification suite for Domain Blocklist E2E, Ed25519 PolicyVerifier,
DNS Telemetry Reports, WebSocket Urgent Commands + Heartbeat Fallback, and Alembic.
"""

import base64
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import backend.app.services.policy_integrity as integrity
from agent.core.crypto import CryptoError, PolicyVerifier
from backend.app.api.ws_agent import WS_CLOSE_TOKEN_EXPIRED, manager
from backend.app.models import Command, Device
from backend.app.services.auth import _hash_token

ALLOWED_ORIGIN = "http://localhost:5173"


def _generate_ed25519_keypair() -> tuple[str, str, str]:
    """Return (private_b64, public_b64, public_pem) for Ed25519 signing/verification."""
    priv = ed25519.Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return (
        base64.b64encode(priv_pem).decode("ascii"),
        base64.b64encode(pub_pem).decode("ascii"),
        pub_pem.decode("utf-8"),
    )


def _parent_headers(client: TestClient) -> dict[str, str]:
    headers = {"Origin": ALLOWED_ORIGIN}
    csrf = client.cookies.get("ogk_csrf", "")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def _register_parent_and_child(client: TestClient, email: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/auth/register",
        json={
            "full_name": "Completion Parent",
            "email": email,
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "consent_accepted": True,
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert reg.status_code == 201, reg.text
    headers = _parent_headers(client)
    child_resp = client.post(
        "/children",
        json={"name": "Completion Child", "age": 11},
        headers=headers,
    )
    assert child_resp.status_code == 201, child_resp.text
    return headers, child_resp.json()["id"]


def _create_paired_device(
    db_session,
    child_id: str,
    *,
    device_id: str,
    token: str,
    expires_delta: timedelta = timedelta(hours=1),
) -> Device:
    device = Device(
        id=device_id,
        child_id=child_id,
        name=f"Device {device_id}",
        device_token_hash=_hash_token(token),
        is_active=True,
        applied_policy_version=0,
        access_token_expires_at=datetime.now(timezone.utc) + expires_delta,
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device


def _base_policy_payload(**overrides) -> dict:
    payload = {
        "name": "Completion Policy",
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits": {
            "study_unlimited": True,
            "study_min": 0,
            "games_min": 60,
            "entertainment_min": 45,
        },
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [],
        "blocked_web_categories": ["adult"],
        "blocked_domains": [],
        "allowed_domains": [],
        "safe_search_enabled": True,
    }
    payload.update(overrides)
    return payload


class TestDomainBlocklistEd25519E2E:
    """Domain blocklist create/PATCH/activate -> GET /api/agent/policy -> PolicyVerifier."""

    def test_domain_policy_lifecycle_signed_and_verified_by_agent(
        self, client: TestClient, db_session, monkeypatch
    ):
        priv_b64, pub_b64, pub_pem = _generate_ed25519_keypair()
        monkeypatch.setattr(integrity, "POLICY_ED25519_PRIVATE_KEY_B64", priv_b64)
        monkeypatch.setattr(integrity, "POLICY_ED25519_PUBLIC_KEY_B64", pub_b64)
        monkeypatch.setattr(integrity, "POLICY_SIGNING_KEY_ID", "completion-key-v1")

        headers, child_id = _register_parent_and_child(client, "e2e-dom@example.com")
        device_token = "e2e-dom-device-token-001"
        _create_paired_device(
            db_session, child_id, device_id="e2e-dom-dev-1", token=device_token
        )

        # 1. Create initial policy v1 and activate it
        create_resp = client.post(
            f"/children/{child_id}/policies",
            json=_base_policy_payload(
                blocked_domains=["initial-block.com"],
                allowed_domains=["khanacademy.org"],
            ),
            headers=headers,
        )
        assert create_resp.status_code == 201, create_resp.text
        v1 = create_resp.json()
        v1_id = v1["id"]
        v1_num = v1["version"]

        act1 = client.post(
            f"/children/{child_id}/policies/{v1_id}/activate", headers=headers
        )
        assert act1.status_code == 200

        # 2. PATCH policy with blocked_domains=["example.com"], allowed_domains=["school.edu.vn"]
        patch_resp = client.patch(
            f"/children/{child_id}/policies/{v1_id}",
            json={
                "blocked_domains": ["example.com"],
                "allowed_domains": ["school.edu.vn"],
            },
            headers=headers,
        )
        assert patch_resp.status_code == 200, patch_resp.text
        v2 = patch_resp.json()
        assert v2["version"] == v1_num + 1
        assert v2["blocked_domains"] == ["example.com"]
        assert v2["allowed_domains"] == ["school.edu.vn"]

        # Activate new version
        act2 = client.post(
            f"/children/{child_id}/policies/{v2['id']}/activate", headers=headers
        )
        assert act2.status_code == 200
        assert act2.json()["policy_version"] == v2["version"]

        # 3. Agent downloads active policy via Bearer token
        agent_resp = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        assert agent_resp.status_code == 200, agent_resp.text
        body = agent_resp.json()

        assert body["policy_version"] == v2["version"]
        assert body["signature_algorithm"] == "Ed25519"
        assert body["key_id"] == "completion-key-v1"
        assert body["policy"]["blocked_domains"] == ["example.com"]
        assert body["policy"]["allowed_domains"] == ["school.edu.vn"]

        # 4. Verify cryptographic integrity with Agent's real PolicyVerifier
        verifier = PolicyVerifier(
            public_key_pem=pub_pem, expected_key_id="completion-key-v1"
        )
        assert verifier.verify_policy(
            policy_data=body["policy"],
            checksum=body["checksum"],
            signature=body["signature"],
            signature_algorithm=body["signature_algorithm"],
            key_id=body["key_id"],
        ) is True

        # Tampering with blocked_domains must fail verification
        tampered_policy = dict(body["policy"], blocked_domains=["tampered.com"])
        with pytest.raises(CryptoError):
            verifier.verify_policy(
                policy_data=tampered_policy,
                checksum=body["checksum"],
                signature=body["signature"],
                signature_algorithm=body["signature_algorithm"],
                key_id=body["key_id"],
            )


class TestDomainEdgeCases:
    """Subdomain normalization, duplicates, malformed domains (422), and legacy policies."""

    def test_subdomain_and_uppercase_normalization(self, client: TestClient, db_session):
        headers, child_id = _register_parent_and_child(client, "dom-sub@example.com")
        resp = client.post(
            f"/children/{child_id}/policies",
            json=_base_policy_payload(
                blocked_domains=["  Sub.Example.COM ", "deep.ads.tracker.net."],
                allowed_domains=["Portal.School.EDU.VN"],
            ),
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["blocked_domains"] == ["sub.example.com", "deep.ads.tracker.net"]
        assert data["allowed_domains"] == ["portal.school.edu.vn"]

    @pytest.mark.parametrize(
        "bad_domains",
        [
            ["example.com", "example.com"],  # exact duplicate
            ["Example.COM", "example.com"],  # case-insensitive duplicate
            ["bad domain.com"],  # internal space
            ["localhost"],  # single label
            ["bad_domain!.com"],  # invalid characters
            ["*.example.com"],  # wildcard prefix
            [".example.com"],  # leading dot
            ["example..com"],  # consecutive dots
            ["example.com:8080"],  # host:port
            ["https://example.com/path"],  # full URL
            ["192.168.1.1"],  # raw IPv4 / all-numeric TLD
            ["éxample.com"],  # non-ASCII label (must use punycode)
            [""],  # empty string
        ],
    )
    def test_duplicate_and_malformed_domains_rejected_with_422(
        self, client: TestClient, db_session, bad_domains: list[str]
    ):
        email = f"dom-bad-{abs(hash(tuple(bad_domains))) % 1000000}@example.com"
        # Use fresh client cookies per registration or reuse single parent
        headers, child_id = _register_parent_and_child(client, email)
        resp = client.post(
            f"/children/{child_id}/policies",
            json=_base_policy_payload(blocked_domains=bad_domains),
            headers=headers,
        )
        assert resp.status_code == 422, f"Expected 422 for {bad_domains}, got {resp.status_code}: {resp.text}"

    def test_legacy_policy_without_blocked_domains_compatible_with_agent_and_patch(
        self, client: TestClient, db_session, monkeypatch
    ):
        priv_b64, pub_b64, pub_pem = _generate_ed25519_keypair()
        monkeypatch.setattr(integrity, "POLICY_ED25519_PRIVATE_KEY_B64", priv_b64)
        monkeypatch.setattr(integrity, "POLICY_ED25519_PUBLIC_KEY_B64", pub_b64)
        monkeypatch.setattr(integrity, "POLICY_SIGNING_KEY_ID", "legacy-key-v1")

        headers, child_id = _register_parent_and_child(client, "dom-legacy@example.com")
        device_token = "legacy-dom-device-token"
        _create_paired_device(
            db_session, child_id, device_id="legacy-dom-dev", token=device_token
        )

        # Omit blocked_domains and allowed_domains completely from POST body
        payload = _base_policy_payload()
        payload.pop("blocked_domains")
        payload.pop("allowed_domains")

        create_resp = client.post(
            f"/children/{child_id}/policies",
            json=payload,
            headers=headers,
        )
        assert create_resp.status_code == 201, create_resp.text
        legacy_pol = create_resp.json()
        assert legacy_pol["blocked_domains"] == []
        assert legacy_pol["allowed_domains"] == []

        client.post(
            f"/children/{child_id}/policies/{legacy_pol['id']}/activate",
            headers=headers,
        )

        # Agent fetches legacy active policy and verifies Ed25519 signature
        agent_resp = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        assert agent_resp.status_code == 200, agent_resp.text
        body = agent_resp.json()
        assert body["policy"]["blocked_domains"] == []
        assert body["policy"]["allowed_domains"] == []

        verifier = PolicyVerifier(
            public_key_pem=pub_pem, expected_key_id="legacy-key-v1"
        )
        assert verifier.verify_policy(
            policy_data=body["policy"],
            checksum=body["checksum"],
            signature=body["signature"],
            signature_algorithm=body["signature_algorithm"],
            key_id=body["key_id"],
        ) is True

        # PATCH unrelated field on legacy policy without touching blocked_domains
        patch_resp = client.patch(
            f"/children/{child_id}/policies/{legacy_pol['id']}",
            json={"weekday_limit_min": 120},
            headers=headers,
        )
        assert patch_resp.status_code == 200, patch_resp.text
        assert patch_resp.json()["blocked_domains"] == []
        assert patch_resp.json()["allowed_domains"] == []


class TestDnsEventsBatchAndReports:
    """POST /events/batch for domain_query & blocked_domain reflected in /reports/*."""

    def test_dns_batch_events_reflected_in_top_domains_and_blocked_count(
        self, client: TestClient, db_session
    ):
        headers, child_id = _register_parent_and_child(client, "dns-rep@example.com")
        device_token = "dns-rep-device-token"
        device = _create_paired_device(
            db_session, child_id, device_id="dns-rep-dev", token=device_token
        )

        pol_resp = client.post(
            f"/children/{child_id}/policies",
            json=_base_policy_payload(blocked_domains=["example.com"]),
            headers=headers,
        )
        assert pol_resp.status_code == 201
        policy_id = pol_resp.json()["id"]
        client.post(f"/children/{child_id}/policies/{policy_id}/activate", headers=headers)

        base_ts = datetime.now(timezone.utc) - timedelta(minutes=10)
        batch_events = [
            {
                "ts": (base_ts + timedelta(seconds=1)).isoformat(),
                "device_id": device.id,
                "child_id": child_id,
                "type": "domain_query",
                "subject": "school.edu.vn",
                "duration_sec": 0,
                "policy_id": policy_id,
            },
            {
                "ts": (base_ts + timedelta(seconds=2)).isoformat(),
                "device_id": device.id,
                "child_id": child_id,
                "type": "domain_query",
                "subject": "school.edu.vn",
                "duration_sec": 0,
                "policy_id": policy_id,
            },
            {
                "ts": (base_ts + timedelta(seconds=3)).isoformat(),
                "device_id": device.id,
                "child_id": child_id,
                "type": "domain_query",
                "subject": "school.edu.vn",
                "duration_sec": 0,
                "policy_id": policy_id,
            },
            {
                "ts": (base_ts + timedelta(seconds=4)).isoformat(),
                "device_id": device.id,
                "child_id": child_id,
                "type": "blocked_domain",
                "subject": "example.com",
                "duration_sec": 0,
                "policy_id": policy_id,
            },
            {
                "ts": (base_ts + timedelta(seconds=5)).isoformat(),
                "device_id": device.id,
                "child_id": child_id,
                "type": "blocked_domain",
                "subject": "example.com",
                "duration_sec": 0,
                "policy_id": policy_id,
            },
        ]

        ingest = client.post(
            "/events/batch",
            json={"events": batch_events},
            headers={"Authorization": f"Bearer {device_token}"},
        )
        assert ingest.status_code == 201, ingest.text
        assert len(ingest.json()) == 5

        top_resp = client.get(
            f"/reports/top-domains?child_id={child_id}",
            headers=headers,
        )
        assert top_resp.status_code == 200, top_resp.text
        top_domains = top_resp.json()["top_domains"]
        assert top_domains == [
            {"domain": "school.edu.vn", "count": 3},
            {"domain": "example.com", "count": 2},
        ]

        blocked_resp = client.get(
            f"/reports/blocked-count?child_id={child_id}",
            headers=headers,
        )
        assert blocked_resp.status_code == 200, blocked_resp.text
        assert blocked_resp.json() == {"child_id": child_id, "blocked_count": 2}


class TestWebSocketUrgentCommandsAndHeartbeatFallback:
    """WS 4001 close + logging, WS urgent command + ACK, and heartbeat fallback when offline."""

    def test_ws_expired_token_delivers_4001_and_logs_without_leaking_token(
        self, client: TestClient, db_session, caplog
    ):
        _, child_id = _register_parent_and_child(client, "ws-exp-log@example.com")
        secret_expired_token = "super-secret-expired-bearer-token-999"
        device = _create_paired_device(
            db_session,
            child_id,
            device_id="ws-exp-log-dev",
            token=secret_expired_token,
            expires_delta=timedelta(minutes=-5),
        )

        with caplog.at_level(logging.INFO, logger="backend.app.api.ws_agent"):
            with pytest.raises(WebSocketDisconnect) as exc_info:
                with client.websocket_connect(
                    "/ws/agent",
                    headers={"Authorization": f"Bearer {secret_expired_token}"},
                ) as ws:
                    ws.receive_text()

        assert exc_info.value.code == WS_CLOSE_TOKEN_EXPIRED == 4001
        assert not manager.is_connected(device.id)
        log_text = "\n".join(r.getMessage() for r in caplog.records)
        assert "ws-exp-log-dev" in log_text
        assert "4001" in log_text
        assert secret_expired_token not in log_text

    def test_ws_urgent_command_delivery_and_heartbeat_fallback_when_disconnected(
        self, client: TestClient, db_session
    ):
        headers, child_id = _register_parent_and_child(client, "ws-fallback@example.com")
        device_token = "ws-fallback-device-token"
        device = _create_paired_device(
            db_session, child_id, device_id="ws-fallback-dev", token=device_token
        )
        agent_headers = {"Authorization": f"Bearer {device_token}"}

        # Phase A: WebSocket connected -> urgent push + WS command_ack
        with client.websocket_connect("/ws/agent", headers=agent_headers) as ws:
            assert manager.is_connected(device.id)
            cmd_resp = client.post(
                f"/devices/{device.id}/commands",
                json={"child_id": child_id, "command": "lock", "message": "Dinner time"},
                headers=headers,
            )
            assert cmd_resp.status_code == 200, cmd_resp.text

            pushed = json.loads(ws.receive_text())
            assert pushed["type"] == "urgent_command"
            assert pushed["command_type"] == "lock"
            ws_cmd_id = pushed["command_id"]

            ws.send_text(json.dumps({"type": "command_ack", "command_id": ws_cmd_id}))

            deadline = time.monotonic() + 3.0
            ack_cmd = None
            while time.monotonic() < deadline:
                db_session.expire_all()
                ack_cmd = db_session.get(Command, ws_cmd_id)
                if ack_cmd and ack_cmd.status == "acknowledged":
                    break
                time.sleep(0.02)

            assert ack_cmd is not None and ack_cmd.status == "acknowledged"

        # WS context exited -> device is now offline
        assert not manager.is_connected(device.id)

        # Heartbeat should show 0 pending commands because WS command was already ACKed
        hb_after_ws = client.post(
            "/heartbeat",
            json={"agent_version": "1.0.0", "os_version": "Windows 11"},
            headers=agent_headers,
        )
        assert hb_after_ws.status_code == 200
        assert hb_after_ws.json()["commands"] == []

        # Phase B: WebSocket disconnected -> command queued -> delivered via /heartbeat -> HTTP /ack
        offline_cmd_resp = client.post(
            f"/devices/{device.id}/commands",
            json={"child_id": child_id, "command": "unlock"},
            headers=headers,
        )
        assert offline_cmd_resp.status_code == 200, offline_cmd_resp.text

        hb_poll = client.post(
            "/heartbeat",
            json={"agent_version": "1.0.0", "os_version": "Windows 11"},
            headers=agent_headers,
        )
        assert hb_poll.status_code == 200, hb_poll.text
        pending_cmds = hb_poll.json()["commands"]
        assert len(pending_cmds) == 1
        polled_cmd_id = pending_cmds[0]["id"]
        assert pending_cmds[0]["command_type"] == "unlock"

        # Agent acknowledges via HTTP POST /commands/{id}/ack
        http_ack = client.post(
            f"/commands/{polled_cmd_id}/ack",
            headers=agent_headers,
        )
        assert http_ack.status_code == 200, http_ack.text
        assert http_ack.json()["status"] == "acknowledged"

        # Next heartbeat confirms no pending commands remain
        hb_clean = client.post(
            "/heartbeat",
            json={"agent_version": "1.0.0", "os_version": "Windows 11"},
            headers=agent_headers,
        )
        assert hb_clean.status_code == 200
        assert hb_clean.json()["commands"] == []


class TestAlembicFreshUpgradeHead:
    """Verify `alembic upgrade head` runs cleanly on a fresh temporary SQLite database."""

    def test_alembic_upgrade_head_on_fresh_sqlite_db(self, tmp_path: Path):
        db_file = tmp_path / "fresh_completion_alembic.db"
        db_url = f"sqlite:///{db_file}"

        backend_dir = Path(__file__).resolve().parents[1]
        cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", db_url)

        alembic_command.upgrade(cfg, "head")

        engine = sa.create_engine(db_url)
        try:
            inspector = sa.inspect(engine)
            tables = set(inspector.get_table_names())
            expected_tables = {
                "alembic_version",
                "parents",
                "children",
                "devices",
                "policies",
                "events",
                "commands",
                "access_requests",
                "audit_logs",
            }
            assert expected_tables.issubset(tables), f"Missing tables: {expected_tables - tables}"

            policy_cols = {c["name"] for c in inspector.get_columns("policies")}
            assert {"blocked_domains_json", "allowed_domains_json"}.issubset(policy_cols)

            device_cols = {c["name"] for c in inspector.get_columns("devices")}
            assert "access_token_expires_at" in device_cols

            event_cols = {c["name"] for c in inspector.get_columns("events")}
            assert {"subject_encrypted", "subject_blind_index"}.issubset(event_cols)
        finally:
            engine.dispose()
