/* Đánh bại thị trường (/choi/danh-bai-thi-truong). Máy chủ giữ ván: mỗi phiên chỉ lộ ra sau khi bạn đã chọn. */
(function () {
  "use strict";
  var root = document.querySelector("[data-db]");
  if (!root) return;
  var svg = root.querySelector("[data-db-chart]");
  var holdBtn = root.querySelector("[data-db-hold-btn]");
  var cashBtn = root.querySelector("[data-db-cash-btn]");
  var startBtn = root.querySelector("[data-db-start]");
  var msg = root.querySelector("[data-db-msg]");
  var done = root.querySelector("[data-db-done]");
  var token = null, prices = [], marks = [], context = 0, total = 0, busy = false;
  var NS = "http://www.w3.org/2000/svg";

  function post(url, data) { return Choi.guiJson(url, root.dataset.csrf, data); }

  function fmt(value) { return Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 2 }); }

  function draw() {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    if (!prices.length) return;
    var w = 600, h = 240, pad = 10;
    var n = context + total;
    var lo = Math.min.apply(null, prices), hi = Math.max.apply(null, prices);
    if (hi - lo < 1) { hi += 1; lo -= 1; }
    function x(i) { return pad + i * (w - 2 * pad) / (n - 1); }
    function y(v) { return h - pad - (v - lo) * (h - 2 * pad) / (hi - lo); }
    var divider = document.createElementNS(NS, "line");
    divider.setAttribute("x1", x(context - 1)); divider.setAttribute("x2", x(context - 1));
    divider.setAttribute("y1", pad); divider.setAttribute("y2", h - pad);
    divider.setAttribute("class", "db-moc");
    svg.appendChild(divider);
    var d = prices.map(function (v, i) { return (i ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); }).join(" ");
    var path = document.createElementNS(NS, "path");
    path.setAttribute("d", d); path.setAttribute("class", "db-duong");
    svg.appendChild(path);
    marks.forEach(function (hold, i) {
      if (!hold) return;
      var dot = document.createElementNS(NS, "circle");
      var at = context - 1 + i;
      dot.setAttribute("cx", x(at)); dot.setAttribute("cy", y(prices[at])); dot.setAttribute("r", 3);
      dot.setAttribute("class", "db-giu");
      svg.appendChild(dot);
    });
  }

  function update(view) {
    root.querySelector("[data-db-step]").textContent = view.step + "/" + total;
    root.querySelector("[data-db-value]").textContent = fmt(view.value);
    root.querySelector("[data-db-hold]").textContent = fmt(view.hold_value);
  }

  function setButtons(on) { holdBtn.disabled = !on; cashBtn.disabled = !on; }

  function start() {
    if (busy) return;
    busy = true;
    msg.textContent = "Đang chọn một mã...";
    done.hidden = true;
    setButtons(false);
    post(root.dataset.new, {}).then(function (data) {
      token = data.van; prices = data.gia.slice(); marks = []; context = data.gia.length; total = data.so_phien;
      update({ step: 0, value: 100, hold_value: 100 });
      root.querySelector("[data-db-position]").textContent = "60 phiên đã qua ở bên trái vạch. Phiên tới bạn chọn gì?";
      msg.textContent = "";
      draw();
      setButtons(true);
    }).catch(function (e) { msg.textContent = e.message; }).then(function () { busy = false; });
  }

  function choose(hold) {
    if (busy || !token) return;
    busy = true;
    setButtons(false);
    post(root.dataset.step, { van: token, giu: hold ? "1" : "0" }).then(function (view) {
      marks.push(hold);
      prices.push(view.close);
      update(view);
      draw();
      root.querySelector("[data-db-position]").textContent = hold ? "Bạn đang giữ cổ phiếu." : "Bạn đang giữ tiền.";
      if (view.done) finish(view); else setButtons(true);
    }).catch(function (e) { msg.textContent = e.message; }).then(function () { busy = false; });
  }

  function finish(view) {
    var edge = view.edge;
    var title = edge > 0 ? "Bạn thắng " + fmt(edge) + " điểm %" : (edge < 0 ? "Bạn thua " + fmt(-edge) + " điểm %" : "Hòa với việc cứ giữ");
    var first = view.first.split("-").reverse().join("/"), last = view.last.split("-").reverse().join("/");
    var text = "Đó là " + view.code + " từ " + first + " tới " + last + ". Tài khoản của bạn thành " + fmt(view.value) +
      ", cứ giữ thì thành " + fmt(view.hold_value) + ".";
    if (view.vni !== null && view.vni !== undefined) text += " VN-Index cùng lúc " + (view.vni >= 0 ? "tăng " : "giảm ") + fmt(Math.abs(view.vni)) + "%.";
    root.querySelector("[data-db-title]").textContent = title;
    root.querySelector("[data-db-summary]").textContent = text;
    done.hidden = false;
  }

  root.querySelector("[data-db-save-form]").addEventListener("submit", function (event) {
    event.preventDefault();
    post(root.dataset.save, { van: token, ten: event.target.ten.value }).then(function (data) {
      msg.textContent = data.tot_nhat ? "Đã lưu, đây là ván tốt nhất tuần của bạn. Tải lại trang để xem bảng." : "Đã lưu. Ván tốt nhất tuần của bạn vẫn là ván trước.";
      event.target.querySelector("button").disabled = true;
    }).catch(function (e) { msg.textContent = e.message; });
  });
  holdBtn.addEventListener("click", function () { choose(true); });
  cashBtn.addEventListener("click", function () { choose(false); });
  startBtn.addEventListener("click", start);
  document.addEventListener("keydown", function (event) {
    if (event.target.closest("input, textarea, select")) return;
    if (event.key === "m" || event.key === "M") choose(true);
    if (event.key === "b" || event.key === "B") choose(false);
  });
})();
