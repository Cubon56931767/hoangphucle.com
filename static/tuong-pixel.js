/* Tường pixel (/tuong-pixel): vẽ tường lên <canvas>, chọn ô, tô, và hỏi máy chủ ô nào vừa đổi.
 * Không có file này (hay trình duyệt tắt JavaScript), trang chỉ hiện ảnh PNG của tường trong <noscript>.
 * Máy chủ (tuong_pixel.py) mới là nơi giữ thời gian chờ; đồng hồ ở đây chỉ để khách nhìn.
 * Màu chỉ đặt bằng element.style (CSSOM), không dùng thuộc tính style viết trong HTML, nên CSP giữ nguyên. */
(function () {
  "use strict";
  var root = document.querySelector("[data-tp]");
  if (!root || !window.fetch || !window.FormData || !window.JSON) return;
  var ui = root.querySelector("[data-tp-ve]");
  var vung = root.querySelector("[data-tp-vung]");
  var canvas = root.querySelector("[data-tp-canvas]");
  var form = root.querySelector("[data-tp-form]");
  if (!ui || !vung || !canvas || !form || !canvas.getContext) return;
  var ctx = canvas.getContext("2d");
  var palette;
  try {
    palette = JSON.parse(root.dataset.tpBangMau);
  } catch (error) {
    return;
  }
  if (!ctx || !palette || !palette.length) return;

  var SIZE = parseInt(root.dataset.tpSize, 10) || 48;
  var CELLS = SIZE * SIZE;
  var DIGITS = "0123456789abcdef";
  var POLL_MS = 7000;
  var POLL_MAX_MS = 60000;
  var MAX_DEVICE_CELL = 80; // Canvas tối đa 3840 điểm ảnh mỗi cạnh, vừa giới hạn của Safari trên điện thoại.
  var COLOR_KEY = "tuong-pixel-mau";
  var api = root.dataset.tpApi;
  var cooldown = parseInt(root.dataset.tpNghi, 10) || 60;
  var version = parseInt(root.dataset.tpPhien, 10) || 0;
  var grid = parseGrid(root.dataset.tpLuoi);
  var rgb = palette.map(function (item) { return hexRgb(item.mau); });

  var button = form.querySelector("[data-tp-to]");
  var chosenText = form.querySelector("[data-tp-chon]");
  var chosenSwatch = form.querySelector("[data-tp-chon-mau]");
  var message = root.querySelector("[data-tp-thong-bao]");
  var waitText = root.querySelector("[data-tp-trang-thai]");
  var waitBar = root.querySelector("[data-tp-thanh-cho]");
  var counter = root.querySelector("[data-tp-dem]");
  var swatches = Array.prototype.slice.call(root.querySelectorAll("[data-tp-mau]"));

  var color = 4;
  var selected = null;
  var hover = null;
  var busy = false;
  var waitUntil = Date.now() + (parseInt(root.dataset.tpCho, 10) || 0) * 1000;
  var waiting = false;
  var waitTimer = 0;
  var pollTimer = 0;
  var failures = 0;
  var zoom = 1;
  var fitCell = 1;
  var deviceCell = 1;
  var pinch = null;
  var pinchEnded = 0;
  var pointerKind = "mouse";
  var theme = {};

  // Tường nhỏ 48 x 48 điểm ảnh, mỗi ô một điểm, rồi phóng to lên canvas thật mà không làm nhoè.
  var small = document.createElement("canvas");
  small.width = SIZE;
  small.height = SIZE;
  var smallCtx = small.getContext("2d");
  var pixels = smallCtx.createImageData(SIZE, SIZE);

  function hexRgb(hex) {
    var value = parseInt(String(hex).replace("#", ""), 16) || 0;
    return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
  }

  function parseGrid(text) {
    var cells = [];
    for (var index = 0; index < CELLS; index++) {
      var found = typeof text === "string" && text.length === CELLS ? DIGITS.indexOf(text.charAt(index)) : -1;
      cells.push(found >= 0 && found < 16 ? found : -1);
    }
    return cells;
  }

  function remember(value) {
    try {
      localStorage.setItem(COLOR_KEY, String(value));
    } catch (error) {
      // Trình duyệt chặn lưu thì thôi, lần sau chọn lại màu.
    }
  }

  function recall() {
    try {
      return localStorage.getItem(COLOR_KEY);
    } catch (error) {
      return null;
    }
  }

  function readTheme() {
    var style = window.getComputedStyle(vung);
    theme = {
      blank: style.getPropertyValue("--tp-trong").trim() || "#1b2420",
      line: style.getPropertyValue("--tp-luoi").trim() || "rgba(128, 128, 128, 0.12)",
      cursor: style.getPropertyValue("--tp-con-tro").trim() || "#3dff7a",
      hover: style.getPropertyValue("--tp-chi").trim() || "rgba(128, 128, 128, 0.8)",
      halo: style.getPropertyValue("--tp-quang").trim() || "#000000"
    };
  }

  function colorName(value) {
    return value >= 0 && value < palette.length ? palette[value].ten : "ô trống";
  }

  function say(text) {
    if (message) message.textContent = text;
  }

  // Câu báo dưới nút "Tô ô này" kèm số giây chờ đếm ngược từng giây. Phần số đếm ẩn với máy đọc màn hình
  // (aria-hidden), để vùng thông báo không bị đọc lại mỗi giây; máy đọc nghe một câu cố định, hết giờ thì nghe
  // "Bạn tô tiếp được rồi." như cũ.
  var countdown = null;

  function sayCountdown(text) {
    if (!message) return;
    message.textContent = text ? text + " " : "";
    var spoken = document.createElement("span");
    spoken.className = "sr-only";
    spoken.textContent = "Chờ " + secondsLeft() + " giây để tô tiếp.";
    countdown = document.createElement("span");
    countdown.className = "tp-dem-nguoc";
    countdown.setAttribute("aria-hidden", "true");
    message.append(spoken, countdown);
    updateCountdown();
  }

  function updateCountdown() {
    if (!countdown) return;
    if (!countdown.isConnected) {
      countdown = null;
      return;
    }
    var left = secondsLeft();
    countdown.textContent = left > 0 ? "Chờ " + left + " giây để tô tiếp." : "";
  }

  // --- Vẽ ---

  // Ô trống để trong suốt: nền và đường kẻ vẽ trước, ô có màu phủ lên, nên đường kẻ chỉ còn ở ô trống.
  function putCell(index) {
    var value = grid[index];
    var painted = value >= 0 && value < rgb.length;
    var c = painted ? rgb[value] : [0, 0, 0];
    var offset = index * 4;
    pixels.data[offset] = c[0];
    pixels.data[offset + 1] = c[1];
    pixels.data[offset + 2] = c[2];
    pixels.data[offset + 3] = painted ? 255 : 0;
  }

  function rebuild() {
    for (var index = 0; index < CELLS; index++) putCell(index);
    smallCtx.putImageData(pixels, 0, 0);
  }

  function outline(cell, width, style) {
    var px = deviceCell;
    ctx.lineWidth = width;
    ctx.strokeStyle = style;
    ctx.strokeRect(cell.x * px + width / 2, cell.y * px + width / 2, px - width, px - width);
  }

  function draw() {
    var px = deviceCell;
    var side = SIZE * px;
    if (canvas.width !== side) {
      canvas.width = side;
      canvas.height = side;
    }
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = theme.blank;
    ctx.fillRect(0, 0, side, side);
    if (px >= 4) {
      ctx.beginPath();
      for (var line = 1; line < SIZE; line++) {
        ctx.moveTo(line * px + 0.5, 0);
        ctx.lineTo(line * px + 0.5, side);
        ctx.moveTo(0, line * px + 0.5);
        ctx.lineTo(side, line * px + 0.5);
      }
      ctx.lineWidth = 1;
      ctx.strokeStyle = theme.line;
      ctx.stroke();
    }
    ctx.drawImage(small, 0, 0, side, side);
    var thick = Math.max(2, Math.round(px / 8));
    if (hover && !(selected && hover.x === selected.x && hover.y === selected.y)) outline(hover, thick, theme.hover);
    if (selected) {
      // Màu sắp tô hiện mờ ở giữa ô đang chọn, viền hai lớp để thấy được trên mọi màu.
      var inset = Math.max(1, Math.round(px * 0.22));
      var c = rgb[color];
      ctx.fillStyle = "rgb(" + c[0] + "," + c[1] + "," + c[2] + ")";
      ctx.fillRect(selected.x * px + inset, selected.y * px + inset, px - 2 * inset, px - 2 * inset);
      outline(selected, thick + 2, theme.halo);
      outline(selected, thick, theme.cursor);
    }
  }

  function countPainted() {
    var painted = 0;
    for (var index = 0; index < CELLS; index++) if (grid[index] >= 0) painted++;
    if (counter) counter.textContent = String(painted);
  }

  function setCell(x, y, value) {
    if (!(x >= 0 && x < SIZE && y >= 0 && y < SIZE && value >= -1 && value < palette.length)) return;
    var index = y * SIZE + x;
    grid[index] = value;
    putCell(index);
  }

  function apply(data) {
    if (!data) return;
    if (typeof data.luoi === "string" && data.luoi.length === CELLS) {
      grid = parseGrid(data.luoi);
      rebuild();
    } else if (Array.isArray(data.doi)) {
      data.doi.forEach(function (item) {
        if (Array.isArray(item) && item.length === 3) setCell(item[0] | 0, item[1] | 0, item[2] | 0);
      });
      smallCtx.putImageData(pixels, 0, 0);
    }
    if (typeof data.phien === "number" && data.phien >= 0) version = data.phien;
    countPainted();
    draw();
  }

  // --- Phóng to, kéo, chụm hai ngón ---

  function cssCell() {
    return deviceCell / (window.devicePixelRatio || 1);
  }

  function sizeCanvas(cssSide) {
    canvas.style.width = cssSide + "px";
    canvas.style.height = cssSide + "px";
  }

  function setZoom(next, anchorX, anchorY, quick) {
    var ratio = window.devicePixelRatio || 1;
    var maxZoom = Math.max(1, MAX_DEVICE_CELL / fitCell);
    zoom = Math.min(Math.max(next, 1), maxZoom);
    var box = vung.getBoundingClientRect();
    var ax = anchorX === undefined ? box.width / 2 : anchorX;
    var ay = anchorY === undefined ? box.height / 2 : anchorY;
    var oldSide = canvas.getBoundingClientRect().width || 1;
    var fx = (vung.scrollLeft + ax - canvas.offsetLeft) / oldSide;
    var fy = (vung.scrollTop + ay - canvas.offsetTop) / oldSide;
    var newSide;
    if (quick) {
      // Trong lúc chụm ngón chỉ kéo giãn ảnh cho mượt, buông tay mới vẽ lại cho nét.
      newSide = SIZE * fitCell * zoom / ratio;
    } else {
      deviceCell = Math.min(MAX_DEVICE_CELL, Math.max(1, Math.round(fitCell * zoom)));
      newSide = SIZE * deviceCell / ratio;
      draw();
    }
    sizeCanvas(newSide);
    vung.scrollLeft = fx * newSide + canvas.offsetLeft - ax;
    vung.scrollTop = fy * newSide + canvas.offsetTop - ay;
  }

  function fit() {
    var ratio = window.devicePixelRatio || 1;
    var width = vung.clientWidth || 300;
    fitCell = Math.max(1, Math.floor(width * ratio / SIZE));
    setZoom(zoom);
  }

  function zoomBy(factor) {
    var box = vung.getBoundingClientRect();
    if (selected) {
      var cell = cssCell();
      var x = canvas.offsetLeft + (selected.x + 0.5) * cell - vung.scrollLeft;
      var y = canvas.offsetTop + (selected.y + 0.5) * cell - vung.scrollTop;
      if (x >= 0 && x <= box.width && y >= 0 && y <= box.height) return setZoom(zoom * factor, x, y);
    }
    setZoom(zoom * factor);
  }

  function showCell(cell) {
    var size = cssCell();
    var left = canvas.offsetLeft + cell.x * size;
    var top = canvas.offsetTop + cell.y * size;
    var margin = size;
    if (left - margin < vung.scrollLeft) vung.scrollLeft = left - margin;
    else if (left + size + margin > vung.scrollLeft + vung.clientWidth) vung.scrollLeft = left + size + margin - vung.clientWidth;
    if (top - margin < vung.scrollTop) vung.scrollTop = top - margin;
    else if (top + size + margin > vung.scrollTop + vung.clientHeight) vung.scrollTop = top + size + margin - vung.clientHeight;
  }

  function distance(touches) {
    return Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY) || 1;
  }

  function middle(touches) {
    var box = vung.getBoundingClientRect();
    return {
      x: (touches[0].clientX + touches[1].clientX) / 2 - box.left,
      y: (touches[0].clientY + touches[1].clientY) / 2 - box.top
    };
  }

  vung.addEventListener("touchstart", function (event) {
    if (event.touches.length === 2) {
      pinch = { distance: distance(event.touches), zoom: zoom };
      event.preventDefault();
    }
  }, { passive: false });
  vung.addEventListener("touchmove", function (event) {
    if (!pinch || event.touches.length !== 2) return;
    event.preventDefault();
    var mid = middle(event.touches);
    setZoom(pinch.zoom * distance(event.touches) / pinch.distance, mid.x, mid.y, true);
  }, { passive: false });
  function endPinch(event) {
    if (!pinch || event.touches.length >= 2) return;
    pinch = null;
    pinchEnded = Date.now();
    setZoom(zoom);
  }
  vung.addEventListener("touchend", endPinch);
  vung.addEventListener("touchcancel", endPinch);
  // Safari trên iPhone: chặn phóng cả trang khi chụm ngón trên tường.
  vung.addEventListener("gesturestart", function (event) { event.preventDefault(); });

  root.querySelectorAll("[data-tp-zoom]").forEach(function (control) {
    control.addEventListener("click", function () {
      var kind = control.getAttribute("data-tp-zoom");
      if (kind === "vua") setZoom(1);
      else zoomBy(kind === "phong" ? 1.5 : 1 / 1.5);
    });
  });

  // --- Chọn ô, chọn màu ---

  function cellAt(event) {
    var box = canvas.getBoundingClientRect();
    var x = Math.floor((event.clientX - box.left) / box.width * SIZE);
    var y = Math.floor((event.clientY - box.top) / box.height * SIZE);
    if (x < 0 || y < 0 || x >= SIZE || y >= SIZE) return null;
    return { x: x, y: y };
  }

  function describe(cell) {
    var now = grid[cell.y * SIZE + cell.x];
    return "Cột " + (cell.x + 1) + ", hàng " + (cell.y + 1) + ", " + (now >= 0 ? "đang là " + colorName(now) : "đang trống") + ".";
  }

  function refreshChoice() {
    if (chosenSwatch) chosenSwatch.style.backgroundColor = palette[color].mau;
    var next = (selected ? describe(selected) : "Chưa chọn ô nào.") + " Sẽ tô: " + colorName(color) + ".";
    // Chỉ thay chữ khi khác đi, để trình đọc màn hình không đọc lại mỗi lần tường tự cập nhật.
    if (chosenText && chosenText.textContent !== next) chosenText.textContent = next;
    refreshButton();
  }

  function select(cell) {
    selected = cell;
    if (cell) showCell(cell);
    refreshChoice();
    draw();
  }

  function pickColor(next, focus) {
    color = (next + palette.length) % palette.length;
    swatches.forEach(function (swatch) {
      var on = Number(swatch.getAttribute("data-tp-mau")) === color;
      swatch.setAttribute("aria-checked", on ? "true" : "false");
      swatch.tabIndex = on ? 0 : -1;
      if (on && focus) swatch.focus();
    });
    remember(color);
    refreshChoice();
    draw();
  }

  swatches.forEach(function (swatch) {
    var value = Number(swatch.getAttribute("data-tp-mau"));
    if (palette[value]) swatch.style.backgroundColor = palette[value].mau;
    swatch.addEventListener("click", function () { pickColor(value); });
    swatch.addEventListener("keydown", function (event) {
      var step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      pickColor(color + step, true);
    });
  });

  canvas.addEventListener("pointerdown", function (event) { pointerKind = event.pointerType || "mouse"; });
  canvas.addEventListener("pointermove", function (event) {
    if (event.pointerType !== "mouse") return;
    var cell = cellAt(event);
    if ((cell && hover && cell.x === hover.x && cell.y === hover.y) || (!cell && !hover)) return;
    hover = cell;
    draw();
  });
  canvas.addEventListener("pointerleave", function () {
    if (!hover) return;
    hover = null;
    draw();
  });
  canvas.addEventListener("click", function (event) {
    if (Date.now() - pinchEnded < 400) return;
    var cell = cellAt(event);
    if (!cell) return;
    var again = selected && selected.x === cell.x && selected.y === cell.y;
    select(cell);
    vung.focus({ preventScroll: true });
    // Chuột: bấm lần nữa vào ô đang chọn là tô. Chạm trên điện thoại thì phải bấm nút, để không tô nhầm.
    if (again && pointerKind === "mouse") paint();
  });

  vung.addEventListener("keydown", function (event) {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    var step = event.shiftKey ? 5 : 1;
    var moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[event.key]) {
      var start = selected || { x: Math.floor(SIZE / 2), y: Math.floor(SIZE / 2) };
      var move = selected ? moves[event.key] : [0, 0];
      select({
        x: Math.min(SIZE - 1, Math.max(0, start.x + move[0])),
        y: Math.min(SIZE - 1, Math.max(0, start.y + move[1]))
      });
    } else if (event.key === "Enter" || event.key === " ") {
      paint();
    } else if (event.key === "+" || event.key === "=") {
      zoomBy(1.5);
    } else if (event.key === "-" || event.key === "_") {
      zoomBy(1 / 1.5);
    } else if (event.key === "[") {
      pickColor(color - 1);
    } else if (event.key === "]") {
      pickColor(color + 1);
    } else if (event.key === "Escape" && selected) {
      select(null);
    } else {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
  });

  // --- Thời gian chờ ---

  function secondsLeft() {
    return Math.max(0, Math.ceil((waitUntil - Date.now()) / 1000));
  }

  function clockText(seconds) {
    var minutes = Math.floor(seconds / 60);
    var rest = seconds % 60;
    return minutes + ":" + (rest < 10 ? "0" : "") + rest;
  }

  function refreshButton() {
    var blocked = busy || !selected || secondsLeft() > 0;
    button.setAttribute("aria-disabled", blocked ? "true" : "false");
  }

  function tick() {
    var left = secondsLeft();
    updateCountdown();
    if (left > 0) {
      waitText.textContent = "Tô tiếp sau " + clockText(left) + ".";
      if (waitBar) waitBar.style.transform = "scaleX(" + Math.min(1, left / cooldown) + ")";
      waiting = true;
    } else {
      waitText.textContent = "Bạn tô được ngay bây giờ.";
      if (waitBar) waitBar.style.transform = "scaleX(0)";
      if (waiting) say("Bạn tô tiếp được rồi.");
      waiting = false;
      clearInterval(waitTimer);
      waitTimer = 0;
    }
    refreshButton();
  }

  function setWait(seconds, gentle) {
    var target = Date.now() + Math.max(0, seconds) * 1000;
    // Lúc hỏi định kỳ, chỉ sửa khi đồng hồ lệch hẳn so với máy chủ, để số giây không nhảy qua lại.
    if (gentle && Math.abs(target - waitUntil) < 1500) return;
    waitUntil = target;
    if (seconds > 0 && !waitTimer) waitTimer = setInterval(tick, 500);
    tick();
  }

  // --- Tô ---

  function paint() {
    if (busy) return;
    if (!selected) return say("Bạn chọn một ô trước đã.");
    var left = secondsLeft();
    if (left > 0) return sayCountdown("Chưa tới lượt bạn.");
    var cell = selected;
    var index = cell.y * SIZE + cell.x;
    var before = grid[index];
    if (before === color) return say("Ô này đã là màu " + colorName(color) + " rồi. Bạn chọn màu khác nhé.");
    var chosen = color;
    busy = true;
    refreshButton();
    setCell(cell.x, cell.y, chosen);
    smallCtx.putImageData(pixels, 0, 0);
    draw();
    var body = new FormData(form);
    body.set("x", String(cell.x));
    body.set("y", String(cell.y));
    body.set("mau", String(chosen));
    body.set("tu", String(version));
    fetch(api, { method: "POST", body: body, credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        var type = response.headers.get("Content-Type") || "";
        if (type.indexOf("application/json") === -1) throw new Error("het-phien");
        return response.json();
      })
      .then(function (data) {
        busy = false;
        if (!data.ok) {
          setCell(cell.x, cell.y, before);
          smallCtx.putImageData(pixels, 0, 0);
        }
        apply(data);
        if (typeof data.cho === "number") setWait(data.cho);
        if (data.ok) {
          sayCountdown("Đã tô cột " + (cell.x + 1) + ", hàng " + (cell.y + 1) + " màu " + colorName(chosen) + ".");
        } else {
          say(data.loi || "Chưa tô được. Bạn thử lại nhé.");
        }
        refreshChoice();
      })
      .catch(function (error) {
        busy = false;
        setCell(cell.x, cell.y, before);
        smallCtx.putImageData(pixels, 0, 0);
        countPainted();
        draw();
        refreshChoice();
        say(error && error.message === "het-phien"
          ? "Trang mở lâu quá nên phiên đã hết hạn. Bạn tải lại trang rồi tô tiếp nhé."
          : "Không gửi được. Bạn kiểm tra mạng rồi thử lại nhé.");
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    paint();
  });

  // --- Hỏi máy chủ ô nào vừa đổi, chỉ khi khách đang nhìn trang ---

  function schedule(delay) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(poll, delay);
  }

  function poll() {
    if (document.hidden) return;
    fetch(api + "?tu=" + encodeURIComponent(version), { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (!response.ok) throw new Error(String(response.status));
        return response.json();
      })
      .then(function (data) {
        failures = 0;
        if (busy) return; // Đang tô dở: lượt sau lấy tiếp, không ghi đè ô vừa tô.
        apply(data);
        if (typeof data.cho === "number") setWait(data.cho, true);
        if (selected) refreshChoice();
      })
      .catch(function () {
        failures = Math.min(failures + 1, 4);
      })
      .then(function () {
        if (!document.hidden) schedule(Math.min(POLL_MS * Math.pow(2, failures), POLL_MAX_MS));
      });
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) clearTimeout(pollTimer);
    else schedule(0);
  });

  // --- Bắt đầu ---

  readTheme();
  rebuild();
  var saved = parseInt(recall(), 10);
  if (saved >= 0 && saved < palette.length) color = saved;
  ui.hidden = false;
  fit();
  pickColor(color);
  setWait(secondsLeft());
  schedule(POLL_MS);

  var resizeTimer = 0;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(fit, 150);
  });
  // Đổi giao diện sáng tối thì ô trống và đường kẻ đổi màu theo.
  if (window.MutationObserver) {
    new MutationObserver(function () {
      readTheme();
      rebuild();
      draw();
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-sang"] });
  }

  // Người bật "giảm chuyển động" trong bảng tuỳ chỉnh của trang: tua nhanh hiện ảnh tĩnh, không chạy ảnh động.
  if (document.documentElement.dataset.motion === "reduce") {
    document.querySelectorAll("img[data-tp-tinh]").forEach(function (image) {
      image.src = image.getAttribute("data-tp-tinh");
    });
  }
})();
