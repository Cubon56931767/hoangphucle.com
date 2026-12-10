/* Trang Bầu trời (/bau-troi) và biểu đồ Internet Việt Nam ở /may-chu.
   - Khối máy bay: hỏi /bau-troi?dang=json 3 phút một lần khi tab đang mở trước mắt, thay khối bằng HTML máy chủ vừa dựng.
   - Rê chuột, chạm hay Tab tới một máy bay: dòng chú thích dưới radar ghi chuyến nào (data-bt-tip).
   - Biểu đồ đường (data-dt-line): rê chuột hay chạm thì hiện vạch dóng và số của giờ gần nhất.
   - Nút "Theo vị trí của tôi": chỉ hỏi vị trí khi khách bấm. Toạ độ làm tròn 2 chữ số rồi mới gửi về máy chủ; máy chủ
     dựng lại khối máy bay, ISS, bão cho chỗ đó. Đã chọn một lần thì nhớ trong localStorage (chỉ một cờ, không nhớ toạ độ),
     lần sau tự xem theo vị trí; bấm "Xem lại quanh Tân Sơn Nhất" để thôi.
   Không có file này thì trang vẫn đủ: radar có <title>, có bảng danh sách, biểu đồ có câu tóm tắt. */
(function () {
  "use strict";

  var REFRESH_MS = 180000;

  function setupTips(root) {
    var box = root.querySelector("[data-bt-tip-box]");
    if (!box) return;
    function show(event) {
      var mark = event.target.closest && event.target.closest("[data-bt-tip]");
      if (mark && root.contains(mark)) box.textContent = mark.getAttribute("data-bt-tip");
    }
    root.addEventListener("pointerover", show);
    root.addEventListener("click", show);
    root.addEventListener("focusin", show);
  }

  function setupPlanes() {
    var holder = document.querySelector("[data-may-bay]");
    if (!holder || !window.fetch) return;
    setupTips(holder);
    var last = Date.now();
    function refresh() {
      if (document.hidden) return;
      last = Date.now();
      fetch(holder.getAttribute("data-url"), { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (data && typeof data["may-bay"] === "string") holder.innerHTML = data["may-bay"];
        })
        .catch(function () {});
    }
    window.setInterval(refresh, REFRESH_MS);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && Date.now() - last > REFRESH_MS) refresh();
    });
  }

  function setupLine(figure) {
    var svg = figure.querySelector("svg");
    var cursor = figure.querySelector("[data-dt-cursor]");
    var box = figure.querySelector("[data-dt-tip-box]");
    var dots = Array.prototype.slice.call(figure.querySelectorAll("[data-dt-tip]"));
    if (!svg || !cursor || !box || !dots.length || !svg.createSVGPoint) return;
    var summary = box.innerHTML;
    var xs = dots.map(function (dot) { return parseFloat(dot.getAttribute("cx")); });

    function at(event) {
      var point = svg.createSVGPoint();
      point.x = event.clientX;
      point.y = event.clientY;
      var matrix = svg.getScreenCTM();
      if (!matrix) return;
      var x = point.matrixTransform(matrix.inverse()).x;
      var best = 0;
      for (var i = 1; i < xs.length; i++) {
        if (Math.abs(xs[i] - x) < Math.abs(xs[best] - x)) best = i;
      }
      cursor.setAttribute("x1", xs[best]);
      cursor.setAttribute("x2", xs[best]);
      cursor.classList.add("dt-hien");
      box.textContent = dots[best].getAttribute("data-dt-tip");
    }
    svg.addEventListener("pointermove", at);
    svg.addEventListener("pointerdown", at);
    svg.addEventListener("pointerleave", function () {
      cursor.classList.remove("dt-hien");
      box.innerHTML = summary;
    });
  }

  var FLAG = "bt-vi-tri";

  function flag(value) {
    try {
      if (value === undefined) return localStorage.getItem(FLAG) === "1";
      if (value) localStorage.setItem(FLAG, "1");
      else localStorage.removeItem(FLAG);
    } catch (error) {
      return false;
    }
    return value;
  }

  function setupLocation() {
    var frame = document.querySelector("[data-bt-vi-tri-khung]");
    var button = document.querySelector("[data-bt-vi-tri]");
    var note = document.querySelector("[data-bt-vi-tri-chu]");
    var holder = document.querySelector("[data-may-bay]");
    if (!frame || !button || !note || !holder || !("geolocation" in navigator) || !window.fetch) return;
    frame.hidden = false;
    var base = holder.getAttribute("data-url");
    var active = false;

    function put(selector, html) {
      var box = document.querySelector(selector);
      if (box && typeof html === "string") box.innerHTML = html;
    }

    function apply(data, url) {
      holder.innerHTML = data["may-bay"];
      holder.setAttribute("data-url", url);
      put("[data-bt-iss]", data.iss);
      put("[data-bt-bao]", data.bao);
      var titles = data["tieu-de"] || {};
      Array.prototype.forEach.call(document.querySelectorAll("[data-bt-tieu-de]"), function (title) {
        var text = titles[title.getAttribute("data-bt-tieu-de")];
        if (text) title.textContent = text;
      });
      active = true;
      flag(true);
      button.textContent = "Xem lại quanh Tân Sơn Nhất";
      button.disabled = false;
      note.textContent = "Đang xem theo chỗ bạn: " + data.noi + ".";
    }

    function locate() {
      button.disabled = true;
      note.textContent = "Đang hỏi vị trí...";
      navigator.geolocation.getCurrentPosition(function (position) {
        var url = base + "&lat=" + encodeURIComponent(position.coords.latitude.toFixed(2)) +
          "&lon=" + encodeURIComponent(position.coords.longitude.toFixed(2));
        fetch(url, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            if (!data || !data.noi) {
              note.textContent = data && data["gioi-han"] ? "Bạn đổi vị trí hơi nhiều lần, thử lại sau ít phút nhé." : "Chưa lấy được số cho chỗ bạn, thử lại sau nhé.";
              button.disabled = false;
              return;
            }
            apply(data, url);
          })
          .catch(function () {
            note.textContent = "Mất kết nối, thử lại sau nhé.";
            button.disabled = false;
          });
      }, function () {
        flag(false);
        note.textContent = "Trình duyệt chưa cho biết vị trí, trang vẫn xem quanh Tân Sơn Nhất.";
        button.disabled = false;
      }, { maximumAge: 600000, timeout: 15000 });
    }

    button.addEventListener("click", function () {
      if (!active) {
        locate();
        return;
      }
      flag(false);
      window.location.reload();
    });
    if (flag()) locate();
  }

  function start() {
    setupPlanes();
    setupLocation();
    Array.prototype.forEach.call(document.querySelectorAll("[data-dt-line]"), setupLine);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
