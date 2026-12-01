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
from doxtr_epub_theme_core.images import process_epub_theme_images
from doxtr_epub_theme_core.tokens import (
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
    assert __version__ == "0.3.0"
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
        assert "_static/doxtr-epub-cover.svg" in archive
        assert "epub-cover.xhtml" in archive
        assert "_static/doxtr-core.js" not in archive
        assert "_static/doxtr-core.css" not in archive

        opf = archive["content.opf"].decode("utf-8")
        assert "doxtr-epub-tokens.css" in opf
        assert "doxtr-epub-core.css" in opf
        assert "doxtr-epub-cover.svg" in opf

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
