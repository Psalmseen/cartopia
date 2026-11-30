"""LOCAL TESTING ONLY: pretend a seller added the DNS records for a connected domain.

    python -m scripts.fake_dns shop.mamankechi.test            # add the records
    python -m scripts.fake_dns shop.mamankechi.test --remove

Writes to DNS_FAKE_FILE, which the app reads instead of real DNS in development.
"""

import argparse
import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models import CustomDomain
from app.services import domain_service


async def records_for(hostname: str) -> dict:
    async with SessionLocal() as session:
        domain = await session.scalar(
            select(CustomDomain)
            .where(CustomDomain.hostname == hostname)
            .order_by(CustomDomain.created_at.desc())
            .limit(1)
        )
    await engine.dispose()
    if domain is None:
        raise SystemExit(f"No store has added {hostname}. Connect it in the seller's pages first.")
    return {
        hostname: {"CNAME": [settings.custom_domain_target]},
        domain_service.txt_name(hostname): {"TXT": [domain_service.txt_value(domain)]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("hostname")
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    if not settings.dns_fake_file:
        raise SystemExit("Set DNS_FAKE_FILE first (docker compose sets it in development).")
    path = Path(settings.dns_fake_file)
    saved = json.loads(path.read_text()) if path.exists() else {}
    if args.remove:
        for name in (args.hostname, domain_service.txt_name(args.hostname)):
            saved.pop(name, None)
    else:
        saved.update(asyncio.run(records_for(args.hostname)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, indent=2))
    print(f"{'Removed' if args.remove else 'Added'} test DNS records for {args.hostname}")


if __name__ == "__main__":
    main()
