# 国会議員ダッシュボード & 政治資金データ基盤 開発規約 (AGENTS.md)

本ドキュメントは、`d:\dev\Giin`（Data Platform `[DP]` ＋ 国会議員ダッシュボード `[GI]`）で作業するすべての AI Agent（Gemini 4 Neon 推論層 / Carbon 実行層 含む）に対する **アーキテクチャ境界・不変条件・検証ゲート** を定めたものです。

> [!IMPORTANT]
> **共通規範と詳細設計（Progressive Disclosure）**:
> - 共通行動規範（Implementation Plan 事前承認・コマンド自律実行・Git ブランチ/即時 Push・`TRACKS.md` / `DROPS.md` 運用・客観的表現・Windows UTF-8 対策）は [`GLOBAL_RULES.md`](file:///C:/Users/m03k0/.gemini/antigravity/rules/GLOBAL_RULES.md) を遵守してください。
> - 詳細仕様は必要時のみ以下を参照し、本ファイルとコード・テスト間の二重定義を増やさないこと：
>   - 全体構成・データフロー・ER 図: [`docs/ssot_architecture_and_er.md`](file:///d:/dev/Giin/docs/ssot_architecture_and_er.md)
>   - 基本DB・22様式・`core_*` 詳細定義: [`docs/base_db_table_definitions.md`](file:///d:/dev/Giin/docs/base_db_table_definitions.md)
>   - 総務省・都道府県テンプレート列定義: [`docs/template_table_definitions.md`](file:///d:/dev/Giin/docs/template_table_definitions.md)
>   - 横断ロードマップ・履歴: [`TRACKS.md`](file:///d:/dev/Giin/TRACKS.md) / [`DROPS.md`](file:///d:/dev/Giin/DROPS.md)

---

## 1. リポジトリ責務と単一 SSoT 境界（完全片方向契約）

`d:\dev\Giin` 内の `[DP]`（Data Platform）がすべての原票・辞書を一元管理し、`[GI]`（Giin）およびモノレポ配下の `[FM]`（`fundmesh/`）へ **片方向でのみ** エクスポートする（`[DP]` から `[GI]` / `[FM]` 側出力ファイルへの逆参照、および `[GI]` 側からの PDF/OCR 直接参照は禁止）。

| 領域 | コード・入力正本 | 主な生成成果物 | 配信境界・制約 |
|:---|:---|:---|:---|
| **`[DP]` Data Platform** | `pipeline/`, `scraper.py`, `run_batch.py`, `scripts/`<br>正本: [`pipeline/paths.py`](file:///d:/dev/Giin/pipeline/paths.py)（`GIIN_PRIVATE_DATA_DIR` / `.local_paths.json` 経由、`D:\local_data\Giin\private\phase1_r7_refresh\base.db` 等・未設定時は `data/private/`）＋ [`party_colors.json`](file:///d:/dev/Giin/pipeline/cleansing/dictionaries/party_colors.json) | `data/political_funds_public.db`（12テーブル）<br>[`data.js`](file:///d:/dev/Giin/data.js)・[`member_name_db.json`](file:///d:/dev/Giin/data/giin/member_name_db.json)<br>[`party_colors.js`](file:///d:/dev/Giin/party_colors.js)・[`seijishikin_summary.js`](file:///d:/dev/Giin/seijishikin_summary.js) | `base.db`（外部配置推奨）および `public.db`（`> 100 MB`）は Git 管理外（`seijishikin_reports/` も同様） |
| **`[GI]` Giin UI** | `giin/`, `index.html`, `app.js`, `style.css`, `functions/`, `testing/giin/` | `dist/`（Cloudflare Pages `https://giin.sibw.dev/` 用 8 ファイル） | `file://` 直接閲覧と Cloudflare Pages 両立のため `data.js`（`window.DIET_DATA`・`data.json` 廃止）等すべて **単一ファイル `< 25 MiB`** を維持 |
| **`[FM]` FundMesh** | `fundmesh/`（同一リポジトリ配下・モノレポ統合済、`fundmesh/AGENTS.md` 参照） | 空間タイル JSON＋Compact D1 | `data/political_funds_public.db` **1 ファイルのみ**を片方向読取（`parties.color_hex` 内包・`party_colors.js` 参照禁止） |

---

## 2. 絶対不変条件（Hard Invariants / Deterministic-First 推測禁止境界）

AI による推測補完・暗黙フォールバックによるデータ汚染を防ぐため、以下を絶対不変条件とする：

1. **国会議員属性のソース制限・動的年齢計算（`[DP]` / `[GI]`）**
   - **情報源**: 一次情報源は衆議院・参議院公式サイトのみ。欠損補完の公認二次情報源は **Wikipedia / Wikidata のみ**とし、特定政党サイトや推測での補完は禁止する。
   - **生年月日の月日補完・性別表示**: 年（および月）が一次情報源と一致する場合にのみ月日を補完し、`secondary_fields`（`birthdate_day` / `birthdate_month_day` / `gender` 等）へ記録する。UI 上で二次情報源由来箇所および性別（`"男性"` / `"女性"`）は `.source-wiki` で識別表示する。
   - **年齢数値の非保持**: `base_diet_members` および `data.js` には生年月（日）のみ保持し年齢数値は保存しない。年齢は [`app.js`](file:///d:/dev/Giin/app.js) の `calculateAge(birthdate, refDate)` がアクセス当日基準で動的算出する（未判明時は `-`）。
   - **参考国民統計**: 国立社会保障・人口問題研究所「人口統計資料集(2024)」表12-8（2022年データ：平均 **48.2歳** / 中央値 **49.4歳**）を公認出典とし、有権者統計は掲載しない。
   - **正規化とインテリジェントマージ**: 属人フラグ `manualLock` は廃止済み。属性抽出（会派・都道府県/`日本国外`/`不明`・学校名・職歴除外・当選回数）の詳細仕様は [`giin/parsers.py`](file:///d:/dev/Giin/giin/parsers.py) および [`testing/giin/test_parsers.py`](file:///d:/dev/Giin/testing/giin/test_parsers.py) を正本とし、`scraper.py` 再取得時は二次補完属性・`base_diet_member_aliases` を非破壊で継承する。

2. **政治資金・名寄せの推測禁止境界（`[DP]`）**
   - **住所解決**: ローカルデジタル庁 ABR ジオコーダ REST サーバー（Port `8013`）のみを使用し、廃止済みのルールベース自治体推測を復活させない。
   - **名寄せ統合**: Embedding ER（[`pipeline/entity_resolution/`](file:///d:/dev/Giin/pipeline/entity_resolution)）は候補提示のみ行い、自動マージは禁止する（`merge_entities_cluster()` は人手承認済み CSV `decision == 'approve'` 経由でのみ実行）。
   - **収支金額の補正**: `seijishikin_overrides/<公開ID>.json` への記録は、原本 PDF 目視および会計恒等式検証を経た確定値のみ許可する。

3. **個人情報保護（匿名化ゲート）・Fail-Fast・アトミック永続化**
   - **匿名化ゲート**: `v_public_*` ビューから公開用 DB を出力する際、秘密列（`full_address`, `payer_address`, `payee_address`, `private_address_key`, `entity_id`）を SQL 射影で物理除外し、個人の `office_address` は空文字化する。
   - **Fail-Fast**: 必須リソース（`base.db`、`base_diet_members`、ABR Port `8013`、NTA 586 万社索引、[`party_colors.json`](file:///d:/dev/Giin/pipeline/cleansing/dictionaries/party_colors.json)）が不在・空・異常な場合はフォールバックせず即停止する。
   - **アトミック永続化と分割コミット**: 配信 JS/JSON は一時ファイル `.tmp` 経由で `os.replace()` 置換する。`base.db` 同期（`sync_batch_db_to_base_db`）および PDF 登録（`register_pdf_files`）は既定 **50 件分割コミット**（途中異常時は未確定バッチのみロールバック）を維持する。

---

## 3. 6 層パイプライン責務境界（L0〜L3 / Shift-Left 規約）と主要 CLI

### 3.1 レイヤー別の本来責務・Shift-Left 原則・アンチパターン

全体再 OCR を回避しつつ新旧 PDF で品質を再現可能にするため、パイプラインは **6 段階の単方向レイヤー** に厳密に責務分離する：

```text
[L0  : 画像前処理・OCR推論 (extractor.py)]                 ← セル検出・朱肉除去・Top-K候補・page_category/structured_json 完結保存
   ↓ (OCRゼロ / テキスト・構造化)
[L0.5: 様式別構造化パーサ (pipeline/forms/*)]              ← 金額/日付 raw_text 修復・脚注/小計/表頭漏出除外・同一頁 ditto 展開・6恒等式一意ソルバ
   ↓ (未エンリッチ相手先行のみ: 数十秒)
[L1  : クレンジング・名寄せエンリッチ (pipeline/cleansing/*)] ← 政党/団体 OCR 誤読補正 SSoT・住所 ABR・法人番号・Entity ID 付与
   ↓ (純粋 DB→DB 同期・既定 allow_pdf_fallback=False)
[L1.5: 正規化同期 (pipeline/base_db/sync.py & inserters.py)] ← batch.db→base.db 50件分割コミット（旧 batch.db 互換フォールバックのみ）
   ↓ (OCRゼロ / 検算・監査)
[L2  : 様式間・会計恒等式検算ゲート (reconcile_*)]          ← base.db 全体で恒等式・CROSS_FORM 監査 & raw_text 決定的検算
   ↓ (OCRゼロ / 公開成果物・ローカルD1)
[L3/Stage 4: 公開SSoT集計・団体間突合 (core_etl.py / FundMesh)] ← 匿名化射影・core_* 集計・突合（前工程漏れを前提としない防御ガードのみ）
```

| レイヤー | 正本ファイル | 本来責務（ここに必ず実装する処理） | 禁止される後工程漏れ（アンチパターン） |
|:---|:---|:---|:---|
| **`L0`** 画像前処理・OCR 推論 | [`pipeline/extractor.py`](file:///d:/dev/Giin/pipeline/extractor.py)<br>[`pipeline/column_constraints.py`](file:///d:/dev/Giin/pipeline/column_constraints.py) | レンダリング・デスクュー・短縦破線/朱肉除去・PARSeq Top-K 候補抽出・`page_category`（`その7/8/11/12/14/15`）および定型 `structured_json`（`その1, 2, 13, 17, 20`）の `batch.db` 完結保存 | `L1.5` 同期時に PDF を再オープンさせるメタデータ欠落、全体再 OCR の常態化 |
| **`L0.5`** 様式別構造化パーサ | [`pipeline/forms/`](file:///d:/dev/Giin/pipeline/forms)（`amount_repairs.py`, `details.py`, `summary.py`, `assets.py`, `cover.py`） | 縦罫線 `1`/カンマ余剰ゼロ/日付連結/単位枠 `100`/`form_13.exp_grants` 修復（明細＋小計両方）、脚注・融合フッタ・表頭/小計漏出除外、同一頁 ditto（`〃`/`同上`）展開、都県 2 段組・番号コード行対応、Top-K 候補からの一意性ガード付き 6 恒等式解決（`unique_solved` のみ） | これらのパーサ修復を `inserters.py`・`core_etl.py`・単発 `scripts/repair_*.py` のみに閉じて実装すること（`L1` で付与した `entity_id` の `_stale_ent` 破棄の原因になる） |
| **`L1`** クレンジング・名寄せ | [`pipeline/cleansing/`](file:///d:/dev/Giin/pipeline/cleansing)（`name.py`, `address.py`, `occupation.py`）<br>[`pipeline/entity_id/`](file:///d:/dev/Giin/pipeline/entity_id) | 相手先様式未エンリッチ行への差分エンリッチ、文脈付き政党/団体 OCR 誤読補正（**単一 SSoT**：`大分県目田市` 等の実在地名を保護）、attached ditto ノイズ除去・`is_ditto_token`/`is_subtotal_leak_name`/`is_non_entity_reference_name` 共通述語提供、ABR/NTA 索引付与 | `org_matching.py`・`core_etl.py` への OCR 誤読正規表現・ditto/漏出判定の重複定義、無文脈の文字置換、自動名寄せマージ |
| **`L1.5`** 純粋 DB 同期 | [`pipeline/base_db/sync.py`](file:///d:/dev/Giin/pipeline/base_db/sync.py)<br>[`pipeline/base_db/inserters.py`](file:///d:/dev/Giin/pipeline/base_db/inserters.py) | `batch.db` → `base.db` の純粋 DB 同期（既定 `allow_pdf_fallback=False`）、`entity_sequences` 双方同期・非破壊衝突リマップ、50 件分割コミット。`inserters.py` 内の `raw_text` 修復呼び出しは `pipeline/forms/amount_repairs.py` を参照する旧 `batch.db` 互換セーフティネットに限定 | 通常同期での暗黙の PDF 再オープン・再 OCR、`inserters.py` への独自修復ロジックの重複追加 |
| **`L2`** 検算ゲート | [`pipeline/base_db/reconcile_*.py`](file:///d:/dev/Giin/pipeline/base_db) | `base.db` 全体での会計恒等式チェック（`INCOME_BREAKDOWN_MISMATCH`, `SUMMARY_*_MISMATCH`, `CROSS_FORM_*`）と様式間整合・監査出力 | 単一セル誤読や恒等式複数解の推測確定（一意根拠のない上書き） |
| **`L3 / Stage 4`** 公開 SSoT・突合 | [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py)<br>[`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py)<br>`fundmesh/` | 匿名化射影・`core_*` 集計・団体間突合・UI 配信物/ローカル D1 生成。前工程漏出チェックは `pipeline/cleansing/name.py` 共通述語の防御的インポートのみに留める | `core_etl.py` 側で独自 ditto 展開・独自小計漏出正規表現・独自 OCR 補正を増設すること |

- **全体再 OCR 回避**: パーサや名寄せ・集計ロジック改修のために全体再 OCR を行わない（新規様式やセル分割異常の特定 `job_id` のみに限定）。
- **恒等式ソルバの一意性厳守**: [`pipeline/identity_solver.py`](file:///d:/dev/Giin/pipeline/identity_solver.py) の自動採用は解が一意（`status == "unique_solved"`）の場合のみ許可し、`ambiguous` / `unsolved` は `needs_review` / VLM・目視確認へ回す。
- **検証と反映**: 本番リモート反映前に `exporters.py`・`build_pages_dist.py`・FundMesh ローカル連携で数値と実画面を確認する。

### 3.2 主要 CLI コマンド早見表

| 用途 | コマンド例 | 補足 |
|:---|:---|:---|
| 国会議員 全件取得→`base.db` 格納＆出力 | `python scraper.py` | テスト時は `-t`（本番 `base.db` 非汚染・`data_full.js` 退避）、`-r` で復元 |
| 国会議員 指定ID更新 / Wiki補完 | `python scraper.py -i 001,006` / `--wiki-enrich` | 欠損補完は `--wiki-enrich -i 056,226`、DB 格納のみは `--no-export` |
| `base.db` → 公開成果物 個別出力 | `python -m pipeline.exporters --public-db ... --data-js data.js --member-name-db data/giin/member_name_db.json --party-colors-js party_colors.js --summary-js seijishikin_summary.js` | 必要な出力フラグのみ指定可（[`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py)） |
| Stage 4 SSoT 一括再構築＆監査 | `python scripts/run_phase1_refresh.py --production --stage4-only` | Stage 0 整合ガード（[`pipeline/db_guard.py`](file:///d:/dev/Giin/pipeline/db_guard.py)）後に `core_*` 再構築＋全成果物出力＋整合監査を実行 |
| 安全スナップショット取得 | `python scripts/backup_private_dbs.py` | WAL 非依存の `backup()` で検証済スナップショット作成（`--include-all` / `--upload-gdrive` 対応） |
| Cloudflare Pages `dist/` 生成・検査 | `python scripts/build_pages_dist.py` | 全配信ファイルの `< 25 MiB` 上限を検証 |

---

## 4. 検証ゲート & 並列エージェント運用規約（Neon / Carbon 最適化）

### 4.1 変更スコープ別の最小十分検証ゲート

変更内容に応じて過剰な全件再実行を避けつつ、該当スコープのゲートを必ず全通過させること：

| 変更領域 | 必須検証コマンド | 合格基準 |
|:---|:---|:---|
| **`[GI]` UI・パーサー・静的資産のみ** | `.venv\Scripts\python.exe testing/run_test_suite.py --scope giin` | Gate 1・Gate 2 (`testing/giin/*`)・Gate 3・Gate 4 全合格（ABR 不要・数秒） |
| **`[DP]` SSoT・エクスポータ単体変更** | `.venv\Scripts\python.exe -m unittest testing/dp/test_core_ssot.py testing/dp/test_abr_and_nta_api.py -v` | 変更領域関連の単体テスト全合格 |
| **`[FM]` FundMesh (`fundmesh/`) 変更** | `fundmesh/` にて `python -m unittest discover -s scripts -p "test_*.py" -v`、`npm test`、`npm run build` | Python・Vitest・TS/Vite ビルド全合格 |
| **全体統合・マージ前最終検証** | `.venv\Scripts\python.exe scripts/start_abr_server.py` 後に `.venv\Scripts\python.exe testing/run_test_suite.py` | Gate 1〜4（`scope=all`）および `py_compile` 全項目 Exit `0` |

### 4.2 並列エージェント・Worktree 安全規約

1. **既存 WIP がある場合の隔離 (`git worktree`)**: `git status` 上に他タスクの未コミット変更（例: 継続中のパイプライン改修やデータ抽出結果）が存在する場合、作業ツリーへ直接上書き・一括 `git add` を行わず、専用 `git worktree` で隔離実装・検証・Push すること。
2. **共有ローカルサービス（ABR Port `8013`）の保護**: `scripts/start_abr_server.py --stop` は他セッションまたはバックグラウンドのバッチ抽出・テストプロセスが ABR を利用中の場合に障害を引き起こすため、共有環境では無断停止しないこと。
3. **排他と非破壊原則**: `data/private/phase1_r7_refresh/base.db` への接続は WAL モード・`timeout=30.0` 以上・50 件分割コミットを前提とし、既存テーブルの破壊的マイグレーションを単発スクリプトで無断実行しないこと。
4. **`TRACKS.md` / `DROPS.md` の毎回更新（必須）**: `[DP]`・`[GI]`・`[FM]` のいずれの領域であっても、機能追加・バグ修正・仕様変更・リファクタリング・運用/リポジトリ構成変更を実施した際は、**毎回必ず同一コミットまたは同一 PR 内で [`TRACKS.md`](file:///d:/dev/Giin/TRACKS.md)（該当 Track ステータス）および完了時は [`DROPS.md`](file:///d:/dev/Giin/DROPS.md)（実装済 Drop 一覧・アーカイブ）を更新してから Push すること**（更新漏れを禁止）。
5. **本番デプロイの既定範囲（本番 DB 除外）**: 通常、ユーザーが「本番デプロイ」と指示した場合は、本番 DB（Cloudflare リモート D1）への書込・シードを含まない Workers・静的アセットのみのデプロイ（`fundmesh/` の `npm run deploy` / `npm run deploy:no-db`）として扱う。リモート D1 への投入（`seed_d1.py --remote` / `--remote --diff`）は、ユーザーが本番 DB 反映を明示的に指示した場合にのみ実行すること。
6. **Git Push 後の GitHub Actions CI 自動テスト結果確認（必須）**: `origin/main`（または PR ブランチ）へ `git push` した後は、`gh run list --repo sibw-dev/Giin --workflow ci-tests.yml --limit 1` および `gh run watch <run_id> --repo sibw-dev/Giin --exit-status` で `ci-tests.yml` の実行結果（`test` / `fundmesh` 両ジョブ）を確認し、失敗時は `gh run view <run_id> --log-failed` で原因を特定・解消してから完了報告すること。

### 4.3 コードベース探索（SpannerCG / ローカル Spanner Omni 活用規約）

本リポジトリは `spannercg.json`（`sibw-dev/Giin`）およびローカル Spanner Omni（`localhost:15000` / `spannercg-omni` コンテナ）でコードグラフを構築済みであり、Antigravity のグローバル MCP 設定（`mcp_config.json`、`--path D:\dev\Giin`）により全セッションから利用可能である。

1. **探索時の優先利用**: アーキテクチャ調査・関数/クラス定義・呼び出し元・影響範囲・関連テストの特定時は、複数回のファイル検索や全行読込を行う前に MCP ツール `spannercg_explore` を優先使用する（クエリは日本語自然文ではなく、シンボル名・ファイル名・英語キーワードで指定すること）。
2. **インデックス差分同期**: ファイル追加・移動・大幅なリファクタリング後は、必要に応じて `spannercg sync` でローカル Spanner Omni のグラフを差分更新する（`spannercg.json` の `repoId` で自動バインド）。
3. **共有コンテナ保護と停止時の復旧**: `spannercg-omni` コンテナは他セッションと共有されるため無断停止・削除しないこと。`ECONNREFUSED` 時は WSL2 `Ubuntu` のアイドル停止が原因のため、`Start-Process wsl -ArgumentList "-d Ubuntu -- sleep infinity" -WindowStyle Hidden` で起動する（コンテナは `--restart unless-stopped` により自動起動）。利用不可時は通常のファイル読込・検索へフォールバックする。

---

## 5. DB エクスポート CSV フォーマット標準規約

SQLite DB（基本 DB・バッチ抽出 DB・公開 DB 等）のテーブルまたはビューを CSV へエクスポートする際は、以下を標準仕様とする：

1. **ヘッダ行構成（必須）**:
   - **1 行目**: カラム物理名（英語識別子。例: `report_uid`, `fiscal_year`, `org_name_raw`）
   - **2 行目**: カラム論理名（テーブル定義書準拠の日本語名称。例: `論理報告書ID`, `対象会計年度`, `政治団体の名称_原文`）
   - **3 行目以降**: データ行（0 件の空テーブルでも 1・2 行目は必ず出力）
2. **DB の `NULL` と `0` の判別（必須）**:
   - 原本から未検知の項目は空文字や `0` で補完せず **`NULL`** として登録・出力し、原本に **`0`**（数値 `0`・チェックなし `0`）がある項目は **`0`** のまま出力する。
3. **文字コード**: Excel 文字化け防止と Python 連携の両立のため、**UTF-8 with BOM（`encoding='utf-8-sig'`）** で出力する。
