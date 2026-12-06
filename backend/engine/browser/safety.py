"""Guard rails for the browsing agent.

The agent may read and navigate the public web, search and fill ordinary
forms. It must never: open non-web or private-network URLs, type into
password or payment fields, or press buttons that pay, buy or delete.
"""

import ipaddress
import os
import re
import socket
from typing import Optional
from urllib.parse import urlparse

ALLOWED_SCHEMES = {"http", "https"}

# Button/link labels the agent must never activate.
BLOCKED_ACTION_RE = re.compile(
    r"(?i)\b(pay( now)?|place (your )?order|complete (purchase|order)|confirm (purchase|order|payment)|"
    r"buy now|checkout|check out|submit payment|purchase|subscribe now|delete( my)? account|"
    r"close account|transfer( funds)?|send money|donate|withdraw)\b"
)

# Field hints that mean credentials or payment data.
SENSITIVE_FIELD_RE = re.compile(
    r"(?i)(password|passwd|passcode|otp|one[-_ ]?time|2fa|totp|pin\b|cvv|cvc|card[-_ ]?(number|no)|"
    r"cc-(number|csc|exp)|iban|routing|account[-_ ]?number|ssn|social[-_ ]?security)"
)


class BrowserSafetyError(ValueError):
    """An action the browsing agent is not allowed to take."""


def _private_networks_allowed() -> bool:
    return os.getenv("BROWSER_ALLOW_PRIVATE_NETWORK", "").lower() in {"1", "true", "yes"}


def _is_private_host(host: str) -> bool:
    lowered = host.lower().strip("[]")
    if lowered in {"localhost", "localhost.localdomain"} or lowered.endswith(".local"):
        return True
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(lowered, None)}
    except (socket.gaierror, UnicodeError):
        return False  # Unresolvable: the browser will fail on its own.
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return True
    return False


def normalize_url(raw: str) -> str:
    """Add https:// to bare domains and validate the URL."""

    url = (raw or "").strip()
    if not url:
        raise BrowserSafetyError("empty URL")
    # Schemes written without "//" (javascript:, data:, mailto:, ...).
    scheme = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):(?!\d+(/|$))", url)
    if scheme and scheme.group(1).lower() not in ALLOWED_SCHEMES:
        raise BrowserSafetyError(f"only http(s) URLs are allowed, not {scheme.group(1)}:")
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url
    check_url(url)
    return url


def check_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise BrowserSafetyError(f"only http(s) URLs are allowed, not {parsed.scheme or 'none'}:")
    if not parsed.hostname:
        raise BrowserSafetyError("URL has no host")
    if not _private_networks_allowed() and _is_private_host(parsed.hostname):
        raise BrowserSafetyError(
            f"{parsed.hostname} is a private or local address; browsing it is blocked"
        )


def check_click(element: dict) -> None:
    label = " ".join(
        str(element.get(key) or "") for key in ("text", "name", "aria", "value", "title")
    )
    if BLOCKED_ACTION_RE.search(label):
        raise BrowserSafetyError(
            f"refusing to press '{label.strip()[:60]}': payments, purchases and "
            "account deletion must be done by a person"
        )


def check_type(element: dict, text: Optional[str] = None) -> None:
    hints = " ".join(
        str(element.get(key) or "")
        for key in ("type", "name", "placeholder", "aria", "autocomplete", "text", "id_attr")
    )
    if str(element.get("type") or "").lower() == "password" or SENSITIVE_FIELD_RE.search(hints):
        raise BrowserSafetyError(
            "refusing to type into a password, one-time-code or payment field; "
            "sign-ins and payments must be done by a person"
        )
