# PR コメント対応手順（`pr-workflow` / comments）

単独オーナー PR の制約のもとで、コメント・レビュースレッドの「参照」「修正対応＆返信」「ユーザー指示による Resolve」の 3 モードを実行する。

## 固有制約

- **モード 2（修正対応＆返信）では絶対にスレッドを自動 Resolve しない**。
- **モード 3（Resolve）ではユーザーが明示指示したスレッドのみ**を実行する。`has_human_comment == true` のスレッドへ `--force-human` を付与してよいのは、**その特定スレッドのクローズをユーザーが明示承認した場合に限る**。
- 仕様判断や人間からの質問は、独断で修正・回答せず先にユーザーへ確認する。

## 共通前準備: スレッド・コメント取得

```bash
python3 <skill-dir>/scripts/gh_pr.py threads --pr <num>
```

- 未解決スレッドのみ取得する場合は `--unresolved-only` を付与する。

## 3 モード

### モード 1: 参照（読み取り専用）

書き込み系コマンド（`reply` / `resolve` / `review` / `git push` 等）は一切実行しない。

`reviewThreads` を整理し、以下の一覧表で提示する（必要に応じ `comments` / `reviews` の総評も補足する）。

| thread_id | 関与区分 | 状態 | 重大度 | ファイル・行 | 要点 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `<id>` | 人間関与あり（人間発） / 人間関与あり（人間途中返信） / AI のみ | 未解決 / 解決済（outdated なら併記） | `[修正必須]` / `[修正推奨]` / `[改善提案]` / `—` | `<path>:<line>` | <1〜2 行要約> |

関与区分の分類ルール:
- `origin == "human"` → **人間関与あり（人間発）**
- `origin == "ai"` かつ `has_human_comment == true` → **人間関与あり（人間途中返信）**
- `has_human_comment == false` → **AI のみ**

行番号の表記: `line` が `null` の場合は `originalLine` を使い、`(outdated)` を添える。表の後に「未解決 N 件（うち人間関与あり M 件）」をサマリーとして添える。

### モード 2: 修正対応＆返信

1. **対象スレッドの仕分け**:
   - **先にユーザー相談が必要なもの**: 仕様判断・設計方針変更を伴う指摘、人間からの質問、複数案がある指摘、納得しづらい指摘。着手前・返信前にユーザーへ選択肢と推奨を提示して確認する。
   - **明確で妥当な修正指摘**: バグ修正・タイポ・テスト追加・規約適合など意図が一意なものは修正へ進む。

2. **修正実装とローカルチェック**:
   コード・ドキュメント・設定を修正した後、対象リポジトリの `AGENTS.md` や `.github/workflows/` に定義されたローカルチェック（リンタ・フォーマッタ・型チェック・テスト・ルールチェック等）を実行して通過を確認する。

3. **コミット＆push**:
   - `AGENTS.md` のコミット方針に従いコミットし、`origin` へ push する。
   - `.env*`・一時ファイル・リポジトリで禁止されたパスは絶対にコミットしない。

4. **PR 本文に埋め込んでいる画像ファイルを更新した場合**:
   push 後の最新コミット SHA で画像 URL を再生成する。

   ```bash
   python3 <skill-dir>/scripts/gh_pr.py image-urls \
     --paths <path/to/updated-image.png> \
     --sha "$(git rev-parse HEAD)"
   ```

   - 出力 JSON の `markdown`（`?raw=true` 付き SHA ベース URL）を用いて、PR 本文の画像 URL を更新するか、対象スレッドへの返信に更新後の画像 URL を添付する。

5. **各スレッドへの返信（Resolve しない）**:

   ```bash
   python3 <skill-dir>/scripts/gh_pr.py reply \
     --pr <num> \
     --thread-id <thread-id> \
     --body '対応しました（コミット `<short-sha>`）。<修正内容の要点>' \
     --agent-tag pr-comments
   ```

   - 長文や複数行は一時ファイル（例: `/tmp/pr-reply.md`）へ書き出して `--body-file /tmp/pr-reply.md` を使う（`--body` とは排他）。
   - `--agent-tag` のデフォルトは `pr-comments`（末尾に `<!-- agent-skill:pr-comments -->` を自動付与）。本文へマーカーを重複記載する必要はない。
   - **このモードでは `gh_pr.py resolve` を実行しない**。

6. **完了報告**:
   - 修正・push したコミット SHA と変更概要
   - 返信済みスレッド一覧（`thread_id` と返信要点）
   - 画像 URL 更新の有無（更新した場合は参照 SHA）
   - ユーザー判断待ちスレッド一覧
   - ローカルチェック結果（WARNING 含む）
   - 自動 Resolve 未実行の旨（次ステップとして `review` モードによる再レビュー、または明示的な Resolve 指示を案内）

### モード 3: スレッドのクローズ（Resolve）

1. **実行前確認**:
   - ユーザーが明示指示した `thread_id` のみを対象とする。
   - 指示対象が曖昧な場合、または `has_human_comment == true` のスレッドを含む場合は、対象 `thread_id`・関与区分・要点を一覧にして実行前に確認する。

2. **`has_human_comment == false`（AI のみ）のスレッド**:
   - `resolve` の `--agent-tag` デフォルトは `pr-review` のため、コメント対応モードからコメント付きで Resolve する場合は `--agent-tag pr-comments` を明示する。

   ```bash
   python3 <skill-dir>/scripts/gh_pr.py resolve \
     --pr <num> \
     --thread-id <thread-id> \
     --comment "<任意: クローズ理由>" \
     --agent-tag pr-comments
   ```

3. **`has_human_comment == true`（人間関与あり）のスレッド**:
   - ユーザーが**その特定スレッドの Resolve を明示的に承認した場合のみ**、`--force-human` を付けて実行する。

   ```bash
   python3 <skill-dir>/scripts/gh_pr.py resolve \
     --pr <num> \
     --thread-id <thread-id> \
     --comment "<任意: クローズ理由>" \
     --agent-tag pr-comments \
     --force-human
   ```

   - `--force-human` なしで実行すると `gh_pr.py resolve` は終了コード `2`（`HUMAN_THREAD_GUARD`）で拒否する。拒否された場合は**独断で `--force-human` を付けて再実行せず**、ユーザーへ理由を報告して承認を求める。

4. **結果確認と報告**:
   - 既に解決済みのスレッドは `already_resolved: true` で安全に no-op 終了する。
   - Resolve 完了スレッド・既に解決済みだったスレッド・承認待ちで未実行のスレッドを分けて報告する。
