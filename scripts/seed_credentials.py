"""Creates the two companies and six demo credentials.

Stores only hashes in the database and writes the raw tokens to a gitignored file.
Running it again ROTATES: every earlier credential of these companies is revoked.

Run: python scripts/seed_credentials.py [--out demo.tokens.json]
"""

import argparse
import json
import secrets
from pathlib import Path

import psycopg

from payment_terms.config import require_env
from payment_terms.db.credentials_repo import hash_token

COMPANIES = ["alder", "birch"]
ROLES = ["feed", "operations", "finance"]


def seed(database_url: str) -> dict[str, str]:
    """Return {"alder_feed": token, ...}."""
    tokens = {}
    with psycopg.connect(database_url) as conn:
        for company in COMPANIES:
            conn.execute(
                "INSERT INTO companies (slug) VALUES (%s) ON CONFLICT DO NOTHING", (company,)
            )
            company_id = conn.execute(
                "SELECT id FROM companies WHERE slug = %s", (company,)
            ).fetchone()[0]
            conn.execute(
                "UPDATE credentials SET revoked_at = now() "
                "WHERE company_id = %s AND revoked_at IS NULL",
                (company_id,),
            )
            for role in ROLES:
                token = secrets.token_urlsafe(32)
                conn.execute(
                    "INSERT INTO credentials (company_id, role, token_hash) VALUES (%s, %s, %s)",
                    (company_id, role, hash_token(token)),
                )
                tokens[f"{company}_{role}"] = token
    return tokens


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="demo.tokens.json")
    out = Path(parser.parse_args().out)
    if not out.name.endswith(".tokens.json"):
        parser.error("--out must end in .tokens.json, which is gitignored")
    out.write_text(json.dumps(seed(require_env("DATABASE_URL_DIRECT")), indent=2))
    print(f"Wrote 6 tokens to {out}. Earlier tokens no longer work.")
