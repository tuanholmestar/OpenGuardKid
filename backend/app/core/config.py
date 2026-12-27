"""Stable paths and settings for the backend database."""







import base64



import os



from pathlib import Path



from urllib.parse import urlparse







from cryptography.hazmat.primitives import serialization



from cryptography.hazmat.primitives.asymmetric import ed25519







BACKEND_DIR = Path(__file__).resolve().parents[2]


def _load_backend_dotenv() -> None:
    """Load backend/.env using stdlib only without overriding existing env vars."""
    env_path = BACKEND_DIR / ".env"
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)


_load_backend_dotenv()


DATA_DIR = BACKEND_DIR / "data"



DATABASE_PATH = DATA_DIR / "openguard_kids.db"



DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATABASE_PATH.as_posix()}"







# SQLite waits up to five seconds when another connection holds a write lock.



SQLITE_BUSY_TIMEOUT_MS = 5_000







# Cookie names



SESSION_COOKIE_NAME = "ogk_session"



CSRF_COOKIE_NAME = "ogk_csrf"







# Session & Cookie settings



ENVIRONMENT = os.getenv("ENVIRONMENT", "development")



IS_PRODUCTION = ENVIRONMENT == "production"







# Cookie security



SESSION_COOKIE_SECURE = IS_PRODUCTION



SESSION_COOKIE_SAMESITE = "lax"  # "strict" breaks cross-site navigation; "lax" balances security and UX



SESSION_COOKIE_HTTPONLY = True







# CSRF cookie - NOT HttpOnly so frontend JS can read it



CSRF_COOKIE_HTTPONLY = False



CSRF_COOKIE_SECURE = IS_PRODUCTION



CSRF_COOKIE_SAMESITE = "lax"







# Session expiry



SESSION_EXPIRY_SECONDS = 12 * 60 * 60  # 12 hours







# Per-user session limit



MAX_SESSIONS_PER_USER = int(os.getenv("MAX_SESSIONS_PER_USER", "5"))







# Login security



MAX_FAILED_ATTEMPTS = 5



LOCKOUT_DURATION_SECONDS = 15 * 60  # 15 minutes







# CORS - specific origins for credentials support



# Can be overridden via ALLOWED_ORIGINS env var (comma-separated)



_allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")



if _allowed_origins_env:



    ALLOWED_ORIGINS = [origin.strip() for origin in _allowed_origins_env.split(",") if origin.strip()]



else:



    # Development defaults - explicit, not for production



    if IS_PRODUCTION:



        raise RuntimeError("ALLOWED_ORIGINS must be set in production environment")



    ALLOWED_ORIGINS = [



        "http://localhost:5173",



        "http://127.0.0.1:5173",



    ]







# Validate ALLOWED_ORIGINS format at startup



def _validate_allowed_origins() -> None:



    """Validate that all allowed origins are well-formed URLs."""



    for origin in ALLOWED_ORIGINS:



        parsed = urlparse(origin)



        if not parsed.scheme or not parsed.netloc:



            raise ValueError(f"Invalid ALLOWED_ORIGINS entry: '{origin}' (must be a valid URL with scheme and host)")



        if parsed.scheme not in ("http", "https"):



            raise ValueError(f"Invalid ALLOWED_ORIGINS entry: '{origin}' (scheme must be http or https)")







_validate_allowed_origins()







# Trusted proxy for X-Forwarded-For (set in production behind reverse proxy)



TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))







# Pairing settings



PAIRING_CODE_LENGTH = 8



PAIRING_CODE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"



PAIRING_CODE_EXPIRY_SECONDS = 600  # 10 minutes



PAIRING_CODE_MAX_ATTEMPTS = 5



# Pepper for HMAC-SHA256 hashing of pairing codes (should be set via env in production)



PAIRING_PEPPER = os.getenv("PAIRING_PEPPER", "dev-pepper-change-in-production")







# Policy integrity settings



# Secret key for HMAC-SHA256 signing of policies (should be set via env in production)



POLICY_SIGNING_SECRET = os.getenv("POLICY_SIGNING_SECRET", "dev-policy-secret-change-in-production")







# Ed25519 asymmetric signing for policy integrity (production-ready)



# Private key used by Backend to sign policies (PEM format, base64 encoded)



# Public key distributed to Agent for verification (PEM format, base64 encoded)



# Generate with: openssl genpkey -algorithm ed25519 -out private_key.pem && openssl pkey -in private_key.pem -pubout -out public_key.pem



POLICY_ED25519_PRIVATE_KEY_B64 = os.getenv("POLICY_ED25519_PRIVATE_KEY_B64", "")



POLICY_ED25519_PUBLIC_KEY_B64 = os.getenv("POLICY_ED25519_PUBLIC_KEY_B64", "")



# Key identifier for key rotation support (must be explicitly set in production)



# No default for production - will be validated at startup



POLICY_SIGNING_KEY_ID = os.getenv("POLICY_SIGNING_KEY_ID", "ed25519-v1")











def _validate_policy_signing_keys() -> None:



    """



    Validate Ed25519 signing keys at startup.







    In production:



    - Ed25519 private key must be configured



    - Ed25519 public key must be configured



    - Key ID must be configured and non-empty (not the development default)



    - Keys must be valid PEM format



    - Private and public keys must match



    - HMAC fallback is disabled







    In development:



    - Ed25519 keys are optional; HMAC fallback is used if not configured



    """



    if not IS_PRODUCTION:



        # Development: Ed25519 is optional, HMAC fallback allowed



        if POLICY_ED25519_PRIVATE_KEY_B64 or POLICY_ED25519_PUBLIC_KEY_B64:



            # If keys are partially configured in dev, validate them



            _load_and_verify_ed25519_keys()



        return







    # Production: strict validation required



    if not POLICY_ED25519_PRIVATE_KEY_B64:



        raise RuntimeError(



            "POLICY_ED25519_PRIVATE_KEY_B64 must be set in production environment"



        )



    if not POLICY_ED25519_PUBLIC_KEY_B64:



        raise RuntimeError(



            "POLICY_ED25519_PUBLIC_KEY_B64 must be set in production environment"



        )



    # Key ID must be explicitly set (not the development default)



    if not POLICY_SIGNING_KEY_ID or POLICY_SIGNING_KEY_ID == "ed25519-v1":



        raise RuntimeError(



            "POLICY_SIGNING_KEY_ID must be explicitly set in production environment (cannot use default)"



        )







    # Reject development default secret in production



    if POLICY_SIGNING_SECRET == "dev-policy-secret-change-in-production":



        raise RuntimeError(



            "POLICY_SIGNING_SECRET must be changed from development default in production"



        )







    # Load and verify keys



    _load_and_verify_ed25519_keys()











def _load_and_verify_ed25519_keys() -> None:



    """



    Load and verify Ed25519 key pair.







    - Decodes base64 PEM data



    - Parses private key as PKCS8 PEM



    - Parses public key as SubjectPublicKeyInfo PEM



    - Verifies both keys are Ed25519



    - Derives public key from private and confirms it matches configured public key



    """



    try:



        # Decode base64



        private_pem = base64.b64decode(POLICY_ED25519_PRIVATE_KEY_B64)



        public_pem = base64.b64decode(POLICY_ED25519_PUBLIC_KEY_B64)



    except Exception as e:



        raise RuntimeError(f"Failed to decode base64 Ed25519 keys: {e}")







    # Parse private key (PKCS8 PEM)



    try:



        private_key = serialization.load_pem_private_key(private_pem, password=None)



    except Exception as e:



        raise RuntimeError(f"Failed to parse Ed25519 private key (must be PKCS8 PEM): {e}")







    # Verify it's Ed25519



    if not isinstance(private_key, ed25519.Ed25519PrivateKey):



        raise RuntimeError("POLICY_ED25519_PRIVATE_KEY_B64 must contain an Ed25519 private key")







    # Parse public key (SubjectPublicKeyInfo PEM)



    try:



        public_key = serialization.load_pem_public_key(public_pem)



    except Exception as e:



        raise RuntimeError(f"Failed to parse Ed25519 public key (must be SubjectPublicKeyInfo PEM): {e}")







    # Verify it's Ed25519



    if not isinstance(public_key, ed25519.Ed25519PublicKey):



        raise RuntimeError("POLICY_ED25519_PUBLIC_KEY_B64 must contain an Ed25519 public key")







    # Derive public key from private and verify match



    derived_public_key = private_key.public_key()



    derived_public_pem = derived_public_key.public_bytes(



        encoding=serialization.Encoding.PEM,



        format=serialization.PublicFormat.SubjectPublicKeyInfo,



    )



    if derived_public_pem != public_pem:



        raise RuntimeError("Ed25519 private and public keys do not match")











# Run startup validation



_validate_allowed_origins()



_validate_policy_signing_keys()
