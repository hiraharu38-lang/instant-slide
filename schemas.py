"""Pydantic schemas for Instant Slide AI v2 structured output."""

from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _normalize_hex(value: str, fallback: str) -> str:
    """Normalize a hex color string to #RRGGBB format."""
    if not isinstance(value, str):
        return fallback
    cleaned = value.strip()
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    if len(cleaned) == 4 and all(c in "0123456789abcdefABCDEF" for c in cleaned[1:]):
        cleaned = "#" + "".join(c * 2 for c in cleaned[1:])
    if HEX_COLOR_RE.match(cleaned):
        return cleaned.upper()
    return fallback


class ThemeColor(BaseModel):
    """Color palette for the entire presentation."""

    primary_hex: str = Field(
        default="#1E3A5F",
        description="メインカラー（HEX形式、例: #1E3A5F）。ヘッダー帯・見出し・グラフ主色に使用。",
    )
    accent_hex: str = Field(
        default="#E07A5F",
        description="アクセントカラー（HEX形式、例: #E07A5F）。強調ライン・バッジ・ハイライトに使用。",
    )
    bg_hex: str = Field(
        default="#F8FAFC",
        description="スライド背景色（HEX形式、例: #F8FAFC）。可読性の高い明るい色を推奨。",
    )
    text_hex: str = Field(
        default="#1E293B",
        description="本文テキスト色（HEX形式、例: #1E293B）。背景色と十分なコントラストがある色。",
    )

    @field_validator("primary_hex", mode="before")
    @classmethod
    def validate_primary(cls, v: str) -> str:
        return _normalize_hex(v, "#1E3A5F")

    @field_validator("accent_hex", mode="before")
    @classmethod
    def validate_accent(cls, v: str) -> str:
        return _normalize_hex(v, "#E07A5F")

    @field_validator("bg_hex", mode="before")
    @classmethod
    def validate_bg(cls, v: str) -> str:
        return _normalize_hex(v, "#F8FAFC")

    @field_validator("text_hex", mode="before")
    @classmethod
    def validate_text(cls, v: str) -> str:
        return _normalize_hex(v, "#1E293B")


class ColumnItem(BaseModel):
    """A column or card item used in two_column and cards layouts."""

    heading: str = Field(
        ...,
        description="カラムまたはカードの見出し（15文字以内推奨）。",
    )
    points: list[str] = Field(
        default_factory=list,
        description="カラム・カード内の箇条書き（2〜3項目、各25文字以内推奨）。",
    )


class ChartData(BaseModel):
    """Data specification for dynamic Matplotlib chart generation."""

    chart_type: Literal["bar", "line", "pie"] = Field(
        ...,
        description="グラフ種別: bar（棒グラフ）, line（折れ線グラフ）, pie（円グラフ）。",
    )
    title: str = Field(
        ...,
        description="グラフのタイトル（日本語可、簡潔に）。",
    )
    labels: list[str] = Field(
        ...,
        description="項目ラベルの配列（3〜6項目推奨）。valuesと同じ長さにする。",
    )
    values: list[float] = Field(
        ...,
        description="数値の配列。labelsと同じ長さにする。",
    )
    unit: str = Field(
        default="",
        description="数値の単位（例: '%', '億円', '人'）。不要なら空文字。",
    )


class SlideSpec(BaseModel):
    """Specification for a single slide."""

    layout_type: Literal["cover", "two_column", "cards", "content_visual", "highlight"] = Field(
        ...,
        description=(
            "スライドのレイアウト種別。"
            "cover: 表紙（1枚目のみ）, "
            "two_column: 2カラム比較, "
            "cards: 3〜4枚のカードグリッド, "
            "content_visual: 左本文＋右ビジュアル（グラフまたはSVG図解）, "
            "highlight: 強調メッセージ・まとめ"
        ),
    )
    title: str = Field(
        ...,
        description="スライドタイトル（24文字以内推奨）。",
    )
    subtitle: Optional[str] = Field(
        default=None,
        description="サブタイトル（coverやhighlightで使用）。",
    )
    bullets: list[str] = Field(
        default_factory=list,
        description="本文の箇条書き（content_visualやhighlightで使用。最大4項目、各30文字以内推奨）。",
    )
    columns: list[ColumnItem] = Field(
        default_factory=list,
        description="カラムまたはカードの配列（two_columnでは2件、cardsでは3〜4件）。",
    )
    chart_data: Optional[ChartData] = Field(
        default=None,
        description="グラフデータ（content_visualで使用。svg_codeと排他）。",
    )
    svg_code: Optional[str] = Field(
        default=None,
        description=(
            "フラットデザインのシンプルな図解・アイコン用SVG文字列"
            "（<svg viewBox='0 0 400 300' xmlns='http://www.w3.org/2000/svg'>...</svg>）。"
            "日本語テキストは含めない。chart_dataと排他。"
        ),
    )


class PresentationSpec(BaseModel):
    """Root schema for a generated presentation."""

    theme_color: ThemeColor = Field(
        ...,
        description="プレゼン全体のカラーパレット。",
    )
    slides: list[SlideSpec] = Field(
        ...,
        min_length=1,
        description="生成されたスライドの配列。",
    )

