/* hoangphucle.com: phần nhỏ phải chạy ngay trong <head>, trước khi trang hiện ra.
 * Chỉ gắn thuộc tính lên thẻ html (giao diện, màu nhấn, cỡ chữ, chế độ đọc...) để trang không nháy màu.
 * Mọi việc còn lại nằm ở site.js, tải sau (defer) nên không còn chặn trang hiện ra.
 * site.js đặt lại đúng các thuộc tính này một lần nữa; đặt hai lần cho ra cùng kết quả.
 * Sửa phần đầu site.js (giao diện, khoá localStorage) thì sửa cả ở đây. */
(function () {
  function recall(key) {
    try {
      return localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  var root = document.documentElement;
  root.classList.add("co-js");
  root.dataset.sang = "a";
  var archived = document.currentScript && document.currentScript.dataset.luuTru;
  if (!archived) root.dataset.dem = "a";

  if (recall("che-do-doc") === "1") root.classList.add("reader");
  var accent = recall("mau-nhan");
  if (["indigo", "emerald", "cyan", "amber", "rose"].indexOf(accent) !== -1) root.dataset.accent = accent;
  var size = recall("co-chu");
  if (["sm", "md", "lg"].indexOf(size) !== -1) root.dataset.fontSize = size;
  if (recall("giam-chuyen-dong") === "1") root.dataset.motion = "reduce";
  if (recall("an-bang-chay") === "1") root.dataset.bangChay = "an";

  var saved = recall("giao-dien");
  var mode = ["dark", "light", "auto"].indexOf(saved) === -1 ? "dark" : saved;
  var systemLight = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;
  var light = mode === "light" || (mode === "auto" && systemLight && systemLight.matches);
  if (light) root.dataset.theme = "light";
  root.dataset.themeMode = mode;
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", light ? "#fbfaf7" : root.dataset.dem ? "#0b0b10" : "#050805");
})();
