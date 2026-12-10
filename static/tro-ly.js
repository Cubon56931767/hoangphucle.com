/* Hỏi trợ lý AI (/tro-ly): gửi tin, rồi hỏi tin mới vài giây một lần. Chữ luôn đặt bằng textContent, không bao giờ
   chèn HTML từ tin nhắn. Mã phía máy chủ: trang/hoi_tro_ly.py. */
(function () {
  "use strict";
  var khung = document.querySelector("[data-tro-ly]");
  if (!khung) return;
  var ds = khung.querySelector("[data-tro-ly-ds]");
  var form = khung.querySelector("[data-tro-ly-form]");
  var o = form.querySelector("textarea");
  var nut = form.querySelector("button[type=submit]");
  var dangGo = khung.querySelector("[data-tro-ly-dang-go]");
  var hopLoi = khung.querySelector("[data-tro-ly-loi]");
  var trangThai = khung.querySelector("[data-tro-ly-trang-thai]");
  var sau = 0;
  var choTraLoi = false;
  var hen = null;
  var lanHoi = 0;

  ds.querySelectorAll("[data-id]").forEach(function (li) {
    sau = Math.max(sau, Number(li.getAttribute("data-id")) || 0);
  });

  function cuonXuong() {
    ds.scrollTop = ds.scrollHeight;
  }

  function themTin(t) {
    if (t.id <= sau) return;
    sau = t.id;
    var mau = ds.querySelector("[data-mau]");
    if (mau && t.ai === "khach") mau.remove();
    var li = document.createElement("li");
    li.className = "tro-ly-dong tro-ly-dong-" + t.ai;
    li.setAttribute("data-id", t.id);
    var ten = document.createElement("span");
    ten.className = "tro-ly-ai";
    ten.textContent = t.ten;
    var p = document.createElement("p");
    p.textContent = t.noi_dung;
    li.appendChild(ten);
    li.appendChild(p);
    ds.appendChild(li);
    if (t.ai !== "khach") choTraLoi = false;
  }

  function capNhatTrangThai(truc) {
    trangThai.textContent = "";
    var den = document.createElement("span");
    den.className = "tro-ly-den" + (truc ? " tro-ly-den-bat" : "");
    den.setAttribute("aria-hidden", "true");
    trangThai.appendChild(den);
    trangThai.appendChild(document.createTextNode(truc
      ? " Trợ lý đang trực, thường trả lời trong vài giây."
      : " Trợ lý đang nghỉ. Tin của bạn vẫn được lưu và chuyển cho mình."));
    dangGo.hidden = !(choTraLoi && truc);
  }

  function baoLoi(chu) {
    hopLoi.querySelector("p").textContent = chu;
    hopLoi.hidden = !chu;
  }

  function nhan(data) {
    (data.tin || []).forEach(themTin);
    capNhatTrangThai(!!data.dang_truc);
    cuonXuong();
  }

  function hoi() {
    clearTimeout(hen);
    fetch(khung.getAttribute("data-tin") + "?sau=" + sau, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data) nhan(data); })
      .catch(function () {})
      .then(henLai);
  }

  function henLai() {
    // Đang chờ câu trả lời thì hỏi nhanh, xong thì thưa dần; tab ẩn thì nghỉ hẳn.
    clearTimeout(hen);
    lanHoi++;
    var cho = choTraLoi ? 2500 : Math.min(30000, 5000 + lanHoi * 1000);
    if (!document.hidden) hen = setTimeout(hoi, cho);
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) { lanHoi = 0; hoi(); }
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var chu = o.value.trim();
    if (!chu || nut.disabled) return;
    nut.disabled = true;
    baoLoi("");
    fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) {
        return r.json().catch(function () { return { loi: "Gửi chưa được. Bạn tải lại trang rồi thử lại nhé." }; });
      })
      .then(function (data) {
        if (data.loi) { baoLoi(data.loi); return; }
        o.value = "";
        choTraLoi = true;
        lanHoi = 0;
        nhan(data);
        henLai();
      })
      .catch(function () { baoLoi("Mất kết nối. Bạn thử lại nhé."); })
      .then(function () { nut.disabled = false; o.focus(); });
  });

  o.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit", { cancelable: true }));
    }
  });

  cuonXuong();
  henLai();
})();
