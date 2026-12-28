---
description: GitHub Pull Request の作成・本文更新、単独オーナー PR の初回レビュー・再レビュー、およびレビューコメントの参照・修正対応・返信・Resolve を一貫して行うスキル。「PR を作成して」「PR をレビューして」「PR コメントを見せて」「指摘を直して返信して」「スレッドを Resolve して」などの依頼時に使用する。
license: MIT
metadata:
    github-path: skills/pr-workflow
    github-ref: refs/tags/v2026.12.27.3
    github-repo: https://github.com/moray21/agent-skills
    github-repo-id: "1513481467"
    github-tree-sha: 10e41a2a43706364c24024c72a000711660cd369
name: pr-workflow
version: 2026.12.27.2
---
# PR ワークフロースキル（`pr-workflow`）

対象リポジトリの `AGENTS.md`・PR テンプレート・ローカルチェックに沿って、Pull Request の作成・レビュー・コメント対応を一貫して行う。

## 絶対制約（ガードレール）

- **デフォルトブランチ（`main` / `master`）上では PR を作成しない**（必ずフィーチャーブランチで作業する）。
- **マージ禁止**: PR の最終マージは人間が行う。このスキルではマージを実行しない。
- **レビューイベントは `COMMENT` のみ**: `APPROVE` / `REQUEST_CHANGES` は単独オーナー PR でエラーになるため使用しない（`gh_pr.py review` は常に `COMMENT` で投稿し、`<!-- agent-skill:pr-review -->` を自動付与する）。
- **人間関与スレッドの保護**: 単独オーナー環境では投稿者ログイン名ではなく、コメント単位の `author_type`（`"ai"` / `"bot"` / `"human"`）とスレッド単位の `origin`・`has_human_comment` で判定する。`has_human_comment == true` のスレッドは**絶対に自動 Resolve しない**（`--force-human` はコメント対応モードでユーザーが特定スレッドを明示承認した場合のみ許可）。
- **機密・不要ファイルの混入禁止**: `.env*`・一時ファイル（`*.swp`, `*.swo`, `*~`, `.DS_Store`）・`AGENTS.md` で禁止されたパスは絶対にステージ・コミットしない。
- **同梱スクリプトの実行方法**: `scripts/gh_pr.py` は Python 3.10+ 標準ライブラリのみで動作する。`gh skill install` 時は実行権限が付かないため、常に `python3 <skill-dir>/scripts/gh_pr.py ...`（例: `python3 .agents/skills/pr-workflow/scripts/gh_pr.py ...`）で明示実行する。

## モード選択と詳細手順

依頼内容に応じて、同梱の該当リファレンスを読んで手順に従う。

| 依頼内容 | 参照先 | 主な用途 |
| :--- | :--- | :--- |
| PR 新規作成・ドラフト PR・本文更新・画像 URL 埋め込み | `references/create.md` | ローカルチェック、テンプレート選択、SHA ベース画像 URL 生成、`gh pr create` / `edit` |
| 初回レビュー・修正後の再レビュー・AI 専用スレッドの検証＆Resolve | `references/review.md` | CI/差分確認、`COMMENT` レビュー一括投稿、AI 専用スレッドの確認・Resolve |
| コメント一覧の参照・指摘の修正対応＆返信・ユーザー指示による Resolve | `references/comments.md` | 関与区分テーブル表示、修正＆返信（自動 Resolve しない）、明示指示スレッドの Resolve |

## 同梱スクリプト（`scripts/gh_pr.py`）の主要サブコマンド

```bash
# PR メタデータと CI チェック状態を取得（権限不足時は REST へフォールバック）
python3 <skill-dir>/scripts/gh_pr.py checks --pr <num>

# レビュースレッド・Issue コメント・レビュー一覧を author_type 付きで取得
python3 <skill-dir>/scripts/gh_pr.py threads --pr <num> [--unresolved-only]

# 単一の COMMENT レビューを差分行検証付きで一括投稿
python3 <skill-dir>/scripts/gh_pr.py review --pr <num> --body-file <md> [--comments-json <json>]

# レビュースレッドへ返信
python3 <skill-dir>/scripts/gh_pr.py reply --pr <num> --thread-id <id> --body <text> [--agent-tag pr-comments|pr-review|none]

# レビュースレッドを Resolve（人間関与ガード付き）
python3 <skill-dir>/scripts/gh_pr.py resolve --pr <num> --thread-id <id> [--comment <text>] [--agent-tag pr-review|pr-comments|none] [--force-human]

# push 済みコミット SHA ベースの ?raw=true 画像 URL を生成
python3 <skill-dir>/scripts/gh_pr.py image-urls --paths <path1> [<path2> ...] [--sha <ref>]
```
