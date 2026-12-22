// Ghép static/style.css từ frontend/styles/index.css. Tách khỏi build.mjs để tests/ dựng được CSS mà không cần
// esbuild (chỉ cần Node): tests/test_don_css.py đo cỡ file này từ chính mã nguồn.
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { darkLayer } from "./dem.mjs";

const here = dirname(fileURLToPath(import.meta.url));

// Bỏ chú thích khỏi file build (chú thích vẫn nằm nguyên trong frontend/styles). Giữ dòng "/* --- tên file --- */"
// để biết luật đến từ file nào. Không đụng chuỗi ("/* ... */" trong content) và url(...).
// Khoảng 15% cỡ file gốc, 30% sau khi nén: chú thích tiếng Việt nén kém hơn mã CSS.
export function stripComments(css) {
  let out = "";
  let i = 0;
  const n = css.length;
  while (i < n) {
    const c = css[i];
    if (c === '"' || c === "'") {
      let j = i + 1;
      while (j < n && css[j] !== c) j += css[j] === "\\" ? 2 : 1;
      out += css.slice(i, j + 1);
      i = j + 1;
      continue;
    }
    if (c === "u" && css.startsWith("url(", i) && !/["']/.test(css[i + 4] || "")) {
      const j = css.indexOf(")", i);
      const end = j < 0 ? n : j + 1;
      out += css.slice(i, end);
      i = end;
      continue;
    }
    if (c === "/" && css[i + 1] === "*") {
      const j = css.indexOf("*/", i + 2);
      let end = j < 0 ? n : j + 2;
      if (css.startsWith("/* ---", i)) {
        out += css.slice(i, end);
        i = end;
        continue;
      }
      // Chú thích đứng riêng một dòng: bỏ luôn cả dòng.
      const lineStart = out.lastIndexOf("\n") + 1;
      const after = css.slice(end).match(/^[ \t]*(\n|$)/);
      if (after && /^[ \t]*$/.test(out.slice(lineStart))) {
        out = out.slice(0, lineStart);
        end += after[0].length;
      }
      i = end;
      continue;
    }
    out += c;
    i++;
  }
  // Bỏ khoảng trắng cuối dòng và mọi dòng trống: file build không ai đọc tay, nhẹ hơn một chút khi nén.
  return out.replace(/[ \t]+$/gm, "").replace(/\n{2,}/g, "\n");
}

export function buildCss(stylesDir = resolve(here, "styles")) {
  const indexCss = readFileSync(resolve(stylesDir, "index.css"), "utf8");
  const bundledCss = indexCss
    .split("\n")
    .map((line) => {
      const m = line.match(/^\s*@import\s+["'](.+?)["']\s*;/);
      if (!m) return line;
      const partPath = resolve(stylesDir, m[1]);
      return `/* --- ${m[1]} --- */\n` + readFileSync(partPath, "utf8").trim();
    })
    .join("\n\n") + "\n";

  // Giao diện tối "Studio Đêm" (data-dem trên thẻ html): chép mọi luật nền sáng sang nền tối và đổi màu (dem.mjs),
  // kẹp giữa hai file chỉnh tay. Không có data-dem thì nền tối vẫn là Terminal như cũ.
  const dem = darkLayer(bundledCss);
  const demBefore = readFileSync(resolve(stylesDir, "themes/dem-truoc.css"), "utf8").trim();
  const demAfter = readFileSync(resolve(stylesDir, "themes/dem-a.css"), "utf8").trim();
  const css =
    bundledCss +
    "\n/* --- ./themes/dem-truoc.css --- */\n" + demBefore +
    "\n\n/* --- Studio Đêm: " + dem.rules + " luật chép từ giao diện sáng, tự tạo bởi frontend/dem.mjs, đừng sửa tay --- */\n" +
    dem.css +
    "\n/* --- ./themes/dem-a.css --- */\n" + demAfter + "\n";
  return { css: stripComments(css), rules: dem.rules, frames: dem.frames };
}

// node css.mjs: in CSS ra stdout (không ghi file).
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.stdout.write(buildCss().css);
}
