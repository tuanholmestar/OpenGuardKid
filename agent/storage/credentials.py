"""Windows DPAPI credential storage for Device Token.

Uses Windows Data Protection API (CryptProtectData / CryptUnprotectData)
via ctypes to avoid external dependencies.
"""

import base64
import os
import sys
from pathlib import Path
from typing import Optional

from agent.core.logging import get_logger

logger = get_logger("credentials")


class CredentialStorageError(Exception):
    """Raised when credential storage operation fails."""
    pass


class DPAPINotAvailableError(CredentialStorageError):
    """Raised when DPAPI is not available (non-Windows)."""
    pass


# DPAPI constants
CRYPTPROTECT_UI_FORBIDDEN = 0x1
CRYPTPROTECT_LOCAL_MACHINE = 0x4  # Machine scope (not used in MVP)

# Entropy for additional protection
DPAPI_ENTROPY = b"OpenGuardKids-Agent-Token-v1"


class DATA_BLOB:
    """Structure for DPAPI data blob."""
    def __init__(self, data: bytes = b""):
        self.cbData = len(data)
        self.pbData = data


def _get_crypt32():
    """Load crypt32.dll."""
    if sys.platform != "win32":
        raise DPAPINotAvailableError("DPAPI is only available on Windows")
    try:
        import ctypes
        return ctypes.windll.crypt32
    except Exception as e:
        raise DPAPINotAvailableError(f"Failed to load crypt32.dll: {e}") from e


def _get_kernel32():
    """Load kernel32.dll for memory management."""
    if sys.platform != "win32":
        raise DPAPINotAvailableError("DPAPI is only available on Windows")
    try:
        import ctypes
        return ctypes.windll.kernel32
    except Exception as e:
        raise DPAPINotAvailableError(f"Failed to load kernel32.dll: {e}") from e


def _protect_data(data: bytes, entropy: Optional[bytes] = None) -> bytes:
    """Encrypt data using DPAPI (CryptProtectData)."""
    crypt32 = _get_crypt32()
    kernel32 = _get_kernel32()

    try:
        import ctypes
        from ctypes import wintypes

        # Prepare input blob
        input_blob = DATA_BLOB(data)
        input_ptr = ctypes.pointer(ctypes.c_void_p(ctypes.addressof(ctypes.create_string_buffer(data))))
        # Better approach: create proper blob structure
        input_blob_struct = ctypes.create_string_buffer(data)
        input_blob = ctypes.c_ulong(len(data)), ctypes.cast(input_blob_struct, ctypes.c_void_p)

        # Actually, let's use the simpler approach with ctypes arrays
        input_data = ctypes.create_string_buffer(data)
        input_blob = ctypes.c_ulong(len(data)), ctypes.addressof(input_data)

        # Prepare entropy blob
        entropy_data = entropy or DPAPI_ENTROPY
        entropy_buffer = ctypes.create_string_buffer(entropy_data)
        entropy_blob = ctypes.c_ulong(len(entropy_data)), ctypes.addressof(entropy_buffer)

        # Output blob (will be allocated by CryptProtectData)
        output_blob = ctypes.c_ulong(0), ctypes.c_void_p(0)

        # Flags
        flags = CRYPTPROTECT_UI_FORBIDDEN

        # Call CryptProtectData
        # BOOL CryptProtectData(
        #   DATA_BLOB *pDataIn,
        #   LPCWSTR szDataDescr,
        #   DATA_BLOB *pOptionalEntropy,
        #   PVOID pvReserved,
        #   PCRYPTPROTECT_PROMPTSTRUCT pPromptStruct,
        #   DWORD dwFlags,
        #   DATA_BLOB *pDataOut
        # )
        descr = "OpenGuardKids Device Token"
        descr_w = ctypes.create_unicode_buffer(descr)

        result = crypt32.CryptProtectData(
            ctypes.byref(ctypes.c_ulong(len(data))),
            descr_w,
            ctypes.byref(ctypes.c_ulong(len(entropy_data))),
            None,
            None,
            flags,
            ctypes.byref(ctypes.c_ulong(0))
        )

        # The above approach is complex. Let me use a simpler ctypes approach.
        # Actually, let me use a more straightforward implementation.

    except Exception as e:
        raise CredentialStorageError(f"DPAPI protect failed: {e}") from e

    # Fallback to simpler implementation using ctypes directly
    return _protect_data_simple(data, entropy)


def _protect_data_simple(data: bytes, entropy: Optional[bytes] = None) -> bytes:
    """Simpler DPAPI protect implementation."""
    import ctypes
    from ctypes import wintypes

    crypt32 = _get_crypt32()
    kernel32 = _get_kernel32()

    # Define DATA_BLOB structure
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_byte)),
        ]

    # Prepare input
    input_buffer = (ctypes.c_byte * len(data)).from_buffer_copy(data)
    input_blob = DATA_BLOB(len(data), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte)))

    # Prepare entropy
    entropy_data = entropy or DPAPI_ENTROPY
    entropy_buffer = (ctypes.c_byte * len(entropy_data)).from_buffer_copy(entropy_data)
    entropy_blob = DATA_BLOB(len(entropy_data), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_byte)))

    # Output blob (will be allocated by CryptProtectData)
    output_blob = DATA_BLOB()

    # Description
    descr = "OpenGuardKids Device Token"
    descr_w = ctypes.create_unicode_buffer(descr)

    # Flags
    flags = CRYPTPROTECT_UI_FORBIDDEN

    # Call CryptProtectData
    success = crypt32.CryptProtectData(
        ctypes.byref(input_blob),
        descr_w,
        ctypes.byref(entropy_blob),
        None,
        None,
        flags,
        ctypes.byref(output_blob)
    )

    if not success:
        error_code = kernel32.GetLastError()
        raise CredentialStorageError(f"CryptProtectData failed with error {error_code}")

    try:
        # Copy output data
        output_data = ctypes.string_at(output_blob.pbData, output_blob.cbData)
        return output_data
    finally:
        # Free the output buffer allocated by CryptProtectData
        if output_blob.pbData:
            kernel32.LocalFree(output_blob.pbData)


def _unprotect_data(encrypted_data: bytes, entropy: Optional[bytes] = None) -> bytes:
    """Decrypt data using DPAPI (CryptUnprotectData)."""
    import ctypes
    from ctypes import wintypes

    crypt32 = _get_crypt32()
    kernel32 = _get_kernel32()

    # Define DATA_BLOB structure
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_byte)),
        ]

    # Prepare input
    input_buffer = (ctypes.c_byte * len(encrypted_data)).from_buffer_copy(encrypted_data)
    input_blob = DATA_BLOB(len(encrypted_data), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte)))

    # Prepare entropy
    entropy_data = entropy or DPAPI_ENTROPY
    entropy_buffer = (ctypes.c_byte * len(entropy_data)).from_buffer_copy(entropy_data)
    entropy_blob = DATA_BLOB(len(entropy_data), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_byte)))

    # Output blob
    output_blob = DATA_BLOB()

    # Description (optional for unprotect)
    descr_ptr = ctypes.c_wchar_p()

    # Flags
    flags = CRYPTPROTECT_UI_FORBIDDEN

    # Call CryptUnprotectData
    success = crypt32.CryptUnprotectData(
        ctypes.byref(input_blob),
        ctypes.byref(descr_ptr),
        ctypes.byref(entropy_blob),
        None,
        None,
        flags,
        ctypes.byref(output_blob)
    )

    if not success:
        error_code = kernel32.GetLastError()
        raise CredentialStorageError(f"CryptUnprotectData failed with error {error_code}")

    try:
        # Copy output data
        output_data = ctypes.string_at(output_blob.pbData, output_blob.cbData)
        return output_data
    finally:
        # Free the output buffer
        if output_blob.pbData:
            kernel32.LocalFree(output_blob.pbData)
        # Free description string if allocated
        if descr_ptr:
            kernel32.LocalFree(descr_ptr)


def get_credential_path() -> Path:
    """Get the path to the encrypted credential file."""
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "OpenGuardKids" / "agent" / "credentials.bin"


def save_device_token(token: str) -> None:
    """Encrypt and save Device Token using DPAPI."""
    if not token:
        raise CredentialStorageError("Cannot save empty token")

    if sys.platform != "win32":
        # On non-Windows, we can't use DPAPI
        # For testing purposes, we'll use a simple file with base64
        # but this should NEVER be used in production
        logger.warning("DPAPI not available on this platform; using test-only fallback")
        path = get_credential_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # In tests, we just store base64 (not encrypted)
        # Real Windows deployment MUST use DPAPI
        encoded = base64.b64encode(token.encode("utf-8")).decode("ascii")
        path.write_text(encoded, encoding="utf-8")
        return

    try:
        encrypted = _protect_data_simple(token.encode("utf-8"))
        path = get_credential_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encrypted)
        logger.info("Device token saved to DPAPI storage")
    except DPAPINotAvailableError:
        raise
    except Exception as e:
        logger.error("Failed to save device token")
        raise CredentialStorageError(f"Failed to save device token: {e}") from e


def load_device_token() -> Optional[str]:
    """Load and decrypt Device Token from DPAPI storage."""
    path = get_credential_path()

    if not path.exists():
        logger.debug("No device token found in storage")
        return None

    if sys.platform != "win32":
        # Test fallback
        logger.warning("DPAPI not available on this platform; using test-only fallback")
        try:
            encoded = path.read_text(encoding="utf-8").strip()
            return base64.b64decode(encoded).decode("utf-8")
        except Exception as e:
            logger.error("Failed to load device token from test storage")
            raise CredentialStorageError(f"Failed to load device token: {e}") from e

    try:
        encrypted = path.read_bytes()
        decrypted = _unprotect_data(encrypted)
        token = decrypted.decode("utf-8")
        logger.info("Device token loaded from DPAPI storage")
        return token
    except CredentialStorageError:
        raise
    except Exception as e:
        logger.error("Failed to load device token")
        raise CredentialStorageError(f"Failed to load device token: {e}") from e


def delete_device_token() -> bool:
    """Delete stored Device Token."""
    path = get_credential_path()
    if path.exists():
        try:
            path.unlink()
            logger.info("Device token deleted from storage")
            return True
        except Exception as e:
            logger.error("Failed to delete device token")
            raise CredentialStorageError(f"Failed to delete device token: {e}") from e
    return False


def has_device_token() -> bool:
    """Check if Device Token exists in storage."""
    path = get_credential_path()
    return path.exists()


def get_refresh_token_path() -> Path:
    return get_credential_path().parent / "refresh_token.bin"


def save_refresh_token(token: str) -> None:
    if not token:
        raise CredentialStorageError("Cannot save empty refresh token")
    path = get_refresh_token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        path.write_text(base64.b64encode(token.encode("utf-8")).decode("ascii"), encoding="utf-8")
        return
    encrypted = _protect_data_simple(token.encode("utf-8"))
    path.write_bytes(encrypted)


def load_refresh_token() -> Optional[str]:
    path = get_refresh_token_path()
    if not path.exists():
        return None
    if sys.platform != "win32":
        return base64.b64decode(path.read_text(encoding="utf-8").strip()).decode("utf-8")
    decrypted = _unprotect_data(path.read_bytes())
    return decrypted.decode("utf-8")


def delete_refresh_token() -> bool:
    path = get_refresh_token_path()
    if path.exists():
        path.unlink()
        return True
    return False