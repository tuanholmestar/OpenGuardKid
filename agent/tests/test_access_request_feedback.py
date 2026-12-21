"""Regression tests for Agent child-request feedback polling (Phase 5.3, Task A).

Verifies:
- GET /access-requests/device/status uses the device Bearer token and is scoped
  to the authenticated device (no client-supplied device_id).
- pending produces no notification; approved/rejected notify once; repeated polls
  do not re-notify the same resolution; a network error does not poison state
  (a later resolution still notifies) and does not crash or block the loop.
"""

import asyncio
import inspect
from datetime import datetime, timezone

import pytest

from agent.core.http_client import (
    AgentAPIError,
    AgentConnectionError,
    AgentTimeoutError,
)
from agent.service.agent_service import AgentService
from agent.service.backend_sync import fetch_device_access_requests
from agent.storage.event_store import EventStore
from agent.tray.tray_app import NotificationDispatcher


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class _DummyActivity:
    def sample(self):  # pragma: no cover - not used by the path under test
        raise AssertionError("sample() should not be called by status polling")


class _FakeClient:
    def __init__(self, responder):
        self._responder = responder
        self.get_calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def get(self, endpoint, device_token=None, extra_headers=None):
        self.get_calls.append((endpoint, device_token))
        result = self._responder(endpoint, device_token)
        if inspect.isawaitable(result):
            result = await result
        return result


def _make_service(tmp_path, responder, notifier):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev-1", child_id="child-1")
    client = _FakeClient(responder)
    service = AgentService(
        store=store,
        activity_source=_DummyActivity(),
        http_client=client,
        device_token_provider=lambda: "tok",
        notifier=notifier,
        access_status_check_seconds=0,
    )
    return store, service, client


def _req(request_id, status, request_type="extra_time", reply=None):
    item = {
        "id": request_id,
        "request_type": request_type,
        "requested_value": "+15" if request_type == "extra_time" else "domain",
        "status": status,
        "parent_reply": reply,
        "created_at": "2026-12-21T11:00:00+00:00",
        "resolved_at": "2026-12-21T12:00:00+00:00" if status != "pending" else None,
    }
    return item


def test_fetch_uses_device_token_and_scopes_endpoint():
    seen = {}

    def responder(endpoint, device_token):
        seen["endpoint"] = endpoint
        seen["device_token"] = device_token
        return {"requests": [_req("r1", "pending")]}

    ok, requests, error = asyncio.run(
        fetch_device_access_requests(_FakeClient(responder), "tok")
    )
    assert ok is True and error is None
    assert len(requests) == 1
    # Device-scoped endpoint, authenticated with the device token, no client device_id.
    assert seen["endpoint"] == "/access-requests/device/status"
    assert seen["device_token"] == "tok"


def test_fetch_tolerates_empty_object():
    ok, requests, error = asyncio.run(fetch_device_access_requests(_FakeClient(lambda e, t: {}), "tok"))
    assert ok is True and requests == [] and error is None


def test_fetch_rejects_malformed_payload():
    ok, requests, error = asyncio.run(
        fetch_device_access_requests(_FakeClient(lambda e, t: {"nope": 1}), "tok")
    )
    assert ok is False and requests is None and error is not None


def test_fetch_returns_false_on_timeout():
    def responder(endpoint, device_token):
        raise AgentTimeoutError("boom")

    ok, requests, error = asyncio.run(fetch_device_access_requests(_FakeClient(responder), "tok"))
    assert ok is False and requests is None and error is not None


def test_fetch_returns_false_on_connection_error():
    def responder(endpoint, device_token):
        raise AgentConnectionError("boom")

    ok, requests, error = asyncio.run(fetch_device_access_requests(_FakeClient(responder), "tok"))
    assert ok is False and error is not None


def test_pending_never_notifies_and_records_state(tmp_path):
    notifier = NotificationDispatcher()
    store, service, client = _make_service(
        tmp_path, lambda e, t: {"requests": [_req("r1", "pending")]}, notifier
    )
    try:
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert notifier.history == []
        assert service._access_request_states.get("r1") == "pending"
        # Every poll hit the device-scoped endpoint with the device token.
        assert all(ep == "/access-requests/device/status" and tok == "tok" for ep, tok in client.get_calls)
    finally:
        store.close()


def test_approved_notifies_once_and_does_not_repeat(tmp_path):
    notifier = NotificationDispatcher()
    store, service, _ = _make_service(
        tmp_path,
        lambda e, t: {"requests": [_req("r1", "approved", reply="Được rồi, chơi thêm nhé")]},
        notifier,
    )
    try:
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 1
        title, message = notifier.history[0]
        assert "đồng ý" in message
        assert "Được rồi, chơi thêm nhé" in message  # parent reply surfaced
        # Second poll must not re-notify the same resolution.
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 1
    finally:
        store.close()


def test_rejected_notifies_with_reply(tmp_path):
    notifier = NotificationDispatcher()
    store, service, _ = _make_service(
        tmp_path,
        lambda e, t: {"requests": [_req("r1", "rejected", request_type="false_positive", reply="Không chặn được")]},
        notifier,
    )
    try:
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 1
        _, message = notifier.history[0]
        assert "từ chối" in message
        assert "báo chặn nhầm" in message
        assert "Không chặn được" in message
    finally:
        store.close()


def test_first_sighting_of_resolved_notifies_once(tmp_path):
    notifier = NotificationDispatcher()
    store, service, _ = _make_service(
        tmp_path, lambda e, t: {"requests": [_req("r9", "approved")]}, notifier
    )
    try:
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 1
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 1
    finally:
        store.close()


def test_network_error_does_not_poison_state_and_recovers(tmp_path):
    notifier = NotificationDispatcher()
    state = {"fail": True}

    def responder(endpoint, device_token):
        if state["fail"]:
            raise AgentTimeoutError("boom")
        return {"requests": [_req("r1", "approved", reply="OK")]}

    store, service, _ = _make_service(tmp_path, responder, notifier)
    try:
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert notifier.history == []  # failed poll -> no notify, no crash
        assert "r1" not in service._access_request_states  # state not poisoned
        state["fail"] = False
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 1  # recovers and notifies once
    finally:
        store.close()


def test_no_cross_request_mixing(tmp_path):
    notifier = NotificationDispatcher()
    store, service, _ = _make_service(
        tmp_path,
        lambda e, t: {
            "requests": [
                _req("r1", "approved", request_type="extra_time", reply="REPLY-A"),
                _req("r2", "rejected", request_type="false_positive", reply="REPLY-B"),
            ]
        },
        notifier,
    )
    try:
        asyncio.run(service._sync_access_request_statuses(NOW, "tok"))
        assert len(notifier.history) == 2
        messages = [m for _, m in notifier.history]
        assert any("REPLY-A" in m and "đồng ý" in m and "thêm 15 phút" in m for m in messages)
        assert any("REPLY-B" in m and "từ chối" in m and "báo chặn nhầm" in m for m in messages)
        # Ensure replies are not swapped between the two notifications.
        assert not any("REPLY-A" in m and "từ chối" in m for m in messages)
        assert not any("REPLY-B" in m and "đồng ý" in m for m in messages)
    finally:
        store.close()


def test_polling_is_non_blocking_async(tmp_path):
    assert inspect.iscoroutinefunction(AgentService._sync_access_request_statuses)

    async def slow_responder(endpoint, device_token):
        await asyncio.sleep(0.05)
        return {"requests": [_req("r1", "approved", reply="x")]}

    async def scenario():
        notifier = NotificationDispatcher()
        store, service, _ = _make_service(tmp_path, slow_responder, notifier)
        try:
            ticks = {"n": 0}

            async def ticker():
                for _ in range(200):
                    ticks["n"] += 1
                    await asyncio.sleep(0.005)

            tick_task = asyncio.create_task(ticker())
            sync_task = asyncio.create_task(service._sync_access_request_statuses(NOW, "tok"))
            # While the HTTP call is in flight (0.05s), the loop must stay responsive.
            await asyncio.sleep(0.02)
            assert ticks["n"] > 0, "event loop blocked during status polling"
            assert not sync_task.done()
            await sync_task
            await tick_task
            assert len(notifier.history) == 1
        finally:
            store.close()

    asyncio.run(scenario())
