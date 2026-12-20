from __future__ import annotations

import base64
import ipaddress
import mimetypes
import socket
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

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


def validate_wordpress_url(site_url: str, *, resolve_dns: bool = True) -> str:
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

    # Direct IP literal check
    try:
        _check_public_ip(host)
    except ValueError as exc:
        if "engellidir" in str(exc):
            raise

    # Resolve DNS to prevent private-IP DNS / nip.io / integer IP SSRF
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(f"WordPress alan adı çözümlenemedi: {exc}")
        if not infos:
            raise ValueError("WordPress alan adı için geçerli IP bulunamadı.")
        for info in infos:
            addr = info[4][0]
            _check_public_ip(addr)

    clean_path = parsed.path.rstrip("/")
    return f"https://{host}{clean_path}"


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
    safe_base = validate_wordpress_url(site_url)
    mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    headers = {
        "Authorization": _auth_header(username, app_password),
        "Content-Disposition": f'attachment; filename="{file_path.name}"',
        "Content-Type": mime,
    }
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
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
    safe_base = validate_wordpress_url(site_url)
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
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        resp = client.post(endpoint, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return {
            "post_id": int(data["id"]),
            "post_url": str(data.get("link") or f"{safe_base}/?p={data['id']}&preview=true"),
        }
