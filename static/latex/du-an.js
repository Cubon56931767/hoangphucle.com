// LaTeX Editor, trang danh sách dự án: lọc thư viện mẫu theo nhóm và chữ, tìm và xếp dự án. Không có JS thì trang vẫn dùng được.
(function () {
  "use strict";
  var boDau = function (s) { return (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase(); };

  var tv = document.querySelector("[data-thu-vien-mau]");
  if (tv) {
    var loc = tv.querySelector("[data-loc-mau]");
    var o = tv.querySelector("[data-tim-mau]");
    var nut = tv.querySelectorAll("[data-nhom-mau]");
    var the = tv.querySelectorAll(".lx-mau-o");
    var khong = tv.querySelector("[data-khong-mau]");
    var nhom = "";
    loc.hidden = false;
    var ap = function () {
      var can = boDau(o.value.trim());
      var con = 0;
      the.forEach(function (t) {
        var hien = (!nhom || t.dataset.nhom === nhom) && (!can || boDau(t.textContent).indexOf(can) >= 0);
        t.hidden = !hien;
        if (hien) con++;
      });
      khong.hidden = con > 0;
    };
    nut.forEach(function (b) {
      b.addEventListener("click", function () {
        nhom = b.dataset.nhomMau;
        nut.forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        ap();
      });
    });
    o.addEventListener("input", ap);
    o.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });
  }

  var ld = document.querySelector("[data-loc-du-an]");
  var bang = document.querySelector(".lx-bang tbody");
  if (ld && bang) {
    var hang = Array.prototype.slice.call(bang.querySelectorAll("tr"));
    if (hang.length < 4) return;
    ld.hidden = false;
    var tim = ld.querySelector("[data-tim-du-an]");
    var xep = ld.querySelector("[data-xep-du-an]");
    var loai = ld.querySelector("[data-loai-du-an]");
    var apDuAn = function () {
      var can = boDau(tim.value.trim());
      hang.sort(function (a, b) {
        return xep.value === "ten" ? a.dataset.ten.localeCompare(b.dataset.ten, "vi") : (b.dataset.sua > a.dataset.sua ? 1 : -1);
      });
      hang.forEach(function (h) {
        var q = h.dataset.quyen;
        h.hidden = !((!can || boDau(h.dataset.ten).indexOf(can) >= 0) &&
                     (!loai.value || (loai.value === "chu" ? q === "chu" : q !== "chu")));
        bang.appendChild(h);
      });
    };
    tim.addEventListener("input", apDuAn);
    xep.addEventListener("change", apDuAn);
    loai.addEventListener("change", apDuAn);
  }
})();
