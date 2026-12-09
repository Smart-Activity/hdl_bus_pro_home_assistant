"""Normalize gateway addresses from YAML and config entries."""
import re
from urllib.parse import urlsplit

import voluptuous as vol


def gateway_host(value):
    """Accept an IPv4 address or hostname, including a bare HTTP URL."""
    if not isinstance(value, str):
        raise vol.Invalid("Enter an IPv4 address or hostname")
    host = value.strip()
    if host.lower().startswith(("http://", "https://")):
        try:
            url = urlsplit(host)
        except ValueError as err:
            raise vol.Invalid("Enter an IPv4 address or hostname") from err
        if url.path not in ("", "/") or url.query or url.fragment:
            raise vol.Invalid("Enter only the host and use the separate UDP port field")
        host = url.netloc
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", host):
        raise vol.Invalid("Enter an IPv4 address or hostname without a port")
    return host.lower()
