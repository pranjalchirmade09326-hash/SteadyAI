from __future__ import annotations

import argparse
import asyncio
import base64
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import clean_database_url


@dataclass(frozen=True, slots=True)
class EncryptionSummary:
    mode: str
    scanned_rows: int
    updated_rows: int
    encrypted_fields: int
    already_encrypted_fields: int


def _looks_like_fernet_token(value: str) -> bool:
    if not value.startswith("gAAAAA") or len(value) < 100:
        return False
    try:
        decoded = base64.urlsafe_b64decode(value.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return False
    return len(decoded) >= 57 and decoded[0] == 0x80


def _classify_key_value(value: str | None, fernet: Fernet) -> str:
    if value is None or value == "":
        return "empty"
    try:
        fernet.decrypt(value.encode("utf-8"))
        return "encrypted"
    except InvalidToken:
        if _looks_like_fernet_token(value):
            return "foreign_fernet"
        return "plaintext"


async def encrypt_user_api_keys(
    *,
    database_url: str,
    encryption_key: str,
    apply: bool = False,
) -> EncryptionSummary:
    """Idempotently encrypt plaintext UserApiKeys rows in one transaction (dry-run by default)."""
    raw_url = database_url.strip()
    if not raw_url:
        raise ValueError("DATABASE_URL (or DIRECT_URL) is required")
    raw_key = encryption_key.strip()
    if not raw_key:
        raise ValueError("API_KEY_ENCRYPTION_KEY is required")
    try:
        fernet = Fernet(raw_key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise ValueError("API_KEY_ENCRYPTION_KEY must be a valid Fernet key") from exc

    cleaned_url, connect_args = clean_database_url(raw_url)
    engine = create_async_engine(cleaned_url, connect_args=connect_args)

    scanned_rows = 0
    updated_rows = 0
    encrypted_fields = 0
    already_encrypted_fields = 0

    try:
        async with engine.begin() as conn:
            result = await conn.execute(
                text(
                    'SELECT id, "geminiApiKey", "groqApiKey" '
                    'FROM "UserApiKeys" '
                    'ORDER BY id ASC '
                    'FOR UPDATE'
                )
            )
            rows = result.mappings().all()
            scanned_rows = len(rows)

            for row in rows:
                row_id = row["id"]
                gemini_val: str | None = row["geminiApiKey"]
                groq_val: str | None = row["groqApiKey"]

                gemini_state = _classify_key_value(gemini_val, fernet)
                groq_state = _classify_key_value(groq_val, fernet)

                if gemini_state == "foreign_fernet" or groq_state == "foreign_fernet":
                    raise RuntimeError(
                        "Detected Fernet-formatted value that failed decryption with the supplied "
                        "API_KEY_ENCRYPTION_KEY; aborting transaction with zero changes."
                    )

                updates: dict[str, Any] = {}
                if gemini_state == "encrypted":
                    already_encrypted_fields += 1
                elif gemini_state == "plaintext" and gemini_val is not None:
                    encrypted_fields += 1
                    updates["geminiApiKey"] = fernet.encrypt(gemini_val.encode("utf-8")).decode("utf-8")

                if groq_state == "encrypted":
                    already_encrypted_fields += 1
                elif groq_state == "plaintext" and groq_val is not None:
                    encrypted_fields += 1
                    updates["groqApiKey"] = fernet.encrypt(groq_val.encode("utf-8")).decode("utf-8")

                if updates:
                    updated_rows += 1
                    if apply:
                        set_clauses = [f'"{col}" = :{col}' for col in updates]
                        params = {**updates, "row_id": row_id}
                        await conn.execute(
                            text(
                                f'UPDATE "UserApiKeys" SET {", ".join(set_clauses)}, "updatedAt" = CURRENT_TIMESTAMP '
                                "WHERE id = :row_id"
                            ),
                            params,
                        )
    finally:
        await engine.dispose()

    return EncryptionSummary(
        mode="apply" if apply else "dry-run",
        scanned_rows=scanned_rows,
        updated_rows=updated_rows,
        encrypted_fields=encrypted_fields,
        already_encrypted_fields=already_encrypted_fields,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Encrypt legacy plaintext UserApiKeys values using Fernet (dry-run by default).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist encrypted values in a single transaction (omit for dry-run).",
    )
    args = parser.parse_args(argv)

    db_url = (os.environ.get("DIRECT_URL") or os.environ.get("DATABASE_URL") or "").strip()
    enc_key = os.environ.get("API_KEY_ENCRYPTION_KEY", "").strip()
    summary = asyncio.run(
        encrypt_user_api_keys(
            database_url=db_url,
            encryption_key=enc_key,
            apply=bool(args.apply),
        )
    )
    print(
        f"mode={summary.mode} scannedRows={summary.scanned_rows} "
        f"updatedRows={summary.updated_rows} encryptedFields={summary.encrypted_fields} "
        f"alreadyEncryptedFields={summary.already_encrypted_fields}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
