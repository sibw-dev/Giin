# Gemini Web アプリ（Skills ＋ Task モード）用スキル一式

Google Gemini Web アプリ（`https://gemini.google.com/`）の **スキル（Skills）** 機能（旧 Gems 後継）と **Task モード** を使い、API 従量課金なしで政治資金収支報告書 PDF の目視検算を行うためのスキル定義集です。

## 収録スキル

| スキル名（ディレクトリ） | 用途 | 同梱ファイル |
|:---|:---|:---|
| [`muse-summary-visual-audit/`](muse-summary-visual-audit/SKILL.md) | 収支総括表（`その2`・`その3〜6`・`その13`）18 項目抽出・6 会計恒等式検算・`Muse` シート `D:V` / `AG` 入力 | `SKILL.md`、`references/prefecture_format_notes.md`（47都道府県＋総務省 95 エントリ） |
| [`diet-clause-visual-audit/`](diet-clause-visual-audit/SKILL.md) | `国会議員関係政治団体 = 1` かつ `号数空` の表紙（`その1`）右欄目視チェック・号数確定（`1号`/`2号`/`3号`/`みなし1号`/複合） | `SKILL.md` |

## 1. Gemini Web アプリへの登録手順（初回のみ）

1. ブラウザで `https://gemini.google.com/` を開く。
2. メニューから **[カスタマイズ] ＞ [スキル] ＞ [スキルを追加] ＞ [ファイルのアップロード]** を開く。
3. 以下のいずれかをアップロードして保存する（ZIP パッケージは Git 管理外の `data/private/gemini_skills/` に生成）：
   - **推奨（ZIP 一括登録）**:
     - `data/private/gemini_skills/muse-summary-visual-audit.zip`（`references/prefecture_format_notes.md` 同梱）
     - `data/private/gemini_skills/diet-clause-visual-audit.zip`
   - **単体登録**: 各ディレクトリの `SKILL.md` をそのまま選択しても利用可能（ただし総括表検算は 47 都道府県リファレンス込みの ZIP 登録を推奨）。

## 2. Gemini Task モードでの実行プロンプト例

入力欄のモードを **`Chat` から `Task` に切り替え**、`@` でスキルと対象スプレッドシートを指定します。1 タスクあたりの件数を抑えると精度・上限管理が安定します（総括表は 5〜10 件、表紙のみ監査は 10〜15 件目安）。

### A. 総括表 18 項目検算（`Muse` シート）

```text
@muse-summary-visual-audit @Muse
Muse シートの 858〜867 行目（AE列が「未反映」の10件）について、A列のPDFを開いて総括表を読み取り、6会計恒等式（W:AB列）が一致することを確認して D列・E:V列・AG列 を入力してください。
※ A:C列 および W:AF列（数式・report_uid・Entity ID・DB反映ステータス・sync_note）は変更しないでください。
※ 分冊後半未発見・判読不能セルは推測や0を入れず空欄のまま AG列に理由を書いてください。
```

### B. 国会議員関係政治団体「号数空」表紙目視監査（`DietClause` シート）

```text
@diet-clause-visual-audit @DietClause
DietClause シートの 2〜16 行目（15件）について、A列のPDF表紙（その1）右欄「国会議員関係政治団体の区分」を拡大確認し、I:P列（disposition〜visual_note）を入力してください。
※ A:H列は変更しないでください。左欄「資金管理団体」と混同せず、チェック印のない号数を団体名から推測しないでください。
```

## 3. ローカル DB への反映

- **`Muse` シート入力完了後**:
  ```powershell
  D:\dev\Giin\.venv\Scripts\python.exe scripts/sync_muse_sheet_overrides.py --sync-overrides
  # 内容確認後
  D:\dev\Giin\.venv\Scripts\python.exe scripts/sync_muse_sheet_overrides.py --sync-overrides --execute
  ```
- **原本チェック結果の取り扱い**: `source_error_corrected` や `diet_candidate_only_clause_blank`・`not_diet_related` と判定された行は、推測で自動補正せず目視根拠（`AG` 列 / `P` 列）を確認した上で `base.db` または `seijishikin_overrides/R7_verified.json` へ反映してください。
