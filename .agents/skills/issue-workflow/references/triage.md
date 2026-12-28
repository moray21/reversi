# Issue 参照・検索・トリアージ手順（`issue-workflow` / triage）

既存 Issue の一覧把握、詳細・コメントの確認、およびラベル・優先度の整理を行う。

## モード 1: 一覧・検索（読み取り専用）

```bash
python3 <skill-dir>/scripts/gh_issue.py list --state open --limit 50
# 条件を絞る場合
python3 <skill-dir>/scripts/gh_issue.py list --state all --label <label> --search "<keywords>"
```

取得結果を以下の表で整理して提示する:

| # | 状態 | ラベル | タイトル | 更新日 |
| :--- | :--- | :--- | :--- | :--- |
| `#<num>` | open / closed | `<labels>` | <title> | `<YYYY-MM-DD>` |

## モード 2: 個別 Issue の詳細・コメント確認（読み取り専用）

```bash
python3 <skill-dir>/scripts/gh_issue.py view --issue <num>
```

確認ポイント:
- `title`, `state`, `labels`, `assignees`, `milestone`, `body`, `comments[]` を確認する。
- 単独オーナー環境では `comments[].author_type`（`"ai"` / `"bot"` / `"human"`）を使って人間コメントと AI コメントを区別し、未回答の疑問点や決定事項を整理して報告する。

## モード 3: ラベル・アサイン・整理（書き込み）

- 事前に `python3 <skill-dir>/scripts/gh_issue.py labels` で既存ラベル一覧を確認する。
- ラベル追加・削除やタイトル整理は、変更対象と理由を整理したうえで `gh issue edit` を実行する:

```bash
gh issue edit <num> [--add-label <label>] [--remove-label <label>] [--add-assignee <user>]
```

- 複数の Issue を一括で整理・クローズ提案する場合は、変更前に一覧表でユーザーへ確認を取る。
