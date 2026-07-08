"""DNS service: BIND zone-file export, serial management, auto-PTR creation."""
import ipaddress
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from netx.models import DnsRecord, DnsZone

VALID_RTYPES = {"A", "AAAA", "CNAME", "MX", "TXT", "NS", "PTR", "SRV"}


def fqdn(name: str) -> str:
    return name if name.endswith(".") else name + "."


def bump_serial(zone: DnsZone) -> None:
    """YYYYMMDDnn-style serial; falls back to increment when rolling within a day."""
    today = int(datetime.now(timezone.utc).strftime("%Y%m%d")) * 100
    current = zone.serial or 0  # None before the ORM applies the column default
    zone.serial = today if current < today else current + 1


def reverse_zone_name(address: str) -> str:
    """in-addr.arpa zone name for the /24 (or ip6.arpa /64) containing address."""
    ip = ipaddress.ip_address(address)
    if ip.version == 4:
        octets = str(ip).split(".")
        return f"{octets[2]}.{octets[1]}.{octets[0]}.in-addr.arpa."
    # IPv6: /64 reverse zone
    nibbles = ip.exploded.replace(":", "")
    return ".".join(reversed(nibbles[:16])) + ".ip6.arpa."


def ptr_record_name(address: str) -> str:
    """Relative PTR owner name inside the zone from reverse_zone_name()."""
    ip = ipaddress.ip_address(address)
    if ip.version == 4:
        return str(ip).split(".")[3]
    nibbles = ip.exploded.replace(":", "")
    return ".".join(reversed(nibbles[16:]))


def ensure_ptr(db: Session, address: str, target_fqdn: str) -> DnsRecord:
    """Create (or update) the PTR record for `address`, creating the reverse zone if needed."""
    zone_name = reverse_zone_name(address)
    zone = db.scalar(select(DnsZone).where(DnsZone.name == zone_name))
    if zone is None:
        zone = DnsZone(name=zone_name, kind="reverse")
        db.add(zone)
        db.flush()

    owner = ptr_record_name(address)
    record = db.scalar(
        select(DnsRecord).where(
            DnsRecord.zone_id == zone.id,
            DnsRecord.name == owner,
            DnsRecord.rtype == "PTR",
        )
    )
    if record:
        record.value = fqdn(target_fqdn)
    else:
        record = DnsRecord(zone_id=zone.id, name=owner, rtype="PTR", value=fqdn(target_fqdn))
        db.add(record)
    bump_serial(zone)
    db.flush()
    return record


def validate_record(zone: DnsZone, name: str, rtype: str, value: str) -> str | None:
    """Return an error string, or None when the record is acceptable."""
    if rtype not in VALID_RTYPES:
        return f"unsupported record type {rtype!r}"
    if rtype == "A":
        try:
            if ipaddress.ip_address(value).version != 4:
                return "A record value must be IPv4"
        except ValueError:
            return f"invalid IPv4 address {value!r}"
    if rtype == "AAAA":
        try:
            if ipaddress.ip_address(value).version != 6:
                return "AAAA record value must be IPv6"
        except ValueError:
            return f"invalid IPv6 address {value!r}"
    cname_conflict = any(
        r.name == name and (r.rtype == "CNAME") != (rtype == "CNAME")
        for r in zone.records
    )
    if cname_conflict:
        return f"CNAME at {name!r} cannot coexist with other record types"
    return None


def export_bind(zone: DnsZone) -> str:
    """Render the zone as a BIND-format master file."""
    lines = [
        f"$ORIGIN {fqdn(zone.name)}",
        f"$TTL {zone.default_ttl}",
        (
            f"@\tIN\tSOA\t{fqdn(zone.primary_ns)} {fqdn(zone.admin_email)} ("
            f" {zone.serial} {zone.refresh} {zone.retry} {zone.expire} {zone.default_ttl} )"
        ),
        f"@\tIN\tNS\t{fqdn(zone.primary_ns)}",
    ]
    for r in sorted(zone.records, key=lambda r: (r.rtype, r.name)):
        ttl = str(r.ttl) if r.ttl else ""
        if r.rtype in ("MX", "SRV") and r.priority is not None:
            value = f"{r.priority} {r.value}"
        elif r.rtype == "TXT":
            value = f'"{r.value}"' if not r.value.startswith('"') else r.value
        else:
            value = r.value
        lines.append(f"{r.name}\t{ttl}\tIN\t{r.rtype}\t{value}")
    return "\n".join(lines) + "\n"
