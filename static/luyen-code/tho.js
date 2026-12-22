/* Worker chạy Python của /trang-khach/luyen-code/. Trang chính đọc file này rồi chuyển vào khung hộp cát, khung mở nó
 * bằng blob:. Không có mạng: mọi file Pyodide xin qua fetch() đều lấy từ những gì trang chính đã chuyển vào. */
"use strict";
const GOC = "https://hop-cat.invalid/";
const LOAI = { wasm: "application/wasm", json: "application/json" };
const kho = {};
let py = null, truoc = Promise.resolve();

self.fetch = async (xin) => {
  const ten = String(xin.url || xin).split("/").pop();
  if (!kho[ten]) throw new TypeError("Hộp cát không có mạng: " + ten);
  return new Response(kho[ten], { headers: { "Content-Type": LOAI[ten.split(".").pop()] || "application/octet-stream" } });
};

function napJs(ten) {
  const url = URL.createObjectURL(new Blob([kho[ten]], { type: "text/javascript" }));
  importScripts(url);
  URL.revokeObjectURL(url);
}

async function mo(tep) {
  Object.assign(kho, tep);
  napJs("pyodide.js");
  napJs("pyodide.asm.js");
  py = await loadPyodide({ indexURL: GOC, packageBaseUrl: GOC });
  await py.loadPackage(["numpy", "pandas", "matplotlib"], { messageCallback() {} });
  await py.runPythonAsync(new TextDecoder().decode(kho["tro-giup.py"]));
  postMessage({ loai: "san-sang" });
}

async function lam(t) {
  if (t.loai === "mo") return mo(t.tep);
  if (t.loai === "them") {
    Object.assign(kho, t.tep);
    await py.loadPackage(["scikit-learn"], { messageCallback() {} });
    return postMessage({ loai: "da-them" });
  }
  const goi = t.loai === "cham"
    ? py.globals.get("cham_js")(t.code, t.dapAn, t.kieu, JSON.stringify(t.phaiCo))
    : py.globals.get("chay_js")(t.code);
  postMessage({ loai: "xong", so: t.so, kq: goi });
}

self.onmessage = (e) => {
  truoc = truoc.then(() => lam(e.data)).catch((loi) => {
    postMessage({ loai: py && e.data.so ? "loi" : "hong", so: e.data.so, loi: String((loi && loi.message) || loi).slice(-2000) });
  });
};
