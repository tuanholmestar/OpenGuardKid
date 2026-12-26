"""Agent configuration management."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from agent.core.crypto import load_ed25519_public_key

ENV_PRODUCTION = "production"
ENV_DEVELOPMENT = "development"


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} must be a boolean (true/false, 1/0, yes/no, on/off)")


@dataclass
class AgentConfig:
    """Agent configuration loaded from environment variables."""

    backend_base_url: str
    agent_version: str
    http_timeout_seconds: float
    pairing_code: Optional[str]
    child_id: Optional[str]
    device_name: Optional[str]
    log_level: str
    ed25519_public_key_pem: Optional[str]
    ed25519_key_id: Optional[str]
    env: str = ENV_PRODUCTION
    allow_checksum_only_dev: bool = False
    tls_pins_sha256: Optional[str] = None

    @classmethod
    def from_env(cls) -> "AgentConfig":
        """Load configuration from environment variables."""
        backend_base_url = os.getenv("OGK_BACKEND_URL", "http://localhost:8000").rstrip("/")
        agent_version = os.getenv("OGK_AGENT_VERSION", "0.1.0")
        http_timeout_seconds = float(os.getenv("OGK_HTTP_TIMEOUT", "10.0"))
        pairing_code = os.getenv("OGK_PAIRING_CODE")
        child_id = os.getenv("OGK_CHILD_ID")
        device_name = os.getenv("OGK_DEVICE_NAME")
        log_level = os.getenv("OGK_LOG_LEVEL", "INFO")
        ed25519_public_key_pem = os.getenv("OGK_ED25519_PUBLIC_KEY_PEM")
        ed25519_key_id = os.getenv("OGK_ED25519_KEY_ID")

        env_raw = os.getenv("OGK_ENV", ENV_PRODUCTION).strip().lower()
        if env_raw not in (ENV_PRODUCTION, ENV_DEVELOPMENT):
            raise ValueError("OGK_ENV must be 'production' or 'development'")
        env = ENV_DEVELOPMENT if env_raw == ENV_DEVELOPMENT else ENV_PRODUCTION
        allow_checksum_only_dev = _parse_bool_env("OGK_ALLOW_CHECKSUM_ONLY_DEV", False)
        tls_pins_sha256 = os.getenv("OGK_TLS_PINS_SHA256")

        return cls(
            backend_base_url=backend_base_url,
            agent_version=agent_version,
            http_timeout_seconds=http_timeout_seconds,
            pairing_code=pairing_code,
            child_id=child_id,
            device_name=device_name,
            log_level=log_level,
            ed25519_public_key_pem=ed25519_public_key_pem,
            ed25519_key_id=ed25519_key_id,
            env=env,
            allow_checksum_only_dev=allow_checksum_only_dev,
            tls_pins_sha256=tls_pins_sha256,
        )

    def validate_for_pairing(self) -> None:
        """Validate configuration required for pairing."""
        if not self.pairing_code:
            raise ValueError("OGK_PAIRING_CODE is required for pairing")
        if not self.child_id:
            raise ValueError("OGK_CHILD_ID is required for pairing")
        if not self.device_name:
            raise ValueError("OGK_DEVICE_NAME is required for pairing")

    def validate_for_operation(self) -> None:
        """Validate configuration required for normal operation (post-pairing).

        Production must have a valid Ed25519 public key. Checksum-only verification
        is available only in development when explicitly enabled with
        OGK_ALLOW_CHECKSUM_ONLY_DEV=1. Invalid keys fail closed; the key material
        is never logged.
        """
        env = (self.env or ENV_PRODUCTION).strip().lower()
        if env not in (ENV_PRODUCTION, ENV_DEVELOPMENT):
            raise ValueError("OGK_ENV must be 'production' or 'development'")

        if env == ENV_PRODUCTION and self.allow_checksum_only_dev:
            raise ValueError(
                "OGK_ALLOW_CHECKSUM_ONLY_DEV is only allowed when OGK_ENV=development"
            )

        if self.ed25519_public_key_pem:
            try:
                load_ed25519_public_key(self.ed25519_public_key_pem)
            except Exception as exc:
                raise ValueError(
                    "OGK_ED25519_PUBLIC_KEY_PEM is not a valid Ed25519 public key"
                ) from exc
            return

        if env == ENV_DEVELOPMENT and self.allow_checksum_only_dev:
            # Explicit, opt-in development checksum-only mode.
            return

        if env == ENV_PRODUCTION:
            raise ValueError(
                "Missing OGK_ED25519_PUBLIC_KEY_PEM: production requires a valid "
                "Ed25519 public key. For explicit development checksum-only testing, "
                "set OGK_ENV=development and OGK_ALLOW_CHECKSUM_ONLY_DEV=1."
            )

        raise ValueError(
            "Missing OGK_ED25519_PUBLIC_KEY_PEM: development requires either a valid "
            "Ed25519 public key or explicit OGK_ALLOW_CHECKSUM_ONLY_DEV=1."
        )


def get_config_path() -> Path:
    """Get the path to the agent config directory."""
    # Use LOCALAPPDATA on Windows, ~/.config on Unix
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "OpenGuardKids" / "agent"


def get_device_id_path() -> Path:
    """Get the path to the device ID file (non-sensitive)."""
    return get_config_path() / "device_id.txt"


def get_child_id_path() -> Path:
    """Get the path to the child ID file (non-sensitive)."""
    return get_config_path() / "child_id.txt"


def save_device_id(device_id: str) -> None:
    """Save device ID to config directory."""
    path = get_device_id_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(device_id, encoding="utf-8")


def load_device_id() -> Optional[str]:
    """Load device ID from config directory."""
    path = get_device_id_path()
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return None


def save_child_id(child_id: str) -> None:
    """Save child ID to config directory."""
    path = get_child_id_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(child_id, encoding="utf-8")


def load_child_id() -> Optional[str]:
    """Load child ID from config directory."""
    path = get_child_id_path()
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return None


def clear_pairing_data() -> None:
    """Clear all pairing-related data (for re-pairing)."""
    for path in [get_device_id_path(), get_child_id_path()]:
        if path.exists():
            path.unlink()