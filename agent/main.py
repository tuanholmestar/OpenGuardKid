"""OpenGuard Kids Windows Agent - Main entry point."""

import argparse
import asyncio
import sys
from typing import Optional

from agent.config import AgentConfig, get_config_path
from agent.core.http_client import HTTPClient
from agent.core.logging import setup_logging, get_logger
from agent.service.pairing import verify_pairing_code, check_pairing_status, clear_pairing

logger = get_logger("main")


def print_banner() -> None:
    """Print agent banner."""
    print("=" * 60)
    print("OpenGuard Kids Windows Agent")
    print("Version: 0.1.0")
    print("Privacy-focused parental control agent")
    print("=" * 60)


async def run_pairing(config: AgentConfig) -> int:
    """Run pairing flow."""
    logger.info("Running pairing flow")
    print("\n[Pairing] Starting device pairing...")

    http_client = HTTPClient(
        base_url=config.backend_base_url,
        timeout=config.http_timeout_seconds,
        agent_version=config.agent_version,
    )

    result = await verify_pairing_code(http_client, config)

    if result.success:
        print(f"\n[Pairing] SUCCESS!")
        print(f"  Device ID: {result.device_id}")
        print(f"  Child ID:  {result.child_id}")
        print(f"  Device Token: [stored securely in DPAPI]")
        print(f"\nAgent is now paired and ready for operation.")
        return 0
    else:
        print(f"\n[Pairing] FAILED!")
        print(f"  Error: {result.error}")
        if result.error_code:
            print(f"  Code: {result.error_code}")

        # Provide helpful hints based on error code
        if result.error_code == 410:
            print("  Hint: Pairing code has expired. Generate a new code from the dashboard.")
        elif result.error_code == 422:
            print("  Hint: Pairing code is invalid or has been exhausted.")
        elif result.error_code == 404:
            print("  Hint: Child not found. Verify OGK_CHILD_ID.")
        elif result.error_code == 503:
            print("  Hint: Cannot connect to backend. Check OGK_BACKEND_URL and network.")

        return 1


async def run_status(config: AgentConfig) -> int:
    """Check pairing status."""
    print("\n[Status] Checking pairing status...")

    paired = await check_pairing_status(config)

    if paired:
        print("  Status: PAIRED")
        print(f"  Config dir: {get_config_path()}")
        return 0
    else:
        print("  Status: NOT PAIRED")
        print("  Run with --pair to pair a new device.")
        return 1


async def run_clear(config: AgentConfig) -> int:
    """Clear pairing data."""
    print("\n[Clear] Clearing pairing data...")
    await clear_pairing(config)
    print("  Pairing data cleared.")
    return 0


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="OpenGuard Kids Windows Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Environment variables:
  OGK_BACKEND_URL         Backend base URL (default: http://localhost:8000)
  OGK_AGENT_VERSION       Agent version (default: 0.1.0)
  OGK_HTTP_TIMEOUT        HTTP timeout in seconds (default: 10.0)
  OGK_PAIRING_CODE        8-character pairing code from dashboard
  OGK_CHILD_ID            Child ID to pair device with
  OGK_DEVICE_NAME         Device name for identification
  OGK_LOG_LEVEL           Log level: DEBUG, INFO, WARNING, ERROR (default: INFO)
  OGK_ED25519_PUBLIC_KEY_PEM  Ed25519 public key (base64 PEM) for policy verification
  OGK_ED25519_KEY_ID         Key ID for policy verification

Examples:
  # Pair a new device
  python -m agent.main --pair

  # Check pairing status
  python -m agent.main --status

  # Clear pairing data (for re-pairing)
  python -m agent.main --clear
        """,
    )

    parser.add_argument(
        "--pair",
        action="store_true",
        help="Run pairing flow to enroll device",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Check current pairing status",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear pairing data (for re-pairing)",
    )
    parser.add_argument(
        "--config-dir",
        action="store_true",
        help="Show configuration directory path",
    )

    return parser.parse_args()


async def main() -> int:
    """Main entry point."""
    args = parse_args()

    # Load configuration
    config = AgentConfig.from_env()

    # Set up logging
    setup_logging(config.log_level)

    print_banner()
    logger.info("Agent starting", extra={"version": config.agent_version})
    logger.info("Backend URL: %s", config.backend_base_url)

    # Show config dir if requested
    if args.config_dir:
        print(f"Config directory: {get_config_path()}")
        return 0

    # Default to status if no action specified
    if not (args.pair or args.status or args.clear):
        args.status = True

    # Run requested action
    if args.pair:
        return await run_pairing(config)
    elif args.status:
        return await run_status(config)
    elif args.clear:
        return await run_clear(config)

    return 0


def cli_entry() -> None:
    """Synchronous entry point for console script."""
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        logger.info("Agent interrupted by user")
        print("\n[Agent] Interrupted")
        sys.exit(130)
    except Exception as e:
        logger.exception("Fatal error: %s", e)
        print(f"\n[Agent] Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli_entry()
