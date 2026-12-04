"""Multi-layout 16:9 PowerPoint (.pptx) builder for Instant Slide AI v2."""

from __future__ import annotations

import io
import logging
from typing import Callable, Optional

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from schemas import ColumnItem, PresentationSpec, SlideSpec, ThemeColor
from visuals import render_chart_png, render_svg_png

logger = logging.getLogger(__name__)

SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)
FONT_NAME = "Meiryo UI"


def hex_to_rgb(hex_color: str) -> RGBColor:
    """Convert #RRGGBB string to python-pptx RGBColor."""
    h = hex_color.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def blend_with_white(hex_color: str, white_ratio: float = 0.88) -> RGBColor:
    """Blend a HEX color with white to create a soft tint."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    nr = int(round(r * (1 - white_ratio) + 255 * white_ratio))
    ng = int(round(g * (1 - white_ratio) + 255 * white_ratio))
    nb = int(round(b * (1 - white_ratio) + 255 * white_ratio))
    return RGBColor(nr, ng, nb)


def is_dark_color(hex_color: str) -> bool:
    """Return True if the color is perceptually dark."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return luminance < 0.55


def _set_slide_background(slide, color: RGBColor) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def _style_paragraph(
    p,
    text: str,
    font_size: int,
    color: RGBColor,
    bold: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    space_after: int = 6,
) -> None:
    p.text = text
    p.alignment = align
    p.space_after = Pt(space_after)
    for run in p.runs:
        run.font.name = FONT_NAME
        run.font.size = Pt(font_size)
        run.font.bold = bold
        run.font.color.rgb = color


def _add_rounded_card(
    slide,
    left,
    top,
    width,
    height,
    fill_color: RGBColor,
    border_color: Optional[RGBColor] = None,
    border_pt: float = 1.0,
    radius: float = 0.06,
):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    shape.adjustments[0] = radius
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if border_color is not None:
        shape.line.color.rgb = border_color
        shape.line.width = Pt(border_pt)
    else:
        shape.line.fill.background()
    return shape


def _add_rect(
    slide,
    left,
    top,
    width,
    height,
    fill_color: RGBColor,
):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.fill.background()
    return shape


def _add_header_and_footer(
    slide,
    title: str,
    theme: ThemeColor,
    slide_index: int,
    total_slides: int,
) -> None:
    """Draw standard top accent bar, header title, divider, and slide number."""
    primary = hex_to_rgb(theme.primary_hex)
    accent = hex_to_rgb(theme.accent_hex)
    text_rgb = hex_to_rgb(theme.text_hex)
    subtle_line = blend_with_white(theme.text_hex, 0.82)

    # Top thin primary bar
    _add_rect(slide, Inches(0), Inches(0), SLIDE_WIDTH, Inches(0.10), primary)

    # Left vertical accent pill next to title
    _add_rect(slide, Inches(0.6), Inches(0.38), Inches(0.10), Inches(0.62), accent)

    # Slide title
    title_box = slide.shapes.add_textbox(Inches(0.85), Inches(0.32), Inches(11.8), Inches(0.75))
    tf = title_box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    _style_paragraph(tf.paragraphs[0], title, font_size=26, color=primary, bold=True, space_after=0)

    # Subtle divider line
    _add_rect(slide, Inches(0.6), Inches(1.16), Inches(12.13), Inches(0.02), subtle_line)

    # Footer slide number
    footer_box = slide.shapes.add_textbox(Inches(11.5), Inches(7.02), Inches(1.3), Inches(0.35))
    ftf = footer_box.text_frame
    _style_paragraph(
        ftf.paragraphs[0],
        f"{slide_index} / {total_slides}",
        font_size=10,
        color=blend_with_white(theme.text_hex, 0.45),
        align=PP_ALIGN.RIGHT,
        space_after=0,
    )


def _add_picture_fit(
    slide,
    img_buf: io.BytesIO,
    box_left,
    box_top,
    box_width,
    box_height,
) -> None:
    """Insert an image into a bounding box while preserving aspect ratio, centered."""
    img_buf.seek(0)
    with Image.open(img_buf) as im:
        img_w, img_h = im.size

    if img_w <= 0 or img_h <= 0:
        return

    img_ratio = img_w / img_h
    box_ratio = box_width / box_height

    if img_ratio > box_ratio:
        target_w = box_width
        target_h = int(box_width / img_ratio)
    else:
        target_h = box_height
        target_w = int(box_height * img_ratio)

    left = int(box_left + (box_width - target_w) / 2)
    top = int(box_top + (box_height - target_h) / 2)

    img_buf.seek(0)
    slide.shapes.add_picture(img_buf, left, top, width=target_w, height=target_h)


def _render_cover(slide, spec: SlideSpec, theme: ThemeColor) -> None:
    """Render the cover slide with bold primary panel and accent geometry."""
    primary = hex_to_rgb(theme.primary_hex)
    accent = hex_to_rgb(theme.accent_hex)
    on_primary = RGBColor(255, 255, 255) if is_dark_color(theme.primary_hex) else hex_to_rgb(theme.text_hex)
    sub_on_primary = (
        blend_with_white(theme.primary_hex, 0.82)
        if is_dark_color(theme.primary_hex)
        else hex_to_rgb(theme.text_hex)
    )

    _set_slide_background(slide, primary)

    # Decorative right side geometric blocks
    _add_rect(slide, Inches(10.55), Inches(0), Inches(2.783), SLIDE_HEIGHT, blend_with_white(theme.primary_hex, 0.12))
    _add_rect(slide, Inches(10.35), Inches(0), Inches(0.22), SLIDE_HEIGHT, accent)

    # Soft decorative circle on right panel
    deco_circle = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(10.95), Inches(4.6), Inches(3.2), Inches(3.2))
    deco_circle.fill.solid()
    deco_circle.fill.fore_color.rgb = accent
    deco_circle.line.fill.background()

    # Accent pill above title
    _add_rect(slide, Inches(1.0), Inches(2.15), Inches(1.8), Inches(0.10), accent)

    # Main Title
    title_box = slide.shapes.add_textbox(Inches(1.0), Inches(2.45), Inches(8.8), Inches(2.1))
    tf = title_box.text_frame
    tf.word_wrap = True
    _style_paragraph(tf.paragraphs[0], spec.title, font_size=40, color=on_primary, bold=True, space_after=12)

    # Subtitle
    if spec.subtitle:
        sub_box = slide.shapes.add_textbox(Inches(1.0), Inches(4.55), Inches(8.8), Inches(1.3))
        stf = sub_box.text_frame
        stf.word_wrap = True
        _style_paragraph(stf.paragraphs[0], spec.subtitle, font_size=20, color=sub_on_primary, bold=False, space_after=0)


def _render_two_column(
    slide,
    spec: SlideSpec,
    theme: ThemeColor,
    slide_index: int,
    total_slides: int,
) -> None:
    """Render a 2-column comparison slide."""
    _set_slide_background(slide, hex_to_rgb(theme.bg_hex))
    _add_header_and_footer(slide, spec.title, theme, slide_index, total_slides)

    columns = list(spec.columns[:2])
    if len(columns) < 2:
        # Fallback: split bullets into two columns
        mid = max(1, (len(spec.bullets) + 1) // 2)
        if not columns:
            columns = [
                ColumnItem(heading="ポイント 1", points=spec.bullets[:mid]),
                ColumnItem(heading="ポイント 2", points=spec.bullets[mid:]),
            ]
        elif len(columns) == 1:
            columns.append(ColumnItem(heading="補足", points=spec.bullets))

    primary = hex_to_rgb(theme.primary_hex)
    accent = hex_to_rgb(theme.accent_hex)
    text_rgb = hex_to_rgb(theme.text_hex)
    border_rgb = blend_with_white(theme.text_hex, 0.82)
    header_colors = [primary, accent]

    card_w = Inches(5.85)
    card_h = Inches(5.25)
    card_top = Inches(1.50)
    lefts = [Inches(0.60), Inches(6.88)]

    for idx, col in enumerate(columns):
        left = lefts[idx]
        hdr_color = header_colors[idx % 2]
        hdr_text_color = RGBColor(255, 255, 255)

        # Card body
        _add_rounded_card(
            slide,
            left,
            card_top,
            card_w,
            card_h,
            fill_color=RGBColor(255, 255, 255),
            border_color=border_rgb,
            border_pt=1.0,
            radius=0.05,
        )

        # Card header bar
        hdr = _add_rounded_card(
            slide,
            left + Inches(0.25),
            card_top + Inches(0.25),
            card_w - Inches(0.50),
            Inches(0.70),
            fill_color=hdr_color,
            border_color=None,
            radius=0.14,
        )
        htf = hdr.text_frame
        htf.word_wrap = True
        htf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _style_paragraph(
            htf.paragraphs[0],
            col.heading,
            font_size=19,
            color=hdr_text_color,
            bold=True,
            align=PP_ALIGN.CENTER,
            space_after=0,
        )

        # Bullet points
        body_box = slide.shapes.add_textbox(
            left + Inches(0.35),
            card_top + Inches(1.18),
            card_w - Inches(0.70),
            card_h - Inches(1.40),
        )
        btf = body_box.text_frame
        btf.word_wrap = True
        points = col.points or ["（内容なし）"]
        for p_idx, point in enumerate(points):
            p = btf.paragraphs[0] if p_idx == 0 else btf.add_paragraph()
            _style_paragraph(p, f"●  {point}", font_size=16, color=text_rgb, space_after=14)


def _render_cards(
    slide,
    spec: SlideSpec,
    theme: ThemeColor,
    slide_index: int,
    total_slides: int,
) -> None:
    """Render 3 cards side-by-side or 4 cards in a clean 2x2 grid."""
    _set_slide_background(slide, hex_to_rgb(theme.bg_hex))
    _add_header_and_footer(slide, spec.title, theme, slide_index, total_slides)

    cards = list(spec.columns[:4])
    if not cards and spec.bullets:
        cards = [
            ColumnItem(heading=f"ポイント {i + 1}", points=[b])
            for i, b in enumerate(spec.bullets[:4])
        ]
    if not cards:
        return

    primary = hex_to_rgb(theme.primary_hex)
    accent = hex_to_rgb(theme.accent_hex)
    text_rgb = hex_to_rgb(theme.text_hex)
    border_rgb = blend_with_white(theme.text_hex, 0.82)

    count = len(cards)
    if count <= 3:
        gap = Inches(0.35)
        total_w = Inches(12.13)
        card_w = int((total_w - gap * (count - 1)) / count)
        card_h = Inches(5.15)
        card_top = Inches(1.55)
        positions = [
            (int(Inches(0.60) + i * (card_w + gap)), int(card_top), card_w, int(card_h))
            for i in range(count)
        ]
        body_font_size = 15
    else:
        # 2x2 grid for 4 cards
        card_w = Inches(5.88)
        card_h = Inches(2.50)
        gap_x = Inches(0.37)
        gap_y = Inches(0.32)
        start_x = Inches(0.60)
        start_y = Inches(1.48)
        positions = []
        for i in range(4):
            row = i // 2
            col = i % 2
            positions.append(
                (
                    int(start_x + col * (card_w + gap_x)),
                    int(start_y + row * (card_h + gap_y)),
                    int(card_w),
                    int(card_h),
                )
            )
        body_font_size = 14

    for idx, (card, (left, top, width, height)) in enumerate(zip(cards, positions)):
        badge_color = primary if idx % 2 == 0 else accent

        _add_rounded_card(
            slide,
            left,
            top,
            width,
            height,
            fill_color=RGBColor(255, 255, 255),
            border_color=border_rgb,
            border_pt=1.0,
            radius=0.06,
        )

        # Top colored accent strip inside card
        _add_rect(
            slide,
            left + Inches(0.22),
            top + Inches(0.18),
            width - Inches(0.44),
            Inches(0.07),
            badge_color,
        )

        # Number badge
        badge = _add_rounded_card(
            slide,
            left + Inches(0.22),
            top + Inches(0.38),
            Inches(0.55),
            Inches(0.42),
            fill_color=badge_color,
            border_color=None,
            radius=0.22,
        )
        btf = badge.text_frame
        btf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _style_paragraph(
            btf.paragraphs[0],
            f"{idx + 1:02d}",
            font_size=13,
            color=RGBColor(255, 255, 255),
            bold=True,
            align=PP_ALIGN.CENTER,
            space_after=0,
        )

        # Card heading
        hdr_box = slide.shapes.add_textbox(
            left + Inches(0.88),
            top + Inches(0.34),
            width - Inches(1.10),
            Inches(0.52),
        )
        htf = hdr_box.text_frame
        htf.word_wrap = True
        htf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _style_paragraph(htf.paragraphs[0], card.heading, font_size=17, color=primary, bold=True, space_after=0)

        # Card points
        pts_box = slide.shapes.add_textbox(
            left + Inches(0.26),
            top + Inches(0.96),
            width - Inches(0.52),
            height - Inches(1.10),
        )
        ptf = pts_box.text_frame
        ptf.word_wrap = True
        for p_idx, pt_text in enumerate(card.points):
            p = ptf.paragraphs[0] if p_idx == 0 else ptf.add_paragraph()
            _style_paragraph(p, f"・{pt_text}", font_size=body_font_size, color=text_rgb, space_after=8)


def _render_content_visual(
    slide,
    spec: SlideSpec,
    theme: ThemeColor,
    slide_index: int,
    total_slides: int,
    warnings_out: Optional[list[str]] = None,
) -> None:
    """Render left bullets + right chart or SVG visual (graceful fallback to text-only)."""
    _set_slide_background(slide, hex_to_rgb(theme.bg_hex))
    _add_header_and_footer(slide, spec.title, theme, slide_index, total_slides)

    visual_buf: Optional[io.BytesIO] = None
    if spec.chart_data is not None:
        visual_buf = render_chart_png(spec.chart_data, theme)
        if visual_buf is None and warnings_out is not None:
            warnings_out.append(f"スライド {slide_index}「{spec.title}」のグラフ描画をスキップしました。")
    elif spec.svg_code:
        visual_buf = render_svg_png(spec.svg_code)
        if visual_buf is None and warnings_out is not None:
            warnings_out.append(f"スライド {slide_index}「{spec.title}」のSVG図解変換をスキップしました。")

    primary = hex_to_rgb(theme.primary_hex)
    accent = hex_to_rgb(theme.accent_hex)
    text_rgb = hex_to_rgb(theme.text_hex)
    border_rgb = blend_with_white(theme.text_hex, 0.82)

    bullets = list(spec.bullets)
    if not bullets and spec.columns:
        for col in spec.columns:
            bullets.append(col.heading)
            bullets.extend(col.points[:1])

    if visual_buf is not None:
        # Left text card (5.6 in) + Right visual card (6.2 in)
        left_w = Inches(5.55)
        right_left = Inches(6.48)
        right_w = Inches(6.25)
    else:
        # Graceful text-only full-width layout
        left_w = Inches(12.13)
        right_left = None
        right_w = None

    panel_top = Inches(1.50)
    panel_h = Inches(5.25)

    # Left content panel
    _add_rounded_card(
        slide,
        Inches(0.60),
        panel_top,
        left_w,
        panel_h,
        fill_color=RGBColor(255, 255, 255),
        border_color=border_rgb,
        border_pt=1.0,
        radius=0.05,
    )

    if spec.subtitle:
        sub_box = slide.shapes.add_textbox(
            Inches(0.92),
            panel_top + Inches(0.28),
            left_w - Inches(0.64),
            Inches(0.55),
        )
        stf = sub_box.text_frame
        stf.word_wrap = True
        _style_paragraph(stf.paragraphs[0], spec.subtitle, font_size=17, color=accent, bold=True, space_after=0)
        bullets_top = panel_top + Inches(0.92)
        bullets_h = panel_h - Inches(1.15)
    else:
        bullets_top = panel_top + Inches(0.40)
        bullets_h = panel_h - Inches(0.70)

    body_box = slide.shapes.add_textbox(Inches(0.92), bullets_top, left_w - Inches(0.64), bullets_h)
    btf = body_box.text_frame
    btf.word_wrap = True
    for idx, bullet in enumerate(bullets or ["（本文なし）"]):
        p = btf.paragraphs[0] if idx == 0 else btf.add_paragraph()
        _style_paragraph(p, f"▸  {bullet}", font_size=17, color=text_rgb, space_after=16)

    # Right visual panel
    if visual_buf is not None and right_left is not None and right_w is not None:
        _add_rounded_card(
            slide,
            right_left,
            panel_top,
            right_w,
            panel_h,
            fill_color=RGBColor(255, 255, 255),
            border_color=border_rgb,
            border_pt=1.0,
            radius=0.05,
        )
        _add_picture_fit(
            slide,
            visual_buf,
            right_left + Inches(0.25),
            panel_top + Inches(0.25),
            right_w - Inches(0.50),
            panel_h - Inches(0.50),
        )


def _render_highlight(
    slide,
    spec: SlideSpec,
    theme: ThemeColor,
    slide_index: int,
    total_slides: int,
) -> None:
    """Render an impactful highlight/takeaway slide."""
    _set_slide_background(slide, hex_to_rgb(theme.bg_hex))
    _add_header_and_footer(slide, spec.title, theme, slide_index, total_slides)

    primary = hex_to_rgb(theme.primary_hex)
    accent = hex_to_rgb(theme.accent_hex)
    text_rgb = hex_to_rgb(theme.text_hex)
    on_primary = RGBColor(255, 255, 255) if is_dark_color(theme.primary_hex) else text_rgb

    hero_text = spec.subtitle or spec.title
    has_bullets = bool(spec.bullets)

    # Central hero banner card
    hero_top = Inches(1.65) if has_bullets else Inches(2.20)
    hero_h = Inches(2.35) if has_bullets else Inches(3.20)

    _add_rounded_card(
        slide,
        Inches(0.90),
        hero_top,
        Inches(11.53),
        hero_h,
        fill_color=primary,
        border_color=None,
        radius=0.08,
    )
    # Left accent bar inside hero card
    _add_rect(slide, Inches(0.90), hero_top + Inches(0.35), Inches(0.16), hero_h - Inches(0.70), accent)

    hero_box = slide.shapes.add_textbox(
        Inches(1.45),
        hero_top + Inches(0.25),
        Inches(10.50),
        hero_h - Inches(0.50),
    )
    htf = hero_box.text_frame
    htf.word_wrap = True
    htf.vertical_anchor = MSO_ANCHOR.MIDDLE
    _style_paragraph(
        htf.paragraphs[0],
        hero_text,
        font_size=28,
        color=on_primary,
        bold=True,
        align=PP_ALIGN.CENTER,
        space_after=0,
    )

    # Supporting takeaway chips below hero banner
    if has_bullets:
        bullets = spec.bullets[:3]
        gap = Inches(0.32)
        total_w = Inches(11.53)
        chip_w = int((total_w - gap * (len(bullets) - 1)) / len(bullets))
        chip_top = Inches(4.35)
        chip_h = Inches(2.15)
        border_rgb = blend_with_white(theme.text_hex, 0.80)

        for idx, bullet in enumerate(bullets):
            left = int(Inches(0.90) + idx * (chip_w + gap))
            _add_rounded_card(
                slide,
                left,
                chip_top,
                chip_w,
                chip_h,
                fill_color=RGBColor(255, 255, 255),
                border_color=border_rgb,
                border_pt=1.0,
                radius=0.08,
            )
            _add_rect(slide, left + Inches(0.25), chip_top + Inches(0.20), Inches(0.90), Inches(0.08), accent)

            tb = slide.shapes.add_textbox(
                left + Inches(0.25),
                chip_top + Inches(0.42),
                chip_w - Inches(0.50),
                chip_h - Inches(0.60),
            )
            tf = tb.text_frame
            tf.word_wrap = True
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            _style_paragraph(tf.paragraphs[0], bullet, font_size=15, color=text_rgb, bold=False, space_after=0)


def build_pptx(
    spec: PresentationSpec,
    status_callback: Optional[Callable[[str], None]] = None,
    warnings_out: Optional[list[str]] = None,
) -> io.BytesIO:
    """Build a 16:9 PowerPoint presentation in memory from a PresentationSpec."""
    prs = Presentation()
    prs.slide_width = SLIDE_WIDTH
    prs.slide_height = SLIDE_HEIGHT
    blank_layout = prs.slide_layouts[6]

    total_slides = len(spec.slides)
    theme = spec.theme_color

    for idx, slide_spec in enumerate(spec.slides, start=1):
        msg = f"スライドを組み立て中... ({idx}/{total_slides}: {slide_spec.layout_type})"
        logger.info(msg)
        if status_callback:
            status_callback(msg)

        slide = prs.slides.add_slide(blank_layout)

        if slide_spec.layout_type == "cover":
            _render_cover(slide, slide_spec, theme)
        elif slide_spec.layout_type == "two_column":
            _render_two_column(slide, slide_spec, theme, idx, total_slides)
        elif slide_spec.layout_type == "cards":
            _render_cards(slide, slide_spec, theme, idx, total_slides)
        elif slide_spec.layout_type == "content_visual":
            _render_content_visual(slide, slide_spec, theme, idx, total_slides, warnings_out=warnings_out)
        elif slide_spec.layout_type == "highlight":
            _render_highlight(slide, slide_spec, theme, idx, total_slides)
        else:
            # Fallback to content_visual for unknown layout
            _render_content_visual(slide, slide_spec, theme, idx, total_slides, warnings_out=warnings_out)

    output = io.BytesIO()
    prs.save(output)
    output.seek(0)
    logger.info("PPTX assembly completed (%d slides, %d bytes).", total_slides, output.getbuffer().nbytes)
    return output

