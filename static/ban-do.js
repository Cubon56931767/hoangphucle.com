/* Bản đồ ở /khach-ghe-tham và /noi-da-di (templates/_ban_do.html).
 * Không có file này trang vẫn đủ: hai bản đồ hiện lần lượt, rê chuột lên chấm thì trình duyệt tự hiện tên (thẻ title).
 * Có file này: hai nút chọn bản đồ Thế giới hay Việt Nam, và chạm hay rê vào chấm thì dòng dưới bản đồ ghi tên nơi
 * (điện thoại không có rê chuột). Chỉ đổi thuộc tính hidden và lớp CSS, không viết style nào. */
(function () {
  "use strict";
  var boxes = document.querySelectorAll("[data-ban-do]");
  Array.prototype.forEach.call(boxes, function (box) {
    var buttons = box.querySelectorAll("[data-bd-nut]");
    var figures = box.querySelectorAll("[data-bd-hinh]");
    var tip = box.querySelector("[data-bd-tip-box]");
    var chooser = box.querySelector("[data-bd-chon]");
    var picked = null;
    if (tip) tip.setAttribute("data-bd-goi-y", tip.textContent);

    function show(name) {
      Array.prototype.forEach.call(figures, function (figure) {
        figure.hidden = figure.getAttribute("data-bd-hinh") !== name;
      });
      Array.prototype.forEach.call(buttons, function (button) {
        button.setAttribute("aria-pressed", button.getAttribute("data-bd-nut") === name ? "true" : "false");
      });
      clear();
    }

    function clear() {
      if (picked) picked.classList.remove("bd-cham-chon");
      picked = null;
      if (tip) tip.textContent = tip.getAttribute("data-bd-goi-y") || "";
    }

    function pick(dot) {
      if (!tip || !dot) return;
      if (picked) picked.classList.remove("bd-cham-chon");
      picked = dot;
      dot.classList.add("bd-cham-chon");
      tip.textContent = dot.getAttribute("data-bd-tip");
    }

    if (figures.length > 1 && chooser) {
      chooser.hidden = false;
      box.classList.add("bd-co-nut");
      Array.prototype.forEach.call(buttons, function (button) {
        button.addEventListener("click", function () {
          show(button.getAttribute("data-bd-nut"));
        });
      });
      show(buttons[0].getAttribute("data-bd-nut"));
    }

    if (tip) {
      tip.hidden = !box.querySelector("[data-bd-tip]");
      box.addEventListener("click", function (event) {
        var dot = event.target.closest ? event.target.closest("[data-bd-tip]") : null;
        if (dot) pick(dot);
      });
      box.addEventListener("mouseover", function (event) {
        var dot = event.target.closest ? event.target.closest("[data-bd-tip]") : null;
        if (dot) pick(dot);
      });
    }
  });
})();
