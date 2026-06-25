#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.license import build_license_payload, build_license_token, build_simple_license_key, get_device_fingerprint, sign_license_payload  # noqa: E402


def command_device_id(_: argparse.Namespace) -> int:
    print(json.dumps(get_device_fingerprint(), indent=2))
    return 0


def command_generate(args: argparse.Namespace) -> int:
    secret = args.secret or os.environ.get("CJ_LICENSE_SEED", os.environ.get("PISO_LICENSE_SECRET", ""))
    if not secret:
        print("Missing signing secret. Set --secret or CJ_LICENSE_SEED.", file=sys.stderr)
        return 1
    payload = build_license_payload(
        device_id=args.device_id,
        customer_name=args.customer or "",
        issued_at=args.issued_at,
        expires_at=args.expires_at,
    )
    signature = sign_license_payload(payload, secret)
    simple_key = build_simple_license_key(args.device_id, secret)
    print("License Key:")
    print(simple_key)
    print("")
    token = build_license_token(payload, signature)
    print("License Token:")
    print(token)
    print("")
    print("Payload:")
    print(json.dumps(payload, separators=(",", ":")))
    print("")
    print(f"Signature:\n{signature}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CJ Piso Wifi license helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    device_parser = subparsers.add_parser("device-id", help="Print the current Orange Pi device fingerprint and device ID")
    device_parser.set_defaults(func=command_device_id)

    generate_parser = subparsers.add_parser("generate", help="Generate a signed license for one device ID")
    generate_parser.add_argument("--device-id", required=True, help="Target Orange Pi device ID")
    generate_parser.add_argument("--customer", default="", help="Customer name")
    generate_parser.add_argument("--issued-at", default=None, help="Issue datetime in ISO format")
    generate_parser.add_argument("--expires-at", default=None, help="Expiry datetime in ISO format")
    generate_parser.add_argument("--secret", default=None, help="License signing secret")
    generate_parser.set_defaults(func=command_generate)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
