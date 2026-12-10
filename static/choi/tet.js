/* Tết Đinh Mùi (/tet): đếm ngược tới Giao thừa và pháo hoa mọi người cùng thấy (máy chủ chỉ chuyền vị trí, màu). */
(function () {
  "use strict";
  var root = document.querySelector("[data-tet]");
  if (!root) return;
  var target = new Date(root.dataset.giaoThua).getTime();
  var count = root.querySelector("[data-tet-count]");
  var canvas = root.querySelector("[data-tet-canvas]");
  var ctx = canvas.getContext("2d");
  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var rockets = [], sparks = [], last = 0, running = false;

  function tick() {
    var left = target - Date.now();
    if (left <= 0) { count.textContent = "Chúc mừng năm mới Đinh Mùi!"; return; }
    var d = Math.floor(left / 864e5), h = Math.floor(left / 36e5) % 24, m = Math.floor(left / 6e4) % 60, s = Math.floor(left / 1e3) % 60;
    count.textContent = "Còn " + d + " ngày " + h + " giờ " + m + " phút " + s + " giây tới Giao thừa";
  }
  tick();
  setInterval(tick, 1000);

  function resize() {
    var ratio = Math.min(window.devicePixelRatio || 1, 2);
    var width = canvas.clientWidth || 600;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(width * 0.47 * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  }
  resize();
  window.addEventListener("resize", resize);

  function launch(x, hue) {
    var w = canvas.clientWidth, h = canvas.clientWidth * 0.47;
    rockets.push({ x: x * w, y: h, vy: -(h / 60) * (0.85 + Math.random() * 0.3), peak: h * (0.18 + Math.random() * 0.25), hue: hue });
    if (!running) { running = true; requestAnimationFrame(frame); }
  }

  function burst(x, y, hue) {
    var n = reduced ? 24 : 70;
    for (var i = 0; i < n; i++) {
      var a = Math.random() * Math.PI * 2, v = 1 + Math.random() * 3.2;
      sparks.push({ x: x, y: y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: 60 + Math.random() * 30, hue: hue + Math.random() * 30 - 15 });
    }
  }

  function frame() {
    var w = canvas.clientWidth, h = canvas.clientWidth * 0.47;
    ctx.fillStyle = "rgba(6, 6, 18, 0.25)";
    ctx.fillRect(0, 0, w, h);
    rockets = rockets.filter(function (r) {
      r.y += r.vy;
      ctx.fillStyle = "hsl(" + r.hue + ", 90%, 70%)";
      ctx.fillRect(r.x - 1, r.y, 2, 6);
      if (r.y <= r.peak) { burst(r.x, r.y, r.hue); return false; }
      return true;
    });
    sparks = sparks.filter(function (p) {
      p.x += p.vx; p.y += p.vy; p.vy += 0.04; p.vx *= 0.985; p.life -= 1;
      ctx.fillStyle = "hsla(" + p.hue + ", 95%, 65%, " + Math.max(p.life / 90, 0) + ")";
      ctx.fillRect(p.x, p.y, 2.2, 2.2);
      return p.life > 0;
    });
    if (rockets.length || sparks.length) requestAnimationFrame(frame);
    else { running = false; ctx.clearRect(0, 0, w, h); }
  }

  canvas.addEventListener("click", function (event) {
    var rect = canvas.getBoundingClientRect();
    var x = (event.clientX - rect.left) / rect.width;
    var hue = Math.floor(Math.random() * 360);
    launch(x, hue);
    Choi.gui(root.dataset.fire, root.dataset.csrf, { x: x.toFixed(3), mau: hue }).catch(function () {});
  });

  function poll() {
    if (document.hidden) return;
    fetch(root.dataset.list + "?sau=" + last, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (data) {
      if (last) (data.phao || []).forEach(function (item, i) { setTimeout(function () { launch(item.x, item.mau); }, i * 250); });
      last = data.cuoi || last;
    }).catch(function () {});
  }
  poll();
  setInterval(poll, 2500);
})();
