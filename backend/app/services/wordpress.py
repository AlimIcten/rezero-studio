from __future__ import annotations

import base64
import ipaddress
import mimetypes
import socket
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpcore
import httpx

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


def _check_public_ip(ip_str: str) -> None:
    ip = ipaddress.ip_address(ip_str)
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NET)
    ):
        raise ValueError("Özel veya yerel ağ IP adreslerine WordPress bağlantısı engellidir.")


def _resolve_and_validate_wordpress_url(
    site_url: str, *, resolve_dns: bool = True
) -> tuple[str, str, list[str]]:
    raw = (site_url or "").strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("WordPress site adresi geçerli bir HTTPS adresi olmalıdır.")
    if parsed.username or parsed.password:
        raise ValueError("WordPress URL içinde kullanıcı adı/şifre bulunamaz.")
    if parsed.port not in (None, 443):
        raise ValueError("WordPress bağlantısı yalnızca standart HTTPS (443) portunu destekler.")

    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("Yerel/özel ağ adreslerine WordPress bağlantısı güvenlik gereği engellidir.")

    validated_ips: list[str] = []
    is_ip_literal = False
    try:
        ipaddress.ip_address(host)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal:
        _check_public_ip(host)
        validated_ips.append(host)
    elif resolve_dns:
        # Resolve DNS once and validate every returned IP to prevent SSRF / DNS rebinding
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(f"WordPress alan adı çözümlenemedi: {exc}")
        if not infos:
            raise ValueError("WordPress alan adı için geçerli IP bulunamadı.")
        seen: set[str] = set()
        for info in infos:
            addr = info[4][0]
            _check_public_ip(addr)
            if addr not in seen:
                seen.add(addr)
                validated_ips.append(addr)

    clean_path = parsed.path.rstrip("/")
    return f"https://{host}{clean_path}", host, validated_ips


def validate_wordpress_url(site_url: str, *, resolve_dns: bool = True) -> str:
    safe_base, _, _ = _resolve_and_validate_wordpress_url(site_url, resolve_dns=resolve_dns)
    return safe_base


class _PinnedIPBackend(httpcore.SyncBackend):
    """Connects TCP only to pre-validated public IPs while preserving original hostname for TLS SNI/Host."""

    def __init__(self, expected_host: str, pinned_ips: list[str]) -> None:
        self._expected_host = expected_host.lower()
        self._pinned_ips = list(pinned_ips)

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        if host.lower() != self._expected_host:
            raise ValueError(f"Beklenmeyen WordPress hedef adresi engellendi: {host}")
        if not self._pinned_ips:
            raise ValueError("Doğrulanmış WordPress IP adresi bulunamadı.")
        last_exc: Optional[Exception] = None
        for ip in self._pinned_ips:
            try:
                return super().connect_tcp(
                    ip,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc


class _PinnedWordPressTransport(httpx.HTTPTransport):
    def __init__(self, expected_host: str, pinned_ips: list[str]) -> None:
        super().__init__(verify=True, trust_env=False)
        ssl_context = self._pool._ssl_context
        self._pool = httpcore.ConnectionPool(
            ssl_context=ssl_context,
            max_connections=10,
            max_keepalive_connections=5,
            http1=True,
            http2=False,
            network_backend=_PinnedIPBackend(expected_host, pinned_ips),
        )


def _build_pinned_client(host: str, pinned_ips: list[str], timeout: float) -> httpx.Client:
    return httpx.Client(
        transport=_PinnedWordPressTransport(host, pinned_ips),
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    )


def _auth_header(username: str, app_password: str) -> str:
    token = base64.b64encode(f"{username}:{app_password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def upload_media_to_wordpress(
    site_url: str,
    username: str,
    app_password: str,
    file_path: Path,
    timeout: float = 60.0,
) -> tuple[str, int]:
    safe_base, host, pinned_ips = _resolve_and_validate_wordpress_url(site_url)
    mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    headers = {
        "Authorization": _auth_header(username, app_password),
        "Content-Disposition": f'attachment; filename="{file_path.name}"',
        "Content-Type": mime,
    }
    with _build_pinned_client(host, pinned_ips, timeout=timeout) as client:
        resp = client.post(
            f"{safe_base}/wp-json/wp/v2/media",
            headers=headers,
            content=file_path.read_bytes(),
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["source_url"]), int(data["id"])


def push_draft_to_wordpress(
    site_url: str,
    username: str,
    app_password: str,
    *,
    title: str,
    content_html: str,
    existing_post_id: Optional[int] = None,
    local_files: Optional[dict[int, Path]] = None,
    timeout: float = 60.0,
) -> dict:
    safe_base, host, pinned_ips = _resolve_and_validate_wordpress_url(site_url)
    headers = {
        "Authorization": _auth_header(username, app_password),
        "Content-Type": "application/json",
    }
    payload = {
        "title": title,
        "content": content_html,
        "status": "draft",
    }
    endpoint = (
        f"{safe_base}/wp-json/wp/v2/posts/{existing_post_id}"
        if existing_post_id
        else f"{safe_base}/wp-json/wp/v2/posts"
    )
    with _build_pinned_client(host, pinned_ips, timeout=timeout) as client:
        resp = client.post(endpoint, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return {
            "post_id": int(data["id"]),
            "post_url": str(data.get("link") or f"{safe_base}/?p={data['id']}&preview=true"),
        }
