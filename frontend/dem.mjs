// Dựng giao diện tối "Studio Đêm" từ chính các luật của giao diện sáng "Studio".
//
// Ý tưởng: mọi luật CSS chỉ áp cho nền sáng (bộ chọn có [data-theme="light"]) được chép thêm một bản
// cho nền tối khi thẻ html có data-dem, rồi đổi màu theo vai trò của từng thuộc tính:
//   - màu chữ tối thành màu chữ sáng, nền sáng thành nền tối, viền mờ đen thành viền mờ trắng,
//   - bóng đổ giữ màu đen nhưng đậm hơn, màu nhấn và dải chuyển màu sáng lên cho dễ đọc trên nền tối.
// Bản sáng không bị đổi một ký tự nào. Sửa bản sáng thì bản tối tự theo ở lần build sau.
// Phần chỉnh tay (bảng màu chính, nền cực quang, gỡ hiệu ứng CRT của Terminal) nằm ở
// styles/themes/dem-truoc.css (nạp trước phần tự tạo) và styles/themes/dem-a.css (nạp sau cùng).

const SCOPE = 'html[data-dem]:not([data-theme="light"])';
const LIGHT = '[data-theme="light"]';
const NOT_LIGHT = ':not([data-theme="light"])';

// ---------- Đọc CSS thành cây ----------

function parse(css) {
  let i = 0;
  const n = css.length;

  function skipComment() {
    const end = css.indexOf("*/", i + 2);
    i = end < 0 ? n : end + 2;
  }

  function readUntil(stops) {
    // Đọc tới ký tự dừng ở cấp ngoài cùng, bỏ qua chú thích, chuỗi và ngoặc tròn.
    let out = "";
    let depth = 0;
    while (i < n) {
      const c = css[i];
      if (c === "/" && css[i + 1] === "*") {
        skipComment();
        continue;
      }
      if (c === '"' || c === "'") {
        const start = i;
        i++;
        while (i < n && css[i] !== c) i += css[i] === "\\" ? 2 : 1;
        i++;
        out += css.slice(start, i);
        continue;
      }
      if (c === "(") depth++;
      if (c === ")") depth--;
      if (depth === 0 && stops.includes(c)) return out;
      out += c;
      i++;
    }
    return out;
  }

  function readBlockRaw() {
    // Đang đứng sau dấu {: đọc nguyên khối tới dấu } khớp.
    let depth = 1;
    const start = i;
    while (i < n && depth > 0) {
      const c = css[i];
      if (c === "/" && css[i + 1] === "*") {
        skipComment();
        continue;
      }
      if (c === '"' || c === "'") {
        i++;
        while (i < n && css[i] !== c) i += css[i] === "\\" ? 2 : 1;
        i++;
        continue;
      }
      if (c === "{") depth++;
      if (c === "}") depth--;
      i++;
    }
    return css.slice(start, i - 1);
  }

  function parseList(endOnBrace) {
    const nodes = [];
    while (i < n) {
      while (i < n && /\s/.test(css[i])) i++;
      if (css[i] === "/" && css[i + 1] === "*") {
        skipComment();
        continue;
      }
      if (i >= n) break;
      if (css[i] === "}") {
        if (endOnBrace) {
          i++;
          return nodes;
        }
        i++;
        continue;
      }
      const head = readUntil(["{", ";", "}"]).trim();
      if (css[i] === ";") {
        i++;
        nodes.push({ type: "stmt", text: head });
        continue;
      }
      if (css[i] !== "{") break;
      i++;
      if (head.startsWith("@")) {
        const name = head.slice(1).split(/[\s(]/)[0].toLowerCase();
        if (["media", "supports", "container", "layer", "document"].includes(name)) {
          nodes.push({ type: "group", head, children: parseList(true) });
        } else {
          nodes.push({ type: "atraw", name, head, body: readBlockRaw() });
        }
      } else {
        nodes.push({ type: "rule", selector: head, body: readBlockRaw() });
      }
    }
    return nodes;
  }

  return parseList(false);
}

// ---------- Bộ chọn ----------

function splitTop(text, sep) {
  const parts = [];
  let depth = 0;
  let quote = null;
  let cur = "";
  for (let k = 0; k < text.length; k++) {
    const c = text[k];
    if (quote) {
      cur += c;
      if (c === "\\") {
        cur += text[++k] || "";
      } else if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'") quote = c;
    if (c === "(" || c === "[") depth++;
    if (c === ")" || c === "]") depth--;
    if (c === sep && depth === 0) {
      parts.push(cur);
      cur = "";
      continue;
    }
    cur += c;
  }
  parts.push(cur);
  return parts;
}

function isLightSelector(sel) {
  return sel.split(NOT_LIGHT).join("").includes(LIGHT);
}

function toDark(sel) {
  const hold = "\u0000KHONGSANG\u0000";
  let s = sel.split(NOT_LIGHT).join(hold);
  if (s.includes('html[data-theme="light"]')) {
    s = s.split('html[data-theme="light"]').join(SCOPE);
  } else {
    s = s.split(LIGHT).join('[data-dem]:not([data-theme="light"])');
  }
  return s.split(hold).join(NOT_LIGHT);
}

// ---------- Màu ----------

const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

function hexToRgba(hex) {
  let h = hex.slice(1);
  if (h.length === 3 || h.length === 4) h = [...h].map((c) => c + c).join("");
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  const a = h.length === 8 ? parseInt(h.slice(6, 8), 16) / 255 : 1;
  return [r, g, b, a];
}

function rgbToHsl(r, g, b) {
  r /= 255;
  g /= 255;
  b /= 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  let h = 0;
  let s = 0;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h /= 6;
  }
  return [h, s, l];
}

function hslToRgb(h, s, l) {
  if (s === 0) return [l * 255, l * 255, l * 255];
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const f = (t) => {
    if (t < 0) t += 1;
    if (t > 1) t -= 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  };
  return [f(h + 1 / 3) * 255, f(h) * 255, f(h - 1 / 3) * 255];
}

function fmt([r, g, b, a]) {
  const R = Math.round(clamp(r, 0, 255));
  const G = Math.round(clamp(g, 0, 255));
  const B = Math.round(clamp(b, 0, 255));
  const A = Math.round(clamp(a, 0, 1) * 1000) / 1000;
  if (A >= 1) return "#" + [R, G, B].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `rgba(${R}, ${G}, ${B}, ${A})`;
}

// Đổi một màu theo vai trò: "chu" (màu chữ), "nen" (nền), "vien" (viền), "bong" (bóng đổ), "nhan" (màu nhấn).
export function mapColor(rgba, role) {
  const [r, g, b, a] = rgba;
  const [h, s, l] = rgbToHsl(r, g, b);
  const neutral = s < 0.18 || l > 0.97 || l < 0.04;
  const make = (L, S = s) => [...hslToRgb(h, clamp(S, 0, 1), clamp(L, 0, 1)), a];

  if (role === "chu") {
    if (l >= 0.55) return [r, g, b, a];
    if (neutral) return make(clamp(1 - l * 0.85, 0.66, 0.96), s);
    return make(clamp(0.92 - l * 0.45, 0.66, 0.84), Math.min(s, 0.9));
  }
  if (role === "nhan") {
    if (neutral) return l > 0.5 ? make(0.12 + (1 - l) * 0.5) : make(clamp(1 - l, 0.7, 0.94));
    return make(clamp(l < 0.62 ? l + (0.66 - l) * 0.8 : l, 0.55, 0.86), Math.min(s, 0.92));
  }
  if (role === "bong") {
    if (l > 0.85 && neutral) return [255, 255, 255, a * 0.07];
    if (neutral || l < 0.2) return [0, 0, 0, clamp(a * 2.4, 0, 0.62)];
    return [...make(clamp(l + 0.1, 0.45, 0.72)).slice(0, 3), clamp(a * 1.3, 0, 0.6)];
  }
  if (role === "vien") {
    if (neutral) {
      if (a < 1 && l < 0.5) return [255, 255, 255, clamp(a * 1.15, 0.05, 0.4)];
      if (a < 1) return [255, 255, 255, clamp(a * 0.25, 0.04, 0.2)];
      return l > 0.5 ? make(0.12 + (1 - l) * 0.9) : make(clamp(1 - l, 0.7, 0.92));
    }
    if (l > 0.82) return make(0.2 + (1 - l) * 0.6, Math.min(s, 0.5));
    return make(clamp(l + 0.08, 0.45, 0.78));
  }
  // Nền.
  if (neutral) {
    if (a < 1) {
      if (l > 0.6) return a >= 0.35 ? [16, 16, 24, a] : [255, 255, 255, a * 0.3];
      return [255, 255, 255, clamp(a * 0.9, 0.03, 0.3)];
    }
    if (l > 0.6) return make(0.065 + (1 - l) * 0.9, Math.min(s, 0.2));
    if (l < 0.25) return make(clamp(1 - l, 0.86, 0.95));
    return make(l * 0.6);
  }
  if (l > 0.8) return make(0.13 + (1 - l) * 0.55, Math.min(s, 0.5));
  if (l < 0.25) return make(clamp(0.9 - l, 0.7, 0.88));
  return make(clamp(l + 0.04, 0.4, 0.68));
}

const NAMED = { white: [255, 255, 255, 1], black: [0, 0, 0, 1] };
const COLOR_RE =
  /url\((?:"[^"]*"|'[^']*'|[^)]*)\)|#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3,4}\b|rgba?\([^)]*\)|hsla?\([^)]*\)|\b(?:white|black)\b/g;

function parseFunc(text) {
  const inner = text.slice(text.indexOf("(") + 1, -1).trim();
  const parts = inner.split(/[\s,/]+/).filter(Boolean);
  if (parts.some((p) => p.startsWith("var(") || p.includes("calc"))) return null;
  const num = (p, scale) => (p.endsWith("%") ? (parseFloat(p) / 100) * scale : parseFloat(p));
  if (text.startsWith("rgb")) {
    if (parts.length < 3) return null;
    return [num(parts[0], 255), num(parts[1], 255), num(parts[2], 255), parts[3] ? num(parts[3], 1) : 1];
  }
  if (parts.length < 3) return null;
  const h = parseFloat(parts[0]) / 360;
  const s = parseFloat(parts[1]) / 100;
  const l = parseFloat(parts[2]) / 100;
  return [...hslToRgb(((h % 1) + 1) % 1, s, l), parts[3] ? num(parts[3], 1) : 1];
}

function mapValue(value, role) {
  return value.replace(COLOR_RE, (m) => {
    if (m.startsWith("url(")) return m;
    let rgba = null;
    if (m.startsWith("#")) rgba = hexToRgba(m);
    else if (NAMED[m]) rgba = NAMED[m];
    else rgba = parseFunc(m);
    if (!rgba || rgba.some((x) => Number.isNaN(x))) return m;
    return fmt(mapColor(rgba, role));
  });
}

function roleOf(prop, block) {
  const p = prop.toLowerCase();
  if (p.startsWith("--")) {
    const name = p.slice(2);
    if (/shadow|glow|^hard/.test(name)) return "bong";
    if (/(^|-)ink$|(^|-)fg(-|$)|text|bright|muted|dim|label|title|chu|^soft$|^ink-soft$/.test(name)) return "chu";
    if (/border|rule|line|stroke|ring|outline|edge/.test(name)) return "vien";
    if (/grad|accent(?!-soft|-wash)|sec-|pt-(?!nen)|pop-|brand|hue|nhan|tone|^c\d|mau/.test(name) && !/bg|surface|wash|soft|nen/.test(name)) {
      return "nhan";
    }
    return "nen";
  }
  if (/^(color|caret-color|-webkit-text-fill-color|text-decoration|text-decoration-color|column-rule-color|text-emphasis-color|fill|stroke)$/.test(p)) {
    return "chu";
  }
  if (/shadow/.test(p) || p === "filter") return "bong";
  if (/^(border|outline)/.test(p)) return "vien";
  if (/^background/.test(p)) return /background-clip:\s*text|-webkit-background-clip:\s*text/.test(block) ? "nhan" : "nen";
  if (/^(accent-color|scrollbar-color)$/.test(p)) return "nhan";
  return "nen";
}

function mapBody(body, renameKeyframes) {
  return splitTop(body, ";")
    .map((decl) => {
      const k = decl.indexOf(":");
      if (k < 0 || !decl.trim()) return decl;
      const prop = decl.slice(0, k).trim();
      let value = decl.slice(k + 1);
      value = mapValue(value, roleOf(prop, body));
      if (/^(animation|animation-name)$/i.test(prop)) value = renameKeyframes(value);
      return decl.slice(0, k + 1) + value;
    })
    .join(";");
}

// ---------- Chép luật nền sáng sang nền tối ----------

export function darkLayer(css) {
  const tree = parse(css);
  const keyframes = new Map();
  const usedFrames = new Set();

  (function collect(nodes) {
    for (const node of nodes) {
      if (node.type === "atraw" && /keyframes$/.test(node.name)) {
        keyframes.set(node.head.split(/\s+/)[1], node);
      } else if (node.type === "group") collect(node.children);
    }
  })(tree);

  const renameKeyframes = (value) =>
    value.replace(/[A-Za-z_][\w-]*/g, (word) => {
      if (!keyframes.has(word)) return word;
      usedFrames.add(word);
      return word + "-dem";
    });

  function walk(nodes, indent) {
    const out = [];
    for (const node of nodes) {
      if (node.type === "rule") {
        const sels = splitTop(node.selector, ",").map((x) => x.trim()).filter(isLightSelector);
        if (!sels.length) continue;
        out.push(indent + sels.map(toDark).join(",\n" + indent) + " {" + mapBody(node.body, renameKeyframes) + "}");
      } else if (node.type === "group") {
        const inner = walk(node.children, indent + "  ");
        if (inner.length) out.push(indent + node.head + " {\n" + inner.join("\n") + "\n" + indent + "}");
      }
    }
    return out;
  }

  const rules = walk(tree, "");
  const frames = [...usedFrames].map((name) => {
    const node = keyframes.get(name);
    const body = node.body.replace(/\{([^{}]*)\}/g, (_, decls) => "{" + mapBody(decls, (v) => v) + "}");
    return node.head.replace(name, name + "-dem") + " {" + body + "}";
  });
  return { css: rules.concat(frames).join("\n") + "\n", rules: rules.length, frames: frames.length };
}
