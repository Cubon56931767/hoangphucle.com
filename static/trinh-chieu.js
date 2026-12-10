/* Trình chiếu bài phân tích (/phan-tich/<slug>/trinh-chieu). Đi cùng templates/trinh_chieu.html,
   trinh_chieu.py và frontend/styles/pages/trinh-chieu.css. Chỉ trang trình chiếu nạp file này.
   Không có file này (hay JS bị tắt) thì các trang xếp dọc, đọc như một bài, link #3 vẫn tới đúng trang.

   Phím: mũi tên, PageUp/PageDown, Space chuyển trang; Home/End trang đầu, trang cuối; gõ số rồi Enter tới trang đó;
   F toàn màn hình; O xem tất cả trang; N ghi chú; P cửa sổ người trình bày; T đổi nền sáng tối; ? bảng phím tắt;
   Esc đóng bảng đang mở. Chuột: bấm nửa trái hay nửa phải. Điện thoại: vuốt ngang hay chạm hai nửa màn hình.
   Địa chỉ giữ số trang (#3), tải lại trang vẫn đứng nguyên chỗ cũ. */
(function () {
  "use strict";

  var root = document.documentElement;

  // Báo một lần cho máy chủ là trang đã chạy JavaScript, để lượt xem này được đếm là người thật (loc_bot.py).
  // Trang trình chiếu không dùng khung chung nên không có nhịp báo "đang xem" của site.js.
  var script = document.currentScript;
  var mark = script && script.dataset ? script.dataset.ma || "" : "";
  if (window.fetch) {
    fetch("/hien-dien.json?o=" + encodeURIComponent(window.location.pathname) + (mark ? "&m=" + encodeURIComponent(mark) : ""), {
      cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" }
    }).catch(function () {
      // Mất mạng thì thôi, lượt này không được đếm.
    });
  }
  // Giao diện riêng của trang chiếu (nút T). Chưa chọn thì theo giao diện chung của trang web (site.js).
  var THEME_KEY = "trinh-chieu-giao-dien";
  var SITE_THEME_KEY = "giao-dien";
  var ACCENT_KEY = "mau-nhan";
  var ACCENTS = ["indigo", "emerald", "cyan", "amber", "rose"];

  function recall(key) {
    try {
      return localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function remember(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch (error) {
      // Trình duyệt chặn lưu thì chỉ là không nhớ được lựa chọn.
    }
  }

  var systemLight = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

  function themeMode() {
    var own = recall(THEME_KEY);
    if (own === "light" || own === "dark") return own;
    var site = recall(SITE_THEME_KEY);
    // Khách mới của trang web thấy giao diện tối trước (như site.js).
    return site === "light" || site === "auto" ? site : "dark";
  }

  function applyTheme() {
    var mode = themeMode();
    var light = mode === "light" || (mode === "auto" && !!systemLight && systemLight.matches);
    if (light) root.setAttribute("data-theme", "light");
    else root.removeAttribute("data-theme");
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", light ? "#e6e6ea" : "#000000");
  }

  // Chạy ngay trong <head>, trước khi trang hiện ra: đúng màu từ đầu, không chớp.
  applyTheme();
  var accent = recall(ACCENT_KEY);
  if (ACCENTS.indexOf(accent) !== -1) root.setAttribute("data-accent", accent);
  root.classList.add("tc-js");
  var presenter = /[?&]nguoi-trinh-bay=/.test(window.location.search);
  if (presenter) root.classList.add("tc-nguoi-trinh-bay");

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();

  function start() {
    var stage = document.querySelector(".tc-san");
    var slides = Array.prototype.slice.call(document.querySelectorAll("[data-tc-trang]"));
    if (!stage || !slides.length) return;
    var total = slides.length;
    var current = 0;
    var overview = false;
    var bar = document.querySelector("[data-tc-thanh]");
    var counter = document.querySelector("[data-tc-dem]");
    var progressBox = document.querySelector("[data-tc-tien-do-khung]");
    var progress = document.querySelector("[data-tc-tien-do]");
    var notesPanel = document.querySelector("[data-tc-ghi-chu]");
    var notesBody = document.querySelector("[data-tc-ghi-chu-noi-dung]");
    var notesNumber = document.querySelector("[data-tc-ghi-chu-so]");
    var nextLine = document.querySelector("[data-tc-ke]");
    var nextName = document.querySelector("[data-tc-ke-ten]");
    var help = document.querySelector("[data-tc-phim]");
    var phone = window.matchMedia("(max-width: 40rem) and (orientation: portrait)");
    var channel = null;
    try {
      channel = window.BroadcastChannel ? new BroadcastChannel("trinh-chieu:" + (document.body.getAttribute("data-tc-kenh") || "")) : null;
    } catch (error) {
      channel = null;
    }

    function button(name) {
      return bar ? bar.querySelector('[data-tc-lenh="' + name + '"]') : null;
    }

    if (bar) bar.hidden = false;
    if (progressBox) progressBox.hidden = false;
    var fullscreenButton = button("toan-man-hinh");
    if (fullscreenButton && !(root.requestFullscreen || root.webkitRequestFullscreen)) fullscreenButton.hidden = true;
    var presenterButton = button("nguoi-trinh-bay");
    if (presenterButton && (!channel || presenter)) presenterButton.hidden = true;

    // --- Chữ vừa trang: trang nào tràn thì thu nhỏ cả trang (chữ, bảng, biểu đồ) cho tới khi vừa ---

    // Tràn là khi có chữ lấn ra ngoài vùng nội dung, kể cả lấn vào lề trong của trang (scrollHeight không thấy phần đó).
    function overflowing(box) {
      if (box.scrollHeight > box.clientHeight + 1 || box.scrollWidth > box.clientWidth + 1) return true;
      var style = window.getComputedStyle(box);
      var edge = box.getBoundingClientRect();
      var last = box.lastElementChild;
      if (last && last.getBoundingClientRect().bottom > edge.bottom - parseFloat(style.paddingBottom) + 1) return true;
      var parts = box.querySelectorAll(".tc-than, .tc-dan");
      for (var index = 0; index < parts.length; index++) {
        if (parts[index].scrollWidth > parts[index].clientWidth + 1) return true;
      }
      return false;
    }

    // Tìm giá trị lớn nhất trong [low, 1] của một biến CSS mà trang không tràn (chia đôi 8 lần).
    function largest(element, name, box, low) {
      var high = 1;
      element.style.setProperty(name, "1");
      if (!overflowing(box)) return;
      for (var step = 0; step < 8; step++) {
        var middle = (low + high) / 2;
        element.style.setProperty(name, middle.toFixed(3));
        if (overflowing(box)) high = middle;
        else low = middle;
      }
      element.style.setProperty(name, low.toFixed(3));
    }

    function fit(slide) {
      var box = slide.querySelector("[data-tc-trong]");
      if (!box) return;
      box.style.removeProperty("--tc-fit");
      // Bảng: chọn cỡ chữ bảng lớn nhất còn vừa trang trước, chỉ khi nhỏ hết mức vẫn tràn mới thu cả trang.
      var table = slide.querySelector(".tc-than-bang");
      if (table) {
        table.style.removeProperty("--tc-bang");
        if (!phone.matches) largest(table, "--tc-bang", box, 0.6);
      }
      if (phone.matches || !overflowing(box)) return;
      var figure = /tc-trang-(bang|bieu-do|hinh|ma)\b/.test(slide.className);
      largest(box, "--tc-fit", box, figure ? 0.4 : 0.55);
    }

    function fitAll() {
      if (overview) return;
      slides.forEach(fit);
    }

    // --- Chuyển trang ---

    // Tên một trang cho dòng "Trang kế": tiêu đề trang, không có thì dòng nhỏ phía trên, rồi chú thích hình.
    function titleOf(slide) {
      var names = ["h1", "h2", ".tc-kicker", "figcaption"];
      for (var index = 0; slide && index < names.length; index++) {
        var heading = slide.querySelector(names[index]);
        if (heading) return heading.textContent.replace(/\s+/g, " ").trim();
      }
      return "";
    }

    function showNotes() {
      if (!notesBody) return;
      var source = slides[current].querySelector("[data-tc-ghi-chu-trang] .tc-ghi-chu-chu");
      while (notesBody.firstChild) notesBody.removeChild(notesBody.firstChild);
      if (source) {
        Array.prototype.forEach.call(source.childNodes, function (node) {
          notesBody.appendChild(node.cloneNode(true));
        });
      }
      if (notesNumber) notesNumber.textContent = "· " + (current + 1) + " / " + total;
      if (nextLine && nextName) {
        var following = slides[current + 1];
        nextLine.hidden = !following;
        nextName.textContent = following ? (current + 2) + ". " + titleOf(following) : "";
      }
      notesBody.scrollTop = 0;
    }

    function go(index, quiet) {
      if (isNaN(index)) return;
      index = Math.max(0, Math.min(total - 1, index));
      slides.forEach(function (slide) {
        slide.classList.remove("is-hien", "is-ke");
      });
      current = index;
      slides[current].classList.add("is-hien");
      if (presenter && slides[current + 1]) slides[current + 1].classList.add("is-ke");
      if (counter) counter.textContent = (current + 1) + " / " + total;
      if (progress) progress.style.transform = "scaleX(" + ((current + 1) / total) + ")";
      if (progressBox) progressBox.setAttribute("aria-valuenow", String(current + 1));
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, "", window.location.pathname + window.location.search + "#" + (current + 1));
      }
      showNotes();
      var box = slides[current].querySelector("[data-tc-trong]");
      if (box && phone.matches) box.scrollTop = 0;
      if (overview) {
        slides[current].focus({ preventScroll: true });
        slides[current].scrollIntoView({ block: "nearest" });
      }
      if (channel && !quiet) channel.postMessage({ trang: current + 1 });
    }

    function next() {
      go(current + 1);
    }

    function previous() {
      go(current - 1);
    }

    function fromHash() {
      var hash = window.location.hash.slice(1);
      try {
        hash = decodeURIComponent(hash);
      } catch (error) {
        return null;
      }
      if (/^\d+$/.test(hash)) return parseInt(hash, 10) - 1;
      var target = hash ? document.getElementById(hash) : null;
      var slide = target && target.closest ? target.closest("[data-tc-trang]") : null;
      return slide ? slides.indexOf(slide) : null;
    }

    // --- Các bảng: tất cả trang, ghi chú, phím tắt, toàn màn hình, sáng tối ---

    function press(name, on) {
      var target = button(name);
      if (target) target.setAttribute("aria-pressed", on ? "true" : "false");
    }

    function setOverview(on) {
      overview = on;
      root.classList.toggle("tc-tong-quan", on);
      press("tong-quan", on);
      slides.forEach(function (slide) {
        if (on) slide.setAttribute("tabindex", "0");
        else slide.removeAttribute("tabindex");
      });
      if (on) {
        slides[current].focus({ preventScroll: true });
        slides[current].scrollIntoView({ block: "center" });
      } else {
        stage.scrollTop = 0;
        fitAll();
      }
    }

    function setNotes(on) {
      if (!notesPanel || presenter) return;
      notesPanel.hidden = !on;
      root.classList.toggle("tc-co-ghi-chu", on);
      press("ghi-chu", on);
    }

    var helpReturn = null;

    function setHelp(on) {
      if (!help) return;
      help.hidden = !on;
      press("phim", on);
      if (on) {
        helpReturn = document.activeElement;
        var close = help.querySelector("[data-tc-lenh]");
        if (close) close.focus();
      } else if (helpReturn && helpReturn.focus) {
        helpReturn.focus();
      }
    }

    function fullscreenElement() {
      return document.fullscreenElement || document.webkitFullscreenElement || null;
    }

    function toggleFullscreen() {
      if (fullscreenElement()) {
        var leave = document.exitFullscreen || document.webkitExitFullscreen;
        if (leave) leave.call(document);
        return;
      }
      var enter = root.requestFullscreen || root.webkitRequestFullscreen;
      if (!enter) return;
      var result = enter.call(root);
      if (result && result.catch) result.catch(function () {});
    }

    ["fullscreenchange", "webkitfullscreenchange"].forEach(function (name) {
      document.addEventListener(name, function () {
        press("toan-man-hinh", !!fullscreenElement());
      });
    });

    function toggleTheme() {
      remember(THEME_KEY, root.getAttribute("data-theme") === "light" ? "dark" : "light");
      applyTheme();
      if (channel) channel.postMessage({ giaoDien: true });
    }

    function openPresenter() {
      if (presenter || !channel) return;
      var address = window.location.pathname + "?nguoi-trinh-bay=1#" + (current + 1);
      var opened = window.open(address, "trinh-chieu-nguoi-trinh-bay", "popup,width=1280,height=760");
      // Trình duyệt chặn cửa sổ mới thì mở ghi chú ngay trong cửa sổ này.
      if (!opened) setNotes(true);
    }

    var commands = {
      truoc: previous,
      sau: next,
      "tong-quan": function () { setOverview(!overview); },
      "ghi-chu": function () { setNotes(notesPanel.hidden); },
      "nguoi-trinh-bay": openPresenter,
      "toan-man-hinh": toggleFullscreen,
      "giao-dien": toggleTheme,
      phim: function () { setHelp(help.hidden); },
    };

    document.addEventListener("click", function (event) {
      var target = event.target.closest ? event.target.closest("[data-tc-lenh]") : null;
      if (!target) return;
      var command = commands[target.getAttribute("data-tc-lenh")];
      if (command) {
        event.preventDefault();
        command();
      }
    });

    // --- Phím ---

    var typed = "";

    document.addEventListener("keydown", function (event) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      var target = event.target || {};
      if (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || "")) return;
      var key = event.key;
      if (/^[0-9]$/.test(key)) {
        typed = (typed + key).slice(-4);
        return;
      }
      if (key === "Enter" && typed) {
        event.preventDefault();
        go(parseInt(typed, 10) - 1);
        typed = "";
        if (overview) setOverview(false);
        return;
      }
      typed = "";
      var onControl = /^(BUTTON|A|SUMMARY)$/.test(target.tagName || "");
      var columns = 1;
      if (overview && slides.length > 1) {
        var top = slides[0].offsetTop;
        columns = slides.filter(function (slide) { return slide.offsetTop === top; }).length || 1;
      }
      var handled = true;
      switch (key) {
        case "ArrowRight":
        case "PageDown":
          next();
          break;
        case "ArrowDown":
          go(current + columns);
          break;
        case "ArrowLeft":
        case "PageUp":
          previous();
          break;
        case "ArrowUp":
          go(current - columns);
          break;
        case " ":
        case "Spacebar":
          if (onControl) return;
          if (event.shiftKey) previous();
          else next();
          break;
        case "Enter":
          if (!overview) return;
          if (target.hasAttribute && target.hasAttribute("data-tc-trang")) go(slides.indexOf(target));
          setOverview(false);
          break;
        case "Home":
          go(0);
          break;
        case "End":
          go(total - 1);
          break;
        case "f":
        case "F":
          toggleFullscreen();
          break;
        case "o":
        case "O":
          setOverview(!overview);
          break;
        case "n":
        case "N":
          if (notesPanel) setNotes(notesPanel.hidden);
          break;
        case "p":
        case "P":
          openPresenter();
          break;
        case "t":
        case "T":
          toggleTheme();
          break;
        case "?":
          setHelp(help.hidden);
          break;
        case "Escape":
          if (help && !help.hidden) setHelp(false);
          else if (overview) setOverview(false);
          else if (notesPanel && !notesPanel.hidden) setNotes(false);
          else handled = false;
          break;
        default:
          handled = false;
      }
      if (handled) event.preventDefault();
    });

    // --- Chuột và cảm ứng: bấm nửa trái lùi, nửa phải tới; vuốt ngang ---

    var touch = null;
    var swiped = 0;

    stage.addEventListener("click", function (event) {
      var slide = event.target.closest ? event.target.closest("[data-tc-trang]") : null;
      if (overview) {
        if (slide) go(slides.indexOf(slide));
        setOverview(false);
        return;
      }
      if (Date.now() - swiped < 500) return;
      if (event.target.closest && event.target.closest("a, button, summary, input, select, textarea, label")) return;
      var selected = window.getSelection ? String(window.getSelection()) : "";
      if (selected) return;
      var box = stage.getBoundingClientRect();
      if (event.clientX < box.left + box.width / 2) previous();
      else next();
    });

    stage.addEventListener("touchstart", function (event) {
      // Vuốt trong bảng đang cuộn ngang được (điện thoại) là cuộn bảng, không phải chuyển trang.
      var table = event.target.closest ? event.target.closest(".bang-cuon") : null;
      var scrolling = table && table.scrollWidth > table.clientWidth + 1;
      touch = event.touches.length === 1 && !scrolling
        ? { x: event.touches[0].clientX, y: event.touches[0].clientY, at: Date.now() } : null;
    }, { passive: true });

    stage.addEventListener("touchend", function (event) {
      if (!touch || overview) return;
      var point = event.changedTouches[0];
      var dx = point.clientX - touch.x;
      var dy = point.clientY - touch.y;
      if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5 && Date.now() - touch.at < 900) {
        swiped = Date.now();
        if (dx < 0) next();
        else previous();
      }
      touch = null;
    }, { passive: true });

    // Thanh điều khiển và con trỏ chuột tự ẩn khi không đụng tới vài giây (đỡ rối mắt lúc chiếu).
    var idle = null;

    function wake() {
      if (bar) bar.classList.remove("tc-an");
      root.classList.remove("tc-yen");
      window.clearTimeout(idle);
      idle = window.setTimeout(function () {
        if (bar) bar.classList.add("tc-an");
        root.classList.add("tc-yen");
      }, 2600);
    }

    document.addEventListener("mousemove", wake);
    document.addEventListener("touchstart", wake, { passive: true });
    document.addEventListener("keydown", wake);

    // --- Đồng bộ với cửa sổ người trình bày, và giữ chỗ khi địa chỉ đổi ---

    if (channel) {
      channel.onmessage = function (event) {
        var data = event.data || {};
        if (data.trang) go(data.trang - 1, true);
        if (data.giaoDien) applyTheme();
        if (data.hoi && !presenter) channel.postMessage({ trang: current + 1 });
      };
    }

    window.addEventListener("storage", function (event) {
      if (event.key === THEME_KEY || event.key === SITE_THEME_KEY) applyTheme();
    });
    if (systemLight && systemLight.addEventListener) systemLight.addEventListener("change", applyTheme);

    window.addEventListener("hashchange", function () {
      var index = fromHash();
      if (index !== null && index !== current) go(index);
    });

    var resizing = null;
    window.addEventListener("resize", function () {
      window.clearTimeout(resizing);
      resizing = window.setTimeout(fitAll, 150);
    });
    if (phone.addEventListener) phone.addEventListener("change", fitAll);

    if (presenter) {
      if (notesPanel) notesPanel.hidden = false;
      var clock = document.querySelector("[data-tc-dong-ho]");
      var shown = document.querySelector("[data-tc-gio]");
      var began = Date.now();
      if (clock && shown) {
        clock.hidden = false;
        clock.addEventListener("click", function () { began = Date.now(); });
        window.setInterval(function () {
          var seconds = Math.floor((Date.now() - began) / 1000);
          var rest = seconds % 60;
          shown.textContent = Math.floor(seconds / 60) + ":" + (rest < 10 ? "0" : "") + rest;
        }, 1000);
      }
    }

    var first = fromHash();
    go(first === null ? 0 : first, true);
    stage.setAttribute("data-tc-san-sang", "");
    fitAll();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitAll);
    window.addEventListener("load", fitAll);
    if (presenter && channel) channel.postMessage({ hoi: true });
    wake();
  }
})();
