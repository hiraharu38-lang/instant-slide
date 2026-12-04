"""Instant Slide AI v2 — Polished Streamlit UI entry point."""

from __future__ import annotations

import html
import logging
import os
import re
from typing import Optional

import streamlit as st

from llm_client import (
    FatalAPIError,
    RetryExhaustedError,
    SlideGenerationError,
    generate_presentation_spec,
)
from pptx_builder import build_pptx
from schemas import PresentationSpec, SlideSpec, ThemeColor

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

TASTE_OPTIONS = [
    "おまかせ",
    "ビジネス・フォーマル",
    "テック・モダン",
    "ポップ・カジュアル",
    "アカデミック・研究",
    "ミニマル・洗練",
]

LAYOUT_META = {
    "cover": ("表紙", "#6366F1"),
    "two_column": ("2カラム比較", "#0EA5E9"),
    "cards": ("カード整理", "#10B981"),
    "content_visual": ("本文＋ビジュアル", "#F59E0B"),
    "highlight": ("強調メッセージ", "#EC4899"),
}

SAMPLE_THEMES = [
    ("Pythonによるデータ分析入門", "テック・モダン"),
    ("生成AIの業務活用戦略", "ビジネス・フォーマル"),
    ("脱炭素社会と再生可能エネルギー", "アカデミック・研究"),
]


def _inject_custom_css() -> None:
    """Inject modern SaaS-inspired CSS for layout, cards, buttons, and typography."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+JP:wght@400;500;700&display=swap');

        html, body, [class*="css"] {
            font-family: 'Inter', 'Noto Sans JP', 'Meiryo UI', sans-serif;
        }

        /* Page background & container width */
        .stApp {
            background: linear-gradient(180deg, #F8FAFC 0%, #F1F5F9 100%);
            color: #0F172A;
        }
        .block-container {
            max-width: 980px !important;
            padding-top: 2.2rem !important;
            padding-bottom: 3.5rem !important;
        }

        /* Enforce high-contrast text on light surfaces (prevents dark-mode washout on mobile) */
        .stApp label,
        .stApp [data-testid="stWidgetLabel"] p,
        .stApp [data-testid="stMarkdownContainer"] > p,
        .stApp [data-testid="stExpander"] summary p {
            color: #0F172A !important;
        }
        .hero-card .hero-title,
        .hero-card .hero-sub {
            color: #FFFFFF !important;
        }
        .hero-card .hero-sub {
            color: #E2E8F0 !important;
        }
        .stApp [data-testid="stCaptionContainer"] p {
            color: #475569 !important;
        }
        .stApp input,
        .stApp textarea,
        .stApp [data-baseweb="select"] > div {
            background-color: #FFFFFF !important;
            color: #0F172A !important;
            -webkit-text-fill-color: #0F172A !important;
            font-size: 16px !important;
        }
        .stApp input::placeholder,
        .stApp textarea::placeholder {
            color: #94A3B8 !important;
            -webkit-text-fill-color: #94A3B8 !important;
        }

        /* Hide default Streamlit chrome clutter */
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}

        /* Hero banner */
        .hero-card {
            background: linear-gradient(135deg, #0F172A 0%, #1E3A5F 55%, #2563EB 100%);
            border-radius: 18px;
            padding: 2rem 2.2rem;
            color: #FFFFFF;
            box-shadow: 0 14px 32px rgba(15, 23, 42, 0.14);
            margin-bottom: 1.5rem;
            position: relative;
            overflow: hidden;
        }
        .hero-badge {
            display: inline-block;
            background: rgba(255, 255, 255, 0.15);
            backdrop-filter: blur(6px);
            border: 1px solid rgba(255, 255, 255, 0.22);
            color: #E0F2FE;
            font-size: 0.75rem;
            font-weight: 600;
            letter-spacing: 0.04em;
            padding: 0.28rem 0.75rem;
            border-radius: 999px;
            margin-bottom: 0.85rem;
        }
        .hero-title {
            font-size: 2rem;
            font-weight: 700;
            line-height: 1.25;
            margin: 0 0 0.55rem 0;
            letter-spacing: -0.02em;
        }
        .hero-sub {
            font-size: 0.96rem;
            color: #CBD5E1;
            line-height: 1.6;
            margin: 0;
        }
        .hero-pills {
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem;
            margin-top: 1.15rem;
        }
        .hero-pill {
            background: rgba(255, 255, 255, 0.10);
            border: 1px solid rgba(255, 255, 255, 0.16);
            color: #F8FAFC;
            font-size: 0.78rem;
            padding: 0.25rem 0.7rem;
            border-radius: 8px;
        }

        /* Form container */
        div[data-testid="stForm"] {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 16px;
            padding: 1.6rem 1.75rem 1.4rem 1.75rem;
            box-shadow: 0 6px 20px rgba(15, 23, 42, 0.05);
        }

        /* Primary buttons */
        div[data-testid="stFormSubmitButton"] > button,
        div[data-testid="stDownloadButton"] > button {
            background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
            color: #FFFFFF !important;
            border: none !important;
            border-radius: 11px !important;
            padding: 0.68rem 1.25rem !important;
            font-weight: 600 !important;
            font-size: 0.98rem !important;
            box-shadow: 0 6px 16px rgba(37, 99, 235, 0.25) !important;
            transition: transform 0.15s ease, box-shadow 0.15s ease !important;
        }
        div[data-testid="stFormSubmitButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {
            transform: translateY(-1px);
            box-shadow: 0 10px 22px rgba(37, 99, 235, 0.34) !important;
        }

        /* Sample theme buttons */
        div.stButton > button[kind="secondary"] {
            background: #FFFFFF !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: 999px !important;
            color: #334155 !important;
            font-size: 0.80rem !important;
            padding: 0.30rem 0.85rem !important;
            transition: all 0.15s ease !important;
        }
        div.stButton > button[kind="secondary"]:hover {
            border-color: #2563EB !important;
            color: #1D4ED8 !important;
            background: #EFF6FF !important;
        }

        /* Feature cards on empty state */
        .feature-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.9rem;
            margin-top: 1.25rem;
        }
        @media (max-width: 720px) {
            .feature-grid {
                grid-template-columns: 1fr;
            }
        }
        .feature-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 1.1rem 1.15rem;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
        }
        .feature-icon {
            font-size: 1.35rem;
            margin-bottom: 0.45rem;
        }
        .feature-title {
            font-size: 0.92rem;
            font-weight: 700;
            color: #0F172A;
            margin-bottom: 0.25rem;
        }
        .feature-desc {
            font-size: 0.80rem;
            color: #64748B;
            line-height: 1.5;
        }

        /* Section heading */
        .section-label {
            font-size: 0.82rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #64748B;
            margin: 1.35rem 0 0.65rem 0;
        }

        /* Summary bar */
        .summary-banner {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 1rem 1.25rem;
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 0.75rem;
            margin-bottom: 1rem;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
        }
        .summary-title {
            font-size: 1.05rem;
            font-weight: 700;
            color: #0F172A;
        }
        .summary-chips {
            display: flex;
            flex-wrap: wrap;
            gap: 0.45rem;
        }
        .summary-chip {
            background: #F1F5F9;
            color: #334155;
            font-size: 0.78rem;
            font-weight: 600;
            padding: 0.28rem 0.68rem;
            border-radius: 999px;
        }

        /* Color swatch grid & card */
        .swatch-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.75rem;
        }
        @media (max-width: 640px) {
            .swatch-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }
        .swatch-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 0.65rem;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
        }
        .swatch-bar {
            height: 44px;
            border-radius: 8px;
            border: 1px solid rgba(15, 23, 42, 0.08);
            margin-bottom: 0.5rem;
        }
        .swatch-name {
            font-size: 0.78rem;
            font-weight: 600;
            color: #334155;
        }
        .swatch-hex {
            font-size: 0.76rem;
            color: #64748B;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        }

        /* Mini slide preview card */
        .mini-slide {
            border-radius: 12px;
            border: 1px solid #CBD5E1;
            overflow: hidden;
            box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
            margin-bottom: 0.55rem;
        }
        .mini-slide-topbar {
            height: 6px;
            width: 100%;
        }
        .mini-slide-body {
            padding: 0.9rem 1.05rem;
        }
        .mini-slide-meta {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem;
            margin-bottom: 0.45rem;
        }
        .mini-slide-num {
            font-size: 0.74rem;
            font-weight: 700;
            opacity: 0.7;
        }
        .mini-slide-badge {
            font-size: 0.72rem;
            font-weight: 600;
            padding: 0.16rem 0.55rem;
            border-radius: 999px;
            color: #FFFFFF;
        }
        .mini-slide-title {
            font-size: 1rem;
            font-weight: 700;
            line-height: 1.35;
            margin-bottom: 0.3rem;
        }
        .mini-slide-sub {
            font-size: 0.82rem;
            opacity: 0.85;
            line-height: 1.45;
        }

        /* Expander polish */
        div[data-testid="stExpander"] {
            background: #FFFFFF;
            border: 1px solid #E2E8F0 !important;
            border-radius: 12px !important;
            margin-bottom: 0.65rem;
        }

        /* Mobile responsive adjustments */
        @media (max-width: 640px) {
            .block-container {
                padding-top: 0.9rem !important;
                padding-left: 0.85rem !important;
                padding-right: 0.85rem !important;
                padding-bottom: 2.5rem !important;
            }
            .hero-card {
                padding: 1.25rem 1.15rem;
                border-radius: 14px;
                margin-bottom: 1rem;
            }
            .hero-title {
                font-size: 1.35rem;
                line-height: 1.3;
            }
            .hero-sub {
                font-size: 0.90rem;
                color: #E2E8F0;
            }
            .hero-pill {
                font-size: 0.74rem;
                padding: 0.22rem 0.58rem;
            }
            div[data-testid="stForm"] {
                padding: 1.1rem 1rem 1rem 1rem;
                border-radius: 14px;
            }
            .summary-banner {
                padding: 0.9rem 1rem;
            }
            .summary-title {
                font-size: 1rem;
            }
            .mini-slide-body {
                padding: 0.8rem 0.9rem;
            }
            .mini-slide-title {
                font-size: 0.98rem;
            }
            .mini-slide-sub {
                font-size: 0.85rem;
            }
            .feature-title {
                font-size: 0.95rem;
            }
            .feature-desc {
                font-size: 0.86rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _get_api_key() -> Optional[str]:
    """Read GEMINI_API_KEY from Streamlit secrets or environment variables."""
    try:
        key = st.secrets.get("GEMINI_API_KEY")
        if key:
            return str(key).strip()
    except Exception:
        pass
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    return env_key or None


def _safe_filename(theme: str) -> str:
    """Create a filesystem-safe .pptx filename from the theme."""
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", theme.strip())
    cleaned = re.sub(r"\s+", "_", cleaned)[:60].strip("_")
    return f"{cleaned or 'presentation'}.pptx"


def _render_hero() -> None:
    """Render the top hero banner."""
    st.markdown(
        """
        <div class="hero-card">
            <div class="hero-badge">Instant Slide AI v2</div>
            <h1 class="hero-title">テーマを入力するだけで、美しいスライドを一括生成</h1>
            <p class="hero-sub">
                AIがプレゼン全体のカラー設計・5種類のレイアウト選定・Matplotlibグラフ・SVG図解を自動で行い、
                そのまま発表に使える 16:9 PowerPoint (.pptx) を生成します。
            </p>
            <div class="hero-pills">
                <span class="hero-pill">🎨 テーマ別カラー自動設計</span>
                <span class="hero-pill">📐 5種レイアウト自動構成</span>
                <span class="hero-pill">📊 動的グラフ & SVG図解</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_empty_features() -> None:
    """Render clean feature overview cards when no presentation has been generated yet."""
    st.markdown(
        """
        <div class="feature-grid">
            <div class="feature-card">
                <div class="feature-icon">🎨</div>
                <div class="feature-title">統一感のある配色</div>
                <div class="feature-desc">テーマに合わせてメイン・アクセント・背景・文字色を自動設計します。</div>
            </div>
            <div class="feature-card">
                <div class="feature-icon">📊</div>
                <div class="feature-title">グラフ＆SVG図解</div>
                <div class="feature-desc">棒・折れ線・円グラフやフラットデザインの図解を透過PNGで配置します。</div>
            </div>
            <div class="feature-card">
                <div class="feature-icon">⚡</div>
                <div class="feature-title">高信頼リトライ</div>
                <div class="feature-desc">API混雑時は指数バックオフと自動モデル切替で安定して生成します。</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_color_palette(theme: ThemeColor) -> None:
    """Render visual swatches for the generated theme color palette."""
    swatches = [
        ("メイン (Primary)", theme.primary_hex),
        ("アクセント (Accent)", theme.accent_hex),
        ("背景 (Background)", theme.bg_hex),
        ("本文 (Text)", theme.text_hex),
    ]
    cards_html = []
    for label, hex_code in swatches:
        safe_label = html.escape(label)
        safe_hex = html.escape(hex_code)
        cards_html.append(
            f'<div class="swatch-card">'
            f'<div class="swatch-bar" style="background-color:{safe_hex};"></div>'
            f'<div class="swatch-name">{safe_label}</div>'
            f'<div class="swatch-hex">{safe_hex}</div>'
            f"</div>"
        )
    st.markdown(f'<div class="swatch-grid">{"".join(cards_html)}</div>', unsafe_allow_html=True)


def _render_mini_slide_card(idx: int, slide: SlideSpec, theme: ThemeColor) -> None:
    """Render a compact theme-styled preview card for a single slide."""
    layout_label, default_badge_color = LAYOUT_META.get(slide.layout_type, (slide.layout_type, "#64748B"))
    is_cover = slide.layout_type == "cover"

    card_bg = html.escape(theme.primary_hex if is_cover else theme.bg_hex)
    card_fg = "#FFFFFF" if is_cover else html.escape(theme.text_hex)
    topbar_color = html.escape(theme.accent_hex if is_cover else theme.primary_hex)
    badge_color = html.escape(theme.accent_hex if is_cover else default_badge_color)

    extras = []
    if slide.chart_data is not None:
        extras.append(f"📊 {slide.chart_data.chart_type}")
    elif slide.svg_code:
        extras.append("🎨 SVG図解")
    extra_html = (
        f'<span style="font-size:0.74rem; opacity:0.85;">{" / ".join(extras)}</span>'
        if extras
        else ""
    )

    summary_text = ""
    if slide.subtitle:
        summary_text = slide.subtitle
    elif slide.bullets:
        summary_text = "・" + " / ".join(slide.bullets[:2])
    elif slide.columns:
        summary_text = " / ".join(c.heading for c in slide.columns[:3])

    st.markdown(
        f"""
        <div class="mini-slide" style="background:{card_bg}; color:{card_fg};">
            <div class="mini-slide-topbar" style="background:{topbar_color};"></div>
            <div class="mini-slide-body">
                <div class="mini-slide-meta">
                    <span class="mini-slide-num">SLIDE {idx:02d} {extra_html}</span>
                    <span class="mini-slide-badge" style="background:{badge_color};">{html.escape(layout_label)}</span>
                </div>
                <div class="mini-slide-title">{html.escape(slide.title)}</div>
                <div class="mini-slide-sub">{html.escape(summary_text)}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_preview(
    spec: PresentationSpec,
    used_model: str,
    pptx_bytes: bytes,
    filename: str,
    warnings: list[str],
    theme_title: str,
) -> None:
    """Render generation summary, color palette, slide list, and download button."""
    chart_count = sum(1 for s in spec.slides if s.chart_data is not None)
    svg_count = sum(1 for s in spec.slides if s.svg_code and s.chart_data is None)

    st.markdown('<div class="section-label">生成結果</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="summary-banner">
            <div class="summary-title">✅ {html.escape(theme_title)}</div>
            <div class="summary-chips">
                <span class="summary-chip">📄 {len(spec.slides)}枚</span>
                <span class="summary-chip">📊 グラフ {chart_count}</span>
                <span class="summary-chip">🎨 SVG {svg_count}</span>
                <span class="summary-chip">🤖 {html.escape(used_model)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.download_button(
        label=f"📥 PowerPointファイルをダウンロード ({filename})",
        data=pptx_bytes,
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        type="primary",
        use_container_width=True,
    )

    if warnings:
        for w in warnings:
            st.warning(w)

    st.markdown('<div class="section-label">テーマカラーパレット</div>', unsafe_allow_html=True)
    _render_color_palette(spec.theme_color)

    st.markdown('<div class="section-label">スライド構成プレビュー</div>', unsafe_allow_html=True)
    for idx, slide in enumerate(spec.slides, start=1):
        _render_mini_slide_card(idx, slide, spec.theme_color)
        layout_label = LAYOUT_META.get(slide.layout_type, (slide.layout_type, ""))[0]
        with st.expander(f"Slide {idx} の詳細を見る（{layout_label}）", expanded=False):
            if slide.subtitle:
                st.markdown(f"**サブタイトル:** {slide.subtitle}")
            if slide.bullets:
                st.markdown("**本文ポイント:**")
                for b in slide.bullets:
                    st.markdown(f"- {b}")
            if slide.columns:
                st.markdown("**カラム / カード:**")
                c_cols = st.columns(min(len(slide.columns), 4))
                for c_col, item in zip(c_cols, slide.columns):
                    with c_col:
                        st.markdown(f"**{item.heading}**")
                        for pt in item.points:
                            st.markdown(f"- {pt}")
            if slide.chart_data is not None:
                st.caption(
                    f"📊 グラフ: 「{slide.chart_data.title}」 ({slide.chart_data.chart_type}) / "
                    f"項目: {', '.join(slide.chart_data.labels)}"
                )
            elif slide.svg_code:
                st.caption("🎨 フラットデザインのSVG図解を挿入済み")


def main() -> None:
    st.set_page_config(
        page_title="Instant Slide AI v2",
        page_icon="📊",
        layout="wide",
    )
    _inject_custom_css()

    if "theme_input" not in st.session_state:
        st.session_state["theme_input"] = ""
    if "taste_input" not in st.session_state:
        st.session_state["taste_input"] = TASTE_OPTIONS[0]

    _render_hero()

    # Quick sample theme chips
    st.caption("サンプルテーマをワンクリックで入力:")
    sample_cols = st.columns(len(SAMPLE_THEMES))
    for col, (sample_theme, sample_taste) in zip(sample_cols, SAMPLE_THEMES):
        with col:
            if st.button(f"💡 {sample_theme}", key=f"sample_{sample_theme}", use_container_width=True):
                st.session_state["theme_input"] = sample_theme
                st.session_state["taste_input"] = sample_taste
                st.rerun()

    with st.form("slide_generation_form"):
        theme = st.text_input(
            "プレゼンのテーマ *",
            key="theme_input",
            placeholder="例: Pythonによるデータ分析入門 / 生成AIの業務活用戦略",
        )
        col1, col2 = st.columns(2)
        with col1:
            num_slides = st.slider("スライド枚数", min_value=3, max_value=12, value=6, step=1)
        with col2:
            taste = st.selectbox("デザインの雰囲気", options=TASTE_OPTIONS, key="taste_input")

        extra_instructions = st.text_area(
            "補足指示（任意）",
            placeholder="例: 大学生の発表向けに分かりやすく。具体的な数値データを含めてほしい。",
            height=84,
        )

        submitted = st.form_submit_button("✨ スライドを生成する", type="primary", use_container_width=True)

    if submitted:
        if not theme or not theme.strip():
            st.warning("テーマを入力してください。")
        else:
            api_key = _get_api_key()
            if not api_key:
                st.error(
                    "GEMINI_API_KEY が設定されていません。\n\n"
                    "対処法: `.streamlit/secrets.toml` に `GEMINI_API_KEY = \"...\"` を設定するか、"
                    "環境変数 `GEMINI_API_KEY` を設定してから再実行してください。"
                )
            else:
                warnings_list: list[str] = []
                with st.status("スライド生成を開始しています...", expanded=True) as status_box:

                    def on_status(message: str) -> None:
                        status_box.write(message)
                        status_box.update(label=message)

                    try:
                        spec, used_model = generate_presentation_spec(
                            api_key=api_key,
                            theme=theme.strip(),
                            num_slides=num_slides,
                            taste=taste,
                            extra_instructions=extra_instructions,
                            status_callback=on_status,
                        )
                        pptx_buf = build_pptx(
                            spec,
                            status_callback=on_status,
                            warnings_out=warnings_list,
                        )
                        status_box.update(label="スライドの生成が完了しました！", state="complete", expanded=False)

                        st.session_state["last_result"] = {
                            "spec": spec,
                            "used_model": used_model,
                            "pptx_bytes": pptx_buf.getvalue(),
                            "filename": _safe_filename(theme),
                            "warnings": warnings_list,
                            "theme_title": theme.strip(),
                        }

                    except FatalAPIError as exc:
                        status_box.update(label="API認証・リクエストエラーが発生しました", state="error", expanded=True)
                        st.error(
                            f"生成に失敗しました: {exc}\n\n"
                            "対処法: APIキーの有効性や権限設定（`.streamlit/secrets.toml`）を確認してください。"
                        )
                    except RetryExhaustedError as exc:
                        status_box.update(label="リトライ上限に達しました", state="error", expanded=True)
                        st.error(
                            f"サーバー混雑またはレート制限により生成を完了できませんでした。\n\n詳細: {exc}\n\n"
                            "対処法: しばらく時間を置いてから再度お試しください。"
                        )
                    except SlideGenerationError as exc:
                        status_box.update(label="スライド生成エラー", state="error", expanded=True)
                        st.error(f"スライド生成中にエラーが発生しました: {exc}")
                    except Exception as exc:
                        logger.exception("Unexpected error during slide generation")
                        status_box.update(label="予期しないエラーが発生しました", state="error", expanded=True)
                        st.error(f"予期しないエラーが発生しました: {exc}")

    # Render preview & download only when a generated result exists (Empty state shows feature cards)
    result = st.session_state.get("last_result")
    if result:
        _render_preview(
            spec=result["spec"],
            used_model=result["used_model"],
            pptx_bytes=result["pptx_bytes"],
            filename=result["filename"],
            warnings=result["warnings"],
            theme_title=result.get("theme_title", "プレゼンテーション"),
        )
    else:
        _render_empty_features()


if __name__ == "__main__":
    main()
