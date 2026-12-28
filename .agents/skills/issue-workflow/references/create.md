# Issue 起票・更新手順（`issue-workflow` / create）

重複を防ぎつつ、構造化された実行可能な Issue を新規作成（または既存 Issue 本文を更新）する。

## 手順（5 ステップ）

### Step 1: 既存 Issue とラベルの確認

```bash
python3 <skill-dir>/scripts/gh_issue.py list --state open --limit 50
python3 <skill-dir>/scripts/gh_issue.py labels
```

- 類似の Issue が既に存在する場合は新規起票せず、既存 Issue への追記（`comment` または本文更新）をユーザーへ提案する。
- 関連するキーワードがある場合は `--search "<keywords>" --state all` でも検索する。

### Step 2: 粒度整理とテンプレート確認

1. **粒度の整理**:
   - レビュー指摘や複数の改善案から一括起票する場合は、関連項目を「1 Issue = 1 つの明確な課題・完了条件」にまとめる（巨大な 1 枚にも、細切れすぎる量産にもしない）。
2. **テンプレートの確認**:
   - `.github/ISSUE_TEMPLATE/` 配下にテンプレート（`.md` / `.yml`）がある場合はその項目構成に合わせる。
   - テンプレートが無い場合は、同梱の `<skill-dir>/assets/bug_report.md`（バグ報告）または `<skill-dir>/assets/task.md`（機能追加・改善タスク）をフォールバックとして使用する。

### Step 3: 本文ファイル作成と起票

本文は一時ファイル（例: `/tmp/issue-body.md`）へ書き出して `--body-file` で渡す。

```bash
python3 <skill-dir>/scripts/gh_issue.py create \
  --title "<簡潔で内容が分かるタイトル>" \
  --body-file /tmp/issue-body.md \
  [--label <existing-label1> ...] \
  [--assignee <user>]
```

- `gh_issue.py create` は指定した `--label` がリポジトリに存在するか事前検証し、未定義ラベルがあればエラー終了する（勝手なラベル作成は行わない）。
- 一括起票する場合は 1 件ずつ一時ファイルを作成して実行し、すべての Issue 番号と URL を控える。
- 作業完了後に一時ファイル（`/tmp/issue-body*.md`）を削除する。

### Step 4: 既存 Issue の本文更新（必要な場合）

手動追記の文脈を消さないよう、先に既存本文を取得してから差分箇所を更新する。

```bash
gh issue view <num> --json body --jq .body > /tmp/issue-body-current.md
# 既存記述を保持した上で /tmp/issue-body.md を作成
gh issue edit <num> --body-file /tmp/issue-body.md [--title "<新タイトル>"] [--add-label <label>]
rm -f /tmp/issue-body-current.md /tmp/issue-body.md
```

### Step 5: 結果報告フォーマット

```markdown
- **作成 / 更新した Issue:**
  - #<num>: <タイトル> (<url>) [ラベル: <labels>]
- **重複確認:** 既存 open Issue を確認し重複なし（関連 Issue があれば記載）
- **補足・注意点:** <未作成ラベルや今後の確認事項があれば記載>
```
