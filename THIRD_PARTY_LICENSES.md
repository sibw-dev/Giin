# Third-Party Licenses (`Giin` / `[DP]` Data Platform)

本リポジトリは [MIT License](LICENSE) の下で公開されていますが、実行・ビルド・解析において以下のサードパーティ製オープンソースソフトウェアを利用しています。各ソフトウェアのライセンス・著作権表示は、それぞれの配布パッケージおよび公式リポジトリに従います。

## Python 依存パッケージ一覧

| パッケージ | ライセンス | 配布元 / URL | 備考 |
| :--- | :--- | :--- | :--- |
| `requests` | Apache-2.0 | https://requests.readthedocs.io | Apache-2.0 通知継承（[NOTICE](NOTICE) 参照） |
| `beautifulsoup4` | MIT | https://www.crummy.com/software/BeautifulSoup/ | |
| `lxml` | BSD-3-Clause | https://lxml.de/ | |
| `pypdf` | BSD-3-Clause | https://github.com/py-pdf/pypdf | |
| `Pillow` | MIT-CMU (HPND) | https://python-pillow.org/ | |
| `numpy` | BSD-3-Clause | https://numpy.org/ | |
| `pandas` | BSD-3-Clause | https://pandas.pydata.org/ | |
| `pypdfium2` | `(Apache-2.0 OR BSD-3-Clause) AND LicenseRef-PdfiumThirdParty` | https://github.com/pypdfium2-team/pypdfium2 | PDFium 本体および同梱サードパーティ（`LicenseRef-PdfiumThirdParty.txt`）の通知要件に準拠。再配布時は同梱ライセンス文書を保持すること |
| `pdfplumber` | MIT | https://github.com/jsvine/pdfplumber | |
| `opencv-python-headless` | Apache-2.0 | https://github.com/opencv/opencv-python | Apache-2.0 通知継承 |
| `rapidocr-onnxruntime` | Apache-2.0 | https://github.com/RapidAI/RapidOCR | Apache-2.0 通知継承 |
| `reportlab` | BSD-3-Clause | https://www.reportlab.com/ | |
| `openvino` | Apache-2.0 | https://docs.openvino.ai/ | オプション（Intel NPU ハイブリッド OCR 加速用） |
| `ndlocr-lite` | CC BY 4.0 | https://github.com/ndl-lab/ndlocr-lite | **国立国会図書館（NDL Lab）** 提供。本リポジトリでは **改変せず** 外部依存パッケージとして実行時に利用。同梱モデル（DEIM / PARSeq 等）および依存パッケージのライセンス詳細は同パッケージ内 `LICENCE` および `LICENCE_DEPENDENCEIES` を参照 |
| `cryptography` | Apache-2.0 OR BSD-3-Clause | https://cryptography.io/ | |
| `openpyxl` | MIT | https://openpyxl.readthedocs.io/ | |
| `PyYAML` | MIT | https://pyyaml.org/ | |
| `onnxruntime` / `onnxruntime-directml` | MIT | https://onnxruntime.ai/ | Windows DirectML 環境では `onnxruntime-directml` を利用 |
| `tokenizers` | Apache-2.0 | https://github.com/huggingface/tokenizers | オプション（Embedding 名寄せ候補提示用） |
| `orjson` | Apache-2.0 OR MIT | https://github.com/ijl/orjson | オプション（FundMesh 空間タイル・Compact D1 JSON シリアライズ高速化用） |
| `certifi` | MPL-2.0 | https://github.com/certifi/python-certifi | 推移的依存（無改変利用） |
| `tqdm` | MPL-2.0 AND MIT | https://tqdm.github.io/ | 推移的依存（無改変利用） |

## 確認上の注記

- 本リポジトリは上記の依存ライブラリ本体を同梱・再配布していません（利用者が `pip install -r requirements.txt` により各配布元から取得します）。
- `ndlocr-lite` の帰属表示については [NOTICE](NOTICE) にも記載しています。
- 収録・参照する公的データおよび二次情報源（衆議院・参議院・総務省・47都道府県選挙管理委員会・国立社会保障・人口問題研究所・デジタル庁 ABR・国税庁法人番号公表サイト・Wikipedia / Wikidata）の規約は、各出典元の公式規定に従います（`README.md` 参照）。
