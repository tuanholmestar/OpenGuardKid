import os
import pytest

from backend.app.services.event_subject_crypto import (
    encrypt_subject,
    decrypt_subject,
    subject_blind_index,
    normalize_subject,
)


def test_round_trip(monkeypatch):
    monkeypatch.setenv("OGK_AES_GCM_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    ct = encrypt_subject("Chrome")
    assert ct.startswith("v1:")
    assert decrypt_subject(ct) == "Chrome"


def test_different_nonces(monkeypatch):
    monkeypatch.setenv("OGK_AES_GCM_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    assert encrypt_subject("Chrome") != encrypt_subject("Chrome")


def test_tampered_rejected(monkeypatch):
    monkeypatch.setenv("OGK_AES_GCM_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    ct = encrypt_subject("Chrome")
    tampered = ct[:-2] + "aa"
    with pytest.raises(Exception):
        decrypt_subject(tampered)


def test_malformed_rejected(monkeypatch):
    monkeypatch.setenv("OGK_AES_GCM_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    with pytest.raises(Exception):
        decrypt_subject("not-a-ciphertext")


def test_missing_encryption_key_fails(monkeypatch):
    monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    with pytest.raises(Exception):
        encrypt_subject("Chrome")


def test_blind_index_deterministic(monkeypatch):
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    assert subject_blind_index(normalize_subject("  Chrome  ")) == subject_blind_index("Chrome")


def test_different_subjects_different_index(monkeypatch):
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "a" * 32)
    assert subject_blind_index("Chrome") != subject_blind_index("Firefox")


def test_missing_blind_index_key_fails(monkeypatch):
    monkeypatch.delenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", raising=False)
    with pytest.raises(Exception):
        subject_blind_index("Chrome")