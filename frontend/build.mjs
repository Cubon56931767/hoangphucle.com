// Build static/anim.js từ frontend/src/main.tsx và static/style.css từ frontend/styles/index.css.
// Mac Mini không cần Node, chỉ cần file kết quả.
import { build } from "esbuild";
import { copyFileSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { buildCss } from "./css.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));

const license = readFileSync(new URL("./node_modules/@animate-ui/react/LICENSE.md", import.meta.url), "utf8")
  .split("\n")
  .slice(0, 3)
  .join(" ")
  .trim();

await build({
  entryPoints: ["src/main.tsx"],
  outfile: "../static/anim.js",
  bundle: true,
  minify: true,
  format: "iife",
  target: ["es2020", "safari15"],
  jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
  legalComments: "eof",
  banner: {
    js:
      "/* hoangphucle.com: hiệu ứng chuyển động. Mã nguồn ở frontend/src/main.tsx.\n" +
      " * Dùng AnimateUI (" + license + ", https://animate-ui.com),\n" +
      " * Motion (MIT, https://motion.dev), Preact (MIT, https://preactjs.com). */",
  },
  // Preact thay cho React lúc build: cùng cách viết, nhưng nhẹ hơn khoảng 200 KB.
  alias: {
    react: "preact/compat",
    "react-dom": "preact/compat",
    "react-dom/client": "preact/compat/client",
    "react/jsx-runtime": "preact/jsx-runtime",
  },
  logLevel: "info",
});

// Trình soạn LaTeX Editor (/latex): CodeMirror 6 và pdf.js, chỉ nạp ở trang soạn. pdf.js cần file worker riêng.
await build({
  entryPoints: ["src/latex/soan.ts"],
  outfile: "../static/latex/soan.js",
  bundle: true,
  minify: true,
  format: "esm",
  target: ["es2022", "safari16"],
  legalComments: "eof",
  banner: {
    js:
      "/* hoangphucle.com: LaTeX Editor. Mã nguồn ở frontend/src/latex/.\n" +
      " * Dùng CodeMirror (MIT, https://codemirror.net), pdf.js (Apache-2.0, https://mozilla.github.io/pdf.js). */",
  },
  logLevel: "info",
});
copyFileSync(new URL("./node_modules/pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url),
  resolve(__dirname, "../static/latex/pdf.worker.min.mjs"));

// Trang luyện code Python (/trang-khach/luyen-code/): ô soạn CodeMirror 6 và phần điều khiển hộp cát.
await build({
  entryPoints: ["src/luyen-code/trang.ts"],
  outfile: "../static/luyen-code/trang.js",
  bundle: true,
  minify: true,
  format: "esm",
  target: ["es2022", "safari16"],
  legalComments: "eof",
  banner: {
    js:
      "/* hoangphucle.com: Luyện code dữ liệu. Mã nguồn ở frontend/src/luyen-code/.\n" +
      " * Dùng CodeMirror (MIT, https://codemirror.net). */",
  },
  logLevel: "info",
});

// Ghép các lớp CSS từ frontend/styles/index.css sang ../static/style.css (cách ghép ở css.mjs).
const { css: fullCss, rules: demRules, frames: demFrames } = buildCss(resolve(__dirname, "styles"));
writeFileSync(resolve(__dirname, "../static/style.css"), fullCss, "utf8");
console.log("  ../static/style.css  " + (Buffer.byteLength(fullCss, "utf8") / 1024).toFixed(1) + "kb" +
  " (Studio Đêm: " + demRules + " luật, " + demFrames + " keyframes)");

