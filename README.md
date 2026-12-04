# Instant Slide AI v2

テーマを入力するだけで、Gemini API によるカラー設計・5種類のレイアウト選定・Matplotlibグラフ描画・SVG図解生成を行い、16:9 の PowerPoint (`.pptx`) を自動生成する Streamlit アプリです。

## Streamlit Community Cloud でのデプロイ設定
- **Main file path**: `app.py`
- **Secrets**:
  ```toml
  GEMINI_API_KEY = "YOUR_GEMINI_API_KEY"
  ```

