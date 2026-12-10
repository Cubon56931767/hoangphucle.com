// Trang dự phòng cho hoangphucle.com (xem du_phong.py và SANG-MAI-R2.md).
// Máy ở nhà chạy: chuyển nguyên yêu cầu và câu trả lời, không đổi gì.
// Máy tắt hay mất mạng (Tunnel báo 502, 503, 504, 530): lấy bản chụp gần nhất trong R2 ra.
// Cần một R2 binding tên DU_PHONG trỏ tới bucket chứa bản chụp.
// LaTeX Editor khi máy tắt (latex_du_phong.py): /latex hiện ô đăng nhập của Worker, người dùng tải zip và PDF
// của chính mình. /latex/du-phong luôn mở được, kể cả khi máy chạy, để thử.

const DOWN = new Set([502, 503, 504, 520, 521, 522, 523, 524, 530]);
const PREFIX = "du-phong/";
// Giống chính sách bảo mật của trang thật: không chạy mã lạ, không nhúng trang vào nơi khác.
const CSP = "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; font-src 'self'; " +
  "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'";

function objectKey(pathname) {
  if (pathname.startsWith("/static/")) return PREFIX + pathname.slice(1);
  const clean = pathname.replace(/^\/+|\/+$/g, "");
  return PREFIX + (clean ? clean + "/" : "") + "index.html";
}

// Máy tắt: trang LaTeX thì hiện lối tải dự án, còn lại là bản chụp.
function offline(request, env, url) {
  if (url.pathname === "/latex" || url.pathname.startsWith("/latex/")) return loginForm();
  // Danh mục lưu trên máy chủ: trang chụp /tham-khao vẫn chạy cho danh mục trong trình duyệt, còn tải bản đã lưu
  // thì qua /latex/du-phong (cùng tài khoản).
  return fromSnapshot(request, env);
}

async function fromSnapshot(request, env) {
  const url = new URL(request.url);
  let object = await env.DU_PHONG.get(objectKey(url.pathname));
  let status = 200;
  if (!object && !url.pathname.startsWith("/static/")) {
    object = await env.DU_PHONG.get(PREFIX + "index.html"); // Trang chưa chụp: đưa về trang chủ bản lưu.
    status = 503;
  }
  if (!object) {
    return new Response("Máy chủ ở nhà đang tạm nghỉ. Bạn quay lại sau ít phút nhé.", {
      status: 503, headers: { "content-type": "text/plain; charset=utf-8", "retry-after": "300" },
    });
  }
  const headers = new Headers();
  object.writeHttpMetadata(headers);
  headers.set("cache-control", "no-store");
  headers.set("content-security-policy", CSP);
  headers.set("x-content-type-options", "nosniff");
  headers.set("x-trang-du-phong", "1");
  if (status === 503) headers.set("retry-after", "300");
  return new Response(object.body, { status, headers });
}

// ---------- LaTeX: tải dự án khi máy tắt ----------

const LATEX = "latex/";
const enc = new TextEncoder();

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function fromBase64(text) {
  return Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", enc.encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function sameBytes(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i];
  return diff === 0;
}

async function checkPassword(stored, password) {
  const parts = String(stored || "").split("$");
  if (parts.length !== 4 || parts[0] !== "pbkdf2_sha256") return false;
  const rounds = Number(parts[1]);
  if (!(rounds > 0 && rounds <= 100000)) return false;
  const key = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt: fromBase64(parts[2]), iterations: rounds }, key, 256);
  return sameBytes(new Uint8Array(bits), fromBase64(parts[3]));
}

async function readPerson(env, id) {
  if (!/^[0-9a-f]{64}$/.test(id)) return null;
  const object = await env.DU_PHONG.get(LATEX + "nguoi/" + id + ".json");
  if (!object) return null;
  try { return await object.json(); } catch (error) { return null; }
}

function page(title, body, status = 200) {
  const html = `<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>${escapeHtml(title)}</title><link rel="stylesheet" href="/static/style.css"></head>
<body><div class="du-phong" role="status">Máy chủ ở nhà đang tạm nghỉ. Đây là lối tải dự án LaTeX dự phòng.</div>
<main class="wrap"><h1>${escapeHtml(title)}</h1>${body}</main></body></html>`;
  return new Response(html, { status, headers: {
    "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "content-security-policy": CSP,
    "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "x-robots-tag": "noindex",
  } });
}

function loginForm(message = "") {
  return page("Tải dự án của bạn", `
<p>LaTeX Editor và Tài liệu tham khảo đang tạm nghỉ vì máy chủ ở nhà tắt. Đăng nhập bằng tài khoản LaTeX Editor để tải
bản mới nhất: dự án LaTeX (file zip, mở lại được ở Overleaf, và PDF dịch gần nhất) và danh mục tham khảo đã lưu.</p>
${message ? `<p role="alert"><strong>${escapeHtml(message)}</strong></p>` : ""}
<form method="post" action="/latex/du-phong/vao">
<p><label>Tên đăng nhập<br><input name="ten" autocomplete="username" required maxlength="40"></label></p>
<p><label>Mật khẩu<br><input name="mat_khau" type="password" autocomplete="current-password" required maxlength="200"></label></p>
<p><button type="submit">Xem dự án của tôi</button></p>
</form>
<p>Bản dự phòng được cập nhật khoảng 30 phút một lần khi máy còn chạy. Tài khoản chưa đăng nhập lại kể từ ngày
10/12/2026 thì chưa có bản dự phòng.</p>`);
}

async function latexLogin(request, env) {
  let form;
  try { form = await request.formData(); } catch (error) { return loginForm("Gửi lại giúp mình nhé."); }
  const name = String(form.get("ten") || "").trim().toLowerCase().slice(0, 40);
  const password = String(form.get("mat_khau") || "").slice(0, 200);
  const id = await sha256Hex(name);
  const person = await readPerson(env, id);
  const ok = person && !person.khoa && await checkPassword(person.xac_minh, password);
  if (!ok) return loginForm("Sai tên đăng nhập hoặc mật khẩu, hoặc tài khoản chưa có bản dự phòng.");
  const rows = (person.du_an || []).map((d) => {
    const base = `/latex/du-phong/tai?u=${id}&ma=${encodeURIComponent(person.ma)}&id=${Number(d.id)}`;
    return `<li><strong>${escapeHtml(d.ten)}</strong> (sửa lần cuối ${escapeHtml(d.sua)} UTC):
<a href="${base}&loai=zip">tải zip</a>${d.pdf ? ` · <a href="${base}&loai=pdf">tải PDF</a>` : ""}</li>`;
  }).join("");
  const lists = (person.tham_khao || []).map((d) => {
    const link = `/latex/du-phong/tai?u=${id}&ma=${encodeURIComponent(person.ma)}&id=${Number(d.id)}&loai=tk`;
    return `<li><strong>${escapeHtml(d.ten)}</strong> (${Number(d.so) || 0} nguồn): <a href="${link}">tải CSL-JSON</a></li>`;
  }).join("");
  return page("Dự án của " + (person.ten_hien || name),
    (rows ? `<h2>LaTeX Editor</h2><ul>${rows}</ul><p>Mở file zip ở Overleaf: New Project, Upload Project.</p>`
      : "<p>Chưa có dự án LaTeX nào.</p>") +
    (lists ? `<h2>Tài liệu tham khảo</h2><ul>${lists}</ul><p>File CSL-JSON nhập được vào Zotero (File, Import),
rồi xuất ra Harvard, APA hay BibTeX như thường.</p>` : ""));
}

async function latexDownload(url, env) {
  const id = url.searchParams.get("u") || "";
  const code = url.searchParams.get("ma") || "";
  const project = Number(url.searchParams.get("id"));
  const kind = ({ pdf: "pdf", tk: "json" })[url.searchParams.get("loai")] || "zip";
  const person = await readPerson(env, id);
  const list = kind === "json" ? person && person.tham_khao : person && person.du_an;
  const item = person && !person.khoa && (list || []).find((d) => Number(d.id) === project);
  if (!item || !code || !sameBytes(enc.encode(code), enc.encode(String(person.ma || "")))) {
    return loginForm("Link tải đã hết hạn. Đăng nhập lại để lấy link mới.");
  }
  const key = kind === "json" ? `${LATEX}tham-khao/${project}.json` : `${LATEX}du-an/${project}.${kind}`;
  const object = await env.DU_PHONG.get(key);
  if (!object) return loginForm("Chưa có file này trong bản dự phòng.");
  const name = (item.tep || "du-an") + "." + kind;
  return new Response(object.body, { headers: {
    "content-type": ({ pdf: "application/pdf", json: "application/json", zip: "application/zip" })[kind],
    "content-disposition": `attachment; filename="${name.replace(/[^\w.-]/g, "-")}"`,
    "cache-control": "no-store", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer",
  } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // Lối tải LaTeX của Worker: luôn do Worker trả lời, không cần máy ở nhà.
    if (url.pathname === "/latex/du-phong" && request.method === "GET") return loginForm();
    if (url.pathname === "/latex/du-phong/vao" && request.method === "POST") return latexLogin(request, env);
    if (url.pathname === "/latex/du-phong/tai" && request.method === "GET") return latexDownload(url, env);
    // Chỉ thay trang khi khách đọc (GET). Gửi lời nhắn, đăng nhập, /admin thì để nguyên lỗi thật.
    const canFallBack = request.method === "GET" && !url.pathname.startsWith("/admin");
    // Xem thử bản lưu mà không cần tắt máy: thêm ?thu-du-phong=1 vào cuối địa chỉ.
    if (canFallBack && url.searchParams.get("thu-du-phong") === "1") {
      return offline(request, env, url);
    }
    let response;
    try {
      response = await fetch(request);
    } catch (error) {
      if (!canFallBack) throw error;
      return offline(request, env, url);
    }
    if (canFallBack && DOWN.has(response.status)) {
      return offline(request, env, url);
    }
    return response;
  },
};
