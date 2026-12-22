// Trang /trang-khach/luyen-code/: giao diện, tiến độ, và phần nói chuyện với khung hộp cát chạy Python.
// Cách ba lớp tách nhau ra sao: xem đầu file trang/luyen_code.py.
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { bracketMatching, HighlightStyle, indentOnInput, indentUnit, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { closeBrackets, closeBracketsKeymap } from "@codemirror/autocomplete";
import { python } from "@codemirror/legacy-modes/mode/python";
import { EditorState, Prec, StateEffect, StateField } from "@codemirror/state";
import { Decoration, type DecorationSet, drawSelection, EditorView, keymap, lineNumbers } from "@codemirror/view";
import { tags as t } from "@lezer/highlight";

type Bai = { ma: string; muc: string; dang: string; ten: string; de: string; goi_y: string; phai_co: string[]; kieu: string; bat_dau: string; dap_an: string };
type Bang = { cot: string[]; chi_so: string[]; o: string[][]; so: boolean[]; hang: number; so_cot: number };
type KetQua = { ra: string; cuoi: string; bang: Bang | null; anh: string[]; loi: string | null; dong: number | null; meo: string; y?: [boolean, string][]; dat?: boolean };
type TepGoi = { ten: string; tep: string; byte: number; gz: boolean };

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const du = document.body.dataset;
const KHOA = "luyen-code-1";
const QUA_GIO = 30_000;
const NHAP = "nhap-tu-do";
const nhap: Bai = {
  ma: NHAP, muc: "Nháp", dang: "Tự do", ten: "Nháp tự do", phai_co: [], kieu: "", dap_an: "", goi_y: "",
  de: "Gõ code Python tùy ý để thử. Có sẵn <code>numpy</code>, <code>pandas</code>, <code>matplotlib</code>, <code>scipy</code> và <code>scikit-learn</code>.",
  bat_dau: "import pandas as pd\n\ndf = pd.DataFrame({'Tên': ['An', 'Bình'], 'Điểm': [8.5, 9]})\ndf\n",
};

// ---------- Tiến độ, lưu trong trình duyệt ----------
let nho: { dang: string; code: Record<string, string>; dat: Record<string, 1> } = { dang: "", code: {}, dat: {} };
try {
  const cu = JSON.parse(localStorage.getItem(KHOA) || "null");
  if (cu && typeof cu === "object") nho = { dang: String(cu.dang || ""), code: cu.code || {}, dat: cu.dat || {} };
} catch { /* trình duyệt chặn lưu: vẫn làm bài được, chỉ không nhớ */ }
const luu = () => { try { localStorage.setItem(KHOA, JSON.stringify(nho)); } catch { /* như trên */ } };

let bai: Bai[] = [];
let nay: Bai = nhap;

// ---------- Ô soạn code ----------
const doiDongLoi = StateEffect.define<number | null>();
const dongLoi = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(cu, tr) {
    if (tr.docChanged) cu = Decoration.none;
    for (const e of tr.effects) if (e.is(doiDongLoi)) {
      cu = e.value && e.value <= tr.state.doc.lines
        ? Decoration.set([Decoration.line({ class: "cm-dong-loi" }).range(tr.state.doc.line(e.value).from)]) : Decoration.none;
    }
    return cu;
  },
  provide: (f) => EditorView.decorations.from(f),
});
const mau = HighlightStyle.define([
  { tag: t.keyword, color: "#ff9ecb" }, { tag: [t.string, t.special(t.string)], color: "#b8e986" },
  { tag: t.comment, color: "#8f9bc9", fontStyle: "italic" }, { tag: [t.number, t.bool, t.atom], color: "#ffc46b" },
  { tag: [t.standard(t.variableName), t.definition(t.variableName), t.propertyName], color: "#7fd8ff" }, { tag: t.operator, color: "#f7e463" },
]);
const giaoDien = EditorView.theme({
  "&": { color: "#e9edff", backgroundColor: "transparent", fontSize: "15px" },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": { fontFamily: '"JetBrains Mono",ui-monospace,Menlo,Consolas,monospace', lineHeight: "1.6", minHeight: "inherit" },
  ".cm-content": { padding: "12px 0", caretColor: "#f7e463" },
  ".cm-cursor": { borderLeftColor: "#f7e463", borderLeftWidth: "2px" },
  ".cm-gutters": { backgroundColor: "#070e26", color: "#7381b8", border: "none", paddingLeft: "6px" },
  "&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground": { backgroundColor: "#33438f" },
  "&.cm-focused .cm-matchingBracket": { backgroundColor: "#33438f", color: "inherit" },
  ".cm-dong-loi": { backgroundColor: "#e8452c33", boxShadow: "inset 3px 0 #ffa08f" },
  // Chữ dưới 16px thì iPhone tự phóng to khi chạm vào ô.
  "@media (max-width: 860px)": { "&": { fontSize: "16px" } },
}, { dark: true });

const viecSoan = [
  lineNumbers(), history(), drawSelection(), indentOnInput(), bracketMatching(), closeBrackets(),
  indentUnit.of("    "), EditorState.tabSize.of(4), StreamLanguage.define(python), syntaxHighlighting(mau), giaoDien, dongLoi,
  Prec.highest(keymap.of([{ key: "Mod-Enter", run: () => { chay(); return true; } }, { key: "Ctrl-Enter", run: () => { chay(); return true; } }])),
  keymap.of([...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab]),
  EditorView.contentAttributes.of({ "aria-label": "Ô viết code Python", autocapitalize: "off", autocorrect: "off", spellcheck: "false" }),
  EditorView.updateListener.of((u) => {
    if (!u.docChanged) return;
    const s = u.state.doc.toString();
    if (s === nay.bat_dau) delete nho.code[nay.ma]; else nho.code[nay.ma] = s;
    luu();
  }),
];
// CodeMirror tự chèn CSS. Đặt trong shadow root thì nó dùng adoptedStyleSheets, CSP không phải mở style viết tại chỗ.
const bong = $("code").attachShadow({ mode: "open" });
const soan = new EditorView({ parent: bong as unknown as HTMLElement, root: bong, state: EditorState.create({ extensions: viecSoan }) });
const code = () => soan.state.doc.toString();
const datCode = (s: string) => soan.setState(EditorState.create({ doc: s, extensions: viecSoan }));

// ---------- Vẽ giao diện ----------
function the<K extends keyof HTMLElementTagNameMap>(ten: K, chu = "", lop = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(ten);
  if (chu) e.textContent = chu;
  if (lop) e.className = lop;
  return e;
}

function veDanhSach() {
  const ds = $("ds"), chon = $<HTMLSelectElement>("chon");
  const cuon = ds.scrollTop;
  ds.replaceChildren(); chon.replaceChildren();
  let muc = "", dang = "";
  [...bai, nhap].forEach((b, i) => {
    if (b.muc !== muc) { ds.append(the("h2", b === nhap ? b.muc : "Mục " + b.muc)); muc = b.muc; dang = ""; }
    if (b.dang !== dang && b !== nhap) { ds.append(the("h3", b.dang)); dang = b.dang; }
    const dat = !!nho.dat[b.ma], so = b === nhap ? "" : `${i + 1}. `;
    const nut = the("button", "", dat ? "dat" : "");
    nut.dataset.ma = b.ma;
    nut.setAttribute("aria-current", String(b === nay));
    nut.append(the("span", dat ? "✓" : b === nhap ? ">" : String(i + 1), "so"), the("span", b.ten));
    ds.append(nut);
    const o = the("option", (dat ? "✓ " : "") + so + b.ten);
    o.value = b.ma; o.selected = b === nay;
    chon.append(o);
  });
  ds.scrollTop = cuon;
  const n = bai.filter((b) => nho.dat[b.ma]).length;
  $("dat").textContent = String(n);
  $("tong").textContent = String(bai.length);
  $("thanh-dat").style.width = bai.length ? (n / bai.length) * 100 + "%" : "0";
}

function mo(b: Bai) {
  if (dangChay) dung("");
  nay = b; nho.dang = b.ma; luu();
  const i = bai.indexOf(b);
  $("nhan").textContent = b === nhap ? "Không chấm điểm" : `Bài ${i + 1}, mục ${b.muc}, dạng ${b.dang}`;
  $("ten").textContent = b.ten;
  // Đề và gợi ý là HTML do chủ trang viết trong bai.json, không phải chữ của khách.
  $("noi-dung").innerHTML = b.de; $("goi-y").innerHTML = b.goi_y;
  $<HTMLDetailsElement>("hop-goi-y").open = false;
  for (const id of ["hop-goi-y", "cham", "xem-dap-an"]) $(id).hidden = b === nhap;
  datCode(nho.code[b.ma] ?? b.bat_dau);
  $("ma-dap-an").textContent = b.dap_an;
  hienDapAn(false);
  $("kq").replaceChildren(the("p", "Chưa chạy. Viết code rồi bấm Chạy.", "cho"));
  veDanhSach();
}

function hienDapAn(co: boolean) {
  $("dap-an").hidden = !co;
  $("xem-dap-an").textContent = co ? "Ẩn đáp án" : "Xem đáp án";
  $("xem-dap-an").setAttribute("aria-expanded", String(co));
}

function veBang(b: Bang) {
  const bang = the("table"), dau = the("tr"), than = the("tbody");
  dau.append(the("th"));
  b.cot.forEach((c, j) => dau.append(the("th", c, b.so[j] ? "phai" : "")));
  b.o.forEach((hang, i) => {
    const tr = the("tr");
    tr.append(the("th", b.chi_so[i]));
    hang.forEach((o, j) => tr.append(the("td", o, [b.so[j] ? "phai" : "", ["nan", "NaN", "None", "NaT", "<NA>"].includes(o) ? "trong" : ""].join(" ").trim())));
    than.append(tr);
  });
  const thead = the("thead"); thead.append(dau); bang.append(thead, than);
  const cuon = the("div", "", "cuon"); cuon.tabIndex = 0; cuon.append(bang);
  return [cuon, the("p", `${b.hang} hàng, ${b.so_cot} cột`, "cho")];
}

function veKetQua(r: KetQua) {
  const kq: Node[] = [];
  if (r.y) {
    kq.push(the("div", r.dat ? "Đạt. Làm tốt lắm!" : "Chưa đạt. Xem các ý bên dưới.", "phan " + (r.dat ? "co" : "chua")));
    const ul = the("ul");
    r.y.forEach(([ok, chu]) => ul.append(the("li", (ok ? "✓ " : "✗ ") + chu, ok ? "co" : "chua")));
    kq.push(ul);
    if (r.dat) {
      const sau = bai.slice(bai.indexOf(nay) + 1).concat(bai).find((b) => !nho.dat[b.ma]);
      if (sau) { const n = the("button", "Làm bài tiếp theo"); n.onclick = () => { mo(sau); scrollTo({ top: 0 }); }; kq.push(n); }
    }
  }
  if (r.loi) {
    kq.push(the("h3", r.dong ? `Lỗi ở dòng ${r.dong}` : "Lỗi"));
    if (r.meo) kq.push(the("p", r.meo, "meo"));
    kq.push(the("pre", r.loi, "loi"));
  }
  if (r.ra) kq.push(the("h3", "Phần in ra"), the("pre", r.ra));
  if (r.bang) kq.push(the("h3", "Giá trị dòng cuối"), ...veBang(r.bang));
  else if (r.cuoi) kq.push(the("h3", "Giá trị dòng cuối"), the("pre", r.cuoi));
  r.anh.forEach((a, i) => { const img = the("img"); img.alt = `Biểu đồ ${i + 1} vẽ từ code của bạn`; img.src = "data:image/png;base64," + a; kq.push(img); });
  if (!r.loi && !r.ra && !r.cuoi && !r.bang && !r.anh.length) kq.push(the("p", "Code chạy xong nhưng không in ra gì. Dùng print(...) hoặc để tên biến ở dòng cuối.", "cho"));
  $("kq").replaceChildren(...kq);
  soan.dispatch({ effects: doiDongLoi.of(r.dong) });
  // Màn hẹp: kết quả nằm dưới ô code, cuộn tới nếu đang khuất.
  const o = document.querySelector(".ket-qua")!, cao = o.getBoundingClientRect().top;
  if (cao > innerHeight * 0.6 || cao < 0) o.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

// ---------- Nói chuyện với hộp cát ----------
const khung = $<HTMLIFrameElement>("hop-cat");
const gui = (tin: object) => khung.contentWindow!.postMessage(tin, "*"); // nguồn gốc rỗng nên không ghi đích cụ thể được
let sanSang = false, dangChay = false, so = 0, henGio = 0;
let coSklearn = false, choThem: (() => void) | null = null, goi: Record<string, TepGoi[]> = {};
const choKhung = new Promise<void>((xong) => {
  addEventListener("message", (e) => {
    if (e.source !== khung.contentWindow || !e.data) return;
    const d = e.data;
    if (d.loai === "khung-san-sang") xong();
    else if (d.loai === "san-sang") { sanSang = true; baoMay("Python đã sẵn sàng.", "xong"); veNut(); }
    else if (d.loai === "da-them") { choThem?.(); choThem = null; }
    else if (d.loai === "hong") { sanSang = false; xongLuot(); baoMay("Không mở được Python. Tải lại trang để thử lại. (" + String(d.loi).slice(-300) + ")", "hong"); }
    else if (d.so !== so || !dangChay) return; // kết quả của lượt đã dừng
    else if (d.loai === "loi") { xongLuot(); $("kq").replaceChildren(the("pre", String(d.loi), "loi")); }
    else if (d.loai === "xong") {
      const cham = dangCham; xongLuot();
      const r = JSON.parse(d.kq) as KetQua;
      if (cham && r.dat) { nho.dat[nay.ma] = 1; luu(); veDanhSach(); }
      veKetQua(r);
    }
  });
});
let dangCham = false;

function baoMay(chu: string, lop = "", phan?: number) {
  $("may").className = lop; $("may-chu").textContent = chu;
  $("may-thanh").hidden = phan === undefined;
  if (phan !== undefined) $("may-i").style.width = Math.round(phan * 100) + "%";
}
function veNut() {
  $<HTMLButtonElement>("chay").disabled = $<HTMLButtonElement>("cham").disabled = !sanSang || dangChay;
  $("dung").hidden = !dangChay;
}
function xongLuot() { clearTimeout(henGio); dangChay = false; veNut(); }

async function taiNhom(nhom: string, chu: string) {
  const ds = goi[nhom], tong = ds.reduce((a, b) => a + b.byte, 0), ra: Record<string, ArrayBuffer> = {};
  let da = 0;
  const mb = (n: number) => (n / 1e6).toFixed(0);
  await Promise.all(ds.map(async (f) => {
    const r = await fetch(du.py + f.tep);
    if (!r.ok || !r.body) throw new Error(`${f.ten}: ${r.status}`);
    const dem = new TransformStream<Uint8Array, Uint8Array>({ transform(k, c) { da += k.byteLength; baoMay(`${chu} (${mb(da)}/${mb(tong)} MB)`, "", da / tong); c.enqueue(k); } });
    let luong: ReadableStream = r.body.pipeThrough(dem);
    if (f.gz) luong = luong.pipeThrough(new DecompressionStream("gzip"));
    ra[f.ten] = await new Response(luong).arrayBuffer();
  }));
  return ra;
}

async function chay(cham = false) {
  if (!sanSang || dangChay) return;
  dangChay = true; dangCham = cham; veNut();
  const luot = ++so, b = nay, s = code();
  $("kq").replaceChildren(the("p", cham ? "Đang chấm..." : "Đang chạy...", "cho"));
  if (!coSklearn && /\b(sklearn|scipy)\b/.test(s + (cham ? b.dap_an : ""))) {
    try {
      const tep = await taiNhom("sklearn", "Đang tải thêm scikit-learn, chỉ lần đầu");
      if (luot !== so || !dangChay) return;
      const cho = new Promise<void>((x) => { choThem = x; });
      gui({ loai: "them", tep }); baoMay("Đang mở scikit-learn...");
      await cho; coSklearn = true; baoMay("Python đã sẵn sàng.", "xong");
    } catch {
      if (luot === so && dangChay) { xongLuot(); baoMay("Python đã sẵn sàng.", "xong"); $("kq").replaceChildren(the("p", "Không tải được scikit-learn. Kiểm tra mạng rồi chạy lại.", "loi")); }
      return;
    }
    if (luot !== so || !dangChay) return;
  }
  henGio = window.setTimeout(() => dung("Code chạy quá 30 giây nên đã dừng. Xem lại có vòng lặp nào không bao giờ kết thúc không."), QUA_GIO);
  gui(cham ? { loai: "cham", so: luot, code: s, dapAn: b.dap_an, kieu: b.kieu, phaiCo: b.phai_co } : { loai: "chay", so: luot, code: s });
}

function dung(chu: string) {
  if (!dangChay) return;
  so++; xongLuot(); sanSang = false; coSklearn = false; choThem = null; veNut();
  gui({ loai: "dung" });
  baoMay("Đang mở lại Python, mất vài giây...");
  if (chu) $("kq").replaceChildren(the("p", chu, "meo"));
}

async function moMay() {
  try {
    khung.src = "/trang-khach/luyen-code/hop-cat";
    const chu = async (u: string) => { const r = await fetch(u); if (!r.ok) throw new Error(String(r.status)); return r.text(); };
    const [ke, ma, troGiup] = await Promise.all([chu(du.py + "goi.json"), chu(du.tho!), chu(du.troGiup!), choKhung]);
    goi = JSON.parse(ke).nhom;
    const tep = await taiNhom("nen", "Đang tải Python, chỉ lâu ở lần đầu");
    tep["tro-giup.py"] = new TextEncoder().encode(troGiup).buffer as ArrayBuffer;
    baoMay("Đang mở Python...");
    gui({ loai: "mo", ma, tep });
  } catch (e) {
    baoMay("Chưa tải được Python. Kiểm tra mạng rồi tải lại trang. (" + ((e as Error).message || e) + ")", "hong");
  }
}

// ---------- Nút ----------
const timBai = (ma?: string) => [...bai, nhap].find((b) => b.ma === ma);
$("ds").addEventListener("click", (e) => { const b = timBai((e.target as HTMLElement).closest<HTMLElement>("button[data-ma]")?.dataset.ma); if (b) mo(b); });
$("chon").addEventListener("change", (e) => { const b = timBai((e.target as HTMLSelectElement).value); if (b) mo(b); });
$("chay").addEventListener("click", () => chay());
$("cham").addEventListener("click", () => chay(true));
$("dung").addEventListener("click", () => dung("Đã dừng."));
$("lai").addEventListener("click", () => {
  // Thay nội dung như một lần gõ, nên Ctrl + Z lấy lại được code cũ.
  soan.dispatch({ changes: { from: 0, to: soan.state.doc.length, insert: nay.bat_dau } }); soan.focus();
});
$("xem-dap-an").addEventListener("click", () => hienDapAn($("dap-an").hidden));
$("chep").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(nay.dap_an); $("chep").textContent = "Đã chép"; } catch { $("chep").textContent = "Không chép được"; }
  setTimeout(() => { $("chep").textContent = "Chép đáp án"; }, 1500);
});
$("ngau-nhien").addEventListener("click", () => {
  const khac = bai.filter((b) => b !== nay), con = khac.filter((b) => !nho.dat[b.ma]), chon = con.length ? con : khac;
  if (chon.length) mo(chon[Math.floor(Math.random() * chon.length)]);
});

(async () => {
  moMay();
  try { bai = await (await fetch(du.bai!)).json(); } catch { /* không có bài thì vẫn còn ô nháp */ }
  mo(timBai(nho.dang) || bai[0] || nhap);
})();
