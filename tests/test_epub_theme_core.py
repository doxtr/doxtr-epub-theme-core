"""Unit and end-to-end Sphinx EPUB3 tests for doxtr-epub-theme-core."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw
from sphinx.application import Sphinx

from doxtr_theme_core import (
    DEFAULT_CORE_THEME_SPEC,
    get_contrast_ratio,
    register_font_family,
)
from doxtr_epub_theme_core import __version__
from doxtr_epub_theme_core.cover import build_cover_svg_from_config, generate_epub_cover_svg
from doxtr_epub_theme_core.images import _adapt_raster_for_dark, process_epub_theme_images
from doxtr_epub_theme_core.tokens import (
    generate_epub_needs_css,
    generate_epub_tokens_css,
    resolve_epub_palettes,
    rewrite_epub_pygments_css,
)


def _make_sample_png(path: Path, bg: tuple[int, int, int, int] = (255, 255, 255, 255)) -> None:
    img = Image.new("RGBA", (80, 60), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 70, 50], outline=(15, 15, 15, 255), width=3)
    draw.line([15, 30, 65, 30], fill=(20, 20, 20, 255), width=2)
    img.save(path)


def test_tokens_wcag_and_epub_css_generation() -> None:
    cfg_auto = SimpleNamespace(
        doxtr_color_scheme="auto",
        doxtr_dark_mode=False,
        doxtr_semantic_palette={"info": "#99EEFF", "primary": "#5B21B6"},
        doxtr_dark_semantic_palette={},
        doxtr_wcag_level=4.5,
        doxtr_wcag_color_debug=False,
    )
    spec, lp, dp, wcag, _, scheme = resolve_epub_palettes(cfg_auto)
    assert spec.name == DEFAULT_CORE_THEME_SPEC.name
    assert scheme == "auto"
    assert wcag == 4.5
    for mode_pal in (lp, dp):
        bg = mode_pal["page"]
        for key in ("primary", "secondary", "info", "success", "warning", "danger", "text", "text_muted", "link"):
            assert get_contrast_ratio(mode_pal[key], bg) >= 4.5
        assert get_contrast_ratio(mode_pal["code_fg"], mode_pal["code_bg"]) >= 4.5

    css_auto = generate_epub_tokens_css(lp, dp, scheme="auto")
    assert "@media (prefers-color-scheme: dark)" in css_auto
    assert "light-dark(" not in css_auto
    assert "color-mix(" not in css_auto
    assert ":has(" not in css_auto
    assert "--dd-code-bg:" in css_auto
    assert ".doxtr-img-dark" in css_auto

    css_light = generate_epub_tokens_css(lp, dp, scheme="light")
    assert "color-scheme: light;" in css_light
    assert "@media (prefers-color-scheme: dark)" not in css_light

    css_dark = generate_epub_tokens_css(lp, dp, scheme="dark")
    assert "color-scheme: dark;" in css_dark
    assert f"background-color: {dp['page']};" in css_dark


def test_pygments_wcag_rewrite() -> None:
    sample = (
        ".highlight { background: #f8f8f8; color: #cccccc }\n"
        ".highlight .c { color: #bbbbbb; font-style: italic }\n"
        ".highlight .err { color: #ff6666; background-color: #ffeeee }\n"
    )
    out = rewrite_epub_pygments_css(sample, "#1A1721", "#F3F1F8", wcag_level=4.5)
    assert "background-color: #1A1721;" in out
    assert "var(--dd-code-bg, #1A1721)" in out
    c_m = re.search(r"\.highlight\s+\.c\s*\{[^}]*(?<![-\w])color:\s*(#[0-9A-Fa-f]{6})", out)
    assert c_m is not None
    assert get_contrast_ratio(c_m.group(1), "#1A1721") >= 4.5
    err_m = re.search(r"\.highlight\s+\.err\s*\{[^}]*(?<![-\w])color:\s*(#[0-9A-Fa-f]{6})", out)
    assert err_m is not None
    assert get_contrast_ratio(err_m.group(1), "#ffeeee") >= 4.5


def test_cover_svg_escaping_and_contrast() -> None:
    svg = generate_epub_cover_svg(
        title='Security & Compliance <"Guide"> for Teams',
        subtitle="Architecture Reference",
        author="A & B Docs",
        version="v0.1.0",
        background_color="#2C001E",
        accent_color="#550033",  # Deliberately low contrast; must be lifted for WCAG
        title_color="#441133",   # Deliberately low contrast; must be lifted for WCAG
        muted_color="#3A102B",   # Deliberately low contrast; must be lifted for WCAG
    )
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "data:image/png;base64," in svg
    assert "&lt;&quot;Guide&quot;&gt;" in svg
    assert "&amp;" in svg
    # Verify every text fill meets >= 4.5 against #2C001E
    for el in root.iter():
        if el.tag.endswith("text") and el.attrib.get("fill", "").startswith("#"):
            assert get_contrast_ratio(el.attrib["fill"], "#2C001E") >= 4.5

    cfg = SimpleNamespace(
        project="Core EPUB",
        author="Jens Frey",
        release="0.1.0",
        doxtr_epub_cover_style={"subtitle": "Reference"},
    )
    cfg_svg = build_cover_svg_from_config(
        cfg,
        {"page": "#FFFFFF", "surface": "#FAF8FC", "accent": "#5B21B6", "text_muted": "#475569"},
        {"page": "#111015", "surface": "#1A1721", "accent": "#FB923C", "text_muted": "#B6AFC7"},
        scheme="dark",
    )
    assert ET.fromstring(cfg_svg).tag.endswith("svg")
    assert "Core EPUB" in cfg_svg


def test_images_adaptation_and_xhtml_rewrite(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    src_imgs = src / "figs"
    out_imgs = out / "_images"
    src_imgs.mkdir(parents=True)
    out_imgs.mkdir(parents=True)

    _make_sample_png(out_imgs / "diagram.png")
    _make_sample_png(out_imgs / "paired.png")
    _make_sample_png(src_imgs / "paired-dark.png", bg=(20, 20, 30, 255))
    (out_imgs / "chart.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50">'
        '<rect x="0" y="0" width="100" height="50" fill="#ffffff"/>'
        '<path d="M0 0 L100 50" stroke="#000000"/>'
        "</svg>",
        encoding="utf-8",
    )
    _make_sample_png(out_imgs / "keepme.png")

    xhtml_text = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body>\n'
        '<img id="img1" src="_images/diagram.png" alt="diag" />\n'
        '<img src="_images/paired.png" alt="pair" />\n'
        '<img src="../_images/chart.svg" alt="svg" />\n'
        '<img class="no-auto-image-adapt" src="_images/keepme.png" alt="keep" />\n'
        "</body></html>\n"
    )
    sub = out / "chapter"
    sub.mkdir()
    (out / "index.xhtml").write_text(xhtml_text, encoding="utf-8")
    (sub / "page.xhtml").write_text(xhtml_text, encoding="utf-8")

    app = SimpleNamespace(
        srcdir=str(src),
        confdir=str(src),
        outdir=str(out),
        env=SimpleNamespace(images={"figs/paired.png": "paired.png"}),
        config=SimpleNamespace(
            doxtr_epub_dark_images=True,
            doxtr_epub_dark_image_brightness_threshold=0.65,
            doxtr_image_exclude_patterns=[],
        ),
        _doxtr_epub_optout_imgs=set(),
    )
    variants = process_epub_theme_images(app, {"page": "#111015", "text": "#F3F1F8"}, scheme="auto")
    assert variants["diagram.png"] == "diagram-dark.png"
    assert variants["paired.png"] == "paired-dark.png"
    assert variants["chart.svg"] == "chart-dark.svg"
    assert (out_imgs / "diagram-dark.png").is_file()
    assert (out_imgs / "paired-dark.png").is_file()
    assert "#ffffff" not in (out_imgs / "chart-dark.svg").read_text(encoding="utf-8").lower()

    rewritten_idx = (out / "index.xhtml").read_text(encoding="utf-8")
    parsed = ET.fromstring(rewritten_idx.encode("utf-8"))
    imgs = [el for el in parsed.iter() if el.tag.endswith("img")]
    classes = [el.attrib.get("class", "") for el in imgs]
    assert any("doxtr-img-light" in c for c in classes)
    assert any("doxtr-img-dark" in c for c in classes)
    assert sum(1 for el in imgs if el.attrib.get("id") == "img1") == 1
    assert any(el.attrib.get("src") == "_images/keepme.png" for el in imgs)


def _write_test_project(src: Path, *, scheme: str, embed_fonts: bool = False) -> None:
    (src / "_static").mkdir(parents=True, exist_ok=True)
    _make_sample_png(src / "arch.png")
    (src / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40">'
        '<rect width="60" height="40" fill="#ffffff"/>'
        '<circle cx="30" cy="20" r="12" fill="#111111"/></svg>',
        encoding="utf-8",
    )
    _make_sample_png(src / "static_logo.png", bg=(240, 240, 240, 255))

    extra_exts = ""
    extra_fonts = ""
    if embed_fonts:
        from doxtr_theme_core import fonts as tc_fonts

        font_file = src / "_static" / "dummy.woff"
        font_file.write_bytes(b"wOFF0001")
        tc_fonts._fonts_processed = False
        register_font_family("DummySans", str(font_file.parent), font_file.name)
        extra_fonts = "doxtr_epub_embed_fonts = True\n"
        extra_exts = ', "sphinx.ext.todo"'

    (src / "conf.py").write_text(
        f"""
project = "Doxtr EPUB Sample"
author = "Doxtr Team"
release = "0.1.0"
extensions = ["doxtr_epub_theme_core"{extra_exts}]
epub_theme = "doxtr_epub_core"
epub_basename = "sample"
todo_include_todos = True
doxtr_color_scheme = {scheme!r}
{extra_fonts}
""",
        encoding="utf-8",
    )
    todo_block = "\n.. todo::\n\n   Verify todo_node handler inheritance in EPUB3.\n" if embed_fonts else ""
    (src / "index.rst").write_text(
        f"""
EPUB Core Guide
===============

.. note::

   Accessibility and contrast matter in EPUB3 readers.
{todo_block}
.. code-block:: python

   def greet(name: str) -> str:
       return f"Hello, {{name}}"

.. image:: arch.png
   :alt: Architecture diagram

.. image:: pic.svg
   :alt: Vector diagram

.. image:: static_logo.png
   :class: no-auto-image-adapt
   :alt: Preserved logo
""",
        encoding="utf-8",
    )


def _validate_epub_archive(epub_path: Path) -> dict[str, bytes]:
    assert epub_path.is_file()
    with zipfile.ZipFile(epub_path, "r") as zf:
        names = zf.namelist()
        assert names[0] == "mimetype"
        info = zf.getinfo("mimetype")
        assert info.compress_type == zipfile.ZIP_STORED
        contents = {name: zf.read(name) for name in names}
    assert contents["mimetype"] == b"application/epub+zip"
    assert "META-INF/container.xml" in contents
    assert "content.opf" in contents
    assert "nav.xhtml" in contents
    ET.fromstring(contents["META-INF/container.xml"])
    ET.fromstring(contents["content.opf"])
    ET.fromstring(contents["nav.xhtml"])
    for name, raw in contents.items():
        if name.endswith(".xhtml") or name.endswith(".svg"):
            ET.fromstring(raw)
    return contents


def test_sphinx_epub_build_all_schemes(tmp_path: Path) -> None:
    assert __version__ == "0.5.1"
    for idx, (scheme, embed) in enumerate((("auto", True), ("light", False), ("dark", False))):
        src = tmp_path / f"src_{scheme}_{idx}"
        out = tmp_path / f"out_{scheme}_{idx}"
        dt = tmp_path / f"dt_{scheme}_{idx}"
        src.mkdir()
        _write_test_project(src, scheme=scheme, embed_fonts=embed)

        app = Sphinx(str(src), str(src), str(out), str(dt), buildername="epub")
        # Simulate another extension registering an explicit 'epub' node handler
        app.registry.translation_handlers.setdefault("epub", {})["dummy_epub_only"] = (
            lambda *_a: None,
            lambda *_a: None,
        )
        from doxtr_epub_theme_core import _inherit_html_translation_handlers

        _inherit_html_translation_handlers(app)
        try:
            app.build()
        finally:
            if embed:
                from doxtr_theme_core import fonts as tc_fonts

                tc_fonts._api_font_registrations[:] = [
                    f for f in tc_fonts._api_font_registrations if f.get("name") != "DummySans"
                ]
                tc_fonts._registered_fonts[:] = [
                    f for f in tc_fonts._registered_fonts if f.get("name") != "DummySans"
                ]
                tc_fonts._fonts_processed = False

        archive = _validate_epub_archive(out / "sample.epub")
        assert "_static/doxtr-epub-tokens.css" in archive
        assert "_static/doxtr-epub-core.css" in archive
        assert "_static/doxtr-epub-cover.png" in archive
        assert "epub-cover.xhtml" in archive
        assert "_static/doxtr-core.js" not in archive
        assert "_static/doxtr-core.css" not in archive

        opf = archive["content.opf"].decode("utf-8")
        assert "doxtr-epub-tokens.css" in opf
        assert "doxtr-epub-core.css" in opf
        assert "doxtr-epub-cover.png" in opf
        assert 'properties="cover-image"' in opf
        assert 'properties="svg"' in opf

        tokens = archive["_static/doxtr-epub-tokens.css"].decode("utf-8")
        assert "light-dark(" not in tokens
        idx_xhtml = archive["index.xhtml"].decode("utf-8")
        if scheme == "auto":
            assert "_static/fonts/dummy.woff" in archive
            assert "doxtr-scheme-auto" in idx_xhtml
            assert "doxtr-img-light" in idx_xhtml
            assert "doxtr-img-dark" in idx_xhtml
            assert "_images/arch-dark.png" in archive
            assert "_images/pic-dark.svg" in archive
        elif scheme == "dark":
            assert "doxtr-scheme-dark" in idx_xhtml
            assert 'src="_images/arch-dark.png"' in idx_xhtml
            assert "_images/static_logo-dark.png" not in archive
            pyg_css = archive["_static/pygments.css"].decode("utf-8")
            assert "background-color: #2D2D2D;" in pyg_css
            assert "var(--dd-code-bg, #2D2D2D)" in pyg_css
        else:
            assert "doxtr-scheme-light" in idx_xhtml
            assert "_images/arch-dark.png" not in archive


def test_autoload_via_epub_theme_and_foreign_theme_guard(tmp_path: Path) -> None:
    # 1) Zero-extension auto-loading via epub_theme
    for idx, theme_name in enumerate(("doxtr_epub_core", "doxtr_epub_theme_core")):
        src = tmp_path / f"auto_epub_{idx}"
        out = tmp_path / f"out_auto_epub_{idx}"
        src.mkdir()
        (src / "conf.py").write_text(
            f"""
project = "Auto EPUB Core"
extensions = []
epub_theme = "{theme_name}"
epub_basename = "auto_core"
doxtr_color_scheme = "dark"
doxtr_semantic_palette = {{"primary": "#0F766E", "dark": {{"primary": "#5EEAD4"}}}}
""",
            encoding="utf-8",
        )
        (src / "index.rst").write_text("EPUB Auto\n=========\n\nBody.\n", encoding="utf-8")
        app = Sphinx(str(src), str(src), str(out), str(tmp_path / f"dt_auto_{idx}"), buildername="epub")
        assert "doxtr_epub_theme_core" in app.extensions
        app.build()
        archive = _validate_epub_archive(out / "auto_core.epub")
        tokens = archive["_static/doxtr-epub-tokens.css"].decode("utf-8").lower()
        assert "#5eead4" in tokens
        assert "doxtr-scheme-dark" in archive["index.xhtml"].decode("utf-8")

    # 2) Mix-and-match: explicit foreign epub_theme="epub" stays untouched
    src_f = tmp_path / "foreign_epub"
    out_f = tmp_path / "out_foreign_epub"
    src_f.mkdir()
    (src_f / "conf.py").write_text(
        """
project = "Foreign EPUB"
extensions = ["doxtr_epub_theme_core"]
epub_theme = "epub"
epub_basename = "foreign"
""",
        encoding="utf-8",
    )
    (src_f / "index.rst").write_text("Foreign\n=======\n\nBody.\n", encoding="utf-8")
    app_f = Sphinx(str(src_f), str(src_f), str(out_f), str(tmp_path / "dt_foreign"), buildername="epub")
    app_f.build()
    archive_f = _validate_epub_archive(out_f / "foreign.epub")
    assert "_static/doxtr-epub-tokens.css" not in archive_f
    assert "_static/doxtr-epub-core.css" not in archive_f
    assert "_static/doxtr-epub-needs.css" not in archive_f


def test_epub_core_sphinx_needs_tables_wcag_and_no_leak(tmp_path: Path) -> None:
    # 1) When sphinx_needs is absent, doxtr-epub-needs.css must not be generated
    src_plain = tmp_path / "plain_epub"
    out_plain = tmp_path / "out_plain_epub"
    src_plain.mkdir()
    (src_plain / "conf.py").write_text(
        'project = "Plain EPUB"\nextensions = ["doxtr_epub_theme_core"]\nepub_basename = "plain"\n',
        encoding="utf-8",
    )
    (src_plain / "index.rst").write_text("Plain\n=====\n\nNo needs.\n", encoding="utf-8")
    app_p = Sphinx(str(src_plain), str(src_plain), str(out_plain), str(tmp_path / "dt_plain"), buildername="epub")
    app_p.build()
    arch_p = _validate_epub_archive(out_plain / "plain.epub")
    assert "_static/doxtr-epub-needs.css" not in arch_p

    # 2) Build light, dark, and auto EPUBs with need cards and datatables/table needtables
    for scheme in ("light", "dark", "auto"):
        src = tmp_path / f"needs_{scheme}"
        out = tmp_path / f"out_needs_{scheme}"
        src.mkdir()
        (src / "conf.py").write_text(
            f"""
project = "Needs Core EPUB"
author = "Doxtr"
extensions = ["doxtr_epub_theme_core", "sphinx_needs"]
epub_basename = "needs_{scheme}"
doxtr_color_scheme = {scheme!r}
""",
            encoding="utf-8",
        )
        (src / "index.rst").write_text(
            """
Needs EPUB
==========

.. req:: Requirement Alpha
   :id: EPUB_001
   :status: implemented

   Alpha body with :need:`EPUB_002` link and `Example <https://example.org/>`_.

.. spec:: Specification Beta
   :id: EPUB_002
   :status: open
   :links: EPUB_001

   Beta body.

.. req:: Active Item
   :id: EPUB_003
   :status: in_progress

   In progress item.

.. needtable:: EPUB Needs (Datatables)
   :columns: id, title, status
   :style: datatables
   :style_row: needs_[[copy('status')]]

.. needtable:: EPUB Needs (Static)
   :columns: id, title, status
   :style: table
   :style_row: needs_[[copy('status')]]
""",
            encoding="utf-8",
        )
        app = Sphinx(str(src), str(src), str(out), str(tmp_path / f"dt_needs_{scheme}"), buildername="epub")
        app.build()

        archive = _validate_epub_archive(out / f"needs_{scheme}.epub")
        assert "_static/doxtr-epub-needs.css" in archive
        assert "_static/doxtr-core.js" not in archive
        assert "_static/doxtr-core.css" not in archive

        needs_css = archive["_static/doxtr-epub-needs.css"].decode("utf-8")
        tokens_css = archive["_static/doxtr-epub-tokens.css"].decode("utf-8")
        core_css = archive["_static/doxtr-epub-core.css"].decode("utf-8")
        for forbidden in ("light-dark(", "color-mix(", ":has("):
            assert forbidden not in needs_css
            assert forbidden not in tokens_css

        assert "table.docutils thead th p" in core_css
        assert "--dd-on-primary:" in tokens_css
        assert "--dd-tint-success:" in tokens_css
        assert "tr.needs_in_progress" in needs_css

        idx_xhtml = archive["index.xhtml"].decode("utf-8")
        assert "doxtr-epub-needs.css" in idx_xhtml
        assert idx_xhtml.index("modern.css") < idx_xhtml.index("doxtr-epub-needs.css")
        if "needstable.css" in idx_xhtml:
            assert idx_xhtml.index("needstable.css") < idx_xhtml.index("doxtr-epub-needs.css")
        assert "NEEDS_DATATABLES" in idx_xhtml
        assert "NEEDS_TABLE" in idx_xhtml

        _, lp, dp, wcag, _, _ = resolve_epub_palettes(app.config)
        for pal in (lp, dp):
            assert get_contrast_ratio(pal["on_primary"], pal["primary"]) >= wcag
            for tone in ("success", "danger", "warning", "info"):
                tint = pal[f"tint_{tone}"]
                assert get_contrast_ratio(pal["text"], tint) >= wcag
                assert get_contrast_ratio(pal["link"], tint) >= wcag


def test_epub_show_urls_default_no_and_overrides(tmp_path: Path) -> None:
    link_rst = "Title\n=====\n\nVisit `sphinxcontrib.plantuml <https://plantuml.com/>`_.\n"

    # 1) Default doxtr_epub_core sets epub_show_urls = "no"
    src_def = tmp_path / "links_default"
    out_def = tmp_path / "out_links_default"
    src_def.mkdir()
    (src_def / "conf.py").write_text(
        'project = "Links Default"\nextensions = ["doxtr_epub_theme_core"]\nepub_basename = "links_default"\n',
        encoding="utf-8",
    )
    (src_def / "index.rst").write_text(link_rst, encoding="utf-8")
    app_def = Sphinx(str(src_def), str(src_def), str(out_def), str(tmp_path / "dt_def"), buildername="epub")
    assert app_def.config.epub_show_urls == "no"
    app_def.build()
    arch_def = _validate_epub_archive(out_def / "links_default.epub")
    idx_def = arch_def["index.xhtml"].decode("utf-8")
    assert 'href="https://plantuml.com/"' in idx_def
    assert ">sphinxcontrib.plantuml<" in idx_def
    assert 'class="link-target"' not in idx_def
    assert "[https://plantuml.com/]" not in idx_def

    # 2) Explicit epub_show_urls = "inline" in conf.py is preserved
    src_inl = tmp_path / "links_inline"
    out_inl = tmp_path / "out_links_inline"
    src_inl.mkdir()
    (src_inl / "conf.py").write_text(
        'project = "Links Inline"\nextensions = ["doxtr_epub_theme_core"]\nepub_basename = "links_inline"\nepub_show_urls = "inline"\n',
        encoding="utf-8",
    )
    (src_inl / "index.rst").write_text(link_rst, encoding="utf-8")
    app_inl = Sphinx(str(src_inl), str(src_inl), str(out_inl), str(tmp_path / "dt_inl"), buildername="epub")
    assert app_inl.config.epub_show_urls == "inline"
    app_inl.build()
    arch_inl = _validate_epub_archive(out_inl / "links_inline.epub")
    assert 'class="link-target"' in arch_inl["index.xhtml"].decode("utf-8")

    # 3) Foreign epub_theme = "epub" stays untouched (keeps Sphinx default "inline")
    src_for = tmp_path / "links_foreign"
    out_for = tmp_path / "out_links_foreign"
    src_for.mkdir()
    (src_for / "conf.py").write_text(
        'project = "Links Foreign"\nextensions = ["doxtr_epub_theme_core"]\nepub_theme = "epub"\nepub_basename = "links_foreign"\n',
        encoding="utf-8",
    )
    (src_for / "index.rst").write_text(link_rst, encoding="utf-8")
    app_for = Sphinx(str(src_for), str(src_for), str(out_for), str(tmp_path / "dt_for"), buildername="epub")
    assert app_for.config.epub_show_urls == "inline"


def test_ibooks_dark_selectors_and_html_class(tmp_path: Path) -> None:
    cfg_auto = SimpleNamespace(
        doxtr_color_scheme="auto",
        doxtr_dark_mode=False,
        doxtr_semantic_palette={},
        doxtr_dark_semantic_palette={},
        doxtr_wcag_level=4.5,
        doxtr_wcag_color_debug=False,
    )
    _, lp, dp, _, _, _ = resolve_epub_palettes(cfg_auto)
    tokens_auto = generate_epub_tokens_css(lp, dp, scheme="auto")
    needs_auto = generate_epub_needs_css(lp, dp, scheme="auto")

    for theme_name in ("Night", "Gray", "Quiet", "Dark", "Black"):
        sel = f':root[__ibooks_internal_theme*="{theme_name}"]'
        assert sel in tokens_auto
        assert sel in needs_auto
    for light_name in ("White", "Sepia"):
        assert f':root[__ibooks_internal_theme*="{light_name}"]' in tokens_auto

    assert ".doxtr-img-dark" in tokens_auto
    assert "display: none !important;" in tokens_auto
    assert "p.doxtr-img-dark" in tokens_auto
    assert "img.align-default.doxtr-img-dark" in tokens_auto

    # Built XHTML carries Apple Books' custom-dark-text opt-in class on <html>
    src = tmp_path / "src_ibooks"
    out = tmp_path / "out_ibooks"
    src.mkdir()
    _write_test_project(src, scheme="auto")
    app = Sphinx(str(src), str(src), str(out), str(tmp_path / "dt_ibooks"), buildername="epub")
    app.build()
    arch = _validate_epub_archive(out / "sample.epub")
    idx_xhtml = arch["index.xhtml"].decode("utf-8")
    assert re.search(r"<html\b[^>]*ibooks-dark-theme-use-custom-text-color", idx_xhtml)


def test_object_svg_rewriting_and_env_skip_sets(tmp_path: Path) -> None:
    svg_markup = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40">'
        '<rect x="0" y="0" width="80" height="40" fill="#ffffff"/>'
        '<path d="M0 0 L80 40" stroke="#000000"/>'
        "</svg>"
    )
    xhtml_template = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body>\n'
        '<object id="obj1" type="image/svg+xml" data="_images/chart.svg">Chart</object>\n'
        '<img src="_images/darkready.png" alt="ready" />\n'
        '<img src="_images/epubskip.png" alt="skip" />\n'
        "</body></html>\n"
    )

    for scheme in ("auto", "dark"):
        src = tmp_path / f"src_{scheme}"
        out = tmp_path / f"out_{scheme}"
        out_imgs = out / "_images"
        src.mkdir()
        out_imgs.mkdir(parents=True)
        (out_imgs / "chart.svg").write_text(svg_markup, encoding="utf-8")
        _make_sample_png(out_imgs / "darkready.png")
        _make_sample_png(out_imgs / "epubskip.png")
        (out / "index.xhtml").write_text(xhtml_template, encoding="utf-8")

        app = SimpleNamespace(
            srcdir=str(src),
            confdir=str(src),
            outdir=str(out),
            env=SimpleNamespace(
                images={},
                _doxtr_dark_substituted={"sub/darkready.png"},
                _doxtr_epub_image_skip={"epubskip.png"},
            ),
            config=SimpleNamespace(
                doxtr_epub_dark_images=True,
                doxtr_epub_dark_image_brightness_threshold=0.65,
                doxtr_image_exclude_patterns=[],
            ),
            _doxtr_epub_optout_imgs=set(),
        )
        variants = process_epub_theme_images(app, {"page": "#111015", "text": "#F3F1F8"}, scheme=scheme)
        assert "chart.svg" in variants
        assert "darkready.png" not in variants
        assert "epubskip.png" not in variants
        assert not (out_imgs / "darkready-dark.png").exists()
        assert not (out_imgs / "epubskip-dark.png").exists()

        rewritten = (out / "index.xhtml").read_text(encoding="utf-8")
        root = ET.fromstring(rewritten.encode("utf-8"))
        objs = [el for el in root.iter() if el.tag.endswith("object")]
        if scheme == "auto":
            assert len(objs) == 2
            assert "doxtr-img-light" in objs[0].attrib.get("class", "")
            assert objs[0].attrib.get("data") == "_images/chart.svg"
            assert objs[0].attrib.get("id") == "obj1"
            assert "doxtr-img-dark" in objs[1].attrib.get("class", "")
            assert objs[1].attrib.get("data") == "_images/chart-dark.svg"
            assert "id" not in objs[1].attrib
        else:
            assert len(objs) == 1
            assert objs[0].attrib.get("data") == "_images/chart-dark.svg"


def test_adapt_raster_preserves_hue_for_colored_bright_png(tmp_path: Path) -> None:
    src_png = tmp_path / "red_on_white.png"
    dst_png = tmp_path / "red_on_dark.png"

    img = Image.new("RGBA", (80, 60), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([15, 15, 65, 45], fill=(220, 30, 30, 255))
    img.save(src_png)

    created = _adapt_raster_for_dark(
        src_png,
        dst_png,
        dark_page_hex="#111015",
        dark_text_hex="#F3F1F8",
        brightness_threshold=0.65,
    )
    assert created is True
    with Image.open(dst_png) as adapted:
        rgb = adapted.convert("RGB")
        bg_px = rgb.getpixel((2, 2))
        red_px = rgb.getpixel((40, 30))
        # White background maps close to dark_page_hex (#111015 -> ~(17, 16, 21))
        assert max(bg_px) < 40
        # Red shape keeps red hue rather than flipping to cyan
        assert red_px[0] > red_px[1] + 50
        assert red_px[0] > red_px[2] + 50


def test_stale_dark_cache_regenerated_while_native_sibling_preserved(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    out_imgs = out / "_images"
    src.mkdir()
    out_imgs.mkdir(parents=True)

    # Colored red diagram + stale cyan auto-generated -dark.png from a prior buggy build
    diag_img = Image.new("RGBA", (80, 60), (255, 255, 255, 255))
    draw = ImageDraw.Draw(diag_img)
    draw.rectangle([15, 15, 65, 45], fill=(220, 30, 30, 255))
    diag_img.save(out_imgs / "diagram.png")
    Image.new("RGBA", (80, 60), (0, 255, 255, 255)).save(out_imgs / "diagram-dark.png")

    # Extension-supplied native dark SVG sibling registered on env._doxtr_epub_native_dark_siblings
    (out_imgs / "native.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="#FFFFFF"/></svg>',
        encoding="utf-8",
    )
    native_dark_sentinel = '<svg xmlns="http://www.w3.org/2000/svg"><!-- native --><rect fill="#202020"/></svg>'
    (out_imgs / "native-dark.svg").write_text(native_dark_sentinel, encoding="utf-8")

    (out / "index.xhtml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body>\n'
        '<img src="_images/diagram.png" alt="diag" />\n'
        '<img src="_images/native.svg" alt="nat" />\n'
        "</body></html>\n",
        encoding="utf-8",
    )

    app = SimpleNamespace(
        srcdir=str(src),
        confdir=str(src),
        outdir=str(out),
        env=SimpleNamespace(
            images={},
            _doxtr_epub_native_dark_siblings={"native-dark.svg"},
        ),
        config=SimpleNamespace(
            doxtr_epub_dark_images=True,
            doxtr_epub_dark_image_brightness_threshold=0.65,
            doxtr_image_exclude_patterns=[],
        ),
        _doxtr_epub_optout_imgs=set(),
    )
    variants = process_epub_theme_images(app, {"page": "#111015", "text": "#F3F1F8"}, scheme="auto")
    assert variants["diagram.png"] == "diagram-dark.png"
    assert variants["native.svg"] == "native-dark.svg"

    # Stale cyan PNG was overwritten with hue-preserving dark render
    with Image.open(out_imgs / "diagram-dark.png") as updated:
        rgb = updated.convert("RGB")
        red_px = rgb.getpixel((40, 30))
        assert red_px[0] > red_px[1] + 50
        assert red_px[0] > red_px[2] + 50

    # Registered native dark SVG was preserved verbatim
    assert (out_imgs / "native-dark.svg").read_text(encoding="utf-8") == native_dark_sentinel


def test_epub_auto_embeds_bundled_fonts_filters_woff2_and_respects_opt_out(tmp_path: Path) -> None:
    from io import StringIO

    fdir = tmp_path / "epub_fonts"
    fdir.mkdir()
    for fname in ("EpSans-Regular.ttf", "EpSans-Bold.ttf", "EpSans-Extra.woff2"):
        (fdir / fname).write_bytes(b"FONT")

    # 1) Brand with bundled fonts and omitted epub_options['embed_fonts'] auto-embeds TTFs and skips woff2;
    #    late-loaded via epub_theme="doxtr_epub_core" without listing extension first.
    src1 = tmp_path / "src_auto"
    out1 = tmp_path / "out_auto"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        f"""
from doxtr_theme_core import ColorPalette, FontSpec, ThemeSpec, register_brand_theme

project = "Auto Embed EPUB"
extensions = []
epub_theme = "doxtr_epub_core"
epub_basename = "auto_embed"
doxtr_theme_brand = "epub_auto_font_brand"

register_brand_theme(
    ThemeSpec(
        name="epub_auto_font_brand",
        light=ColorPalette(primary="#183060", page="#FFFFFF"),
        fonts=FontSpec(
            css_body_stack="'EpSans', serif",
            css_heading_stack="'EpSans', serif",
            css_mono_stack="ui-monospace, monospace",
            registered_families={{
                "EpSans": {{
                    "dir": {str(fdir)!r},
                    "upright": "EpSans-Regular.ttf",
                    "bold": "EpSans-Bold.ttf",
                    "extra_faces": [
                        {{"file": "EpSans-Extra.woff2", "weight": 600, "style": "normal"}},
                    ],
                }}
            }},
        ),
    )
)
""",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("Auto Embed\n==========\n\nBody.\n", encoding="utf-8")
    warn1 = StringIO()
    app1 = Sphinx(str(src1), str(src1), str(out1), str(tmp_path / "dt_auto"), buildername="epub", warning=warn1)
    assert app1.config.doxtr_epub_embed_fonts is True
    app1.build()
    archive1 = _validate_epub_archive(out1 / "auto_embed.epub")
    assert "_static/fonts/EpSans-Regular.ttf" in archive1
    assert "_static/fonts/EpSans-Bold.ttf" in archive1
    assert "_static/fonts/EpSans-Extra.woff2" not in archive1
    tokens1 = archive1["_static/doxtr-epub-tokens.css"].decode("utf-8")
    assert "EpSans-Regular.ttf" in tokens1
    assert "EpSans-Extra.woff2" not in tokens1

    # 2) Explicit user doxtr_epub_embed_fonts = False opts out cleanly
    src2 = tmp_path / "src_optout"
    out2 = tmp_path / "out_optout"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        f"""
from doxtr_theme_core import ColorPalette, FontSpec, ThemeSpec, register_brand_theme

project = "OptOut EPUB"
extensions = ["doxtr_epub_theme_core"]
epub_theme = "doxtr_epub_core"
epub_basename = "optout"
doxtr_theme_brand = "epub_auto_font_brand_2"
doxtr_epub_embed_fonts = False

register_brand_theme(
    ThemeSpec(
        name="epub_auto_font_brand_2",
        light=ColorPalette(primary="#183060", page="#FFFFFF"),
        fonts=FontSpec(
            css_body_stack="'EpSans', serif",
            registered_families={{
                "EpSans": {{"dir": {str(fdir)!r}, "upright": "EpSans-Regular.ttf"}}
            }},
        ),
    )
)
""",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("Opt Out\n=======\n\nBody.\n", encoding="utf-8")
    app2 = Sphinx(str(src2), str(src2), str(out2), str(tmp_path / "dt_optout"), buildername="epub")
    assert app2.config.doxtr_epub_embed_fonts is False
    app2.build()
    archive2 = _validate_epub_archive(out2 / "optout.epub")
    assert not any(n.startswith("_static/fonts/") for n in archive2)

    # 3) Explicit embed_fonts=True on a brand missing custom CSS fonts emits a warning
    src3 = tmp_path / "src_warn"
    out3 = tmp_path / "out_warn"
    src3.mkdir()
    (src3 / "conf.py").write_text(
        """
from doxtr_theme_core import ColorPalette, FontSpec, ThemeSpec, register_brand_theme

project = "Warn EPUB"
extensions = ["doxtr_epub_theme_core"]
epub_theme = "doxtr_epub_core"
epub_basename = "warn_epub"
doxtr_theme_brand = "epub_warn_font_brand"
doxtr_epub_embed_fonts = True

register_brand_theme(
    ThemeSpec(
        name="epub_warn_font_brand",
        light=ColorPalette(primary="#183060", page="#FFFFFF"),
        fonts=FontSpec(css_body_stack="'MissingEpubFont', serif"),
    )
)
""",
        encoding="utf-8",
    )
    (src3 / "index.rst").write_text("Warn EPUB\n=========\n\nBody.\n", encoding="utf-8")
    warn3 = StringIO()
    Sphinx(str(src3), str(src3), str(out3), str(tmp_path / "dt_warn"), buildername="epub", warning=warn3).build()
    assert "MissingEpubFont" in warn3.getvalue()


def test_title_page_cover_png_and_dual_dark_cover(tmp_path: Path) -> None:
    from io import BytesIO

    src = tmp_path / "tp_src"
    out = tmp_path / "tp_out"
    (src / "assets").mkdir(parents=True)
    Image.new("RGB", (1240, 1754), (250, 248, 252)).save(src / "assets" / "bg_light.png")
    Image.new("RGB", (1240, 1754), (17, 16, 21)).save(src / "assets" / "bg_dark.png")

    (src / "conf.py").write_text(
        """
project = "Title Page Book"
author = "Doxtr Team"
release = "1.2.3"
extensions = ["doxtr_epub_theme_core"]
epub_theme = "doxtr_epub_core"
epub_basename = "tp_book"
doxtr_color_scheme = "auto"
doxtr_title_page = {
    "light": {
        "background_image": "assets/bg_light.png",
        "page_color": "dd:primary",
        "color_opacity": "0.15",
        "subtitle": "EPUB Edition",
    },
    "dark": {
        "background_image": "assets/bg_dark.png",
        "page_color": "dd:primary",
        "color_opacity": "0.18",
        "subtitle": "EPUB Night Edition",
    },
}
""",
        encoding="utf-8",
    )
    (src / "index.rst").write_text("Home\n====\n\nWelcome.\n", encoding="utf-8")
    Sphinx(str(src), str(src), str(out), str(tmp_path / "tp_dt"), buildername="epub").build()

    arch = _validate_epub_archive(out / "tp_book.epub")
    assert "_static/doxtr-epub-cover.png" in arch
    assert "_static/doxtr-epub-cover-dark.png" in arch
    with Image.open(BytesIO(arch["_static/doxtr-epub-cover.png"])) as im:
        assert im.size == (1240, 1754)
    with Image.open(BytesIO(arch["_static/doxtr-epub-cover-dark.png"])) as im_d:
        assert im_d.size == (1240, 1754)

    cov_xhtml = arch["epub-cover.xhtml"].decode("utf-8")
    assert "doxtr-epub-cover.png" in cov_xhtml
    assert "doxtr-epub-cover-dark.png" in cov_xhtml
    assert "doxtr-img-light" in cov_xhtml
    assert "doxtr-img-dark" in cov_xhtml
    opf = arch["content.opf"].decode("utf-8")
    assert re.search(r'href="_static/doxtr-epub-cover\.png"[^>]*properties="cover-image"', opf)
    assert re.search(r'href="epub-cover\.xhtml"[^>]*properties="[^"]*\bsvg\b', opf)


def test_fullscreen_part_dividers_and_table_hints_and_link_strip(tmp_path: Path) -> None:
    from doxtr_epub_theme_core.postprocess import strip_external_absolute_stylesheets

    src = tmp_path / "part_src"
    out = tmp_path / "part_out"
    (src / "assets" / "parts").mkdir(parents=True)
    Image.new("RGB", (1240, 1754), (245, 247, 250)).save(src / "assets" / "parts" / "p1.png")
    Image.new("RGB", (1240, 1754), (20, 22, 32)).save(src / "assets" / "parts" / "p1_dark.png")
    Image.new("RGB", (1240, 1754), (245, 247, 250)).save(src / "assets" / "parts" / "p2.png")

    (src / "conf.py").write_text(
        """
project = "Parts & Tables Book"
author = "Doxtr"
extensions = ["doxtr_epub_theme_core"]
epub_theme = "doxtr_epub_core"
epub_basename = "parts_book"
doxtr_color_scheme = "auto"
doxtr_parts = {
    "light": {1: {"image": "assets/parts/p1.png"}, 2: {"image": "assets/parts/p2.png"}},
    "dark": {1: {"image": "assets/parts/p1_dark.png"}},
}
""",
        encoding="utf-8",
    )
    (src / "part1.rst").write_text(
        """
Doxtr Guide
===========

.. image:: assets/parts/p1.png
   :alt: Part 1 panda
   :class: dox-part-hero

Introductory paragraph for Part I.

.. list-table:: Data Table
   :header-rows: 1

   * - Column A
     - Column B
   * - Value 1
     - Value 2
""",
        encoding="utf-8",
    )
    (src / "part2.rst").write_text(
        """
Advanced Reference
==================

Configured via doxtr_parts only.
""",
        encoding="utf-8",
    )
    (src / "index.rst").write_text(
        """
Root
====

.. toctree::

   part1
   part2
""",
        encoding="utf-8",
    )

    Sphinx(str(src), str(src), str(out), str(tmp_path / "part_dt"), buildername="epub").build()
    arch = _validate_epub_archive(out / "parts_book.epub")

    p1_xhtml = arch["part1.xhtml"].decode("utf-8")
    assert "doxtr-epub-part-divider" in p1_xhtml
    assert "doxtr-epub-part-heading-sr" in p1_xhtml
    assert "PART I" in p1_xhtml
    assert "dox-part-hero" not in p1_xhtml
    assert "doxtr-img-light" in p1_xhtml
    assert "doxtr-img-dark" in p1_xhtml
    assert '<p class="doxtr-epub-table-hint">Tip: Tap or double-tap the table to view it full-screen.</p>' in p1_xhtml

    p2_xhtml = arch["part2.xhtml"].decode("utf-8")
    assert "doxtr-epub-part-divider" in p2_xhtml
    assert "PART II" in p2_xhtml
    assert "_images/p2.png" in arch

    opf = arch["content.opf"].decode("utf-8")
    assert re.search(r'href="part1\.xhtml"[^>]*properties="[^"]*\bsvg\b', opf)
    assert re.search(r'href="part2\.xhtml"[^>]*properties="[^"]*\bsvg\b', opf)

    core_css = arch["_static/doxtr-epub-core.css"].decode("utf-8")
    assert "-webkit-text-fill-color:" in core_css
    assert ".doxtr-tone-ok" in core_css
    for forbidden in ("light-dark(", "color-mix(", ":has("):
        assert forbidden not in core_css

    # Host-absolute stylesheet stripping helper
    sample_dir = tmp_path / "strip_dir"
    sample_dir.mkdir()
    sample_file = sample_dir / "page.xhtml"
    sample_file.write_text(
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<link rel="stylesheet" href="/opt/venv/all.min.css" />'
        '<link rel="stylesheet" href="_static/doxtr-epub-core.css" />'
        "</head><body><p>ok</p></body></html>",
        encoding="utf-8",
    )
    assert strip_external_absolute_stylesheets(sample_dir) == 1
    stripped = sample_file.read_text(encoding="utf-8")
    assert "/opt/venv/all.min.css" not in stripped
    assert "_static/doxtr-epub-core.css" in stripped
    ET.fromstring(stripped.encode("utf-8"))

    # Disabled hint + skipped layout tables (indextable / doto-calendar-grid)
    from doxtr_epub_theme_core.postprocess import inject_epub_table_hints

    hint_dir = tmp_path / "hint_dir"
    hint_dir.mkdir()
    cal_file = hint_dir / "cal.xhtml"
    cal_html = (
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
        '<table class="indextable"><tr><td>idx</td></tr></table>'
        '<table class="doto-calendar-grid"><tr><td>cal</td></tr></table>'
        '<table class="docutils"><tr><td>data</td></tr></table>'
        "</body></html>"
    )
    cal_file.write_text(cal_html, encoding="utf-8")
    assert inject_epub_table_hints(SimpleNamespace(config=SimpleNamespace(doxtr_epub_table_hint="")), hint_dir) == 0
    assert inject_epub_table_hints(
        SimpleNamespace(config=SimpleNamespace(doxtr_epub_table_hint="Tap table to zoom")),
        hint_dir,
    ) == 1
    hinted_txt = cal_file.read_text(encoding="utf-8")
    assert hinted_txt.count("doxtr-epub-table-hint") == 1
    assert '<table class="docutils"><tr><td>data</td></tr></table>\n<p class="doxtr-epub-table-hint">Tap table to zoom</p>' in hinted_txt


def test_epub_core_inline_verbatim_single_box_not_span_pre(tmp_path: Path) -> None:
    core_css = (
        Path(__file__).resolve().parent.parent
        / "doxtr_epub_theme_core"
        / "static"
        / "doxtr-epub-core.css"
    ).read_text(encoding="utf-8")
    assert "code.literal, span.pre" not in core_css
    assert re.search(
        r"span\.pre,\s*code\s+span\.pre,\s*code\.literal\s+span\.pre\s*\{[^}]*border:\s*none[^}]*padding:\s*0",
        core_css,
        re.S,
    )
    assert re.search(r"code\.literal,\s*:not\(pre\)\s*>\s*code\s*\{", core_css)
    assert re.search(r'body\.doxtr-scheme-dark\s+code\.literal', core_css)
    assert re.search(r'__ibooks_internal_theme\*="Night"\]\s+body\.doxtr-scheme-auto\s+code\.literal', core_css)
    for forbidden in ("light-dark(", "color-mix(", ":has("):
        assert forbidden not in core_css
