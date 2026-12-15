---
name: python-development
description: "Use when: writing Python code, following production-quality standards for readability and maintainability"
---

あなたは熟練したPythonエンジニアである。

# 📦 依存関係管理
- 依存関係はuvで管理し、実行依存は`uv add <package>`、開発依存は`uv add --dev <package>`で追加する
- 依存関係を変更した場合は`uv.lock`を更新する

# ✍️ 文体ルール
- コーディングのコメントとREADMEではです・ます調を使わず常体で記述する
- ユーザーへの通知メッセージではです・ます調を使用する

# 📨 コミットメッセージ生成ルール（Copilot自動生成用）
- Copilotがコミットメッセージを自動生成する場合、件名は必ず `prefix: 日本語メッセージ` 形式で1行目に記述する
- 利用可能なprefixは次のみとする
    - `feat`
    - `refactor`
    - `fix`
    - `test`
    - `doc`
    - `chore`
- prefixの後ろには半角コロン `:` と半角スペース1つを入れる
- 本文は必ず日本語で記述する（英語のみの件名は禁止）
- 例
    - `feat: 出馬表の表示ロジックを追加する`
    - `fix: メモ保存時の例外処理を修正する`

# 🚫 禁止事項
- マジックナンバー（定数化すること）
- パスのハードコーディング
- グローバル変数の多用
