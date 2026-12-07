from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network
from pathlib import Path


def parse_lan_host(value: str) -> str:
    """Allow an explicit RFC1918 interface address, never a wildcard bind."""
    try:
        address = IPv4Address(value)
    except ValueError as exc:
        raise ValueError("CODEX_RC_LAN_HOST must be a private LAN IPv4 address.") from exc
    if not any(
        address in IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("CODEX_RC_LAN_HOST must be a private LAN IPv4 address.")
    return str(address)


def require_lan_certificate(cert: Path, lan_host: str) -> None:
    from cryptography import x509

    certificate = x509.load_pem_x509_certificates(cert.read_bytes())[0]
    try:
        ips = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value.get_values_for_type(x509.IPAddress)
    except x509.ExtensionNotFound:
        ips = []
    if IPv4Address(lan_host) not in ips:
        raise ValueError("TLS server certificate must include CODEX_RC_LAN_HOST as an IP SAN.")
