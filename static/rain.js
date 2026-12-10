/* Mưa ký tự ASCII ở nền trang. Chỉ trang trí, không đụng tới nội dung.
   Tự tắt khi người dùng bật "giảm chuyển động". Trình duyệt tự tạm dừng khi tab bị ẩn. */
(function () {
  var canvas = document.getElementById("rain");
  if (!canvas || !canvas.getContext) return;

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (reduce.matches) {
    canvas.hidden = true;
    return;
  }

  var ctx = canvas.getContext("2d");
  var chars = "01{}[]<>/\\|=+-*#$%&;:?!~^ABCDEF789xz".split("");
  var fontFamily = "ui-monospace, Menlo, Consolas, monospace";
  var headColor = "#e4ffee";
  var trailColor = "#3dff7a";
  var fontSize = 12;
  var columnWidth = 15;
  var rowHeight = 16;
  var columns = [];
  var width = 0;
  var height = 0;
  var last = 0;
  var running = true;

  function pick() {
    return chars[Math.floor(Math.random() * chars.length)];
  }

  // Cột xa thì nhỏ, mờ và rơi chậm. Cột gần thì rõ và rơi nhanh hơn.
  function newColumn(spread) {
    var depth = Math.random();
    return {
      row: -Math.floor(Math.random() * spread),
      speed: 0.25 + depth * 0.5,
      alpha: 0.22 + depth * 0.6,
      font: "500 " + (depth < 0.35 ? fontSize - 2 : fontSize) + "px " + fontFamily,
      glyph: null
    };
  }

  function resize() {
    var nextWidth = canvas.clientWidth;
    var nextHeight = canvas.clientHeight;
    if (nextWidth === width && nextHeight === height) return;
    width = nextWidth;
    height = nextHeight;

    var ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(width * ratio);
    canvas.height = Math.floor(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.textBaseline = "top";

    var narrow = width < 640;
    fontSize = narrow ? 11 : 12;
    columnWidth = narrow ? 14 : 15;
    rowHeight = fontSize + 4;

    columns = [];
    var count = Math.ceil(width / columnWidth);
    var rows = Math.ceil(height / rowHeight);
    for (var i = 0; i < count; i++) {
      var column = newColumn(30);
      // Rải sẵn các cột khắp màn hình để mới vào trang đã thấy mưa.
      column.row += Math.floor(Math.random() * rows);
      columns.push(column);
    }
  }

  // Xin khung hình sau một lúc chờ. Mưa chỉ vẽ 20 hình mỗi giây, nên chờ bằng hẹn giờ rồi mới xin khung,
  // thay vì xin đủ 60 khung mỗi giây rồi bỏ không 40 khung (khung bỏ không vẫn bắt máy dựng lại trang).
  function later(wait) {
    setTimeout(function () {
      requestAnimationFrame(draw);
    }, wait);
  }

  function draw(now) {
    if (!running) return;
    // Chế độ đọc giấu mưa đi, giao diện sáng và Studio Đêm không có mưa: không vẽ, chỉ ngó lại 4 lần mỗi giây.
    var root = document.documentElement;
    if (root.classList.contains("reader") || root.dataset.theme === "light" || root.dataset.dem) {
      later(250);
      return;
    }
    if (now - last < 50) { // 20 hình mỗi giây là đủ, đỡ tốn pin
      requestAnimationFrame(draw);
      return;
    }
    last = now;
    later(34);

    // Làm mờ dần những gì đã vẽ để tạo đuôi. Nền canvas vẫn trong suốt.
    ctx.globalCompositeOperation = "destination-out";
    ctx.globalAlpha = 1;
    ctx.fillStyle = "rgba(0, 0, 0, 0.075)";
    ctx.fillRect(0, 0, width, height);
    ctx.globalCompositeOperation = "source-over";

    for (var i = 0; i < columns.length; i++) {
      var column = columns[i];
      var before = Math.floor(column.row);
      column.row += column.speed;
      var row = Math.floor(column.row);
      if (row === before || row < 0) continue;

      var x = i * columnWidth;
      ctx.font = column.font;
      ctx.globalAlpha = column.alpha;

      // Đầu dòng vừa đi qua thì trở về màu xanh của đuôi.
      if (column.glyph) {
        ctx.clearRect(x, before * rowHeight, columnWidth, rowHeight);
        ctx.fillStyle = trailColor;
        ctx.fillText(column.glyph, x, before * rowHeight);
      }

      column.glyph = pick();
      ctx.fillStyle = headColor;
      ctx.fillText(column.glyph, x, row * rowHeight);

      // Rơi hết màn hình thì nghỉ một quãng ngẫu nhiên rồi rơi lại.
      if (row * rowHeight > height) {
        columns[i] = newColumn(60);
      }
    }
  }

  function stopIfReduced() {
    if (reduce.matches) {
      running = false;
      canvas.hidden = true;
    }
  }

  if (reduce.addEventListener) reduce.addEventListener("change", stopIfReduced);
  window.addEventListener("resize", resize);
  resize();
  requestAnimationFrame(draw);
})();
