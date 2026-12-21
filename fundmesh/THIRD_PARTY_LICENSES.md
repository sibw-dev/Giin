# Third-Party Licenses (`FundMesh`)

本リポジトリの `fundmesh/` はルート [MIT License](../LICENSE) の下で公開されていますが、ビルド・実行・テストにおいて以下の主要サードパーティ製オープンソースソフトウェアを利用しています。各ソフトウェアのライセンス・著作権表示は、それぞれの配布パッケージおよび公式リポジトリに従います。

## npm 依存パッケージ一覧（`package.json` 主要依存）

| パッケージ | 種別 | ライセンス | 配布元 / URL |
| :--- | :---: | :--- | :--- |
| `react` | dependencies | MIT | https://react.dev/ |
| `react-dom` | dependencies | MIT | https://react.dev/ |
| `sigma` | dependencies | MIT | https://www.sigmajs.org/ |
| `graphology` | dependencies | MIT | https://graphology.github.io/ |
| `lucide-react` | dependencies | ISC | https://lucide.dev/ |
| `@vis.gl/react-google-maps` | dependencies | MIT | https://visgl.github.io/react-google-maps/ |
| `@cloudflare/workers-types` | devDependencies | MIT OR Apache-2.0 | https://github.com/cloudflare/workerd |
| `@tailwindcss/vite` | devDependencies | MIT | https://tailwindcss.com/ |
| `tailwindcss` | devDependencies | MIT | https://tailwindcss.com/ |
| `@testing-library/react` | devDependencies | MIT | https://testing-library.com/ |
| `@types/node` | devDependencies | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped |
| `@types/react` | devDependencies | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped |
| `@types/react-dom` | devDependencies | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped |
| `@vitejs/plugin-react` | devDependencies | MIT | https://github.com/vitejs/vite-plugin-react |
| `jsdom` | devDependencies | MIT | https://github.com/jsdom/jsdom |
| `typescript` | devDependencies | Apache-2.0 | https://www.typescriptlang.org/ |
| `vite` | devDependencies | MIT | https://vite.dev/ |
| `vitest` | devDependencies | MIT | https://vitest.dev/ |
| `wrangler` | devDependencies | Apache-2.0 OR MIT | https://github.com/cloudflare/workers-sdk |

## 確認上の注記

- 推移的依存パッケージのライセンス詳細は、`npm install` 後の `node_modules/` 内各パッケージの `LICENSE` および `package.json` を参照してください。
- 表示する政治資金データの出典・利用規約については、`README.md` および上流 `Giin` リポジトリ（`THIRD_PARTY_LICENSES.md` / `NOTICE`）に従います。
