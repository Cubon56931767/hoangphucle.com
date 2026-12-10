/* Con trỏ của mọi người (trang chủ): thấy chuột của những khách khác đang xem trang này, kèm tên thành phố.
   Chỉ chạy trên máy có chuột. Vị trí gửi lên máy chủ mỗi giây, máy chủ giữ 6 giây trong bộ nhớ rồi quên.
   CSP không cho style nội dòng hay thẻ style: mọi kiểu dáng gán bằng CSSOM (element.style). */
(function () {
  "use strict";
  var holder = document.querySelector("[data-con-tro]");
  if (!holder || !window.matchMedia || !window.matchMedia("(pointer: fine)").matches) return;
  var toggle = holder.querySelector("button");
  var KEY = "con-tro-tat";
  var off = false;
  try { off = localStorage.getItem(KEY) === "1"; } catch (e) {}
  var layer = document.createElement("div");
  Object.assign(layer.style, { position: "absolute", left: "0", top: "0", width: "100%", height: "0", pointerEvents: "none", zIndex: "40" });
  document.body.appendChild(layer);
  var pos = null, moved = false, others = {};
  var COLORS = ["#a78bfa", "#34d399", "#f472b6", "#fbbf24", "#60a5fa", "#fb7185"];

  function label() { toggle.textContent = off ? "Hiện con trỏ của khách khác" : "Ẩn con trỏ của khách khác"; toggle.setAttribute("aria-pressed", off ? "false" : "true"); }
  label();
  holder.hidden = false;
  toggle.addEventListener("click", function () {
    off = !off;
    try { localStorage.setItem(KEY, off ? "1" : "0"); } catch (e) {}
    label();
    if (off) { layer.innerHTML = ""; others = {}; }
  });

  document.addEventListener("mousemove", function (event) {
    var doc = document.documentElement;
    pos = { x: event.pageX / Math.max(doc.scrollWidth, 1), y: event.pageY / Math.max(doc.scrollHeight, 1) };
    moved = true;
  }, { passive: true });

  function cursor(id) {
    if (others[id]) return others[id];
    var color = COLORS[parseInt(id.slice(0, 2), 16) % COLORS.length];
    var el = document.createElement("div");
    Object.assign(el.style, { position: "absolute", transition: "left .9s linear, top .9s linear", willChange: "left, top" });
    var arrow = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    arrow.setAttribute("width", "16"); arrow.setAttribute("height", "16"); arrow.setAttribute("viewBox", "0 0 16 16"); arrow.setAttribute("aria-hidden", "true");
    var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M1 1 L1 13 L4.5 9.5 L7 15 L9 14 L6.5 8.5 L11.5 8.5 Z");
    path.setAttribute("fill", color); path.setAttribute("stroke", "#111"); path.setAttribute("stroke-width", "1");
    arrow.appendChild(path);
    var tag = document.createElement("span");
    Object.assign(tag.style, { display: "inline-block", marginLeft: "4px", padding: "1px 6px", borderRadius: "999px", background: color,
      color: "#111", font: "600 11px/1.5 system-ui, sans-serif", whiteSpace: "nowrap", verticalAlign: "top" });
    el.appendChild(arrow); el.appendChild(tag);
    layer.appendChild(el);
    others[id] = { el: el, tag: tag };
    return others[id];
  }

  function send() {
    if (off || document.hidden || !pos) return;
    if (!moved && Math.random() < 0.7) return;
    moved = false;
    var body = new FormData();
    body.append("x", pos.x.toFixed(4)); body.append("y", pos.y.toFixed(4)); body.append("trang", location.pathname);
    fetch("/con-tro.json", { method: "POST", body: body, credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (data) {
      if (off) return;
      var doc = document.documentElement, seen = {};
      (data.khac || []).forEach(function (item) {
        var c = cursor(item.id);
        c.el.style.left = (item.x * doc.scrollWidth) + "px";
        c.el.style.top = (item.y * doc.scrollHeight) + "px";
        c.tag.textContent = item.noi;
        seen[item.id] = true;
      });
      Object.keys(others).forEach(function (id) { if (!seen[id]) { others[id].el.remove(); delete others[id]; } });
    }).catch(function () {});
  }
  setInterval(send, 1000);
})();
