"""DNS lookups for proving a seller controls their domain."""

import json
from pathlib import Path
from typing import Literal

import dns.asyncresolver
import dns.exception
import dns.resolver

from app.core.config import settings

RecordType = Literal["CNAME", "TXT", "A"]


class DnsUnavailable(Exception):
    """We couldn't get an answer, which says nothing about the records."""


def _fake_records(name: str, kind: RecordType) -> list[str]:
    path = Path(settings.dns_fake_file)
    records = json.loads(path.read_text()) if path.exists() else {}
    return list(records.get(name, {}).get(kind, []))


async def lookup(name: str, kind: RecordType) -> list[str]:
    """The records of one type at `name`; empty when there are none."""
    if settings.dns_fake_file:  # local testing only (refused in staging and production)
        return _fake_records(name, kind)
    try:
        answer = await dns.asyncresolver.resolve(name, kind, lifetime=5)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException as e:
        raise DnsUnavailable(type(e).__name__) from None
    if kind == "CNAME":
        return [str(r.target).rstrip(".").lower() for r in answer]
    if kind == "TXT":
        return [b"".join(r.strings).decode(errors="replace") for r in answer]
    return [r.address for r in answer]
