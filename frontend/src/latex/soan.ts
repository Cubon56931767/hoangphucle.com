// Trình soạn của LaTeX Editor (hoangphucle.com/latex/du-an/<id>). Build ra static/latex/soan.js (node build.mjs).
// Máy chủ: trang/latex.py. Nhiều người cùng gõ: @codemirror/collab, máy chủ giữ thứ tự các bước sửa.
import { EditorView, basicSetup } from "codemirror";
import { EditorState, Compartment, StateEffect, StateField, ChangeSet, type Extension, type Range } from "@codemirror/state";
import { Decoration, type DecorationSet, WidgetType, keymap } from "@codemirror/view";
import { StreamLanguage, HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { stex } from "@codemirror/legacy-modes/mode/stex";
import { tags as t } from "@lezer/highlight";
import { collab, getSyncedVersion, receiveUpdates, sendableUpdates, getClientID } from "@codemirror/collab";
import { autocompletion, snippetCompletion, type CompletionContext, type Completion } from "@codemirror/autocomplete";
import { setDiagnostics, type Diagnostic } from "@codemirror/lint";
import { indentWithTab } from "@codemirror/commands";
import * as pdfjs from "pdfjs-dist";
import { KY_HIEU, LENH, MOI_TRUONG } from "./tu-dien";

// ---------- Chung ----------

const body = document.body;
const API = body.dataset.api!;
const CSRF = body.dataset.csrf!;
const QUYEN = body.dataset.quyen!;
const CHI_XEM = QUYEN === "xem";
const $ = <T extends Element = HTMLElement>(s: string, goc: ParentNode = document) => goc.querySelector(s) as T;
const $$ = <T extends Element = HTMLElement>(s: string, goc: ParentNode = document) => Array.from(goc.querySelectorAll(s)) as T[];

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string, chu?: string | null): HTMLElementTagNameMap[K] {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (chu !== undefined && chu !== null) n.textContent = chu;
  return n;
}

class LoiApi extends Error {
  constructor(msg: string, public status: number, public data: any) { super(msg); }
}

async function goi(duong: string, du_lieu?: Record<string, any> | FormData, tuy_chon: { phuong_thuc?: string } = {}) {
  const coGui = du_lieu !== undefined;
  let body_: FormData | undefined;
  if (coGui) {
    body_ = du_lieu instanceof FormData ? du_lieu : new FormData();
    if (!(du_lieu instanceof FormData)) for (const [k, v] of Object.entries(du_lieu)) if (v !== undefined && v !== null) body_.append(k, String(v));
    body_.append("csrf_token", CSRF);
  }
  const r = await fetch(API + duong, {
    method: tuy_chon.phuong_thuc || (coGui ? "POST" : "GET"), body: body_, credentials: "same-origin",
    headers: { Accept: "application/json" },
  });
  let data: any = {};
  try { data = await r.json(); } catch { data = {}; }
  if (!r.ok) throw new LoiApi(data.loi || `Lỗi ${r.status}`, r.status, data);
  return data;
}

const nho = {
  doc<T>(k: string, mac_dinh: T): T { try { const v = localStorage.getItem("lx-" + k); return v === null ? mac_dinh : JSON.parse(v); } catch { return mac_dinh; } },
  ghi(k: string, v: unknown) { try { localStorage.setItem("lx-" + k, JSON.stringify(v)); } catch { /* chế độ ẩn danh */ } },
};

let thongBaoHen = 0;
function bao(chu: string, loai: "" | "loi" | "ok" = "") {
  const o = $("[data-trang-thai]");
  o.textContent = chu;
  o.dataset.loai = loai;
  clearTimeout(thongBaoHen);
  if (chu) thongBaoHen = window.setTimeout(() => { o.textContent = ""; }, loai === "loi" ? 8000 : 3500);
}

function gio(iso: string) {
  const d = new Date(iso);
  if (isNaN(+d)) return iso;
  return d.toLocaleString("vi-VN", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
}

// Hộp hỏi thay cho prompt(): trả về chuỗi người nhập, hay null nếu huỷ.
function hoi(tieu_de: string, gia_tri = "", goi_y = "", nhac = false): Promise<string | null> {
  const hop = $<HTMLDialogElement>("[data-hop]");
  const than = $("[data-hop-than]");
  than.replaceChildren();
  than.append(el("h2", "", tieu_de));
  if (goi_y) than.append(el("p", "lx-mo", goi_y));
  const o = el("input");
  o.value = gia_tri;
  o.autocomplete = "off";
  than.append(o);
  if (nhac) ganNhac(o);
  const hang = el("div", "lx-hop-nut");
  const huy = el("button", "", "Huỷ"); huy.value = "huy";
  const ok = el("button", "lx-chinh", "Đồng ý"); ok.value = "ok";
  hang.append(huy, ok);
  than.append(hang);
  return new Promise((xong) => {
    hop.onclose = () => xong(hop.returnValue === "ok" ? o.value.trim() : null);
    hop.returnValue = "";
    hop.showModal();
    o.focus();
    o.select();
    o.onkeydown = (e) => { if (e.key === "Enter" && !e.defaultPrevented) { e.preventDefault(); hop.close("ok"); } };
  });
}

function xacNhan(cau: string): Promise<boolean> {
  const hop = $<HTMLDialogElement>("[data-hop]");
  const than = $("[data-hop-than]");
  than.replaceChildren(el("p", "", cau));
  const hang = el("div", "lx-hop-nut");
  const huy = el("button", "", "Huỷ"); huy.value = "huy";
  const ok = el("button", "lx-chinh lx-nguy", "Đồng ý"); ok.value = "ok";
  hang.append(huy, ok);
  than.append(hang);
  return new Promise((xong) => { hop.onclose = () => xong(hop.returnValue === "ok"); hop.returnValue = ""; hop.showModal(); });
}

// ---------- Dữ liệu dự án ----------

type Tep = { id: number; duong_dan: string; la_chu: boolean; kich_thuoc: number; phien_ban: number };
type DuAn = { id: number; ten: string; trinh: string; tep_chinh: string; quyen: string; ma_xem: string; ma_sua: string; chu: any };
let duAn: DuAn;
let cacTep: Tep[] = [];
let cayPhien = -1;
let thanhVien: any[] = [];
let toi: { id: number; ten: string } | null = null;
let trinhMay: string | null = null;
const thuMucRong = new Set<string>(nho.doc<string[]>(`thu-muc-${body.dataset.duAn}`, []));
const noiDungTep = new Map<number, string>(); // chữ của mọi file .tex/.bib để gợi ý \ref, \cite

async function taiCay() {
  const d = await goi("/cay");
  duAn = d.du_an;
  cacTep = d.tep;
  cayPhien = d.cay_phien;
  thanhVien = d.thanh_vien;
  toi = d.toi;
  trinhMay = d.trinh_may;
  $("[data-ten-du-an]").textContent = duAn.ten;
  document.title = `${duAn.ten} · LaTeX Editor`;
  for (const p of [...thuMucRong]) if (cacTep.some((f) => f.duong_dan.startsWith(p + "/"))) thuMucRong.delete(p);
  veCay();
  // Lấy chữ các file nhỏ để gợi ý nhãn và trích dẫn.
  for (const f of cacTep) {
    if (f.la_chu && /\.(tex|bib)$/i.test(f.duong_dan) && !noiDungTep.has(f.id) && f.kich_thuoc < 400000) {
      goi(`/tep/${f.id}`).then((x) => noiDungTep.set(f.id, x.noi_dung)).catch(() => {});
    }
  }
}

// ---------- Cây file ----------

let tepDangMo: number | null = null;

function veCay() {
  const cay = $("[data-cay]");
  cay.replaceChildren();
  type Nut = { ten: string; duong: string; con: Map<string, Nut>; tep?: Tep };
  const goc: Nut = { ten: "", duong: "", con: new Map() };
  const them = (duong: string, tep?: Tep) => {
    const phan = duong.split("/");
    let n = goc;
    phan.forEach((p, i) => {
      const d = phan.slice(0, i + 1).join("/");
      if (!n.con.has(p)) n.con.set(p, { ten: p, duong: d, con: new Map() });
      n = n.con.get(p)!;
    });
    if (tep) n.tep = tep;
  };
  for (const p of thuMucRong) them(p);
  for (const f of cacTep) them(f.duong_dan, f);
  const dong = nho.doc<string[]>(`dong-${duAn.id}`, []);
  const ve = (n: Nut, cha: HTMLElement, sau: number) => {
    const cacCon = [...n.con.values()].sort((a, b) => (+!!a.tep - +!!b.tep) || a.ten.localeCompare(b.ten, "vi"));
    for (const c of cacCon) {
      const hang = el("div", "lx-cay-dong");
      hang.style.paddingLeft = `${8 + sau * 14}px`;
      hang.setAttribute("role", "treeitem");
      hang.tabIndex = 0;
      if (c.tep) {
        const f = c.tep;
        hang.dataset.tep = String(f.id);
        const bieu = /\.(png|jpe?g|gif|bmp|pdf|eps|svg)$/i.test(f.duong_dan) ? "▣" : /\.bib$/i.test(f.duong_dan) ? "❝" : "▤";
        hang.append(el("span", "lx-bieu", bieu), el("span", "lx-cay-ten", c.ten));
        if (f.duong_dan === duAn.tep_chinh) hang.append(el("span", "lx-chinh-sao", "★")), hang.title = "File chính";
        if (f.id === tepDangMo) hang.classList.add("dang-mo");
        hang.onclick = () => moTep(f.id);
        hang.onkeydown = (e) => { if (e.key === "Enter") moTep(f.id); };
        if (!CHI_XEM) {
          const nut = el("span", "lx-cay-viec");
          const doi = el("button", "", "✎"); doi.title = "Đổi tên, chuyển thư mục"; doi.setAttribute("aria-label", "Đổi tên " + c.ten);
          doi.onclick = (e) => { e.stopPropagation(); doiTenTep(f); };
          const xoa = el("button", "", "🗑"); xoa.title = "Xoá"; xoa.setAttribute("aria-label", "Xoá " + c.ten);
          xoa.onclick = (e) => { e.stopPropagation(); xoaTep(f); };
          nut.append(doi, xoa);
          hang.append(nut);
        }
        cha.append(hang);
      } else {
        const mo = !dong.includes(c.duong);
        hang.classList.add("lx-thu-muc");
        hang.setAttribute("aria-expanded", String(mo));
        hang.append(el("span", "lx-bieu", mo ? "▾" : "▸"), el("span", "lx-cay-ten", c.ten));
        hang.onclick = () => {
          const ds = nho.doc<string[]>(`dong-${duAn.id}`, []);
          nho.ghi(`dong-${duAn.id}`, mo ? [...ds, c.duong] : ds.filter((x) => x !== c.duong));
          veCay();
        };
        if (!CHI_XEM) {
          const nut = el("span", "lx-cay-viec");
          const themTep = el("button", "", "＋"); themTep.title = "File mới trong thư mục này";
          themTep.onclick = (e) => { e.stopPropagation(); taoTep(c.duong + "/"); };
          const doi = el("button", "", "✎"); doi.title = "Đổi tên thư mục";
          doi.onclick = (e) => { e.stopPropagation(); doiTenThuMuc(c.duong); };
          nut.append(themTep, doi);
          hang.append(nut);
        }
        hang.addEventListener("dragover", (e) => { e.preventDefault(); hang.classList.add("keo-vao"); });
        hang.addEventListener("dragleave", () => hang.classList.remove("keo-vao"));
        hang.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); hang.classList.remove("keo-vao"); if (e.dataTransfer?.files.length) taiLen(e.dataTransfer.files, c.duong); });
        cha.append(hang);
        if (mo) ve(c, cha, sau + 1);
      }
    }
  };
  ve(goc, cay, 0);
}

async function taoTep(tien_to = "") {
  const ten = await hoi("File mới", tien_to, "Ví dụ: chuong/hai.tex, tai-lieu.bib. Thư mục tự tạo theo đường dẫn.");
  if (!ten) return;
  try {
    const d = await goi("/tep/moi", { duong_dan: ten });
    await taiCay();
    moTep(d.id);
  } catch (e: any) { bao(e.message, "loi"); }
}

async function taoThuMuc() {
  const ten = await hoi("Thư mục mới", "", "Thư mục trống chỉ lưu trên máy này cho tới khi có file bên trong.");
  if (!ten) return;
  thuMucRong.add(ten.replace(/^\/+|\/+$/g, ""));
  nho.ghi(`thu-muc-${duAn.id}`, [...thuMucRong]);
  veCay();
}

async function doiTenTep(f: Tep) {
  const ten = await hoi("Đổi tên file", f.duong_dan, "Đổi cả thư mục bằng cách sửa đường dẫn.");
  if (!ten || ten === f.duong_dan) return;
  try { await goi(`/tep/${f.id}/doi-ten`, { duong_dan: ten }); await taiCay(); capNhatDuongTep(); } catch (e: any) { bao(e.message, "loi"); }
}

async function doiTenThuMuc(cu: string) {
  const moi = await hoi("Đổi tên thư mục", cu);
  if (!moi || moi === cu) return;
  if (thuMucRong.has(cu)) { thuMucRong.delete(cu); thuMucRong.add(moi); nho.ghi(`thu-muc-${duAn.id}`, [...thuMucRong]); }
  try { await goi("/thu-muc/doi-ten", { cu, moi }); await taiCay(); capNhatDuongTep(); } catch (e: any) { bao(e.message, "loi"); }
}

async function xoaTep(f: Tep) {
  if (!(await xacNhan(`Xoá ${f.duong_dan}? File chữ vẫn còn một bản trong Lịch sử.`))) return;
  try {
    await goi(`/tep/${f.id}/xoa`, {});
    trangThaiTep.delete(f.id);
    if (tepDangMo === f.id) { tepDangMo = null; }
    await taiCay();
    if (tepDangMo === null) moTepMacDinh();
  } catch (e: any) { bao(e.message, "loi"); }
}

async function taiLen(ds: FileList | File[], thu_muc = ""): Promise<string[]> {
  const fd = new FormData();
  let tong = 0;
  for (const f of Array.from(ds)) { fd.append("tep", f, f.name); tong += f.size; }
  fd.append("thu_muc", thu_muc);
  bao(`Đang tải lên ${(tong / 1048576).toFixed(1)} MB...`);
  try {
    const d = await goi("/tai-len", fd);
    bao("Đã tải lên.", "ok");
    await taiCay();
    for (const id of d.id) { trangThaiTep.delete(id); noiDungTep.delete(id); }
    if (tepDangMo !== null && d.id.includes(tepDangMo)) moTep(tepDangMo, true);
    return d.duong || [];
  } catch (e: any) { bao(e.message, "loi"); return []; }
}

// Dán ảnh (chụp màn hình) hay kéo ảnh thả vào trình soạn: tải vào thư mục hinh/ rồi chèn \includegraphics.
const DUOI_ANH: Record<string, string> = { "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "application/pdf": "pdf" };
async function chenAnh(v: EditorView, ds: File[], vi_tri?: number) {
  const anh = ds.filter((f) => DUOI_ANH[f.type]);
  if (!anh.length || CHI_XEM || !coFileChu) return false;
  const gio = new Date();
  const dau = `${gio.getFullYear()}${String(gio.getMonth() + 1).padStart(2, "0")}${String(gio.getDate()).padStart(2, "0")}-${String(gio.getHours()).padStart(2, "0")}${String(gio.getMinutes()).padStart(2, "0")}${String(gio.getSeconds()).padStart(2, "0")}`;
  const doiTen = anh.map((f, i) => {
    const goc = f.name && f.name !== "image.png" ? f.name.replace(/\.[^.]+$/, "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) : "";
    return new File([f], `${goc || "anh-" + dau + (anh.length > 1 ? "-" + (i + 1) : "")}.${DUOI_ANH[f.type]}`, { type: f.type });
  });
  const tepDaMo = tepDangMo;
  const duong = await taiLen(doiTen, "hinh");
  if (!duong.length || tepDangMo !== tepDaMo) return true;
  const chen = duong.map((d) => `\\begin{figure}[h]\n  \\centering\n  \\includegraphics[width=0.8\\linewidth]{${d}}\n  \\caption{}\n  \\label{fig:${d.replace(/^hinh\//, "").replace(/\.[^.]+$/, "")}}\n\\end{figure}\n`).join("\n");
  const tai = Math.min(vi_tri ?? v.state.selection.main.head, v.state.doc.length);
  const dongDau = v.state.doc.lineAt(tai);
  const o = dongDau.text.trim() ? dongDau.to : dongDau.from;
  const them = (dongDau.text.trim() ? "\n" : "") + chen;
  v.dispatch({ changes: { from: o, insert: them }, selection: { anchor: o + them.indexOf("\\caption{") + 9 } });
  v.focus();
  bao("Đã thêm ảnh vào hinh/ và chèn vào bài. Gõ chú thích trong \\caption{}.", "ok");
  return true;
}

// Ctrl/Cmd + bấm vào \input{...}, \include{...}, \includegraphics{...}, \bibliography{...}: mở file đó.
const LENH_MO_TEP = /\\(input|include|subfile|includegraphics|includepdf|bibliography|addbibresource|lstinputlisting)\*?(?:\[[^\]]*\])?\{([^}]*)\}/g;
function timTepTheoTen(ten: string, lenh: string): Tep | undefined {
  const goc = ten.trim().replace(/^\.\//, "");
  const thu = [goc];
  if (lenh === "input" || lenh === "include" || lenh === "subfile") thu.push(goc + ".tex");
  if (lenh === "bibliography") thu.push(goc + ".bib");
  if (lenh === "includegraphics") for (const d of ["pdf", "png", "jpg", "jpeg", "eps"]) thu.push(`${goc}.${d}`);
  for (const t of thu) { const f = cacTep.find((x) => x.duong_dan === t); if (f) return f; }
  return undefined;
}
function moTepDuoiChuot(v: EditorView, e: MouseEvent) {
  if (!(e.ctrlKey || e.metaKey) || e.button !== 0) return false;
  const pos = v.posAtCoords({ x: e.clientX, y: e.clientY });
  if (pos == null) return false;
  const dong = v.state.doc.lineAt(pos);
  for (const m of dong.text.matchAll(LENH_MO_TEP)) {
    const tu = dong.from + m.index!, den = tu + m[0].length;
    if (pos < tu || pos > den) continue;
    const ten = m[2].split(",").map((x) => x.trim()).find(Boolean) || "";
    const f = timTepTheoTen(ten, m[1]);
    if (f) { moTep(f.id); return true; }
    bao(`Không thấy file ${ten} trong dự án.`, "loi");
    return true;
  }
  return false;
}

// ---------- Trình soạn ----------

const ngonNgu = StreamLanguage.define(stex);
const toMau = HighlightStyle.define([
  { tag: t.keyword, color: "var(--lx-tu-khoa)" },
  { tag: [t.tagName, t.typeName], color: "var(--lx-moi-truong)", fontWeight: "600" },
  { tag: t.atom, color: "var(--lx-nguyen-tu)" },
  { tag: t.number, color: "var(--lx-so)" },
  { tag: t.comment, color: "var(--lx-chu-thich)", fontStyle: "italic" },
  { tag: [t.string, t.special(t.string)], color: "var(--lx-toan)" },
  { tag: t.bracket, color: "var(--lx-ngoac)" },
  { tag: t.meta, color: "var(--lx-meta)" },
  { tag: t.variableName, color: "var(--lx-bien)" },
  { tag: t.invalid, color: "var(--lx-loi)" },
]);

const coChu = new Compartment();
const chinhTa = new Compartment();
const ngatDong = new Compartment();
// Lần đầu mở trình soạn: theo giao diện người dùng đã chọn ở trang chính (khoá "giao-dien" của static/site.js).
// Chưa chọn gì hay chọn "auto" thì theo máy.
function theoGiaoDienTrang(): boolean {
  let g: string | null = null;
  try { g = localStorage.getItem("giao-dien"); } catch { /* chế độ ẩn danh */ }
  if (g === "light") return false;
  if (g === "auto") return matchMedia("(prefers-color-scheme: dark)").matches;
  return g === "dark" || matchMedia("(prefers-color-scheme: dark)").matches;
}
const caiDat = nho.doc("cai-dat", { co: 14, chinh_ta: false, ngat_dong: true, toi: theoGiaoDienTrang(), tu_dich: false, pdf_toi: false });

const theCoChu = (n: number) => EditorView.theme({ "&": { fontSize: `${n}px` } });
const theChinhTa = (b: boolean) => EditorView.contentAttributes.of({ spellcheck: b ? "true" : "false", lang: "vi" });
const theNgat = (b: boolean) => (b ? EditorView.lineWrapping : []);

// Con trỏ của người khác.
type ConTro = { ma_may: string; ten: string; mau: string; chon: number[] };
// Cùng thứ tự với MAU_NGUOI ở trang/latex.py (lớp .lx-chon-N trong soan.css tô vùng người khác đang chọn).
const MAU_NGUOI = ["#e4572e", "#17bebb", "#7c5cff", "#ffc914", "#2e86ab", "#76b041", "#d7263d", "#f29e4c", "#3bceac", "#ee6c4d"];
const datConTro = StateEffect.define<ConTro[]>();

class ConTroWidget extends WidgetType {
  constructor(readonly ten: string, readonly mau: string) { super(); }
  eq(o: ConTroWidget) { return o.ten === this.ten && o.mau === this.mau; }
  toDOM() {
    const s = el("span", "lx-con-tro");
    s.style.borderColor = this.mau;
    const n = el("span", "lx-con-tro-ten", this.ten);
    n.style.background = this.mau;
    s.append(n);
    return s;
  }
}

const truongConTro = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(deco, tr) {
    deco = deco.map(tr.changes);
    for (const e of tr.effects) {
      if (e.is(datConTro)) {
        const dai = tr.state.doc.length;
        const ds: Range<Decoration>[] = [];
        for (const c of e.value) {
          if (c.chon.length < 2) continue;
          const a = Math.min(Math.max(c.chon[0], 0), dai), h = Math.min(Math.max(c.chon[1], 0), dai);
          if (a !== h) ds.push(Decoration.mark({ class: `lx-chon-${MAU_NGUOI.indexOf(c.mau) >= 0 ? MAU_NGUOI.indexOf(c.mau) : 0}` }).range(Math.min(a, h), Math.max(a, h)));
          ds.push(Decoration.widget({ widget: new ConTroWidget(c.ten, c.mau), side: 1 }).range(h));
        }
        deco = Decoration.set(ds, true);
      }
    }
    return deco;
  },
  provide: (f) => EditorView.decorations.from(f),
});

// Vùng có bình luận.
const datBinhLuan = StateEffect.define<{ id: number; tu: number; den: number }[]>();
const truongBinhLuan = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(deco, tr) {
    deco = deco.map(tr.changes);
    for (const e of tr.effects) if (e.is(datBinhLuan)) {
      const dai = tr.state.doc.length;
      const ds = e.value.filter((b) => b.den > b.tu && b.den <= dai)
        .map((b) => Decoration.mark({ class: "lx-co-bl", attributes: { "data-bl": String(b.id) } }).range(b.tu, b.den));
      deco = Decoration.set(ds, true);
    }
    return deco;
  },
  provide: (f) => EditorView.decorations.from(f),
});

// Dòng nhấp nháy khi nhảy từ PDF hay từ lỗi.
const nhayDong = StateEffect.define<number | null>();
const truongNhay = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(deco, tr) {
    deco = deco.map(tr.changes);
    for (const e of tr.effects) if (e.is(nhayDong)) {
      deco = e.value === null ? Decoration.none : Decoration.set([Decoration.line({ class: "lx-dong-nhay" }).range(e.value)]);
    }
    return deco;
  },
  provide: (f) => EditorView.decorations.from(f),
});

function goiY(ctx: CompletionContext) {
  const truoc = ctx.matchBefore(/\\[a-zA-Z@]*\{[^}\n]*$|\\[a-zA-Z@]*$/);
  if (!truoc) return null;
  const chu = truoc.text;
  const m = chu.match(/^\\([a-zA-Z@]*)\{([^}]*)$/);
  if (m) {
    const lenh = m[1];
    const tu = truoc.from + chu.lastIndexOf("{") + 1 + (m[2].lastIndexOf(",") + 1);
    let ds: Completion[] = [];
    if (lenh === "begin" || lenh === "end") ds = MOI_TRUONG.map((x) => ({ label: x, type: "type" }));
    else if (/^(ref|eqref|autoref|cref|Cref|pageref|nameref|vref)$/.test(lenh)) ds = nhanTrongDuAn().map((x) => ({ label: x, type: "variable" }));
    else if (/^(cite|citep|citet|citeauthor|citeyear|parencite|textcite|autocite|nocite)$/.test(lenh)) ds = khoaTrichDan().map(([k, ten]) => ({ label: k, detail: ten, type: "text" }));
    else if (/^(input|include|subfile)$/.test(lenh)) ds = cacTep.filter((f) => /\.tex$/.test(f.duong_dan)).map((f) => ({ label: f.duong_dan.replace(/\.tex$/, ""), type: "namespace" }));
    else if (lenh === "includegraphics") ds = cacTep.filter((f) => /\.(png|jpe?g|pdf|eps)$/i.test(f.duong_dan)).map((f) => ({ label: f.duong_dan, type: "namespace" }));
    else if (/^(bibliography|addbibresource)$/.test(lenh)) ds = cacTep.filter((f) => /\.bib$/.test(f.duong_dan)).map((f) => ({ label: lenh === "bibliography" ? f.duong_dan.replace(/\.bib$/, "") : f.duong_dan, type: "namespace" }));
    else if (lenh === "usepackage") ds = GOI.map((x) => ({ label: x, type: "namespace" }));
    else return null;
    return { from: tu, options: ds, validFor: /^[^,}\s]*$/ };
  }
  if (truoc.from === truoc.to && !ctx.explicit) return null;
  const tu_dinh_nghia = lenhTuDinhNghia().map((x) => ({ label: "\\" + x, type: "function", detail: "tự định nghĩa" }));
  return {
    from: truoc.from,
    options: [
      ...LENH.map(([nhan, mau, mo_ta]) => (mau ? snippetCompletion(mau, { label: nhan, detail: mo_ta, type: "keyword" }) : { label: nhan, detail: mo_ta, type: "keyword" })),
      ...MOI_TRUONG.map((x) => snippetCompletion(`\\begin{${x}}\n\t#{}\n\\end{${x}}`, { label: `\\begin{${x}}`, type: "type", boost: -1 })),
      ...tu_dinh_nghia,
    ],
    validFor: /^\\[a-zA-Z@]*$/,
  };
}

const GOI = ["amsmath", "amssymb", "amsthm", "graphicx", "hyperref", "geometry", "booktabs", "enumitem", "xcolor", "tikz", "pgfplots",
  "natbib", "biblatex", "fontspec", "babel", "inputenc", "fontenc", "caption", "subcaption", "float", "multirow", "longtable", "array",
  "siunitx", "listings", "minted", "algorithm2e", "algorithmic", "fancyhdr", "titlesec", "setspace", "csquotes", "cleveref", "mathtools",
  "physics", "chemfig", "mhchem", "tabularx", "url", "microtype", "lipsum", "parskip", "appendix", "tocloft", "makecell"];

function tatCaChu() {
  const ds: string[] = [];
  for (const [id, chu] of noiDungTep) if (id !== tepDangMo) ds.push(chu);
  if (view) ds.push(view.state.doc.toString());
  return ds;
}
function nhanTrongDuAn() {
  const s = new Set<string>();
  for (const chu of tatCaChu()) for (const m of chu.matchAll(/\\label\{([^}]+)\}/g)) s.add(m[1]);
  return [...s];
}
function khoaTrichDan(): [string, string][] {
  const ra: [string, string][] = [];
  for (const f of cacTep) if (/\.bib$/i.test(f.duong_dan)) {
    const chu = f.id === tepDangMo && view ? view.state.doc.toString() : noiDungTep.get(f.id) || "";
    for (const m of chu.matchAll(/@\w+\s*\{\s*([^,\s]+)\s*,([\s\S]*?)(?=\n@|$)/g)) {
      const tieu = (m[2].match(/title\s*=\s*[{"](.+?)[}"]\s*,?\s*\n/i) || [])[1] || "";
      ra.push([m[1], tieu.replace(/[{}]/g, "").slice(0, 60)]);
    }
  }
  return ra;
}
function lenhTuDinhNghia() {
  const s = new Set<string>();
  for (const chu of tatCaChu()) for (const m of chu.matchAll(/\\(?:newcommand|renewcommand|DeclareMathOperator)\*?\{?\\([a-zA-Z]+)/g)) s.add(m[1]);
  return [...s];
}

let view: EditorView;
// Trình soạn đang giữ một file chữ (có phần sửa chung). Lúc mới mở trang hay đang xem ảnh thì chưa.
let coFileChu = false;
const trangThaiTep = new Map<number, EditorState>();
let lichDay = 0;
let hetGoLuc = 0;

function phanMoRong(phien_ban: number, ma_may?: string): Extension[] {
  return [
    basicSetup,
    EditorView.cspNonce.of(body.dataset.nonce || ""),
    keymap.of([
      indentWithTab,
      { key: "Mod-s", run: () => { dich(); return true; }, preventDefault: true },
      { key: "Mod-Enter", run: () => { dich(); return true; } },
      { key: "Mod-b", run: (v) => boc(v, "\\textbf{", "}") },
      { key: "Mod-i", run: (v) => boc(v, "\\textit{", "}") },
      { key: "Ctrl-Alt-ArrowRight", run: () => { timTrenPdf(); return true; } },
      { key: "Mod-Shift-f", run: () => { veTimDuAn(); return true; }, preventDefault: true },
    ]),
    ngonNgu,
    syntaxHighlighting(toMau),
    collab({ startVersion: phien_ban, clientID: ma_may }),
    autocompletion({ override: [goiY], icons: false }),
    truongConTro,
    truongBinhLuan,
    truongNhay,
    coChu.of(theCoChu(caiDat.co)),
    chinhTa.of(theChinhTa(caiDat.chinh_ta)),
    ngatDong.of(theNgat(caiDat.ngat_dong)),
    EditorState.readOnly.of(CHI_XEM),
    EditorView.domEventHandlers({
      paste: (e, v) => {
        const ds = Array.from(e.clipboardData?.files || []);
        if (!ds.some((f) => DUOI_ANH[f.type])) return false;
        e.preventDefault();
        chenAnh(v, ds);
        return true;
      },
      drop: (e, v) => {
        const ds = Array.from(e.dataTransfer?.files || []);
        if (!ds.some((f) => DUOI_ANH[f.type])) return false;
        e.preventDefault();
        chenAnh(v, ds, v.posAtCoords({ x: e.clientX, y: e.clientY }) ?? undefined);
        return true;
      },
      mousedown: (e, v) => moTepDuoiChuot(v, e),
    }),
    EditorView.updateListener.of((u) => {
      if (u.docChanged) {
        hetGoLuc = Date.now();
        henDay(300);
        if (caiDat.tu_dich && !CHI_XEM) henTuDich();
        henMucLuc();
      }
      if (u.selectionSet || u.docChanged) henNhip(600);
      if (u.selectionSet) hienNutBinhLuan(u.view);
    }),
  ];
}

function boc(v: EditorView, dau: string, cuoi: string) {
  if (CHI_XEM) return false;
  v.dispatch(v.state.changeByRange((r) => ({
    changes: [{ from: r.from, insert: dau }, { from: r.to, insert: cuoi }],
    range: r.empty ? { anchor: r.from + dau.length } as any : { anchor: r.from + dau.length, head: r.to + dau.length } as any,
  })));
  v.focus();
  return true;
}

function taoView() {
  view = new EditorView({ parent: $("[data-soan]"), state: EditorState.create({ doc: "", extensions: [EditorState.readOnly.of(true), EditorView.cspNonce.of(body.dataset.nonce || "")] }) });
}

async function moTep(id: number, tai_lai = false, dong?: number) {
  const f = cacTep.find((x) => x.id === id);
  if (!f) return;
  if (coFileChu && tepDangMo !== null && tepDangMo !== id && trangThaiTep.has(tepDangMo)) {
    await day();
    trangThaiTep.set(tepDangMo, view.state);
    noiDungTep.set(tepDangMo, view.state.doc.toString());
  }
  tepDangMo = id;
  nho.ghi(`mo-${duAn.id}`, id);
  veCay();
  capNhatDuongTep();
  const xemAnh = $("[data-xem-anh]");
  if (!f.la_chu) {
    coFileChu = false;
    $("[data-soan]").hidden = true;
    xemAnh.hidden = false;
    xemAnh.replaceChildren();
    const url = `${API}/tep/${id}/tho?v=${f.kich_thuoc}`;
    if (/\.(png|jpe?g|gif|bmp)$/i.test(f.duong_dan)) {
      const img = el("img"); img.src = url; img.alt = f.duong_dan; xemAnh.append(img);
    } else {
      xemAnh.append(el("p", "", `${f.duong_dan} (${(f.kich_thuoc / 1024).toFixed(0)} KB) không xem trực tiếp được.`));
    }
    const a = el("a", "lx-nut", "Tải file này"); a.href = url; a.download = f.duong_dan.split("/").pop()!;
    xemAnh.append(a);
    veMucLuc();
    return;
  }
  $("[data-soan]").hidden = false;
  xemAnh.hidden = true;
  let st = tai_lai ? undefined : trangThaiTep.get(id);
  if (!st) {
    const d = await goi(`/tep/${id}`);
    if (tepDangMo !== id) return;
    st = EditorState.create({ doc: d.noi_dung, extensions: phanMoRong(d.phien_ban) });
    noiDungTep.set(id, d.noi_dung);
  }
  trangThaiTep.set(id, st);
  view.setState(st);
  coFileChu = true;
  apBinhLuanVaoSoan();
  apLoiVaoSoan();
  veMucLuc();
  if (dong) denDong(dong);
  await keo();
}

function capNhatDuongTep() {
  const f = cacTep.find((x) => x.id === tepDangMo);
  $("[data-duong-tep]").textContent = f ? f.duong_dan : "";
}

function moTepMacDinh() {
  const nhoMo = nho.doc<number | null>(`mo-${duAn.id}`, null);
  const f = cacTep.find((x) => x.id === nhoMo) || cacTep.find((x) => x.duong_dan === duAn.tep_chinh) || cacTep.find((x) => x.la_chu);
  if (f) moTep(f.id);
}

function denDong(dong: number, cot = 0) {
  const d = Math.min(Math.max(dong, 1), view.state.doc.lines);
  const line = view.state.doc.line(d);
  view.dispatch({ selection: { anchor: Math.min(line.from + cot, line.to) }, effects: [EditorView.scrollIntoView(line.from, { y: "center" }), nhayDong.of(line.from)] });
  view.focus();
  setTimeout(() => view.dispatch({ effects: nhayDong.of(null) }), 1600);
}

async function moTheoDuong(duong: string, dong: number) {
  const f = cacTep.find((x) => x.duong_dan === duong) || cacTep.find((x) => x.duong_dan === duong + ".tex");
  if (!f) { bao(`Không thấy file ${duong} trong dự án.`, "loi"); return; }
  if (f.id === tepDangMo) denDong(dong); else await moTep(f.id, false, dong);
  chuyenTab("giua");
}

// ---------- Đồng bộ (sửa chung) ----------

let dangDay = false;
let dangKeo = false;

function henDay(ms: number) {
  clearTimeout(lichDay);
  lichDay = window.setTimeout(() => { day(); }, ms);
}

async function day(): Promise<void> {
  if (CHI_XEM || tepDangMo === null || !view || dangDay || !coFileChu) return;
  const id = tepDangMo;
  const can = sendableUpdates(view.state);
  if (!can.length) return;
  dangDay = true;
  try {
    const phien = getSyncedVersion(view.state);
    await goi(`/tep/${id}/day`, {
      phien_ban: phien,
      buoc: JSON.stringify(can.map((u) => ({ ma_may: u.clientID, buoc: u.changes.toJSON() }))),
    });
    // Máy chủ đã nhận: lấy về (gồm bước của chính mình) để collab xác nhận.
    dangDay = false;
    await keo();
    datLuu("Đã lưu");
  } catch (e: any) {
    dangDay = false;
    if (e instanceof LoiApi && e.status === 409) { await keo(); henDay(50); return; }
    if (e instanceof LoiApi && e.data?.tai_lai) { bao(e.message, "loi"); await moTep(id, true); return; }
    datLuu("Chưa lưu được, đang thử lại", true);
    henDay(3000);
  } finally {
    dangDay = false;
  }
}

async function keo() {
  if (tepDangMo === null || !view || dangKeo || !coFileChu) return;
  const f = cacTep.find((x) => x.id === tepDangMo);
  if (!f || !f.la_chu) return;
  const id = tepDangMo;
  dangKeo = true;
  try {
    const phien = getSyncedVersion(view.state);
    const d = await goi(`/tep/${id}/buoc?tu=${phien}`);
    if (tepDangMo !== id) return;
    if (d.tai_lai) {
      const con = sendableUpdates(view.state).length;
      if (con) bao("Có thay đổi chưa gửi được nên trình soạn tải lại file. Phần gõ vài giây cuối có thể mất.", "loi");
      dangKeo = false;
      await moTep(id, true);
      return;
    }
    if (d.buoc.length && getSyncedVersion(view.state) === phien) {
      const cap = d.buoc.map((b: any) => ({ changes: ChangeSet.fromJSON(b.buoc), clientID: b.ma_may }));
      view.dispatch(receiveUpdates(view.state, cap));
      trangThaiTep.set(id, view.state);
      if (cap.some((u: any) => u.clientID !== getClientID(view.state))) henMucLuc();
    }
  } catch (e: any) {
    if (e instanceof LoiApi && e.status === 404) { await taiCay(); if (!cacTep.some((x) => x.id === id)) moTepMacDinh(); }
  } finally {
    dangKeo = false;
  }
}

function datLuu(chu: string, loi = false) {
  const o = $("[data-trang-thai]");
  if (o.dataset.loai === "loi" && !loi) return;
  o.textContent = chu;
  o.dataset.loai = loi ? "loi" : "";
}

// Mỗi giây: gửi phần đã gõ, lấy phần người khác gõ.
setInterval(() => {
  if (document.hidden) return;
  if (!coFileChu) return;
  if (!CHI_XEM && sendableUpdates(view.state).length) day(); else keo();
}, 1000);

// ---------- Có mặt ----------

const MA_MAY = Math.random().toString(36).slice(2, 12);
let lichNhip = 0;
let tinCuoi = 0;
let tinDaDoc = nho.doc<number>(`tin-doc-${body.dataset.duAn}`, 0);
let blPhien = "";
let dichSoBiet = 0;

function henNhip(ms: number) { clearTimeout(lichNhip); lichNhip = window.setTimeout(nhip, ms); }

async function nhip() {
  clearTimeout(lichNhip);
  try {
    const chon = view?.state.selection.main;
    const d = await goi("/nhip", { ma_may: MA_MAY, tep: tepDangMo ?? "", chon: chon ? `${chon.anchor},${chon.head}` : "" });
    veNguoi(d.nguoi);
    if (d.cay_phien !== cayPhien) await taiCay();
    if (d.tin_cuoi !== tinCuoi) {
      tinCuoi = d.tin_cuoi;
      if (benDangMo === "tro-chuyen") taiTroChuyen(); else demTin();
    }
    if (d.binh_luan !== blPhien) { blPhien = d.binh_luan; await taiBinhLuan(); }
    if (d.dich_so > dichSoBiet && !dangChoDich) { dichSoBiet = d.dich_so; choDich(d.dich_so); }
  } catch (e: any) {
    if (e instanceof LoiApi && e.status === 401) bao("Phiên đăng nhập đã hết. Tải lại trang để đăng nhập.", "loi");
  }
  lichNhip = window.setTimeout(nhip, document.hidden ? 15000 : 2500);
}

function veNguoi(ds: any[]) {
  const o = $("[data-nguoi]");
  o.replaceChildren();
  const daThay = new Set<number>();
  for (const n of ds) {
    if (daThay.has(n.nguoi)) continue;
    daThay.add(n.nguoi);
    const a = el("span", "lx-anh", n.ten.trim().slice(0, 1).toUpperCase());
    a.style.background = n.mau;
    const f = cacTep.find((x) => x.id === n.tep);
    a.title = `${n.ten}${f ? " · đang ở " + f.duong_dan : ""}`;
    a.onclick = () => { if (f) moTep(f.id); };
    o.append(a);
  }
  if (view) view.dispatch({ effects: datConTro.of(ds.filter((n) => n.tep === tepDangMo)) });
}

// ---------- Mục lục ----------

let lichMucLuc = 0;
function henMucLuc() { clearTimeout(lichMucLuc); lichMucLuc = window.setTimeout(veMucLuc, 500); }

function veMucLuc() {
  const ol = $("[data-muc-luc]");
  ol.replaceChildren();
  const f = cacTep.find((x) => x.id === tepDangMo);
  if (!f || !f.la_chu || !view) return;
  const bac: Record<string, number> = { part: 0, chapter: 1, section: 2, subsection: 3, subsubsection: 4, frametitle: 3 };
  const doc = view.state.doc;
  for (let i = 1; i <= doc.lines; i++) {
    const dong = doc.line(i).text;
    const m = dong.match(/^\s*\\(part|chapter|section|subsection|subsubsection|frametitle)\*?(?:\[[^\]]*\])?\{(.*)/);
    if (!m) continue;
    let ten = m[2];
    let sau = 1, j = 0;
    for (; j < ten.length && sau; j++) { if (ten[j] === "{") sau++; if (ten[j] === "}") sau--; }
    ten = ten.slice(0, sau ? ten.length : j - 1).replace(/\\[a-zA-Z]+\*?/g, "").replace(/[{}$]/g, "").trim();
    const li = el("li", "lx-muc-" + bac[m[1]], ten || m[1]);
    li.tabIndex = 0;
    li.onclick = () => denDong(i);
    li.onkeydown = (e) => { if (e.key === "Enter") denDong(i); };
    ol.append(li);
  }
}

// ---------- Dịch ----------

let dangChoDich = false;
let lichTuDich = 0;
let ketQua: any = null;

// Dịch liên tục: ngừng gõ chừng 0,8 giây là dịch. Đang dịch mà gõ tiếp thì nhớ lại, dịch xong lượt này
// dịch luôn lượt mới, nên PDF luôn đuổi kịp chữ. latexmk giữ file .aux giữa các lần nên lần sau nhanh hơn.
const CHO_LIEN_TUC = 800;
let canDichLai = false;
function henTuDich() {
  clearTimeout(lichTuDich);
  if (dangChoDich) { canDichLai = true; return; }
  lichTuDich = window.setTimeout(() => {
    if (Date.now() - hetGoLuc >= CHO_LIEN_TUC - 50 && !dangChoDich) dich(true);
  }, CHO_LIEN_TUC);
}

async function dich(tu_dong = false) {
  if (CHI_XEM) { bao("Bạn chỉ có quyền xem."); return; }
  if (dangChoDich) { if (tu_dong) canDichLai = true; return; }
  if (!tu_dong) canDichLai = false;
  await day();
  try {
    const d = await goi("/dich", tu_dong ? { tu_dong: "1" } : {});
    dichSoBiet = d.so;
    choDich(d.so, tu_dong);
  } catch (e: any) {
    if (tu_dong && e.status === 429) {
      caiDat.tu_dich = false; luuCaiDat();
      $<HTMLInputElement>("[data-tu-dich]").checked = false;
    }
    bao(e.message, "loi");
  }
}

async function choDich(so: number, tu_dong = false) {
  dangChoDich = true;
  const nut = $("[data-viec=dich]");
  nut.classList.add("dang");
  nut.textContent = "Đang dịch";
  $("[data-viec=dung]").hidden = CHI_XEM;
  try {
    for (let i = 0; i < 900; i++) {
      const d = await goi("/dich");
      if (d.trang_thai === "cho") nut.textContent = "Đang chờ lượt";
      if (d.trang_thai === "chay") nut.textContent = "Đang dịch";
      if ((d.trang_thai === "xong" && d.so >= so) || d.trang_thai === "chua") {
        ketQua = d.ket_qua;
        veLoi();
        if (d.co_pdf) await taiPdf(d.pdf_phien);
        if (ketQua) {
          const n = ketQua.loi.filter((x: any) => x.loai === "loi").length;
          if (ketQua.da_dung) bao("Đã dừng dịch.");
          else bao(ketQua.ok ? `Dịch xong trong ${ketQua.giay} giây${n ? `, còn ${n} lỗi` : ""}.` : "Dịch chưa ra PDF. Xem lỗi bên dưới.", ketQua.ok && !n ? "ok" : "loi");
          // Dịch liên tục: không bật bảng lỗi mỗi lần đang gõ dở; số lỗi vẫn hiện trên nút.
          if (!ketQua.ok && !tu_dong) moLoi(true);
        }
        break;
      }
      await new Promise((r) => setTimeout(r, i < 40 ? 250 : 900));
    }
  } catch (e: any) {
    bao(e.message, "loi");
  } finally {
    dangChoDich = false;
    nut.classList.remove("dang");
    nut.textContent = "Dịch";
    $("[data-viec=dung]").hidden = true;
  }
  if (canDichLai && caiDat.tu_dich && !CHI_XEM) {
    canDichLai = false;
    henTuDich();
  }
}

function veLoi() {
  const khung = $("[data-loi]");
  khung.replaceChildren();
  const ds: any[] = ketQua?.loi || [];
  const dem = { loi: 0, "canh-bao": 0, hop: 0 } as Record<string, number>;
  ds.forEach((x) => dem[x.loai]++);
  const nhan = $("[data-dem-loi]");
  nhan.textContent = dem.loi ? `${dem.loi} lỗi` : dem["canh-bao"] ? `${dem["canh-bao"]} cảnh báo` : "Nhật ký";
  nhan.parentElement!.dataset.loai = dem.loi ? "loi" : dem["canh-bao"] ? "canh-bao" : "";
  const dau = el("div", "lx-loi-dau");
  dau.append(el("strong", "", dem.loi || dem["canh-bao"] || dem.hop ? `${dem.loi} lỗi · ${dem["canh-bao"]} cảnh báo · ${dem.hop} dòng tràn` : "Không có lỗi."));
  const nk = el("button", "", "Nhật ký đầy đủ");
  nk.onclick = xemNhatKy;
  const dong = el("button", "", "Đóng");
  dong.onclick = () => moLoi(false);
  dau.append(nk, dong);
  khung.append(dau);
  const ten = { loi: "Lỗi", "canh-bao": "Cảnh báo", hop: "Tràn dòng" } as Record<string, string>;
  for (const x of ds) {
    const the = el("div", `lx-loi-the lx-${x.loai}`);
    const tieu = el("div", "lx-loi-tieu");
    tieu.append(el("span", "lx-loi-loai", ten[x.loai]), el("span", "", x.tin));
    the.append(tieu);
    if (x.tep) the.append(el("div", "lx-loi-cho", `${x.tep}${x.dong ? `, dòng ${x.dong}` : ""}`));
    if (x.goi_y) the.append(el("div", "lx-loi-goi-y", "Gợi ý: " + x.goi_y));
    if (x.chi_tiet) { const p = el("pre", "lx-loi-chi-tiet", x.chi_tiet); the.append(p); }
    if (x.tep) { the.tabIndex = 0; the.onclick = () => moTheoDuong(x.tep, x.dong || 1); }
    khung.append(the);
  }
  apLoiVaoSoan();
}

function apLoiVaoSoan() {
  if (!view) return;
  const f = cacTep.find((x) => x.id === tepDangMo);
  const ds: Diagnostic[] = [];
  if (f && ketQua) for (const x of ketQua.loi) {
    if (x.tep !== f.duong_dan || !x.dong || x.loai === "hop") continue;
    if (x.dong > view.state.doc.lines) continue;
    const l = view.state.doc.line(x.dong);
    ds.push({ from: l.from, to: l.to, severity: x.loai === "loi" ? "error" : "warning", message: x.tin + (x.goi_y ? "\n" + x.goi_y : "") });
  }
  view.dispatch(setDiagnostics(view.state, ds));
}

function moLoi(mo: boolean) {
  $("[data-loi]").hidden = !mo;
  $("[data-pdf]").hidden = mo && window.innerWidth < 900;
}

async function xemNhatKy() {
  const d = await goi("/nhat-ky");
  moBen("nhat-ky", "Nhật ký dịch");
  const pre = el("pre", "lx-nhat-ky", d.nhat_ky || "Chưa có nhật ký.");
  $("[data-ben-than]").replaceChildren(pre);
}

// ---------- PDF ----------

pdfjs.GlobalWorkerOptions.workerSrc = body.dataset.worker!;
let pdfDoc: pdfjs.PDFDocumentProxy | null = null;
let tyLe = nho.doc<number | "rong">("ty-le", "rong");
let tyLeThat = 1;
const trangPdf: { khung: HTMLDivElement; ve: boolean; w: number; h: number }[] = [];
let quanSat: IntersectionObserver | null = null;
let pdfPhien = 0;

async function taiPdf(phien: number) {
  if (phien && phien === pdfPhien && pdfDoc) return;
  const khung = $("[data-pdf]");
  const truocCuon = khung.scrollTop / Math.max(1, khung.scrollHeight);
  const truocTrai = khung.scrollLeft;
  try {
    const r = await fetch(`${API}/pdf?v=${phien}`, { credentials: "same-origin" });
    if (!r.ok) return;
    const data = new Uint8Array(await r.arrayBuffer());
    const moi = await pdfjs.getDocument({ data }).promise;
    if (pdfDoc) pdfDoc.loadingTask.destroy();
    pdfDoc = moi;
    pdfPhien = phien;
    $<HTMLAnchorElement>("[data-tai-pdf]").href = `${API}/pdf?tai=1&v=${phien}`;
    await vePdf();
    khung.scrollTop = truocCuon * khung.scrollHeight;
    khung.scrollLeft = truocTrai;
  } catch (e: any) {
    bao("Không mở được PDF: " + e.message, "loi");
  }
}

// Ở chế độ "Vừa rộng", khung PDF đổi bề rộng (kéo thanh chia, xoay máy, mở tab PDF trên điện thoại) thì vẽ lại.
let rongDaVe = 0;
let henVeLai = 0;
function theoDoiBeRong() {
  const khung = $("[data-pdf]");
  new ResizeObserver(() => {
    const w = khung.clientWidth;
    if (tyLe !== "rong" || !pdfDoc || w < 50 || Math.abs(w - rongDaVe) < 24) return;
    clearTimeout(henVeLai);
    henVeLai = window.setTimeout(() => { vePdf(); }, 150);
  }).observe(khung);
}

async function vePdf() {
  const khung = $("[data-pdf]");
  if (!pdfDoc) return;
  rongDaVe = khung.clientWidth;
  quanSat?.disconnect();
  const trang1 = await pdfDoc.getPage(1);
  const vp1 = trang1.getViewport({ scale: 1 });
  tyLeThat = tyLe === "rong" ? Math.max(0.3, (khung.clientWidth - 28) / vp1.width) : tyLe;
  $("[data-ty-le]").textContent = tyLe === "rong" ? "Vừa rộng" : `${Math.round(tyLeThat * 100)}%`;
  const moi: typeof trangPdf = [];
  const cacKhung: HTMLDivElement[] = [];
  for (let i = 1; i <= pdfDoc.numPages; i++) {
    const p = i === 1 ? trang1 : await pdfDoc.getPage(i);
    const vp = p.getViewport({ scale: tyLeThat });
    const k = el("div", "lx-trang");
    k.style.width = `${vp.width}px`;
    k.style.height = `${vp.height}px`;
    k.dataset.trang = String(i);
    moi.push({ khung: k, ve: false, w: vp.width, h: vp.height });
    cacKhung.push(k);
  }
  // Vẽ trước các trang đang hiện trên màn hình rồi mới thay, để PDF mới thay PDF cũ không chớp trắng
  // (quan trọng khi dịch liên tục: mỗi lần ngừng gõ là một bản PDF mới).
  const nhin = khung.getBoundingClientRect();
  const dangThay = trangPdf.filter((tp) => {
    const r = tp.khung.getBoundingClientRect();
    return r.bottom > nhin.top && r.top < nhin.bottom;
  }).map((tp) => +tp.khung.dataset.trang!).filter((so) => so <= moi.length).slice(0, 4);
  const doc = pdfDoc;
  await Promise.all(dangThay.map((so) => veVao(moi[so - 1], so, doc)));
  if (doc !== pdfDoc) return;
  khung.replaceChildren(...cacKhung);
  trangPdf.length = 0;
  trangPdf.push(...moi);
  quanSat = new IntersectionObserver((ds) => {
    for (const d of ds) if (d.isIntersecting) veTrang(+(d.target as HTMLElement).dataset.trang!);
  }, { root: khung, rootMargin: "600px 0px" });
  cacKhung.forEach((k) => quanSat!.observe(k));
}

async function veTrang(so: number) {
  const tp = trangPdf[so - 1];
  if (!tp || tp.ve || !pdfDoc) return;
  await veVao(tp, so, pdfDoc);
}

async function veVao(tp: (typeof trangPdf)[number], so: number, doc: pdfjs.PDFDocumentProxy) {
  if (tp.ve) return;
  tp.ve = true;
  const p = await doc.getPage(so);
  if (doc !== pdfDoc) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
  const vp = p.getViewport({ scale: tyLeThat * dpr });
  const canvas = el("canvas");
  canvas.width = Math.floor(vp.width);
  canvas.height = Math.floor(vp.height);
  canvas.style.width = `${tp.w}px`;
  canvas.style.height = `${tp.h}px`;
  await p.render({ canvas, canvasContext: canvas.getContext("2d")!, viewport: vp }).promise;
  tp.khung.querySelector("canvas")?.remove();
  tp.khung.prepend(canvas);
}

function doiTyLe(moi: number | "rong") {
  tyLe = moi;
  nho.ghi("ty-le", moi);
  const khung = $("[data-pdf]");
  const ti = khung.scrollTop / Math.max(1, khung.scrollHeight);
  vePdf().then(() => { khung.scrollTop = ti * khung.scrollHeight; });
}

$("[data-pdf]").addEventListener("dblclick", async (e) => {
  const k = (e.target as HTMLElement).closest(".lx-trang") as HTMLElement | null;
  if (!k) return;
  const r = k.getBoundingClientRect();
  const x = (e.clientX - r.left) / tyLeThat, y = (e.clientY - r.top) / tyLeThat;
  try {
    const d = await goi(`/synctex/nguoc?trang=${k.dataset.trang}&x=${x.toFixed(1)}&y=${y.toFixed(1)}`);
    await moTheoDuong(d.tep, d.dong);
  } catch (err: any) { bao(err.message, "loi"); }
});

async function timTrenPdf() {
  const f = cacTep.find((x) => x.id === tepDangMo);
  if (!f || !view) return;
  const dong = view.state.doc.lineAt(view.state.selection.main.head).number;
  try {
    const d = await goi(`/synctex/xuoi?tep=${encodeURIComponent(f.duong_dan)}&dong=${dong}`);
    const tp = trangPdf[d.trang - 1];
    if (!tp) return;
    chuyenTab("phai");
    const khung = $("[data-pdf]");
    khung.scrollTo({ top: tp.khung.offsetTop + d.y * tyLeThat - khung.clientHeight / 3, behavior: "smooth" });
    const nhay = el("div", "lx-pdf-nhay");
    Object.assign(nhay.style, { left: `${d.x * tyLeThat - 4}px`, top: `${d.y * tyLeThat - 2}px`, width: `${d.w * tyLeThat + 8}px`, height: `${d.h * tyLeThat + 4}px` });
    tp.khung.append(nhay);
    setTimeout(() => nhay.remove(), 1800);
  } catch (err: any) { bao(err.message, "loi"); }
}

// ---------- Bảng bên: bình luận, trò chuyện, lịch sử, chia sẻ, menu ----------

let benDangMo = "";
function moBen(loai: string, tieu_de: string) {
  benDangMo = loai;
  $("[data-ben]").hidden = false;
  $("[data-ben-tieu-de]").textContent = tieu_de;
  $("[data-ben-than]").replaceChildren();
  body.classList.add("co-ben");
  $$("[data-mo]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mo === loai)));
}
function dongBen() {
  benDangMo = "";
  $("[data-ben]").hidden = true;
  body.classList.remove("co-ben");
  $$("[data-mo]").forEach((b) => b.setAttribute("aria-pressed", "false"));
}

// Bình luận
let binhLuan: any[] = [];
async function taiBinhLuan() {
  try { binhLuan = (await goi("/binh-luan")).binh_luan; } catch { return; }
  const mo = binhLuan.filter((b) => !b.cha && !b.xong).length;
  const dem = $("[data-dem-bl]");
  dem.hidden = !mo;
  dem.textContent = String(mo);
  apBinhLuanVaoSoan();
  if (benDangMo === "binh-luan") veBinhLuan();
}
function apBinhLuanVaoSoan() {
  if (!view) return;
  view.dispatch({ effects: datBinhLuan.of(binhLuan.filter((b) => !b.cha && !b.xong && b.tep === tepDangMo)) });
}

function veBinhLuan() {
  moBen("binh-luan", "Bình luận");
  const than = $("[data-ben-than]");
  if (!CHI_XEM) than.append(el("p", "lx-mo", "Bôi đen một đoạn trong file rồi bấm nút Bình luận hiện ra bên cạnh."));
  const goc = binhLuan.filter((b) => !b.cha).sort((a, b) => +a.xong - +b.xong || b.id - a.id);
  if (!goc.length) than.append(el("p", "lx-mo", "Chưa có bình luận nào."));
  for (const b of goc) {
    const the = el("div", "lx-bl-the" + (b.xong ? " xong" : ""));
    const f = cacTep.find((x) => x.id === b.tep);
    const cho = el("button", "lx-bl-cho", `${f ? f.duong_dan : "(file đã xoá)"}: “${b.trich.slice(0, 80)}”`);
    cho.onclick = async () => {
      if (!f) return;
      if (tepDangMo !== f.id) await moTep(f.id);
      const dai = view.state.doc.length;
      view.dispatch({ selection: { anchor: Math.min(b.tu, dai), head: Math.min(b.den, dai) }, scrollIntoView: true });
      view.focus();
    };
    the.append(cho);
    for (const x of [b, ...binhLuan.filter((r) => r.cha === b.id)]) {
      const dong = el("div", "lx-bl-dong");
      const ai = el("strong", "", x.ten); ai.style.color = x.mau;
      dong.append(ai, el("span", "lx-mo", " · " + gio(x.luc)), el("p", "", x.noi_dung));
      the.append(dong);
    }
    if (!CHI_XEM) {
      const hang = el("div", "lx-bl-nut");
      const tl = el("button", "", "Trả lời");
      tl.onclick = async () => { const nd = await hoi("Trả lời bình luận", "", "Gõ @tên để nhắc ai đó.", true); if (nd) { try { baoDaNhac(await goi("/binh-luan", { cha: b.id, noi_dung: nd })); await taiBinhLuan(); } catch (e: any) { bao(e.message, "loi"); } } };
      const xg = el("button", "", b.xong ? "Mở lại" : "Đã xử lý");
      xg.onclick = async () => { await goi(`/binh-luan/${b.id}/xong`, {}); await taiBinhLuan(); };
      hang.append(tl, xg);
      if (toi && (b.nguoi === toi.id || QUYEN === "chu")) {
        const xoa = el("button", "lx-nguy", "Xoá");
        xoa.onclick = async () => { if (await xacNhan("Xoá bình luận này và các trả lời?")) { await goi(`/binh-luan/${b.id}/xoa`, {}); await taiBinhLuan(); } };
        hang.append(xoa);
      }
      the.append(hang);
    }
    than.append(the);
  }
}

const nutBinhLuan = el("button", "lx-nut-bl", "＋ Bình luận");
nutBinhLuan.hidden = true;
nutBinhLuan.onmousedown = (e) => e.preventDefault();
nutBinhLuan.onclick = async () => {
  const r = view.state.selection.main;
  if (r.empty || tepDangMo === null) return;
  const trich = view.state.sliceDoc(r.from, r.to).slice(0, 300);
  await day();
  const nd = await hoi("Bình luận", "", `Về đoạn: “${trich.slice(0, 80)}”. Gõ @tên để nhắc ai đó.`, true);
  if (!nd) return;
  // Vị trí theo bản máy chủ: gửi xong phần đã gõ rồi mới lấy vị trí.
  const sel = view.state.selection.main;
  try {
    baoDaNhac(await goi("/binh-luan", { tep: tepDangMo, tu: sel.from, den: sel.to, trich, noi_dung: nd }));
    await taiBinhLuan();
    veBinhLuan();
  } catch (e: any) { bao(e.message, "loi"); }
};

function hienNutBinhLuan(v: EditorView) {
  if (CHI_XEM) return;
  const r = v.state.selection.main;
  if (r.empty) { nutBinhLuan.hidden = true; return; }
  const toaDo = v.coordsAtPos(r.head);
  const khung = $("[data-giua]").getBoundingClientRect();
  if (!toaDo) return;
  nutBinhLuan.hidden = false;
  nutBinhLuan.style.top = `${toaDo.top - khung.top - 4}px`;
}

// Nhắc tên (@tên): gợi ý thành viên dự án khi gõ @. Người được nhắc nhận thông báo qua kênh họ cài ở trang Tài khoản.
function thanhVienNhac(): { ten: string; ten_dang_nhap: string }[] {
  const ds = [duAn.chu, ...thanhVien].filter((x: any) => x && x.ten_dang_nhap && (!toi || x.id !== toi.id));
  return ds.map((x: any) => ({ ten: x.ten, ten_dang_nhap: x.ten_dang_nhap }));
}

function ganNhac(o: HTMLInputElement | HTMLTextAreaElement) {
  const goiY = el("div", "lx-nhac");
  goiY.hidden = true;
  o.insertAdjacentElement("afterend", goiY);
  let chon = 0;
  let ds: { ten: string; ten_dang_nhap: string }[] = [];
  const dangGo = () => {
    const truoc = o.value.slice(0, o.selectionStart ?? o.value.length);
    const m = /(^|[\s(])@([\w.-]*)$/.exec(truoc);
    return m ? m[2] : null;
  };
  const ve = () => {
    const can = dangGo();
    ds = can === null ? [] : thanhVienNhac().filter((x) => (x.ten_dang_nhap + " " + x.ten).toLowerCase().includes(can.toLowerCase())).slice(0, 6);
    goiY.replaceChildren();
    goiY.hidden = !ds.length;
    chon = Math.min(chon, Math.max(0, ds.length - 1));
    ds.forEach((x, i) => {
      const b = el("button", i === chon ? "chon" : "");
      b.type = "button";
      b.append(el("strong", "", "@" + x.ten_dang_nhap), document.createTextNode(" " + x.ten));
      b.onmousedown = (e) => { e.preventDefault(); dien(x.ten_dang_nhap); };
      goiY.append(b);
    });
  };
  const dien = (ten: string) => {
    const vt = o.selectionStart ?? o.value.length;
    const truoc = o.value.slice(0, vt).replace(/@[\w.-]*$/, "@" + ten + " ");
    o.value = truoc + o.value.slice(vt);
    o.selectionStart = o.selectionEnd = truoc.length;
    goiY.hidden = true;
    o.focus();
  };
  o.addEventListener("input", () => { chon = 0; ve(); });
  o.addEventListener("blur", () => { goiY.hidden = true; });
  o.addEventListener("keydown", (e: Event) => {
    const k = e as KeyboardEvent;
    if (goiY.hidden || !ds.length) return;
    if (k.key === "ArrowDown" || k.key === "ArrowUp") { k.preventDefault(); chon = (chon + (k.key === "ArrowDown" ? 1 : ds.length - 1)) % ds.length; ve(); }
    else if (k.key === "Enter" || k.key === "Tab") { k.preventDefault(); k.stopImmediatePropagation(); dien(ds[chon].ten_dang_nhap); }
    else if (k.key === "Escape") { k.preventDefault(); k.stopPropagation(); goiY.hidden = true; }
  }, true);
}

function baoDaNhac(d: any) {
  if (d && d.da_bao && d.da_bao.length) bao(`Đã nhắc ${d.da_bao.map((t: string) => "@" + t).join(", ")}.`, "ok");
}

// Trò chuyện
let tinTroChuyen: any[] = [];
async function taiTroChuyen() {
  const sau = tinTroChuyen.length ? tinTroChuyen[tinTroChuyen.length - 1].id : 0;
  const d = await goi(`/tro-chuyen?sau=${sau}`);
  tinTroChuyen.push(...d.tin);
  if (benDangMo === "tro-chuyen") {
    veTinMoi(d.tin);
    tinDaDoc = tinCuoi = Math.max(tinCuoi, ...tinTroChuyen.map((x) => x.id), 0);
    nho.ghi(`tin-doc-${duAn.id}`, tinDaDoc);
  }
  demTin();
}
function demTin() {
  const dem = $("[data-dem-tc]");
  const chua = tinCuoi > tinDaDoc && benDangMo !== "tro-chuyen";
  dem.hidden = !chua;
  dem.textContent = "•";
}
function veTinMoi(ds: any[]) {
  const list = $(".lx-tc-ds");
  if (!list) return;
  for (const x of ds) {
    const d = el("div", "lx-tc-tin" + (toi && x.nguoi === toi.id ? " cua-toi" : ""));
    const ai = el("strong", "", x.ten); ai.style.color = x.mau;
    d.append(ai, el("span", "lx-mo", " " + gio(x.luc)), el("p", "", x.noi_dung));
    list.append(d);
  }
  list.scrollTop = list.scrollHeight;
}
function veTroChuyen() {
  moBen("tro-chuyen", "Trò chuyện");
  const than = $("[data-ben-than]");
  const list = el("div", "lx-tc-ds");
  than.append(list);
  veTinMoi(tinTroChuyen);
  if (!CHI_XEM) {
    const o = el("textarea", "lx-tc-o"); o.rows = 2; o.placeholder = "Nhắn cho mọi người trong dự án (Enter để gửi, @tên để nhắc ai đó)";
    o.onkeydown = async (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.defaultPrevented) {
        e.preventDefault();
        const nd = o.value.trim();
        if (!nd) return;
        o.value = "";
        try { baoDaNhac(await goi("/tro-chuyen", { noi_dung: nd })); await taiTroChuyen(); } catch (err: any) { bao(err.message, "loi"); o.value = nd; }
      }
    };
    than.append(o);
    ganNhac(o);
    o.focus();
  }
  taiTroChuyen();
}

// Lịch sử
async function veLichSu(chi_tep = true) {
  moBen("lich-su", "Lịch sử");
  const than = $("[data-ben-than]");
  const hang = el("div", "lx-ls-loc");
  const b1 = el("button", chi_tep ? "chon" : "", "File này");
  const b2 = el("button", chi_tep ? "" : "chon", "Cả dự án");
  b1.onclick = () => veLichSu(true);
  b2.onclick = () => veLichSu(false);
  hang.append(b1, b2);
  if (!CHI_XEM) {
    const dat = el("button", "", "Đặt tên phiên bản");
    dat.onclick = async () => { const n = await hoi("Đặt tên cho phiên bản hiện tại", "", "Ví dụ: Bản nộp lần 1. Mọi file chữ được lưu kèm tên này."); if (n) { await day(); await goi("/lich-su/dat-ten", { nhan: n }); veLichSu(chi_tep); } };
    hang.append(dat);
  }
  than.append(hang);
  const d = await goi(`/lich-su${chi_tep && tepDangMo !== null ? `?tep=${tepDangMo}` : ""}`);
  if (!d.lich_su.length) than.append(el("p", "lx-mo", "Chưa có bản lưu nào. Trình soạn tự lưu một bản mỗi vài phút khi có người sửa."));
  const ds = el("ol", "lx-ls-ds");
  for (const x of d.lich_su) {
    const li = el("li");
    const nut = el("button");
    nut.append(el("strong", "", x.nhan || gio(x.luc)), el("span", "lx-mo", ` ${x.nhan ? gio(x.luc) + " · " : ""}${x.ten || ""} · ${x.duong_dan}`));
    nut.onclick = () => xemBanCu(x.id);
    li.append(nut);
    ds.append(li);
  }
  than.append(ds);
}

async function xemBanCu(id: number) {
  const d = await goi(`/lich-su/${id}`);
  moBen("lich-su", `Bản lúc ${gio(d.luc)}`);
  const than = $("[data-ben-than]");
  const hang = el("div", "lx-ls-loc");
  const ve = el("button", "", "◂ Danh sách");
  ve.onclick = () => veLichSu();
  hang.append(ve);
  if (!CHI_XEM) {
    const kp = el("button", "lx-chinh", "Khôi phục bản này");
    kp.onclick = async () => {
      if (!(await xacNhan(`Thay nội dung ${d.duong_dan} bằng bản lúc ${gio(d.luc)}? Bản hiện tại vẫn được giữ trong lịch sử.`))) return;
      await day();
      const r = await goi(`/lich-su/${id}/khoi-phuc`, {});
      await taiCay();
      trangThaiTep.delete(r.tep);
      await moTep(r.tep, true);
      bao("Đã khôi phục.", "ok");
    };
    hang.append(kp);
  }
  than.append(hang, el("p", "lx-mo", `${d.duong_dan}: so với bản lưu trước đó. Dòng xanh là thêm, dòng đỏ là bỏ.`));
  const pre = el("div", "lx-khac");
  for (const [loai, chu] of d.khac) {
    const dong = el("div", loai === "+" ? "them" : loai === "-" ? "bo" : loai === "~" ? "gon" : "", (loai === "~" ? "··· " : loai + " ") + chu);
    pre.append(dong);
  }
  than.append(pre);
}

// Chia sẻ
async function veChiaSe() {
  await taiCay();
  moBen("chia-se", "Chia sẻ");
  const than = $("[data-ben-than]");
  const form = el("form", "lx-cs-them");
  const o = el("input"); o.placeholder = "Tên đăng nhập của bạn bè"; o.required = true; o.autocapitalize = "none";
  const q = el("select");
  q.append(new Option("Được sửa", "sua"), new Option("Chỉ xem", "xem"));
  const nut = el("button", "lx-chinh", "Mời");
  form.append(o, q, nut);
  form.onsubmit = async (e) => {
    e.preventDefault();
    try { await goi("/chia-se", { viec: "them", ten_dang_nhap: o.value, quyen: q.value }); veChiaSe(); } catch (err: any) { bao(err.message, "loi"); }
  };
  than.append(el("p", "lx-mo", "Bạn bè cần tạo tài khoản ở trang LaTeX Editor trước, rồi gửi bạn tên đăng nhập."), form);
  const ds = el("ul", "lx-cs-ds");
  const chu = el("li");
  chu.append(el("strong", "", duAn.chu.ten), el("span", "lx-mo", ` @${duAn.chu.ten_dang_nhap} · chủ dự án`));
  ds.append(chu);
  for (const n of thanhVien) {
    const li = el("li");
    li.append(el("strong", "", n.ten), el("span", "lx-mo", ` @${n.ten_dang_nhap} · ${n.quyen === "sua" ? "được sửa" : "chỉ xem"} `));
    const bo = el("button", "lx-nguy", "Bỏ");
    bo.onclick = async () => { await goi("/chia-se", { viec: "xoa", nguoi: n.id }); veChiaSe(); };
    li.append(bo);
    ds.append(li);
  }
  than.append(ds);
  const link = (loai: "xem" | "sua", ma: string, mo_ta: string) => {
    const k = el("div", "lx-cs-link");
    k.append(el("strong", "", loai === "xem" ? "Link chỉ xem" : "Link mời cùng sửa"), el("p", "lx-mo", mo_ta));
    if (ma) {
      const url = `${location.origin}/latex/${loai === "xem" ? "xem" : "tham-gia"}/${ma}`;
      const o2 = el("input"); o2.readOnly = true; o2.value = url; o2.onclick = () => o2.select();
      const chep = el("button", "", "Chép"); chep.onclick = () => { navigator.clipboard?.writeText(url); bao("Đã chép link.", "ok"); };
      const tat = el("button", "lx-nguy", "Tắt link"); tat.onclick = async () => { await goi("/chia-se", { viec: `link-${loai}`, bat: 0 }); veChiaSe(); };
      k.append(o2, chep, tat);
    } else {
      const bat = el("button", "", "Tạo link"); bat.onclick = async () => { await goi("/chia-se", { viec: `link-${loai}`, bat: 1 }); veChiaSe(); };
      k.append(bat);
    }
    than.append(k);
  };
  link("xem", duAn.ma_xem, "Ai có link đều xem được mã và PDF, không cần tài khoản.");
  link("sua", duAn.ma_sua, "Ai có tài khoản và có link đều được thêm vào dự án với quyền sửa.");
}

// Menu: cài đặt, tải về, đếm chữ, phím tắt
function veMenu() {
  moBen("menu", "Cài đặt");
  const than = $("[data-ben-than]");
  const nhom = (ten: string) => { const s = el("fieldset", "lx-menu-nhom"); s.append(el("legend", "", ten)); than.append(s); return s; };

  const da = nhom("Dự án");
  const trinh = el("select");
  for (const [k, v] of [["pdflatex", "pdfLaTeX"], ["xelatex", "XeLaTeX (tiếng Việt, phông máy)"], ["lualatex", "LuaLaTeX"]]) trinh.append(new Option(v, k, false, k === duAn.trinh));
  trinh.disabled = CHI_XEM || trinhMay === "tectonic";
  const chinh = el("select");
  for (const f of cacTep.filter((x) => /\.tex$/i.test(x.duong_dan))) chinh.append(new Option(f.duong_dan, f.duong_dan, false, f.duong_dan === duAn.tep_chinh));
  chinh.disabled = CHI_XEM;
  const luu = async () => { try { await goi("/cai-dat", { trinh: trinh.value, tep_chinh: chinh.value }); await taiCay(); bao("Đã lưu cài đặt dự án.", "ok"); } catch (e: any) { bao(e.message, "loi"); } };
  trinh.onchange = luu; chinh.onchange = luu;
  const l1 = el("label", "", "Bộ dịch"); l1.append(trinh);
  const l2 = el("label", "", "File chính"); l2.append(chinh);
  da.append(l1, l2);
  if (trinhMay === "tectonic") da.append(el("p", "lx-mo", "Máy chủ dùng Tectonic (kiểu XeLaTeX) cho mọi dự án."));
  if (QUYEN === "chu") {
    const doi = el("button", "", "Đổi tên dự án");
    doi.onclick = async () => { const n = await hoi("Tên dự án", duAn.ten); if (n) { await goi("/cai-dat", { ten: n, trinh: duAn.trinh, tep_chinh: duAn.tep_chinh }); await taiCay(); } };
    da.append(doi);
  }
  if (!CHI_XEM) {
    const xoaTam = el("button", "", "Xoá file tạm (.aux...) rồi dịch lại");
    xoaTam.onclick = async () => { try { await goi("/dich/xoa-tam", {}); dich(); } catch (e: any) { bao(e.message, "loi"); } };
    da.append(xoaTam);
  }

  const so = nhom("Trình soạn");
  const co = el("select");
  for (const n of [12, 13, 14, 15, 16, 18, 20]) co.append(new Option(`${n}px`, String(n), false, n === caiDat.co));
  co.onchange = () => { caiDat.co = +co.value; luuCaiDat(); view.dispatch({ effects: coChu.reconfigure(theCoChu(caiDat.co)) }); };
  const l3 = el("label", "", "Cỡ chữ"); l3.append(co);
  so.append(l3);
  const hop = (nhan: string, khoa: "chinh_ta" | "ngat_dong" | "toi" | "pdf_toi", doi: () => void) => {
    const l = el("label", "lx-hop-chon");
    const c = el("input"); c.type = "checkbox"; c.checked = caiDat[khoa];
    c.onchange = () => { caiDat[khoa] = c.checked; luuCaiDat(); doi(); };
    l.append(c, document.createTextNode(" " + nhan));
    so.append(l);
  };
  hop("Kiểm tra chính tả của trình duyệt", "chinh_ta", () => view.dispatch({ effects: chinhTa.reconfigure(theChinhTa(caiDat.chinh_ta)) }));
  hop("Ngắt dòng dài", "ngat_dong", () => view.dispatch({ effects: ngatDong.reconfigure(theNgat(caiDat.ngat_dong)) }));
  hop("Nền tối", "toi", apNen);
  hop("PDF nền tối (chỉ đổi cách xem, file PDF vẫn như cũ)", "pdf_toi", apNen);

  const tai = nhom("Tải về");
  const z = el("a", "lx-nut", "Cả dự án (.zip)"); z.href = body.dataset.zip! + "?pdf=1";
  const p = el("a", "lx-nut", "PDF"); p.href = `${API}/pdf?tai=1`;
  tai.append(z, p);

  const dem = nhom("Đếm chữ");
  const kq = demChu();
  dem.append(el("p", "", `${kq.chu.toLocaleString("vi-VN")} chữ trong văn bản, ${kq.toan} công thức, ${kq.muc} mục, ${kq.hinh} hình, ${kq.bang} bảng (đếm trên các file .tex, bỏ lệnh và chú thích).`));

  const pt = nhom("Phím tắt");
  const ds = el("dl", "lx-phim");
  for (const [k, v] of [["Ctrl/Cmd + S", "Lưu và dịch"], ["Ctrl/Cmd + Enter", "Dịch"], ["Ctrl/Cmd + B, I", "Đậm, nghiêng"], ["Ctrl/Cmd + /", "Bật tắt chú thích %"], ["Ctrl/Cmd + F", "Tìm, thay"], ["Ctrl/Cmd + Shift + F", "Tìm trong cả dự án"], ["Ctrl + Space", "Gợi ý lệnh"], ["Ctrl + Alt + →", "Tìm dòng này trên PDF"], ["Bấm đúp vào PDF", "Nhảy tới dòng mã"]]) {
    ds.append(el("dt", "", k), el("dd", "", v));
  }
  pt.append(ds);
}

function luuCaiDat() { nho.ghi("cai-dat", caiDat); }
function apNen() {
  document.documentElement.dataset.nen = caiDat.toi ? "toi" : "sang";
  $("[data-pdf]")?.classList.toggle("lx-pdf-toi", !!caiDat.pdf_toi);
  // Nút trên thanh trên cùng: hiện biểu tượng của nền sẽ chuyển sang.
  const nut = $("[data-viec=\"doi-nen\"]");
  if (nut) {
    const nhan = caiDat.toi ? "Chuyển sang nền sáng" : "Chuyển sang nền tối";
    nut.textContent = caiDat.toi ? "☀" : "☾";
    nut.title = nhan; nut.setAttribute("aria-label", nhan);
  }
}

// ---------- Chèn bảng: chọn số hàng, cột trên lưới như Overleaf ----------

function moChonBang(nut: HTMLElement) {
  document.querySelector(".lx-chon-bang")?.remove();
  const hop = el("div", "lx-chon-bang");
  const nhan = el("div", "lx-chon-bang-nhan", "Chọn kích thước bảng");
  const luoi = el("div", "lx-chon-bang-luoi");
  const SO_HANG = 8, SO_COT = 8;
  const o: HTMLButtonElement[] = [];
  for (let h = 1; h <= SO_HANG; h++) for (let c = 1; c <= SO_COT; c++) {
    const b = el("button");
    b.type = "button";
    b.setAttribute("aria-label", `${h} hàng, ${c} cột`);
    b.onmouseenter = b.onfocus = () => {
      o.forEach((x, i) => x.classList.toggle("chon", Math.floor(i / SO_COT) < h && (i % SO_COT) < c));
      nhan.textContent = `${h} hàng × ${c} cột`;
    };
    b.onclick = () => { hop.remove(); chenBang(h, c); };
    o.push(b);
    luoi.append(b);
  }
  hop.append(nhan, luoi);
  const r = nut.getBoundingClientRect();
  hop.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - 230))}px`;
  hop.style.top = `${r.bottom + 6}px`;
  document.body.append(hop);
  o[0].focus();
  const dong = (e: Event) => {
    if (e instanceof KeyboardEvent && e.key !== "Escape") return;
    if (e instanceof MouseEvent && hop.contains(e.target as Node)) return;
    hop.remove();
    document.removeEventListener("mousedown", dong, true);
    document.removeEventListener("keydown", dong, true);
  };
  document.addEventListener("mousedown", dong, true);
  document.addEventListener("keydown", dong, true);
}

function chenBang(hang: number, cot: number) {
  if (!view || CHI_XEM || !coFileChu) return;
  const dau = Array.from({ length: cot }, (_, i) => `Cột ${i + 1}`).join(" & ");
  const dong = Array.from({ length: cot }, () => " ").join(" & ");
  const than = Array.from({ length: Math.max(1, hang - 1) }, () => `    ${dong} \\\\`).join("\n");
  const chu = `\\begin{table}[h]\n  \\centering\n  \\begin{tabular}{${"l".repeat(cot)}}\n    \\hline\n    ${dau} \\\\\n    \\hline\n${than}\n    \\hline\n  \\end{tabular}\n  \\caption{}\n  \\label{tab:}\n\\end{table}\n`;
  const r = view.state.selection.main;
  view.dispatch({ changes: { from: r.from, to: r.to, insert: chu }, selection: { anchor: r.from + chu.indexOf("Cột 1") } });
  view.focus();
}

// ---------- Tải dự án về, mở tiếp ở nơi khác ----------

function veXuat() {
  moBen("xuat", "Tải về, làm tiếp ở nơi khác");
  const than = $("[data-ben-than]");
  than.append(el("p", "", "Dự án là của bạn. Lúc nào cần (máy chủ bận, cần nộp gấp) cứ lấy ra và làm tiếp ở nơi khác."));
  const z = el("a", "lx-nut lx-chinh", "Tải cả dự án (.zip)");
  z.href = body.dataset.zip! + "?pdf=1";
  than.append(z, el("p", "meta", "Đủ mọi file: .tex, .bib, hình, kèm bản PDF dịch gần nhất. Dự án dùng XeLaTeX hay LuaLaTeX có thêm file latexmkrc để nơi khác chọn đúng bộ dịch."));
  const p = el("a", "lx-nut", "Chỉ tải PDF");
  p.href = `${API}/pdf?tai=1`;
  than.append(p);
  const f = el("a", "lx-nut lx-chinh", "Mở bản sao trên Overleaf");
  f.href = body.dataset.overleaf!; f.target = "_blank"; f.rel = "noopener";
  f.onclick = () => { void day(); };
  than.append(el("h3", "", "Overleaf"), f,
    el("p", "meta", "Overleaf tạo một dự án mới từ bản hiện tại (cần tài khoản Overleaf). Sửa bên đó không tự cập nhật về đây."));
  than.append(el("h3", "", "Trên máy riêng"),
    el("p", "meta", "Giải nén file zip rồi mở bằng TeXstudio, hay VS Code với tiện ích LaTeX Workshop. Cần cài TeX Live hoặc MiKTeX. Mở Terminal ở thư mục đó, gõ latexmk là dịch được."));
}

// ---------- Tìm trong cả dự án ----------

function veTimDuAn() {
  moBen("tim", "Tìm trong dự án");
  const than = $("[data-ben-than]");
  const o = el("input", "lx-o-tim");
  o.type = "search"; o.placeholder = "Chữ cần tìm (Enter)";
  const hoa = el("label", "lx-hop-chon");
  const c = el("input"); c.type = "checkbox";
  hoa.append(c, document.createTextNode(" Phân biệt hoa thường"));
  const ra = el("div", "lx-ket-qua-tim");
  than.append(o, hoa, ra);
  const tim = async () => {
    const can = o.value;
    ra.replaceChildren();
    if (!can) return;
    const thuong = !c.checked;
    let dem = 0;
    const thieu = cacTep.filter((f) => f.la_chu && f.id !== tepDangMo && !noiDungTep.has(f.id) && f.kich_thuoc < 400000);
    await Promise.all(thieu.map((f) => goi(`/tep/${f.id}`).then((x) => noiDungTep.set(f.id, x.noi_dung)).catch(() => {})));
    if (o.value !== can) return;
    for (const f of cacTep) {
      if (!f.la_chu) continue;
      const chu = f.id === tepDangMo && coFileChu ? view.state.doc.toString() : noiDungTep.get(f.id);
      if (chu === undefined) continue;
      const dong = chu.split("\n");
      const trung: [number, string][] = [];
      dong.forEach((d, i) => { if ((thuong ? d.toLowerCase().includes(can.toLowerCase()) : d.includes(can))) trung.push([i + 1, d]); });
      if (!trung.length) continue;
      const nhom = el("div", "lx-tim-nhom");
      nhom.append(el("div", "lx-tim-tep", `${f.duong_dan} (${trung.length})`));
      for (const [so, d] of trung.slice(0, 200)) {
        const b = el("button", "lx-tim-dong");
        b.type = "button";
        b.append(el("span", "lx-tim-so", String(so)), document.createTextNode(d.trim().slice(0, 160)));
        b.onclick = () => moTheoDuong(f.duong_dan, so);
        nhom.append(b);
        dem++;
      }
      ra.append(nhom);
    }
    if (!dem) ra.append(el("p", "meta", "Không thấy."));
  };
  o.onkeydown = (e) => { if (e.key === "Enter") tim(); };
  c.onchange = tim;
  const chon = coFileChu ? view.state.sliceDoc(view.state.selection.main.from, view.state.selection.main.to) : "";
  if (chon && !chon.includes("\n")) { o.value = chon; tim(); }
  o.focus();
}

// ---------- Thêm tài liệu tham khảo có thật: theo DOI, hoặc tìm theo tên bài trên Crossref ----------

const LA_DOI = /^(https?:\/\/(dx\.)?doi\.org\/|doi:\s*)?10\.\d{4,9}\/\S+$/i;

async function themTuDoi() {
  if (CHI_XEM) return;
  const vao = await hoi("Thêm tài liệu tham khảo", "", "Dán DOI (ví dụ 10.2307/2325486), hoặc gõ tên bài, tên tác giả để tìm. Thông tin lấy từ Crossref nên luôn là bài có thật.");
  if (!vao) return;
  if (LA_DOI.test(vao)) { await themDoi(vao); return; }
  moBen("tai-lieu", "Tìm tài liệu tham khảo");
  const than = $("[data-ben-than]");
  than.append(el("p", "meta", `Đang tìm "${vao}" trên Crossref...`));
  try {
    const d = await goi("/tim-bai", { q: vao });
    than.replaceChildren();
    if (!d.bai.length) { than.append(el("p", "meta", "Không thấy bài nào. Thử gõ tên khác, hay dán DOI.")); return; }
    for (const b of d.bai) {
      const o = el("div", "lx-bai");
      o.append(el("div", "lx-bai-ten", b.ten));
      o.append(el("div", "meta", [b.tac_gia, b.nam, b.noi].filter(Boolean).join(" · ")));
      const nut = el("button", "lx-chinh", "Thêm và trích dẫn");
      nut.type = "button";
      nut.onclick = async () => { nut.disabled = true; await themDoi(b.doi); nut.textContent = "Đã thêm"; };
      o.append(el("div", "meta", "DOI " + b.doi), nut);
      than.append(o);
    }
  } catch (e: any) { than.replaceChildren(el("p", "meta", e.message)); }
}

async function themDoi(doi: string) {
  bao("Đang lấy thông tin từ Crossref...");
  try {
    await day();
    const d = await goi("/doi", { doi });
    await taiCay();
    const f = cacTep.find((x) => x.id === tepDangMo);
    if (f && /\.tex$/i.test(f.duong_dan) && coFileChu && view && !CHI_XEM) {
      const r = view.state.selection.main;
      const chen = `\\cite{${d.khoa}}`;
      view.dispatch({ changes: { from: r.head, insert: chen }, selection: { anchor: r.head + chen.length } });
    }
    noiDungTep.delete(d.tep_id);
    bao(d.da_co ? `Đã có sẵn ${d.khoa} trong ${d.tep}.` : `Đã thêm ${d.khoa} vào ${d.tep}.`, "ok");
  } catch (e: any) { bao(e.message, "loi"); }
}

function demChu() {
  let chu = 0, toan = 0, muc = 0, hinh = 0, bang = 0;
  for (const f of cacTep) {
    if (!/\.tex$/i.test(f.duong_dan)) continue;
    let s = f.id === tepDangMo && view ? view.state.doc.toString() : noiDungTep.get(f.id) || "";
    const batDau = s.indexOf("\\begin{document}");
    if (batDau >= 0) s = s.slice(batDau + 16);
    s = s.replace(/(^|[^\\])%.*$/gm, "$1");
    toan += (s.match(/\$\$[\s\S]+?\$\$|\$[^$]+\$|\\\[[\s\S]+?\\\]|\\begin\{(equation|align|gather|multline)\*?\}/g) || []).length;
    muc += (s.match(/\\(chapter|section|subsection|subsubsection)\*?\{/g) || []).length;
    hinh += (s.match(/\\begin\{figure\*?\}/g) || []).length;
    bang += (s.match(/\\begin\{table\*?\}/g) || []).length;
    s = s.replace(/\\begin\{(equation|align|gather|multline|tikzpicture|tabular)\*?\}[\s\S]*?\\end\{\1\*?\}/g, " ")
      .replace(/\$\$[\s\S]+?\$\$|\$[^$]+\$|\\\[[\s\S]+?\\\]/g, " ")
      .replace(/\\(label|ref|cite\w*|eqref|includegraphics|input|include|usepackage|bibliography\w*|begin|end)(\[[^\]]*\])?\{[^}]*\}/g, " ")
      .replace(/\\[a-zA-Z@]+\*?/g, " ").replace(/[{}\[\]&~\\#^_]/g, " ");
    chu += (s.match(/[\p{L}\p{N}][\p{L}\p{N}'’-]*/gu) || []).length;
  }
  return { chu, toan, muc, hinh, bang };
}

// Bảng ký hiệu
function veKyHieu() {
  const k = $("[data-ky-hieu]");
  if (!k.hidden) { k.hidden = true; return; }
  k.hidden = false;
  k.replaceChildren();
  const dau = el("div", "lx-kh-dau");
  const tim = el("input"); tim.placeholder = "Tìm ký hiệu: alpha, mũi tên, tổng...";
  const dong = el("button", "", "✕"); dong.onclick = () => (k.hidden = true);
  dau.append(tim, dong);
  const luoi = el("div", "lx-kh-luoi");
  const ve = () => {
    luoi.replaceChildren();
    const q = tim.value.trim().toLowerCase();
    for (const [nhom, ds] of Object.entries(KY_HIEU)) {
      const hien = ds.filter(([ky, lenh, ten]) => !q || lenh.toLowerCase().includes(q) || ten.toLowerCase().includes(q) || nhom.toLowerCase().includes(q) || ky === q);
      if (!hien.length) continue;
      luoi.append(el("h3", "", nhom));
      const o = el("div", "lx-kh-nhom");
      for (const [ky, lenh, ten] of hien) {
        const b = el("button", "", ky);
        b.title = `${lenh} (${ten})`;
        b.onclick = () => { if (!CHI_XEM) { view.dispatch(view.state.replaceSelection(lenh + (/[a-zA-Z]$/.test(lenh) ? " " : ""))); view.focus(); } };
        o.append(b);
      }
      luoi.append(o);
    }
  };
  tim.oninput = ve;
  k.append(dau, luoi);
  ve();
  tim.focus();
}

const MAU_CHEN: Record<string, [string, string]> = {
  dam: ["\\textbf{", "}"], nghieng: ["\\textit{", "}"], muc: ["\\section{", "}"],
  ds: ["\\begin{itemize}\n  \\item ", "\n\\end{itemize}"], pt: ["\\begin{equation}\n  ", "\n\\end{equation}"],
  hinh: ["\\begin{figure}[h]\n  \\centering\n  \\includegraphics[width=0.8\\linewidth]{", "}\n  \\caption{}\n  \\label{fig:}\n\\end{figure}"],
  bang: ["\\begin{table}[h]\n  \\centering\n  \\begin{tabular}{lll}\n    ", " &  &  \\\\\n     &  &  \\\\\n  \\end{tabular}\n  \\caption{}\n\\end{table}"],
  cite: ["\\cite{", "}"], ref: ["\\ref{", "}"],
};

// ---------- Khung kéo, tab trên điện thoại ----------

function chuyenTab(tab: string) {
  if (window.innerWidth >= 900) return;
  body.dataset.tab = tab;
  $$("[data-tab]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === tab)));
  if (tab === "phai" && pdfDoc && !trangPdf.length) vePdf();
}

function caiKeo() {
  const khung = $("[data-khung]");
  const rong = nho.doc("rong", { trai: 220, phai: 0.48 });
  const ap = () => {
    khung.style.setProperty("--lx-trai", `${rong.trai}px`);
    khung.style.setProperty("--lx-phai", `${Math.round(rong.phai * 1000) / 10}%`);
  };
  ap();
  for (const k of $$("[data-keo]")) {
    k.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      k.setPointerCapture(e.pointerId);
      const tong = khung.getBoundingClientRect();
      const di = (ev: PointerEvent) => {
        if (k.dataset.keo === "trai") rong.trai = Math.min(Math.max(ev.clientX - tong.left, 120), 480);
        else rong.phai = Math.min(Math.max((tong.right - ev.clientX) / tong.width, 0.2), 0.75);
        ap();
      };
      const tha = () => {
        k.removeEventListener("pointermove", di);
        k.removeEventListener("pointerup", tha);
        nho.ghi("rong", rong);
        if (tyLe === "rong") vePdf();
      };
      k.addEventListener("pointermove", di);
      k.addEventListener("pointerup", tha);
    });
  }
}

// ---------- Khởi động ----------

async function batDau() {
  apNen();
  taoView();
  theoDoiBeRong();
  $("[data-giua]").append(nutBinhLuan);
  caiKeo();
  const tu = $<HTMLInputElement>("[data-tu-dich]");
  tu.checked = caiDat.tu_dich;
  tu.disabled = CHI_XEM;
  tu.onchange = () => { caiDat.tu_dich = tu.checked; luuCaiDat(); if (tu.checked) dich(true); };
  document.addEventListener("click", async (e) => {
    const nut = (e.target as HTMLElement).closest("button, a") as HTMLElement | null;
    if (!nut) return;
    const viec = nut.dataset.viec, mo = nut.dataset.mo, chen = nut.dataset.chen, tab = nut.dataset.tab;
    if (viec === "dich") dich();
    else if (viec === "dung") goi("/dich/dung", {}).catch(() => {});
    else if (viec === "tep-moi") taoTep();
    else if (viec === "thu-muc-moi") taoThuMuc();
    else if (viec === "tai-len") $<HTMLInputElement>("[data-chon-tep]").click();
    else if (viec === "xuoi") timTrenPdf();
    else if (viec === "doi") themTuDoi();
    else if (viec === "doi-nen") { caiDat.toi = !caiDat.toi; luuCaiDat(); apNen(); }
    else if (viec === "thu-nho") doiTyLe(Math.max(0.3, Math.round((tyLeThat - 0.1) * 10) / 10));
    else if (viec === "phong-to") doiTyLe(Math.min(4, Math.round((tyLeThat + 0.1) * 10) / 10));
    else if (viec === "vua-rong") doiTyLe("rong");
    else if (mo) {
      if (mo === benDangMo) { dongBen(); return; }
      if (mo === "binh-luan") veBinhLuan();
      else if (mo === "tro-chuyen") veTroChuyen();
      else if (mo === "lich-su") veLichSu();
      else if (mo === "chia-se") veChiaSe();
      else if (mo === "menu") veMenu();
      else if (mo === "ky-hieu") veKyHieu();
      else if (mo === "tim") veTimDuAn();
      else if (mo === "xuat") veXuat();
      else if (mo === "loi") moLoi(Boolean($("[data-loi]").hidden));
    } else if (chen === "bang" && !CHI_XEM && view) {
      moChonBang(nut);
    } else if (chen && !CHI_XEM && view) {
      const [a, b] = MAU_CHEN[chen];
      boc(view, a, b);
    } else if (tab) chuyenTab(tab);
    if (nut.matches("[data-dong-ben]")) dongBen();
  });
  $("[data-tai-pdf]").addEventListener("click", (e) => { if (!pdfDoc) { e.preventDefault(); bao("Chưa có PDF. Bấm Dịch trước nhé."); } });
  const chon = $<HTMLInputElement>("[data-chon-tep]");
  if (chon) chon.onchange = () => { if (chon.files?.length) taiLen(chon.files); chon.value = ""; };
  const cay = $("[data-cay]");
  if (!CHI_XEM) {
    cay.addEventListener("dragover", (e) => { e.preventDefault(); cay.classList.add("keo-vao"); });
    cay.addEventListener("dragleave", () => cay.classList.remove("keo-vao"));
    cay.addEventListener("drop", (e) => { e.preventDefault(); cay.classList.remove("keo-vao"); if (e.dataTransfer?.files.length) taiLen(e.dataTransfer.files); });
  }
  window.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); dich(); }
    if (e.key === "Escape" && !$("[data-ky-hieu]").hidden) $("[data-ky-hieu]").hidden = true;
  });
  window.addEventListener("beforeunload", (e) => { if (coFileChu && !CHI_XEM && sendableUpdates(view.state).length) { day(); e.preventDefault(); } });
  let henCo = 0;
  window.addEventListener("resize", () => { clearTimeout(henCo); henCo = window.setTimeout(() => { if (tyLe === "rong") vePdf(); }, 250); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { keo(); nhip(); } });
  if (window.innerWidth < 900) chuyenTab("giua");

  try {
    await taiCay();
  } catch (e: any) {
    bao(e.message, "loi");
    return;
  }
  if (!trinhMay && !CHI_XEM) bao("Máy chủ chưa cài bộ dịch LaTeX, tạm chưa dịch được. Bạn vẫn soạn và lưu bình thường.", "loi");
  moTepMacDinh();
  const d = await goi("/dich");
  dichSoBiet = d.so;
  if (d.ket_qua) { ketQua = d.ket_qua; veLoi(); }
  if (d.co_pdf) taiPdf(d.pdf_phien);
  else if (!CHI_XEM && trinhMay) dich(true);
  if (d.trang_thai === "cho" || d.trang_thai === "chay") choDich(d.so);
  nhip();
  // Link trong thông báo nhắc tên: #tro-chuyen hay #binh-luan mở sẵn khung đó.
  const neo = location.hash.slice(1);
  if (neo === "tro-chuyen" || neo === "binh-luan") $<HTMLElement>(`[data-mo="${neo}"]`)?.click();
}

batDau();
