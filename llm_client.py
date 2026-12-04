"""Gemini API client with exponential backoff, jitter, and model fallback."""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, Optional

from google import genai
from google.genai import types
from google.genai.errors import APIError

from schemas import PresentationSpec

logger = logging.getLogger(__name__)

# Primary and fallback models (attempt 1-3: primary, 4-6: fallback1, 7-8: fallback2)
PRIMARY_MODEL = "gemini-4-hydrogen"
FALLBACK_MODEL_1 = "gemini-3.8-flash"
FALLBACK_MODEL_2 = "gemini-3.1-flash-lite"

RETRYABLE_STATUS_CODES = {429, 500, 503, 504}
FATAL_STATUS_CODES = {400, 401, 403}

MAX_ATTEMPTS = 8
BASE_DELAY_SECONDS = 2.0
MAX_DELAY_SECONDS = 30.0


class SlideGenerationError(Exception):
    """Base exception for slide generation failures."""


class FatalAPIError(SlideGenerationError):
    """Raised on non-retryable API errors (400, 401, 403)."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RetryExhaustedError(SlideGenerationError):
    """Raised when all retry attempts are exhausted."""


def select_model_for_attempt(attempt: int) -> str:
    """Return the model name to use for the given 1-based attempt number."""
    if attempt <= 3:
        return PRIMARY_MODEL
    if attempt <= 6:
        return FALLBACK_MODEL_1
    return FALLBACK_MODEL_2


def build_prompt(
    theme: str,
    num_slides: int,
    taste: str = "おまかせ",
    extra_instructions: str = "",
) -> str:
    """Build the system/user prompt for generating a structured PresentationSpec."""
    taste_line = (
        f"デザインの雰囲気・テイスト: {taste}"
        if taste and taste != "おまかせ"
        else "デザインの雰囲気・テイスト: テーマに最もふさわしい洗練された雰囲気を自動選定"
    )
    extra_block = (
        f"\n追加の補足指示:\n{extra_instructions.strip()}\n"
        if extra_instructions and extra_instructions.strip()
        else ""
    )

    return f"""あなたはプロのプレゼンテーションデザイナー兼構成作家です。
以下の条件に従い、発表資料としてそのまま使える高品質なスライド構成JSONを生成してください。

【入力条件】
- テーマ: {theme}
- スライド枚数: 厳密に {num_slides} 枚（`slides` 配列の要素数を必ず {num_slides} 個出力すること。1枚だけで終わらせないこと）
- {taste_line}
{extra_block}
【カラーパレット設計ルール (theme_color)】
- `bg_hex` は明るく清潔感のある背景色（例: #F8FAFC, #FFFFFF, #F5F7FA 等）にする。
- `text_hex` は `bg_hex` に対してコントラストの高い濃い色（例: #1E293B, #0F172A 等）にする。
- `primary_hex` はテーマを象徴するメインカラー、`accent_hex` は視線誘導に効くアクセントカラーにする。
- すべて `#RRGGBB` 形式の6桁HEXコードにする。

【スライド構成・レイアウト設計ルール (slides)】
- 1枚目は必ず `layout_type: "cover"` とし、`title` と `subtitle` を設定する。
- 最終スライドはまとめや結論として `highlight` または `cards` を活用する。
- 中間のスライドは `two_column`, `cards`, `content_visual`, `highlight` をバランスよく組み合わせ、同じレイアウトが連続しすぎないようにする。
- 各レイアウトの必須データ:
  1. `cover`: `title`, `subtitle`
  2. `two_column`: `title`, `columns` にちょうど2件（比較・Before/After・メリット/課題など）
  3. `cards`: `title`, `columns` に3〜4件（特徴・ステップ・ポイントの整理）
  4. `content_visual`: `title`, `bullets`（3〜4項目）、および `chart_data` か `svg_code` のどちらか一方のみ（両方同時に入れない）
  5. `highlight`: `title`, `subtitle`（強調メッセージ）, `bullets`（補足ポイント2〜3項目）

【文字数・はみ出し防止ルール（厳守）】
- `title`: 24文字以内
- `subtitle`: 40文字以内
- `bullets`: 最大4項目、各項目30文字以内
- `columns`: 各 `heading` は15文字以内、`points` は2〜3項目、各25文字以内

【グラフデータ生成ルール (chart_data)】
- 全体で少なくとも1〜2枚の `content_visual` スライドに、テーマに関連する説得力のある統計・比較データを用いた `chart_data` を含める（`bar`, `line`, `pie` を適切に選択）。
- `labels` と `values` は必ず同じ要素数（3〜6個）にする。

【SVG図解生成ルール (svg_code)】
- 全体で少なくとも1〜2枚の `content_visual` スライドに、概念図・プロセス図・象徴的なフラットアイコンを表す `svg_code` を含める。
- `chart_data` を設定したスライドには `svg_code` を設定しない（排他）。
- ルート要素は必ず `<svg viewBox="0 0 400 300" xmlns="http://www.w3.org/2000/svg">` とする。
- フラットデザインのシンプルな幾何学図形（`<rect>`, `<circle>`, `<ellipse>`, `<line>`, `<polygon>`, `<path>`）で構成し、カラーパレットの `primary_hex` や `accent_hex` を活かす。
- 日本語テキストはフォント欠損を防ぐためSVG内に絶対に埋め込まない（`<text>` タグは使わないか、数字・アルファベット1〜3文字の記号のみ）。
- 外部URL（`http://`, `https://`, `<image>`）や `<script>` は絶対に含めない。

日本語で自然かつ簡潔で分かりやすい内容を作成してください。"""


def _extract_status_code(exc: Exception) -> Optional[int]:
    """Extract HTTP status code from a google-genai APIError or similar exception."""
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    response = getattr(exc, "response", None)
    if response is not None:
        resp_code = getattr(response, "status_code", None)
        if isinstance(resp_code, int):
            return resp_code
    return None


def _compute_backoff_seconds(attempt: int) -> float:
    """Compute exponential backoff with jitter for the given 1-based attempt."""
    exp_delay = BASE_DELAY_SECONDS * (2 ** (attempt - 1))
    jitter = random.uniform(0.0, 1.0)
    return min(exp_delay + jitter, MAX_DELAY_SECONDS)


def generate_presentation_spec(
    api_key: str,
    theme: str,
    num_slides: int,
    taste: str = "おまかせ",
    extra_instructions: str = "",
    status_callback: Optional[Callable[[str], None]] = None,
    client: Optional[genai.Client] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[PresentationSpec, str]:
    """Generate a PresentationSpec via Gemini with retry and model fallback.

    Returns:
        (PresentationSpec, used_model_name)
    """
    if not api_key and client is None:
        raise FatalAPIError(
            "GEMINI_API_KEY が設定されていません。.streamlit/secrets.toml を確認してください。",
            status_code=401,
        )

    genai_client = client or genai.Client(api_key=api_key)
    prompt = build_prompt(
        theme=theme,
        num_slides=num_slides,
        taste=taste,
        extra_instructions=extra_instructions,
    )

    last_error: Optional[Exception] = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        model_name = select_model_for_attempt(attempt)
        msg = f"AI構成を生成中... (試行 {attempt}/{MAX_ATTEMPTS} | モデル: {model_name})"
        logger.info(msg)
        if status_callback:
            status_callback(msg)

        try:
            response = genai_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=PresentationSpec,
                    temperature=0.7,
                    max_output_tokens=8192,
                ),
            )
            raw_text = response.text
            if not raw_text:
                raise ValueError("Gemini APIから空のレスポンスが返却されました。")

            spec = PresentationSpec.model_validate_json(raw_text)
            if len(spec.slides) < num_slides:
                raise ValueError(
                    f"生成されたスライド枚数が指定より不足しています ({len(spec.slides)}/{num_slides}枚)。"
                )
            logger.info(
                "スライド構成の生成に成功しました (attempt=%d, model=%s, slides=%d)",
                attempt,
                model_name,
                len(spec.slides),
            )
            return spec, model_name

        except APIError as exc:
            status_code = _extract_status_code(exc)
            last_error = exc
            logger.warning(
                "Gemini APIエラー発生 (attempt=%d/%d, model=%s, status=%s): %s",
                attempt,
                MAX_ATTEMPTS,
                model_name,
                status_code,
                exc,
            )

            if status_code in FATAL_STATUS_CODES:
                raise FatalAPIError(
                    f"APIエラー (HTTP {status_code}): APIキーやリクエスト内容を確認してください。詳細: {exc}",
                    status_code=status_code,
                ) from exc

            if status_code in RETRYABLE_STATUS_CODES or status_code is None:
                if attempt >= MAX_ATTEMPTS:
                    break
                delay = _compute_backoff_seconds(attempt)
                next_model = select_model_for_attempt(attempt + 1)
                wait_msg = (
                    f"一時エラー (HTTP {status_code or '不明'}) を検知。"
                    f"{delay:.1f}秒待機後にモデル `{next_model}` で再試行します "
                    f"({attempt}/{MAX_ATTEMPTS})..."
                )
                logger.info(wait_msg)
                if status_callback:
                    status_callback(wait_msg)
                sleep_fn(delay)
                continue

            # Other non-retryable 4xx API errors
            raise FatalAPIError(
                f"APIエラー (HTTP {status_code}): {exc}",
                status_code=status_code,
            ) from exc

        except Exception as exc:
            # Handle transient network errors or occasional malformed JSON responses
            status_code = _extract_status_code(exc)
            last_error = exc
            logger.warning(
                "予期しないエラー発生 (attempt=%d/%d, model=%s, status=%s): %s",
                attempt,
                MAX_ATTEMPTS,
                model_name,
                status_code,
                exc,
            )
            if status_code in FATAL_STATUS_CODES:
                raise FatalAPIError(
                    f"APIエラー (HTTP {status_code}): {exc}",
                    status_code=status_code,
                ) from exc

            if attempt >= MAX_ATTEMPTS:
                break
            delay = _compute_backoff_seconds(attempt)
            next_model = select_model_for_attempt(attempt + 1)
            wait_msg = (
                f"応答処理でエラーが発生しました。"
                f"{delay:.1f}秒待機後にモデル `{next_model}` で再試行します "
                f"({attempt}/{MAX_ATTEMPTS})..."
            )
            if status_callback:
                status_callback(wait_msg)
            sleep_fn(delay)

    raise RetryExhaustedError(
        f"最大リトライ回数 ({MAX_ATTEMPTS}回) に達したため生成を中断しました。最後のエラー: {last_error}"
    ) from last_error

