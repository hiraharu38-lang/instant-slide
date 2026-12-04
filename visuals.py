"""Visual generation utilities: Matplotlib charts and sanitized SVG-to-PNG rendering."""

from __future__ import annotations

import colorsys
import io
import logging
import re
from typing import Optional

import matplotlib

matplotlib.use("Agg")

import matplotlib.font_manager as fm  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import resvg_py  # noqa: E402

from schemas import ChartData, ThemeColor  # noqa: E402

logger = logging.getLogger(__name__)

# Preferred Japanese-capable fonts across Windows, macOS, and Linux
_JP_FONT_CANDIDATES = [
    "Meiryo",
    "Yu Gothic",
    "MS Gothic",
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "IPAexGothic",
    "IPAGothic",
    "Noto Sans CJK JP",
    "Noto Sans JP",
    "TakaoGothic",
]

_FONT_CONFIGURED = False


def _configure_japanese_font() -> None:
    """Configure Matplotlib to use an available Japanese font with safe fallback."""
    global _FONT_CONFIGURED
    if _FONT_CONFIGURED:
        return

    available_fonts = {f.name for f in fm.fontManager.ttflist}
    selected = [name for name in _JP_FONT_CANDIDATES if name in available_fonts]
    selected.append("DejaVu Sans")

    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = selected
    plt.rcParams["axes.unicode_minus"] = False
    logger.info("Matplotlib font priority configured: %s", selected[:3])
    _FONT_CONFIGURED = True


def _hex_to_rgb_norm(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def _rgb_norm_to_hex(r: float, g: float, b: float) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(round(r * 255)))),
        max(0, min(255, int(round(g * 255)))),
        max(0, min(255, int(round(b * 255)))),
    )


def _generate_palette(theme: ThemeColor, count: int) -> list[str]:
    """Generate a harmonious color palette derived from primary and accent colors."""
    base = [theme.primary_hex, theme.accent_hex]
    if count <= len(base):
        return base[:count]

    pr, pg, pb = _hex_to_rgb_norm(theme.primary_hex)
    ph, pl, ps = colorsys.rgb_to_hls(pr, pg, pb)
    ar, ag, ab = _hex_to_rgb_norm(theme.accent_hex)
    ah, al, a_s = colorsys.rgb_to_hls(ar, ag, ab)

    palette = list(base)
    step_idx = 0
    while len(palette) < count:
        if step_idx % 2 == 0:
            new_l = max(0.25, min(0.78, pl + 0.14 * ((step_idx // 2) + 1) * (1 if pl < 0.5 else -1)))
            new_h = (ph + 0.08 * ((step_idx // 2) + 1)) % 1.0
            r, g, b = colorsys.hls_to_rgb(new_h, new_l, max(0.3, ps * 0.85))
        else:
            new_l = max(0.25, min(0.78, al + 0.14 * ((step_idx // 2) + 1) * (1 if al < 0.5 else -1)))
            new_h = (ah - 0.08 * ((step_idx // 2) + 1)) % 1.0
            r, g, b = colorsys.hls_to_rgb(new_h, new_l, max(0.3, a_s * 0.85))
        palette.append(_rgb_norm_to_hex(r, g, b))
        step_idx += 1

    return palette[:count]


def _format_value(val: float, unit: str) -> str:
    if float(val).is_integer():
        num_str = f"{int(val):,}"
    else:
        num_str = f"{val:,.1f}"
    return f"{num_str}{unit}" if unit else num_str


def render_chart_png(
    chart_data: ChartData,
    theme: ThemeColor,
    dpi: int = 200,
) -> Optional[io.BytesIO]:
    """Render a transparent PNG chart in memory using Matplotlib."""
    _configure_japanese_font()

    n = min(len(chart_data.labels), len(chart_data.values))
    if n == 0:
        logger.warning("ChartData has no valid labels/values; skipping chart rendering.")
        return None

    labels = chart_data.labels[:n]
    values = chart_data.values[:n]
    unit = chart_data.unit or ""

    fig = None
    try:
        fig, ax = plt.subplots(figsize=(6.0, 4.3), dpi=dpi)
        fig.patch.set_alpha(0.0)
        ax.patch.set_alpha(0.0)

        text_color = theme.text_hex
        primary = theme.primary_hex
        accent = theme.accent_hex

        if chart_data.chart_type == "bar":
            max_val = max(values)
            colors = [accent if v == max_val else primary for v in values]
            x_pos = range(n)
            bars = ax.bar(x_pos, values, color=colors, width=0.58, edgecolor="none", zorder=3)
            ax.set_xticks(list(x_pos))
            ax.set_xticklabels(labels, fontsize=10, color=text_color)
            ax.tick_params(axis="y", colors=text_color, labelsize=9.5)
            ax.yaxis.grid(True, linestyle="--", alpha=0.35, color=text_color, zorder=0)
            ax.set_axisbelow(True)
            for spine in ("top", "right"):
                ax.spines[spine].set_visible(False)
            for spine in ("left", "bottom"):
                ax.spines[spine].set_color(text_color)
                ax.spines[spine].set_alpha(0.35)

            y_max = max(values) if max(values) > 0 else 1
            ax.set_ylim(min(0, min(values) * 1.15), y_max * 1.18)
            for bar, val in zip(bars, values):
                ax.text(
                    bar.get_x() + bar.get_width() / 2.0,
                    bar.get_height() + y_max * 0.025,
                    _format_value(val, unit),
                    ha="center",
                    va="bottom",
                    fontsize=9.5,
                    fontweight="bold",
                    color=text_color,
                )
            if unit:
                ax.set_ylabel(unit, fontsize=9.5, color=text_color)

        elif chart_data.chart_type == "line":
            x_pos = list(range(n))
            ax.plot(
                x_pos,
                values,
                color=primary,
                linewidth=2.8,
                marker="o",
                markersize=7.5,
                markerfacecolor=accent,
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.5,
                zorder=4,
            )
            ax.fill_between(x_pos, values, min(0, min(values)), color=primary, alpha=0.12, zorder=2)
            ax.set_xticks(x_pos)
            ax.set_xticklabels(labels, fontsize=10, color=text_color)
            ax.tick_params(axis="y", colors=text_color, labelsize=9.5)
            ax.yaxis.grid(True, linestyle="--", alpha=0.35, color=text_color, zorder=0)
            ax.set_axisbelow(True)
            for spine in ("top", "right"):
                ax.spines[spine].set_visible(False)
            for spine in ("left", "bottom"):
                ax.spines[spine].set_color(text_color)
                ax.spines[spine].set_alpha(0.35)

            val_range = (max(values) - min(values)) or max(abs(max(values)), 1)
            ax.set_ylim(min(values) - val_range * 0.15, max(values) + val_range * 0.22)
            for x, val in zip(x_pos, values):
                ax.annotate(
                    _format_value(val, unit),
                    (x, val),
                    textcoords="offset points",
                    xytext=(0, 9),
                    ha="center",
                    fontsize=9.5,
                    fontweight="bold",
                    color=text_color,
                )
            if unit:
                ax.set_ylabel(unit, fontsize=9.5, color=text_color)

        elif chart_data.chart_type == "pie":
            positive_pairs = [(lbl, v) for lbl, v in zip(labels, values) if v > 0]
            if not positive_pairs:
                logger.warning("Pie chart has no positive values; skipping.")
                return None
            p_labels, p_values = zip(*positive_pairs)
            palette = _generate_palette(theme, len(p_values))
            wedges, texts, autotexts = ax.pie(
                p_values,
                labels=p_labels,
                colors=palette,
                autopct="%1.1f%%",
                startangle=90,
                counterclock=False,
                pctdistance=0.72,
                wedgeprops={"edgecolor": "#FFFFFF", "linewidth": 2.0, "width": 0.58},
                textprops={"color": text_color, "fontsize": 10},
            )
            for autotext in autotexts:
                autotext.set_color("#FFFFFF")
                autotext.set_fontweight("bold")
                autotext.set_fontsize(9)
            ax.axis("equal")

        ax.set_title(
            chart_data.title,
            fontsize=13,
            fontweight="bold",
            color=text_color,
            pad=14,
        )

        # Rotate x labels slightly if many or long labels
        if chart_data.chart_type in ("bar", "line") and (
            n >= 5 or any(len(lbl) >= 7 for lbl in labels)
        ):
            plt.setp(ax.get_xticklabels(), rotation=20, ha="right")

        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, transparent=True)
        buf.seek(0)
        return buf

    except Exception as exc:
        logger.warning("Failed to render Matplotlib chart '%s': %s", chart_data.title, exc)
        return None
    finally:
        if fig is not None:
            plt.close(fig)


# --- SVG sanitization & PNG conversion ---

_DOCTYPE_ENTITY_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)[^>]*>", re.IGNORECASE | re.DOTALL)
_SCRIPT_TAG_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_IMAGE_TAG_RE = re.compile(r"<image\b[^>]*?(?:/>|>.*?</image>)", re.IGNORECASE | re.DOTALL)
_EXTERNAL_HREF_RE = re.compile(
    r"""\s(?:xlink:)?href\s*=\s*["']\s*(?:https?:|file:|ftp:|//|data:)[^"']*["']""",
    re.IGNORECASE,
)
_EXTERNAL_URL_RE = re.compile(
    r"""url\(\s*["']?\s*(?:https?:|file:|ftp:|//)[^)]*\)""",
    re.IGNORECASE,
)
_EVENT_HANDLER_RE = re.compile(r"""\son[a-z]+\s*=\s*["'][^"']*["']""", re.IGNORECASE)
_SVG_EXTRACT_RE = re.compile(r"<svg\b[^>]*>.*</svg>", re.IGNORECASE | re.DOTALL)


def sanitize_svg(svg_code: str) -> str:
    """Sanitize SVG string by removing external references, scripts, and DTD/entities."""
    if not svg_code or not isinstance(svg_code, str):
        return ""

    cleaned = svg_code.strip()
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:svg|xml)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    # Remove DTD/XXE declarations and dangerous tags/attributes
    cleaned = _DOCTYPE_ENTITY_RE.sub("", cleaned)
    cleaned = _SCRIPT_TAG_RE.sub("", cleaned)
    cleaned = _IMAGE_TAG_RE.sub("", cleaned)
    cleaned = _EXTERNAL_HREF_RE.sub("", cleaned)
    cleaned = _EXTERNAL_URL_RE.sub("none", cleaned)
    cleaned = _EVENT_HANDLER_RE.sub("", cleaned)

    match = _SVG_EXTRACT_RE.search(cleaned)
    if not match:
        return ""
    cleaned = match.group(0)

    # Ensure SVG namespace is present
    if "xmlns=" not in cleaned[:200]:
        cleaned = cleaned.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)

    return cleaned


def render_svg_png(svg_code: str, width: int = 800) -> Optional[io.BytesIO]:
    """Sanitize an SVG string and render it to a transparent PNG in memory.

    Returns None without raising if the SVG is invalid or fails to render.
    """
    try:
        sanitized = sanitize_svg(svg_code)
        if not sanitized:
            logger.warning("SVG sanitization produced empty content; skipping SVG rendering.")
            return None

        png_bytes = resvg_py.svg_to_bytes(svg_string=sanitized, width=width)
        if not png_bytes:
            logger.warning("resvg_py returned empty PNG bytes; skipping SVG rendering.")
            return None

        buf = io.BytesIO(png_bytes)
        buf.seek(0)
        return buf
    except Exception as exc:
        logger.warning("Failed to convert SVG to PNG (skipping image): %s", exc)
        return None

