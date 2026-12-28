# Issue 着手連携・コメント・クローズ手順（`issue-workflow` / close）

Issue からの実装着手（PR 連携）および、ユーザー指示に基づくコメント投稿・クローズ・再オープンを行う。

## モード 1: Issue から実装着手〜PR 連携

1. **要件の確認**:
   ```bash
   python3 <skill-dir>/scripts/gh_issue.py view --issue <num>
   ```
   本文とコメントの要件・受け入れ基準・制約事項を読み、曖昧な仕様判断があれば実装前にユーザーへ確認する。

2. **Issue 連動ブランチの作成**:
   デフォルトブランチを最新化したうえで、Issue 番号を含むブランチを作成する（例: `fix/issue-12-short-slug` / `feat/issue-15-short-slug`）。

3. **実装・ローカルチェック**:
   対象リポジトリの `AGENTS.md` に従って実装し、リンタ・型チェック・テストを実行する。

4. **PR 作成時の自動クローズ連携**:
   PR 作成（`pr-workflow` スキル等）の本文に `Closes #<num>`（バグ修正なら `Fixes #<num>`）を記載し、PR マージ時に GitHub 側で自動クローズされるようにする。**この段階では Issue を手動クローズしない**。

## モード 2: Issue へのコメント投稿

```bash
python3 <skill-dir>/scripts/gh_issue.py comment \
  --issue <num> \
  --body "<コメント内容>" \
  --agent-tag issue-workflow
```

- 長文や複数行・コードブロックを含む場合は一時ファイル（例: `/tmp/issue-comment.md`）へ書き出して `--body-file /tmp/issue-comment.md` を使い、投稿後に一時ファイルを削除する。
- `--agent-tag` のデフォルトは `issue-workflow`（末尾に `<!-- agent-skill:issue-workflow -->` を自動付与）。

## モード 3: 直接クローズ・再オープン（ユーザー明示指示時のみ）

PR を伴わずに Issue を閉じる場合（既に対応済み、重複、対応見送り等）は、必ずユーザーの明示指示または承認を得たうえで、理由をコメントしてクローズする。

```bash
# 完了としてクローズ
python3 <skill-dir>/scripts/gh_issue.py close \
  --issue <num> \
  --reason completed \
  --comment "<対応内容や参照コミット・PR>" \
  --agent-tag issue-workflow

# 対応見送りとしてクローズ
python3 <skill-dir>/scripts/gh_issue.py close \
  --issue <num> \
  --reason not_planned \
  --comment "<見送り理由>" \
  --agent-tag issue-workflow

# 重複としてクローズ
python3 <skill-dir>/scripts/gh_issue.py close \
  --issue <num> \
  --reason duplicate \
  --duplicate-of <other-num> \
  --comment "<重複先 #<other-num> の補足>" \
  --agent-tag issue-workflow

# 再オープン
python3 <skill-dir>/scripts/gh_issue.py reopen \
  --issue <num> \
  --comment "<再オープン理由>" \
  --agent-tag issue-workflow
```

- 既に同状態（`already_closed: true` / `already_open: true`）の場合は安全に no-op 終了する。
- 完了後、対象 Issue 番号・URL・適用した状態（`closed (completed / not_planned)` または `open`）を簡潔に報告する。
