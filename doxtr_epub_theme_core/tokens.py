"""EPUB3-compatible palette resolution, WCAG enforcement, and CSS token emitter."""

from __future__ import annotations

import re
import textwrap
from typing import Any

from doxtr_theme_core import (
    enforce_pygments_css_wcag,
    resolve_theme_palettes,
    resolve_wcag_palette,
)

_RE_HIGHLIGHT_RULE = re.compile(r"(\.highlight\s*\{)([^}]*)(\})")


def _normalize_mode_palette(
    raw: dict[str, Any],
    *,
    is_dark: bool,
    wcag_level: float,
    color_debug: bool,
) -> dict[str, str]:
    return resolve_wcag_palette(
        raw,
        is_dark=is_dark,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )


def resolve_epub_palettes(
    config: Any,
) -> tuple[Any, dict[str, str], dict[str, str], float, bool, str]:
    """Resolve WCAG-checked light/dark palettes and color scheme mode for EPUB."""
    return resolve_theme_palettes(config)


_STANDARD_EPUB_PALETTE_KEYS: frozenset[str] = frozenset(
    {
        "primary",
        "on_primary",
        "secondary",
        "on_secondary",
        "accent",
        "on_accent",
        "info",
        "on_info",
        "success",
        "on_success",
        "warning",
        "on_warning",
        "danger",
        "on_danger",
        "tint_success",
        "tint_danger",
        "tint_warning",
        "tint_info",
        "page",
        "text",
        "text_muted",
        "surface",
        "surface_alt",
        "border",
        "code_bg",
        "code_fg",
        "link",
        "dark",
    }
)


def _format_css_font_stack(family_or_stack: str, fallback_stack: str) -> str:
    val = family_or_stack.strip()
    if "," in val or "'" in val or '"' in val:
        return val
    return f"'{val}', {fallback_stack}"


def _css_vars_block(pal: dict[str, str]) -> str:
    pairs = [
        ("primary", pal["primary"]),
        ("on-primary", pal["on_primary"]),
        ("secondary", pal["secondary"]),
        ("on-secondary", pal["on_secondary"]),
        ("accent", pal["accent"]),
        ("on-accent", pal["on_accent"]),
        ("info", pal["info"]),
        ("on-info", pal["on_info"]),
        ("success", pal["success"]),
        ("on-success", pal["on_success"]),
        ("warning", pal["warning"]),
        ("on-warning", pal["on_warning"]),
        ("danger", pal["danger"]),
        ("on-danger", pal["on_danger"]),
        ("tint-success", pal["tint_success"]),
        ("tint-danger", pal["tint_danger"]),
        ("tint-warning", pal["tint_warning"]),
        ("tint-info", pal["tint_info"]),
        ("bg", pal["page"]),
        ("text", pal["text"]),
        ("text-muted", pal["text_muted"]),
        ("surface", pal["surface"]),
        ("surface-alt", pal["surface_alt"]),
        ("border", pal["border"]),
        ("code-bg", pal["code_bg"]),
        ("code-fg", pal["code_fg"]),
        ("link", pal["link"]),
    ]
    seen_names = {name for name, _ in pairs}
    for extra_key in sorted(set(pal) - _STANDARD_EPUB_PALETTE_KEYS):
        raw_val = pal.get(extra_key)
        if not isinstance(raw_val, str) or not raw_val.strip().startswith("#"):
            continue
        css_key = re.sub(r"[^a-z0-9]+", "-", str(extra_key).lower()).strip("-")
        if css_key and css_key not in seen_names:
            pairs.append((css_key, raw_val.strip()))
            seen_names.add(css_key)
    return "\n".join(f"  --dd-{name}: {val};" for name, val in pairs)


_READER_DARK_SELECTORS: tuple[str, ...] = (
    'html[data-theme="dark"]',
    'html[data-color-scheme="dark"]',
    "html.dark",
    "body.dark",
    'body[data-theme="dark"]',
    "body.doxtr-scheme-dark",
)

# Keep Apple Books internal theme selectors in standalone rule blocks (CSS3 [attr*=...],
# no CSS4 `i` flag) so older EPUB CSS parsers never drop unrelated selector lists.
_IBOOKS_DARK_ROOT_SELECTORS: tuple[str, ...] = (
    ':root[__ibooks_internal_theme*="Night"]',
    ':root[__ibooks_internal_theme*="Gray"]',
    ':root[__ibooks_internal_theme*="Quiet"]',
    ':root[__ibooks_internal_theme*="Dark"]',
    ':root[__ibooks_internal_theme*="Black"]',
)

_IBOOKS_LIGHT_ROOT_SELECTORS: tuple[str, ...] = (
    ':root[__ibooks_internal_theme*="White"]',
    ':root[__ibooks_internal_theme*="Sepia"]',
)


def _img_hide_rule(role: str, prefixes: tuple[str, ...] = ("",)) -> str:
    selectors: list[str] = []
    for prefix in prefixes:
        pref = f"{prefix} " if prefix else ""
        selectors.extend(
            [
                f"{pref}.doxtr-img-{role}",
                f"{pref}img.doxtr-img-{role}",
                f"{pref}svg.doxtr-img-{role}",
                f"{pref}object.doxtr-img-{role}",
                f"{pref}p.doxtr-img-{role}",
                f"{pref}div.doxtr-img-{role}",
            ]
        )
    return ",\n".join(selectors) + " { display: none !important; }"


def _img_show_rules(role: str, prefixes: tuple[str, ...] = ("",)) -> str:
    inline_sels: list[str] = []
    block_sels: list[str] = []
    for prefix in prefixes:
        pref = f"{prefix} " if prefix else ""
        inline_sels.extend(
            [
                f"{pref}.doxtr-img-{role}",
                f"{pref}img.doxtr-img-{role}",
                f"{pref}object.doxtr-img-{role}",
            ]
        )
        block_sels.extend(
            [
                f"{pref}p.doxtr-img-{role}",
                f"{pref}div.doxtr-img-{role}",
                f"{pref}svg.doxtr-img-{role}",
                f"{pref}img.align-center.doxtr-img-{role}",
                f"{pref}img.align-default.doxtr-img-{role}",
                f"{pref}object.align-center.doxtr-img-{role}",
                f"{pref}object.align-default.doxtr-img-{role}",
            ]
        )
    return (
        ",\n".join(inline_sels)
        + " { display: inline-block !important; }\n"
        + ",\n".join(block_sels)
        + " { display: block !important; }"
    )


def generate_epub_tokens_css(
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
    css_body_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_heading_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_mono_stack: str = "ui-monospace, 'Cascadia Mono', monospace",
    heading_fonts: dict[str, str] | None = None,
    font_faces_css: str = "",
) -> str:
    """Emit EPUB3-compatible hex CSS custom properties (no light-dark/color-mix/:has)."""
    mode = scheme.lower() if scheme in {"light", "dark", "auto"} else "auto"
    heading_font_lines = []
    for lvl, fam in sorted((heading_fonts or {}).items()):
        if isinstance(fam, str) and fam.strip():
            safe_lvl = re.sub(r"[^a-z0-9]+", "-", str(lvl).lower()).strip("-")
            if safe_lvl:
                heading_font_lines.append(
                    f"  --dd-font-heading-{safe_lvl}: {_format_css_font_stack(fam, css_heading_stack)};"
                )
    heading_font_extra = ("\n" + "\n".join(heading_font_lines)) if heading_font_lines else ""
    font_vars = (
        f"  --dd-font-sans: {css_body_stack};\n"
        f"  --dd-font-heading: {css_heading_stack};\n"
        f"  --dd-font-mono: {css_mono_stack};{heading_font_extra}"
    )
    light_vars = _css_vars_block(light_palette)
    dark_vars = _css_vars_block(dark_palette)

    chunks: list[str] = []
    if font_faces_css.strip():
        chunks.append(font_faces_css.strip())

    if mode == "dark":
        hide_light = _img_hide_rule("light")
        show_dark = _img_show_rules("dark")
        chunks.append(
            f""":root {{
  color-scheme: dark;
{font_vars}
{dark_vars}
}}

body {{
  background-color: {dark_palette["page"]};
  color: {dark_palette["text"]};
}}

{hide_light}
{show_dark}
"""
        )
    elif mode == "light":
        hide_dark = _img_hide_rule("dark")
        chunks.append(
            f""":root {{
  color-scheme: light;
{font_vars}
{light_vars}
}}

body {{
  background-color: {light_palette["page"]};
  color: {light_palette["text"]};
}}

{hide_dark}
"""
        )
    else:
        hide_dark_default = _img_hide_rule("dark")
        media_hide_light = textwrap.indent(_img_hide_rule("light"), "  ")
        media_show_dark = textwrap.indent(_img_show_rules("dark"), "  ")

        dark_selectors = ",\n".join(_READER_DARK_SELECTORS)
        hide_light_reader = _img_hide_rule("light", _READER_DARK_SELECTORS)
        show_dark_reader = _img_show_rules("dark", _READER_DARK_SELECTORS)

        ibooks_light_root = ",\n".join(_IBOOKS_LIGHT_ROOT_SELECTORS)
        hide_dark_ibooks_light = _img_hide_rule("dark", _IBOOKS_LIGHT_ROOT_SELECTORS)
        show_light_ibooks_light = _img_show_rules("light", _IBOOKS_LIGHT_ROOT_SELECTORS)

        ibooks_dark_root = ",\n".join(_IBOOKS_DARK_ROOT_SELECTORS)
        ibooks_dark_body = ",\n".join(f"{sel} body" for sel in _IBOOKS_DARK_ROOT_SELECTORS)
        hide_light_ibooks_dark = _img_hide_rule("light", _IBOOKS_DARK_ROOT_SELECTORS)
        show_dark_ibooks_dark = _img_show_rules("dark", _IBOOKS_DARK_ROOT_SELECTORS)

        chunks.append(
            f""":root {{
  color-scheme: light dark;
{font_vars}
{light_vars}
}}

{hide_dark_default}

@media (prefers-color-scheme: dark) {{
  :root {{
{dark_vars}
  }}
  body {{
    background-color: {dark_palette["page"]};
    color: {dark_palette["text"]};
  }}
{media_hide_light}
{media_show_dark}
}}

{dark_selectors} {{
  color-scheme: dark;
{dark_vars}
  background-color: {dark_palette["page"]};
  color: {dark_palette["text"]};
}}

{hide_light_reader}

{show_dark_reader}

{ibooks_light_root} {{
  color-scheme: light;
{light_vars}
}}

{hide_dark_ibooks_light}

{show_light_ibooks_light}

{ibooks_dark_root} {{
  color-scheme: dark;
{dark_vars}
}}

{ibooks_dark_body} {{
  background-color: {dark_palette["page"]};
  color: {dark_palette["text"]};
}}

{hide_light_ibooks_dark}

{show_dark_ibooks_dark}
"""
        )
    return "\n\n".join(chunks)


def rewrite_epub_pygments_css(
    css_text: str,
    background_color: str,
    foreground_color: str,
    *,
    wcag_level: float = 4.5,
    color_debug: bool = False,
) -> str:
    """Enforce WCAG contrast and keep hex fallback before CSS custom properties."""
    rewritten = enforce_pygments_css_wcag(
        css_text,
        background_color,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    fallback_body = (
        f" background-color: {background_color}; "
        f"background: var(--dd-code-bg, {background_color}); "
        f"color: {foreground_color}; "
        f"color: var(--dd-code-fg, {foreground_color}); "
    )

    def _patch_highlight(match: re.Match[str]) -> str:
        body = re.sub(r"background(?:-color)?\s*:[^;]+;?", "", match.group(2))
        body = re.sub(r"(?<![-\w])color\s*:[^;]+;?", "", body).strip()
        return f"{match.group(1)}{fallback_body}{body}}}"

    return _RE_HIGHLIGHT_RULE.sub(_patch_highlight, rewritten, count=1)


def _sn_vars_declarations(p: dict[str, str]) -> str:
    entries = [
        ("--sn-color-bg-gray", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-bg-lightgray", f"var(--dd-surface, {p['surface']})"),
        ("--sn-color-bg-green", f"var(--dd-tint-success, {p['tint_success']})"),
        ("--sn-color-bg-red", f"var(--dd-tint-danger, {p['tint_danger']})"),
        ("--sn-color-bg-yellow", f"var(--dd-tint-warning, {p['tint_warning']})"),
        ("--sn-color-bg-blue", f"var(--dd-tint-info, {p['tint_info']})"),
        ("--sn-color-border-lightgray", f"var(--dd-border, {p['border']})"),
        ("--sn-color-border-green", f"var(--dd-success, {p['success']})"),
        ("--sn-color-border-red", f"var(--dd-danger, {p['danger']})"),
        ("--sn-color-border-yellow", f"var(--dd-warning, {p['warning']})"),
        ("--sn-color-border-blue", f"var(--dd-info, {p['info']})"),
        ("--sn-color-bar-green", f"var(--dd-success, {p['success']})"),
        ("--sn-color-bar-red", f"var(--dd-danger, {p['danger']})"),
        ("--sn-color-bar-yellow", f"var(--dd-warning, {p['warning']})"),
        ("--sn-color-bar-orange", f"var(--dd-accent, {p['accent']})"),
        ("--sn-color-bar-blue", f"var(--dd-info, {p['info']})"),
        ("--sn-color-need-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-need-row-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-need-bg", f"var(--dd-surface, {p['surface']})"),
        ("--sn-color-need-bg-head", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-complete-bg-head", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-complete-bg-foot", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-table-label", f"var(--dd-text, {p['text']})"),
        ("--sn-color-table-btn-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-table-popover-bg", f"var(--dd-surface, {p['surface']})"),
        ("--sn-color-table-popover-fg", f"var(--dd-text, {p['text']})"),
        ("--sn-color-debug-btn-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-debug-btn-on-text", f"var(--dd-danger, {p['danger']})"),
        ("--sn-color-debug-btn-off-text", f"var(--dd-info, {p['info']})"),
        ("--sn-color-forbidden-dead-link", f"var(--dd-danger, {p['danger']})"),
    ]
    return "\n".join(f"  {k}: {v};" for k, v in entries)


def _epub_needs_mode_rules(p: dict[str, str], *, selector_prefix: str = "") -> str:
    pref = f"{selector_prefix} " if selector_prefix else ""

    def _s(selector: str) -> str:
        return ",\n".join(f"{pref}{part.strip()}" for part in selector.split(","))

    return f"""{_s('div.needstable')} {{
  --needstable-label-color: var(--dd-text, {p['text']});
  --needstable-border-color: var(--dd-border, {p['border']});
  --needstable-focus-color: var(--dd-accent, {p['accent']});
  --needstable-popover-bg: var(--dd-surface, {p['surface']});
  --needstable-popover-color: var(--dd-text, {p['text']});
  --needstable-hover-bg: var(--dd-surface-alt, {p['surface_alt']});
  --needstable-current-bg: var(--dd-primary, {p['primary']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('div.needstable div.needstable-controls, div.needstable div.needstable-footer')} {{
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('div.needstable input.needstable-search-input, div.needstable select.needstable-page-size-select, div.needstable button.needstable-button, div.needstable button.needstable-page, div.needstable details.needstable-columns > summary')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border: 1px solid {p['border']};
  border: 1px solid var(--dd-border, {p['border']});
}}

{_s('div.needstable button.needstable-page[aria-current="page"]')} {{
  background-color: {p['primary']};
  background-color: var(--dd-primary, {p['primary']});
  color: {p['on_primary']};
  color: var(--dd-on-primary, {p['on_primary']});
  border-color: {p['primary']};
  border-color: var(--dd-primary, {p['primary']});
}}

{_s('div.needstable div.needstable-columns-list')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border-color: {p['border']};
  border-color: var(--dd-border, {p['border']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE, table.NEEDS_DATATABLES.NEEDS_DATATABLES')} {{
  width: 100%;
  border-collapse: collapse;
  background-color: {p['page']};
  background-color: var(--dd-bg, {p['page']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE thead th p, table.NEEDS_DATATABLES.NEEDS_DATATABLES thead th p, table.NEEDS_TABLE.NEEDS_TABLE thead th a, table.NEEDS_DATATABLES.NEEDS_DATATABLES thead th a')} {{
  color: inherit;
  margin: 0;
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tbody td, table.NEEDS_DATATABLES.NEEDS_DATATABLES tbody td')} {{
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border-color: {p['border']};
  border-color: var(--dd-border, {p['border']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tbody td p, table.NEEDS_DATATABLES.NEEDS_DATATABLES tbody td p')} {{
  margin: 0;
  color: inherit;
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tbody td a, table.NEEDS_DATATABLES.NEEDS_DATATABLES tbody td a')} {{
  color: {p['link']};
  color: var(--dd-link, {p['link']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE > tbody > tr:nth-child(odd), table.NEEDS_DATATABLES.NEEDS_DATATABLES > tbody > tr:nth-child(odd)')} {{
  background-color: {p['page']};
  background-color: var(--dd-bg, {p['page']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE > tbody > tr:nth-child(even), table.NEEDS_DATATABLES.NEEDS_DATATABLES > tbody > tr:nth-child(even)')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_green, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_green, table.NEEDS_TABLE.NEEDS_TABLE tr.needs_implemented, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_implemented')} {{
  background-color: {p['tint_success']} !important;
  background-color: var(--dd-tint-success, {p['tint_success']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_red, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_red, table.NEEDS_TABLE.NEEDS_TABLE tr.needs_open, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_open')} {{
  background-color: {p['tint_danger']} !important;
  background-color: var(--dd-tint-danger, {p['tint_danger']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_yellow, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_yellow, table.NEEDS_TABLE.NEEDS_TABLE tr.needs_in_progress, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_in_progress')} {{
  background-color: {p['tint_warning']} !important;
  background-color: var(--dd-tint-warning, {p['tint_warning']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_blue, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_blue')} {{
  background-color: {p['tint_info']} !important;
  background-color: var(--dd-tint-info, {p['tint_info']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_gray, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_gray')} {{
  background-color: {p['surface_alt']} !important;
  background-color: var(--dd-surface-alt, {p['surface_alt']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.need.need.need')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border-color: {p['border']};
  border-color: var(--dd-border, {p['border']});
}}

{_s('table.need.need.need > tbody > tr.head')} {{
  background-color: {p['surface_alt']};
  background-color: var(--dd-surface-alt, {p['surface_alt']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.need.need.need > tbody > tr > td')} {{
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.need.need.need a')} {{
  color: {p['link']};
  color: var(--dd-link, {p['link']});
}}

{_s('table.need.need.need span.needs_label')} {{
  color: {p['text_muted']};
  color: var(--dd-text-muted, {p['text_muted']});
}}

{_s('p.needs_filter_warning, p.needs_max_items_notice')} {{
  background-color: {p['tint_warning']};
  background-color: var(--dd-tint-warning, {p['tint_warning']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border: 1px solid {p['warning']};
  border: 1px solid var(--dd-warning, {p['warning']});
  border-left-width: 4px;
  padding: 0.55em 0.85em;
}}"""


def generate_epub_needs_css(
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
) -> str:
    """Emit EPUB3-compatible sphinx-needs stylesheet (hex fallbacks, no light-dark/color-mix/:has)."""
    mode = scheme.lower() if scheme in {"light", "dark", "auto"} else "auto"
    base_pal = dark_palette if mode == "dark" else light_palette

    chunks: list[str] = [
        "/* doxtr-epub-theme-core: WCAG-compliant sphinx-needs overrides (priority 850) */",
        f":root,\nbody {{\n{_sn_vars_declarations(base_pal)}\n}}",
        _epub_needs_mode_rules(base_pal),
    ]

    if mode == "auto":
        dark_vars = _sn_vars_declarations(dark_palette)
        dark_rules_plain = _epub_needs_mode_rules(dark_palette)
        dark_selectors = ",\n".join(_READER_DARK_SELECTORS)
        class_scoped = "\n\n".join(
            _epub_needs_mode_rules(dark_palette, selector_prefix=sel)
            for sel in (
                'html[data-theme="dark"]',
                "body.dark",
                "body.doxtr-scheme-dark",
            )
        )
        ibooks_vars = ",\n".join(_IBOOKS_DARK_ROOT_SELECTORS)
        ibooks_scoped = "\n\n".join(
            _epub_needs_mode_rules(dark_palette, selector_prefix=sel)
            for sel in _IBOOKS_DARK_ROOT_SELECTORS
        )
        chunks.append(
            f"@media (prefers-color-scheme: dark) {{\n:root,\nbody {{\n{dark_vars}\n}}\n\n{dark_rules_plain}\n}}"
        )
        chunks.append(f"{dark_selectors} {{\n{dark_vars}\n}}\n\n{class_scoped}")
        chunks.append(f"{ibooks_vars} {{\n{dark_vars}\n}}\n\n{ibooks_scoped}")

    return "\n\n".join(chunks) + "\n"
