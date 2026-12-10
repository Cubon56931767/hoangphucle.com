/* Trang Thị trường: bản đồ nhiệt (templates/_ban_do_nhiet.html) và biểu đồ 30 phiên trong thẻ chỉ số (market.html).
 * Không có file này trang vẫn đủ: ô là link, rê chuột thì trình duyệt tự hiện chú thích (thẻ title), chip sàn tải lại
 * trang, biểu đồ là hình SVG tĩnh có mô tả.
 * Có file này:
 *  - rê chuột, bấm Tab tới hay chạm vào ô thì hiện khung chú thích; trên màn hình cảm ứng chạm lần đầu chỉ xem,
 *    chạm lần nữa mới mở trang mã;
 *  - bấm chip sàn thì chỉ thay phần bản đồ (hỏi /thi-truong/ban-do-nhiet.json), không tải lại cả trang;
 *  - rê chuột, chạm hay dùng phím mũi tên trên biểu đồ chỉ số thì hiện ngày, giá đóng cửa, tăng giảm so với phiên trước.
 * Mọi chữ đi qua textContent. Chỉ đặt biến CSS (--x, --y), thuộc tính hidden và lớp, không viết style nào. */
(function () {
  "use strict";

  var NUMBER = window.Intl ? new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : null;

  function number(value) {
    return NUMBER ? NUMBER.format(value) : value.toFixed(2);
  }

  function signed(value) {
    return (value > 0 ? "+" : "") + number(value);
  }

  function fill(box, lines, hint) {
    box.textContent = "";
    lines.forEach(function (line, index) {
      var part = document.createElement(index ? "span" : "strong");
      part.textContent = line;
      box.appendChild(part);
    });
    if (hint) {
      var note = document.createElement("span");
      note.className = "meta";
      note.textContent = hint;
      box.appendChild(note);
    }
  }

  // --- Bản đồ nhiệt ---

  function setupHeat(section) {
    var frame = section.querySelector(".bdn-khung");
    var tip = section.querySelector("[data-bdn-tip]");
    var picked = null;
    var touch = false;
    var pressing = false; // Đang bấm hay chạm: ô nhận focus vì cú bấm, không phải vì phím Tab.

    if (frame && tip) {
      // Chuyển chú thích từ thẻ title sang khung riêng, để trình duyệt không hiện thêm khung của nó.
      Array.prototype.forEach.call(section.querySelectorAll(".bdn-o"), function (tile) {
        var title = tile.querySelector("title");
        if (!title) return;
        tile.setAttribute("data-tip", title.textContent);
        if (tile.hasAttribute("href")) tile.setAttribute("aria-label", title.textContent.split("\n").join(". "));
        title.parentNode.removeChild(title);
      });

      var place = function (x, y) {
        var box = frame.getBoundingClientRect();
        var wide = tip.offsetWidth;
        var tall = tip.offsetHeight;
        var left = x - box.left + 14;
        var top = y - box.top + 14;
        if (left + wide > box.width) left = x - box.left - wide - 14;
        if (top + tall > box.height) top = y - box.top - tall - 14;
        left = Math.max(0, Math.min(left, box.width - wide));
        top = Math.max(0, top);
        tip.style.setProperty("--x", left + "px");
        tip.style.setProperty("--y", top + "px");
      };

      var show = function (tile, x, y, hint) {
        if (picked && picked !== tile) picked.classList.remove("bdn-chon");
        picked = tile;
        tile.classList.add("bdn-chon");
        fill(tip, (tile.getAttribute("data-tip") || "").split("\n"), hint);
        tip.hidden = false;
        place(x, y);
      };

      var hide = function () {
        if (picked) picked.classList.remove("bdn-chon");
        picked = null;
        tip.hidden = true;
      };

      frame.addEventListener("pointerdown", function (event) {
        touch = event.pointerType !== "mouse";
        pressing = true;
      });
      frame.addEventListener("pointermove", function (event) {
        if (event.pointerType !== "mouse") return;
        var tile = event.target.closest ? event.target.closest(".bdn-o") : null;
        if (tile) show(tile, event.clientX, event.clientY);
        else hide();
      });
      frame.addEventListener("pointerleave", function (event) {
        if (event.pointerType === "mouse") hide();
      });
      frame.addEventListener("click", function (event) {
        var tile = event.target.closest ? event.target.closest(".bdn-o") : null;
        pressing = false;
        if (!tile || !touch) return;
        // Màn hình cảm ứng: chạm lần đầu chỉ xem, chạm lần nữa vào đúng ô đó mới mở trang mã.
        if (picked === tile && tile.hasAttribute("href")) return;
        event.preventDefault();
        show(tile, event.clientX, event.clientY, tile.hasAttribute("href") ? "Chạm lần nữa để mở trang mã." : "");
      });
      frame.addEventListener("focusin", function (event) {
        var tile = event.target.closest ? event.target.closest(".bdn-o") : null;
        if (!tile || pressing) return;
        var box = tile.getBoundingClientRect();
        show(tile, box.left + box.width / 2, box.bottom - 10);
      });
      frame.addEventListener("focusout", function () {
        if (!touch) hide();
      });
      document.addEventListener("click", function (event) {
        if (frame.isConnected && !frame.contains(event.target)) hide();
      });
      document.addEventListener("keydown", function (event) {
        if (frame.isConnected && event.key === "Escape") hide();
      });
    }

    // Đổi sàn tại chỗ. Lỗi gì cũng quay về cách cũ: mở link của chip (tải lại trang).
    var url = section.getAttribute("data-bdn-json");
    Array.prototype.forEach.call(section.querySelectorAll("[data-bdn-san]"), function (chip) {
      chip.addEventListener("click", function (event) {
        if (!window.fetch || !window.DOMParser || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        var choice = chip.getAttribute("data-bdn-san");
        section.setAttribute("aria-busy", "true");
        fetch(url + "?san=" + encodeURIComponent(choice), { credentials: "same-origin", headers: { Accept: "application/json" } })
          .then(function (response) {
            if (!response.ok) throw new Error("HTTP " + response.status);
            return response.json();
          })
          .then(function (data) {
            var parsed = new DOMParser().parseFromString(data.html || "", "text/html");
            var fresh = parsed.querySelector("[data-bdn]");
            if (!fresh) throw new Error("trống");
            fresh = document.importNode(fresh, true);
            section.parentNode.replaceChild(fresh, section);
            if (window.history && history.replaceState) history.replaceState(null, "", chip.getAttribute("href"));
            setupHeat(fresh);
            var current = fresh.querySelector('[data-bdn-san="' + choice + '"]');
            if (current) current.focus();
          })
          .catch(function () {
            window.location.href = chip.href;
          });
      });
    });
  }

  // --- Biểu đồ 30 phiên trong thẻ chỉ số ---

  function setupChart(box) {
    var days = (box.getAttribute("data-ngay") || "").split("|");
    var closes = (box.getAttribute("data-gia") || "").split("|").map(parseFloat);
    var before = parseFloat(box.getAttribute("data-truoc"));
    var line = box.querySelector("polyline");
    var svg = box.querySelector("svg");
    if (!line || !svg || days.length !== closes.length || closes.length < 2) return;
    var height = svg.viewBox.baseVal.height || 60;
    var ys = (line.getAttribute("points") || "").split(" ").map(function (pair) {
      return parseFloat(pair.split(",")[1]) / height;
    });
    var name = box.getAttribute("data-ten") || "";
    var mark = document.createElement("span");
    var dot = document.createElement("span");
    var tip = document.createElement("p");
    mark.className = "cs-moc";
    dot.className = "cs-cham";
    tip.className = "cs-tip";
    tip.setAttribute("aria-live", "polite");
    mark.hidden = dot.hidden = tip.hidden = true;
    box.appendChild(mark);
    box.appendChild(dot);
    box.appendChild(tip);
    box.tabIndex = 0;
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", name + ": " + closes.length + " phiên gần nhất. Phím mũi tên trái, phải để xem từng phiên.");
    var at = -1;
    var count = closes.length;

    function show(index) {
      at = Math.max(0, Math.min(count - 1, index));
      var x = at / (count - 1);
      mark.style.setProperty("--x", x);
      dot.style.setProperty("--x", x);
      dot.style.setProperty("--y", ys[at] || 0);
      var previous = at ? closes[at - 1] : before;
      var lines = [number(closes[at])];
      if (previous > 0) {
        var diff = closes[at] - previous;
        lines.push((diff > 0 ? "▲ " : diff < 0 ? "▼ " : "") + signed(diff) + " (" + signed(diff / previous * 100) + "%) so với phiên trước");
      }
      lines.push("Đóng cửa phiên " + days[at]);
      fill(tip, lines);
      mark.hidden = dot.hidden = tip.hidden = false;
    }

    function hide() {
      at = -1;
      mark.hidden = dot.hidden = tip.hidden = true;
    }

    function fromPointer(event) {
      var rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      show(Math.round((event.clientX - rect.left) / rect.width * (count - 1)));
    }

    box.addEventListener("pointermove", fromPointer);
    box.addEventListener("pointerdown", fromPointer);
    box.addEventListener("pointerleave", function (event) {
      if (event.pointerType === "mouse" && document.activeElement !== box) hide();
    });
    box.addEventListener("focus", function () {
      if (at < 0) show(count - 1);
    });
    box.addEventListener("blur", hide);
    box.addEventListener("keydown", function (event) {
      var moves = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: count - 1 };
      if (event.key === "Escape") {
        hide();
        return;
      }
      if (!(event.key in moves)) return;
      event.preventDefault();
      show(moves[event.key]);
    });
    document.addEventListener("pointerdown", function (event) {
      if (!box.contains(event.target)) hide();
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-bdn]"), setupHeat);
  Array.prototype.forEach.call(document.querySelectorAll("[data-cs-chart]"), setupChart);
})();
