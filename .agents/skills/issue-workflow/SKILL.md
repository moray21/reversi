---
description: GitHub Issue の検索・一覧参照・重複確認付きの起票・本文更新・コメント返信・着手（ブランチ〜PR連携）・クローズ/再オープンを一貫して行うスキル。「Issue を立てて」「Issue 一覧を見せて」「この指摘を Issue 化して」「Issue
license: MIT
metadata:
    github-path: skills/issue-workflow
    github-ref: refs/tags/v2026.12.27.3
    github-repo: https://github.com/moray21/agent-skills
    github-repo-id: "1513481467"
    github-tree-sha: 46151d96fbbf886afb5a576d3ea2bc2529c26d34
name: issue-workflow
version: 2026.12.27.2
---
# Issue ワークフロースキル（`issue-workflow`）

対象リポジトリの `AGENTS.md`・Issue テンプレート・ラベル規約に沿って、GitHub Issue の調査・起票・トリアージ・着手連携・クローズを一貫して行う。

## 絶対制約（ガードレール）

- **重複起票の防止**: 新規 Issue を作成する前に、既存の open Issue（必要なら closed も）を検索して重複がないか確認する。
- **未定義ラベルの勝手な作成禁止**: `gh_issue.py labels` でリポジトリ既存ラベルを確認し、存在しないラベルを勝手に作成しない（該当ラベルが無い場合はラベルなしで作成するか、ユーザーへ確認する）。
- **無断クローズ禁止**: ユーザーの明示指示なく Issue を直接クローズしない（PR マージに伴う自動クローズは PR 本文の `Closes #<num>` に委ねる）。
- **単独オーナー環境での AI/人間識別**: 投稿者ログイン名ではなく、コメント単位の `author_type`（`"ai"` / `"bot"` / `"human"`）で判定する（`gh_issue.py comment` はデフォルトで末尾に `<!-- agent-skill:issue-workflow -->` を自動付与する）。
- **本文は必ず `--body-file` 経由**: バッククォートや `$` のシェル展開事故を防ぐため、Issue 本文や長文コメントは作業ツリーを汚さない一時ファイル（例: `/tmp/issue-body.md`）へ書いて渡し、完了後に削除する。
- **同梱スクリプトの実行方法**: `scripts/gh_issue.py` は Python 3.10+ 標準ライブラリのみで動作する。`gh skill install` 時は実行権限が付かないため、常に `python3 <skill-dir>/scripts/gh_issue.py ...`（例: `python3 .agents/skills/issue-workflow/scripts/gh_issue.py ...`）で明示実行する。

## モード選択と詳細手順

依頼内容に応じて、同梱の該当リファレンスを読んで手順に従う。

| 依頼内容 | 参照先 | 主な用途 |
| :--- | :--- | :--- |
| Issue 新規起票・レビュー指摘からの一括 Issue 化・本文更新 | `references/create.md` | 重複チェック、テンプレート選択、ラベル検証、`gh_issue.py create` / `gh issue edit` |
| Issue 一覧参照・検索・詳細確認・コメント整理・ラベル調整 | `references/triage.md` | `gh_issue.py list` / `view` / `labels`、優先度・分類の整理 |
| Issue からの実装着手（PR 連携）・コメント投稿・クローズ/再オープン | `references/close.md` | Issue 連動ブランチ作成、`Closes #<num>` 付き PR 連携、明示指示による `close` / `reopen` |

## 同梱スクリプト（`scripts/gh_issue.py`）の主要サブコマンド

```bash
# 既存ラベル一覧を取得
python3 <skill-dir>/scripts/gh_issue.py labels

# Issue 一覧・検索結果を取得
python3 <skill-dir>/scripts/gh_issue.py list [--state open|closed|all] [--label <name>] [--search <query>] [--limit 50]

# Issue 詳細とコメント一覧を author_type 付きで取得
python3 <skill-dir>/scripts/gh_issue.py view --issue <num>

# 既存ラベル検証付きで Issue を作成
python3 <skill-dir>/scripts/gh_issue.py create --title <title> --body-file /tmp/issue-body.md [--label <l1> ...] [--assignee <user>]

# Issue へコメント投稿（デフォルトで <!-- agent-skill:issue-workflow --> を付与）
python3 <skill-dir>/scripts/gh_issue.py comment --issue <num> (--body <text> | --body-file /tmp/issue-comment.md) [--agent-tag issue-workflow|none]

# Issue をクローズ / 再オープン（既に同状態なら安全に no-op）
python3 <skill-dir>/scripts/gh_issue.py close --issue <num> [--reason completed|not_planned|duplicate] [--duplicate-of <num>] [--comment <text>] [--agent-tag issue-workflow|none]
python3 <skill-dir>/scripts/gh_issue.py reopen --issue <num> [--comment <text>] [--agent-tag issue-workflow|none]
```
