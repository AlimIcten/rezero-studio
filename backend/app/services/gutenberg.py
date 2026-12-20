from __future__ import annotations

import html
from pathlib import Path
import re
from typing import Optional
from urllib.parse import urlparse

from app.models import Chapter, ChapterBlock


def sanitize_http_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return raw
    return ""


def render_inline_markdown_safe(text: str) -> str:
    """HTML-escape first, then convert safe subset ***bold+italic***, **bold**, __underline__, *italic*."""
    escaped = html.escape(text or "", quote=False)
    # Bold + Italic: ***...*** (must run before ** and * to prevent cross-nested tags)
    escaped = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", escaped)
    # Bold: **...**
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    # Underline: __...__
    escaped = re.sub(r"__(.+?)__", r"<u>\1</u>", escaped)
    # Italic: *...*
    escaped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped)
    return escaped


def normalize_dialogue_quotes(text: str) -> str:
    s = (text or "").strip()
    if s.startswith('"') and s.endswith('"') and s.count('"') == 2:
        return f"“{s[1:-1]}”"
    return s


def render_gutenberg_html(
    chapter: Chapter,
    blocks: list[ChapterBlock],
    *,
    media_url_map: Optional[dict[int, tuple[str, int]]] = None,
) -> dict:
    """Render blocks into rezeroturkce.com-compatible WordPress Gutenberg block HTML."""
    out_parts: list[str] = []
    footer_parts: list[str] = []
    local_warnings: list[dict] = []
    media_map = media_url_map or {}

    for blk in blocks:
        if blk.block_type == "scene_break":
            out_parts.append(
                '<!-- wp:paragraph {"align":"center"} -->\n'
                '<p class="has-text-align-center">△▼△▼△▼△</p>\n'
                "<!-- /wp:paragraph -->"
            )
            continue

        if blk.block_type == "image":
            wp_media = media_map.get(blk.id)
            img_id_attr = ""
            if wp_media:
                src_url, media_id = wp_media
                img_id_attr = f',"id":{media_id}'
                img_class = f' class="wp-image-{media_id}"'
            else:
                ext_url = sanitize_http_url(blk.image_url)
                if ext_url:
                    src_url = ext_url
                    img_class = ""
                elif blk.image_local_path:
                    safe_fname = Path(blk.image_local_path).name
                    placeholder = f"YUKLENECEK_GORSEL_{safe_fname}"
                    src_url = placeholder
                    img_class = ""
                    local_warnings.append(
                        {
                            "block_id": blk.id,
                            "filename": safe_fname,
                            "placeholder": placeholder,
                        }
                    )
                else:
                    continue

            alt_escaped = html.escape(blk.image_alt or "", quote=True)
            src_escaped = html.escape(src_url, quote=True)
            credit_url = sanitize_http_url(blk.image_credit_url)
            credit_label = html.escape((blk.image_credit_label or "Görsel Sahibi").strip(), quote=False)

            caption_html = ""
            if credit_url:
                caption_html = (
                    f'<figcaption class="wp-element-caption">'
                    f'<a href="{html.escape(credit_url, quote=True)}">{credit_label}</a>'
                    f"</figcaption>"
                )

            out_parts.append(
                f'<!-- wp:image {{"align":"center"{img_id_attr},"sizeSlug":"large"}} -->\n'
                f'<figure class="wp-block-image aligncenter size-large">'
                f'<img src="{src_escaped}" alt="{alt_escaped}"{img_class}/>'
                f"{caption_html}"
                f"</figure>\n"
                f"<!-- /wp:image -->"
            )
            continue

        if blk.block_type == "translator_note":
            txt = (blk.translated_tr or "").strip()
            if not txt:
                continue
            rendered = render_inline_markdown_safe(txt)
            if blk.note_style == "footer":
                prefix = "" if txt.startswith("#") else "# "
                footer_parts.append(
                    f"<!-- wp:paragraph -->\n<p>{prefix}{rendered}</p>\n<!-- /wp:paragraph -->"
                )
            else:
                out_parts.append(
                    f"<!-- wp:paragraph -->\n<p><em>(<strong>Ç.N:</strong> {rendered})</em></p>\n<!-- /wp:paragraph -->"
                )
            continue

        # Standard paragraph
        raw_tr = (blk.translated_tr or "").strip()
        if not raw_tr:
            continue
        rendered_body = render_inline_markdown_safe(normalize_dialogue_quotes(raw_tr))
        clean_speaker = (blk.speaker_name or "").strip().rstrip(": ")
        if blk.speaker_status == "approved" and clean_speaker:
            speaker_safe = html.escape(clean_speaker, quote=False)
            p_inner = f"<strong>{speaker_safe}:</strong> {rendered_body}"
        else:
            p_inner = rendered_body

        out_parts.append(
            f"<!-- wp:paragraph -->\n<p>{p_inner}</p>\n<!-- /wp:paragraph -->"
        )

    out_parts.extend(footer_parts)
    return {
        "title": chapter.title_tr or chapter.source_title_jp or f"Bölüm {chapter.chapter_key}",
        "html": "\n\n".join(out_parts),
        "local_images_warning": local_warnings,
    }
