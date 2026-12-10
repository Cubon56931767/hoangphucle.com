(function () {
  var TIME_ZONE = "Asia/Ho_Chi_Minh";
  var READER_KEY = "che-do-doc";
  var SOUND_KEY = "am-thanh";
  var ACCENT_KEY = "mau-nhan";
  var FONTSIZE_KEY = "co-chu";
  var MOTION_KEY = "giam-chuyen-dong";
  var ACCENTS = ["indigo", "emerald", "cyan", "amber", "rose"];
  var FONTSIZES = ["sm", "md", "lg"];

  // localStorage có thể bị chặn (cửa sổ ẩn danh, trình duyệt khoá). Khi đó chỉ là không nhớ được.
  function remember(key, value) {
    try {
      if (value) localStorage.setItem(key, value);
      else localStorage.removeItem(key);
    } catch (error) {
      // Không lưu được thì thôi.
    }
  }

  function recall(key) {
    try {
      return localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  // Báo cho CSS biết trang có JavaScript, trước khi trang hiện ra. Máy tính lãi kép dựa vào đây để hiện sẵn ô nhập.
  document.documentElement.classList.add("co-js");
  // Giao diện sáng "Studio" (bản A, chủ trang chọn ngày 16/11/2026). Đặt trước khi vẽ để không nháy.
  document.documentElement.dataset.sang = "a";
  // Giao diện tối "Studio Đêm" (data-dem, CSS tự tạo từ bản sáng ở frontend/dem.mjs), từ 17/11/2026.
  // Nền Terminal cũ nằm ở trang Lưu trữ giao diện: khách chọn bản lưu trữ thì base.html gắn data-luu-tru vào thẻ
  // script này, và Studio Đêm không bật (CSS cũ không có lớp đó).
  var archived = document.currentScript && document.currentScript.dataset.luuTru;
  if (!archived) document.documentElement.dataset.dem = "a";

  // Chế độ đọc và tuỳ chỉnh hiển thị: chạy ngay trong <head> để không chớp giao diện khi tải trang.
  if (recall(READER_KEY) === "1") document.documentElement.classList.add("reader");
  var savedAccent = recall(ACCENT_KEY);
  if (ACCENTS.indexOf(savedAccent) !== -1) document.documentElement.dataset.accent = savedAccent;
  var savedFontSize = recall(FONTSIZE_KEY);
  if (FONTSIZES.indexOf(savedFontSize) !== -1) document.documentElement.dataset.fontSize = savedFontSize;
  if (recall(MOTION_KEY) === "1") document.documentElement.dataset.motion = "reduce";
  // Bảng giá chạy dưới thanh menu: khách đã bấm ẩn thì ẩn từ trước khi trang hiện, không giật (frontend/src/bang-chay.ts).
  if (recall("an-bang-chay") === "1") document.documentElement.dataset.bangChay = "an";

  // Giao diện: tự động theo máy (mặc định cho khách mới), tối (Terminal), hoặc sáng (Studio).
  // Đặt ngay trong <head> để trang hiện ra là đã đúng màu, không chớp.
  var THEME_KEY = "giao-dien";
  var THEME_MODES = ["dark", "light", "auto"];
  var systemLight = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

  function themeMode() {
    var saved = recall(THEME_KEY);
    // Khách mới (chưa chọn gì) thấy giao diện tối trước, theo ý chủ trang ngày 03/11/2026.
    return THEME_MODES.indexOf(saved) === -1 ? "dark" : saved;
  }

  function applyTheme(mode) {
    var light = mode === "light" || (mode === "auto" && systemLight && systemLight.matches);
    if (light) document.documentElement.dataset.theme = "light";
    else delete document.documentElement.dataset.theme;
    document.documentElement.dataset.themeMode = mode;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", light ? "#fbfaf7" : document.documentElement.dataset.dem ? "#0b0b10" : "#050805");
    return light;
  }

  applyTheme(themeMode());
  if (systemLight && systemLight.addEventListener) {
    // Chế độ tự động: máy đổi sáng tối (ví dụ lúc chiều tối) thì trang đổi theo ngay.
    systemLight.addEventListener("change", function () {
      if (themeMode() === "auto") applyTheme("auto");
    });
  }

  function setTheme(mode) {
    // Lưu cả "auto": khi không lưu gì thì khách được xem giao diện tối, nên chế độ tự động phải ghi rõ ra.
    remember(THEME_KEY, mode);
    applyTheme(mode);
    var button = document.querySelector("[data-theme-toggle]");
    if (!button) return;
    var icons = { dark: "☾", light: "☀", auto: "◐" };
    var label = button.dataset["label" + mode.charAt(0).toUpperCase() + mode.slice(1)];
    button.querySelector("[data-theme-icon]").textContent = icons[mode];
    button.querySelector("[data-theme-label]").textContent = label;
    button.title = (button.dataset.titlePrefix || "") + label + (button.dataset.titleSuffix || "");
    button.setAttribute("aria-label", button.title);
    document.dispatchEvent(new Event("theme-changed"));
  }

  // Nút ở thanh trên cùng chỉ đổi qua lại giữa tối và sáng, nên lần bấm nào cũng thấy đổi.
  // Chế độ "tự động theo máy" chọn trong hộp Tuỳ chỉnh hiển thị: để nó trong vòng bấm thì có một lần bấm
  // trông như không có tác dụng (tự động lúc đó trùng màu với giao diện đang hiện).
  // Giao diện vừa được bấm chọn mà hiệu ứng chưa đổi xong. Máy chậm thì lần bấm sau có thể tới trước
  // khi hiệu ứng của lần trước kịp đổi màu, nên mọi lần đổi đều lấy lựa chọn mới nhất này.
  var requestedTheme = "";

  function nextTheme() {
    var event = arguments[0];
    var showing = requestedTheme || (document.documentElement.dataset.theme === "light" ? "light" : "dark");
    var targetMode = showing === "light" ? "dark" : "light";
    requestedTheme = targetMode;
    var reduce = (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) ||
      document.documentElement.dataset.motion === "reduce";
    // Hiệu ứng vòng tròn của lần bấm trước chưa xong mà bấm tiếp thì đổi ngay, không chồng hiệu ứng mới lên.
    var busy = document.documentElement.classList.contains("vt-theme-circle");
    if (document.startViewTransition && !reduce && !busy && event && typeof event.clientX === "number") {
      var x = event.clientX;
      var y = event.clientY;
      var endRadius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
      document.documentElement.classList.add("vt-theme-circle");
      var vt = document.startViewTransition(function () {
        setTheme(requestedTheme || targetMode);
      });
      vt.ready.then(function () {
        document.documentElement.animate(
          { clipPath: ["circle(0px at " + x + "px " + y + "px)", "circle(" + endRadius + "px at " + x + "px " + y + "px)"] },
          { duration: 360, easing: "cubic-bezier(0.16, 1, 0.3, 1)", pseudoElement: "::view-transition-new(root)" }
        );
      }).catch(function () {});
      vt.finished.then(function () {
        document.documentElement.classList.remove("vt-theme-circle");
        requestedTheme = "";
      }).catch(function () {
        document.documentElement.classList.remove("vt-theme-circle");
        requestedTheme = "";
      });
      // Hiệu ứng chỉ dài 0,36 giây. Máy chậm hay tab bị tạm dừng làm nó kẹt thì bỏ hiệu ứng,
      // vì trong lúc hiệu ứng chạy trình duyệt phủ một lớp ảnh chụp lên trang.
      setTimeout(function () {
        if (document.documentElement.classList.contains("vt-theme-circle") && vt.skipTransition) vt.skipTransition();
      }, 1000);
      return;
    }
    setTheme(targetMode);
    // Còn hiệu ứng đang chờ đổi màu thì giữ lựa chọn này cho nó, không thì không còn gì phải nhớ.
    if (!busy) requestedTheme = "";
  }

  // Chuyển trang mượt (@view-transition trong CSS): tab đang ẩn thì trình duyệt bỏ qua hiệu ứng,
  // và báo lỗi "Transition was skipped" nếu không ai bắt. Bỏ qua là bình thường, nên bắt lại cho console sạch.
  ["pagereveal", "pageswap"].forEach(function (name) {
    window.addEventListener(name, function (event) {
      var transition = event.viewTransition;
      if (!transition) return;
      [transition.ready, transition.finished, transition.updateCallbackDone].forEach(function (step) {
        if (step) step.catch(function () {});
      });
    });
  });

  function setupTheme() {
    var button = document.querySelector("[data-theme-toggle]");
    if (!button) return;
    setTheme(themeMode());
    button.hidden = false;
    button.addEventListener("click", nextTheme);
  }

  function setReader(on) {
    document.documentElement.classList.toggle("reader", on);
    remember(READER_KEY, on ? "1" : "");
    var button = document.querySelector("[data-reader-toggle]");
    if (button) {
      button.setAttribute("aria-pressed", on ? "true" : "false");
      button.textContent = on ? "Tắt chế độ đọc" : "Chế độ đọc";
    }
  }

  function setupReader() {
    var button = document.querySelector("[data-reader-toggle]");
    if (!button) return;
    setReader(document.documentElement.classList.contains("reader"));
    button.hidden = false;
    button.addEventListener("click", function () {
      setReader(!document.documentElement.classList.contains("reader"));
    });
  }

  // Âm thanh gõ phím trong cửa sổ dòng lệnh. Mặc định tắt. Tự tạo tiếng bằng Web Audio, không tải file nào.
  var audio = null;

  function soundOn() {
    return recall(SOUND_KEY) === "1";
  }

  function beep(kind) {
    if (!soundOn()) return;
    var Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    try {
      audio = audio || new Context();
      var now = audio.currentTime;
      var tone = audio.createOscillator();
      var gain = audio.createGain();
      // Phím gõ: tiếng tách ngắn, cao thấp ngẫu nhiên một chút cho đỡ máy móc.
      var settings = {
        key: { type: "square", freq: 1800 + Math.random() * 600, length: 0.025, volume: 0.025 },
        enter: { type: "triangle", freq: 660, length: 0.09, volume: 0.06 },
        error: { type: "sawtooth", freq: 140, length: 0.18, volume: 0.05 }
      }[kind];
      tone.type = settings.type;
      tone.frequency.setValueAtTime(settings.freq, now);
      if (kind === "enter") tone.frequency.exponentialRampToValueAtTime(990, now + settings.length);
      gain.gain.setValueAtTime(settings.volume, now);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + settings.length);
      tone.connect(gain);
      gain.connect(audio.destination);
      tone.start(now);
      tone.stop(now + settings.length + 0.02);
    } catch (error) {
      // Trình duyệt không phát được thì thôi, cửa sổ vẫn chạy.
    }
  }

  // Trang Thị trường: số tự nhảy mà không tải lại trang. Trình duyệt hỏi chính máy chủ này (không hỏi nguồn
  // bên ngoài) 15 đến 30 giây một lần, rồi chỉ thay chữ ở ô đã đổi. Tab đang ẩn thì tạm dừng.
  var STATES = /^board-(up|down|ref|ceil|floor|flat)$/;

  function priceNumber(text) {
    var cleaned = String(text).replace(/\./g, "").replace(",", ".").replace(/[^0-9.+-]/g, "");
    var value = parseFloat(cleaned);
    return isNaN(value) ? null : value;
  }

  function flash(cell, before, after) {
    var oldValue = priceNumber(before);
    var newValue = priceNumber(after);
    var kind = oldValue === null || newValue === null || newValue === oldValue ? "tick" : newValue > oldValue ? "tick-up" : "tick-down";
    cell.classList.remove("tick", "tick-up", "tick-down");
    void cell.offsetWidth; // Đọc lại kích thước để trình duyệt chạy lại hiệu ứng từ đầu.
    cell.classList.add(kind);
  }

  function setState(element, state) {
    Array.prototype.slice.call(element.classList).forEach(function (name) {
      if (STATES.test(name)) element.classList.remove(name);
    });
    element.classList.add("board-" + state);
  }

  function setupLiveBoard() {
    var box = document.querySelector("[data-board-live]");
    if (!box) return;
    var status = box.querySelector("[data-live-status]");
    var url = box.dataset.boardLive;
    var shape = box.dataset.shape;
    var every = Math.max(10, parseInt(box.dataset.refresh, 10) || 30);
    var failures = 0;
    var timer = null;
    var clock = new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit", second: "2-digit" });

    function say(text) {
      if (status) status.textContent = text;
    }

    function schedule(seconds) {
      clearTimeout(timer);
      timer = setTimeout(tick, seconds * 1000);
    }

    function apply(data) {
      // Một bảng vừa có số, hoặc rổ VN30 vừa đổi: thay chữ không đủ, tải lại cả trang.
      if (data.shape !== shape) {
        window.location.reload();
        return;
      }
      var changed = 0;
      document.querySelectorAll("[data-k]").forEach(function (cell) {
        var text = data.cells[cell.dataset.k];
        if (typeof text !== "string" || text === cell.textContent) return;
        var before = cell.textContent;
        cell.textContent = text;
        if (cell.dataset.k.indexOf("m:") !== 0 && !/:time$/.test(cell.dataset.k)) {
          flash(cell, before, text);
          changed += 1;
        }
      });
      document.querySelectorAll("[data-row]").forEach(function (row) {
        var state = data.states[row.dataset.row];
        if (state) setState(row, state);
      });
      every = Math.max(10, data.refresh || every);
      say("Số tự cập nhật mỗi " + every + " giây. Lần gần nhất " + clock.format(new Date()) +
        (changed ? ", " + changed + " ô vừa đổi." : ", chưa có gì đổi."));
    }

    function tick() {
      if (document.visibilityState !== "visible") return; // visibilitychange sẽ gọi lại.
      fetch(url, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          failures = 0;
          apply(data);
          schedule(every);
        })
        .catch(function () {
          failures += 1;
          // Lỗi liên tiếp thì chờ lâu dần, tối đa 5 phút, để không dồn yêu cầu vào máy chủ.
          var wait = Math.min(300, every * Math.pow(2, failures));
          say("Tạm mất kết nối với máy chủ. Thử lại sau " + wait + " giây.");
          schedule(wait);
        });
    }

    if (!window.fetch) {
      say("Trình duyệt này không tự cập nhật được. Bấm Tải lại để xem số mới.");
      return;
    }
    say("Số tự cập nhật mỗi " + every + " giây, không cần tải lại trang.");
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") schedule(1);
      else clearTimeout(timer);
    });
    schedule(every);
  }

  // Bảng tin ở trang chủ: tin bạn nhắn qua Telegram hiện lên trong vài giây, không cần tải lại trang.
  // Mọi chữ đi qua textContent, nên tin nhắn không thể thành HTML.
  function setupBoardNews() {
    var box = document.querySelector("[data-board-news]");
    if (!box || !window.fetch) return;
    var list = box.querySelector("[data-board-list]");
    var url = box.dataset.boardNews;
    var last = "";
    var failures = 0;
    var timer = null;

    function render(items) {
      var signature = JSON.stringify(items);
      if (signature === last) return;
      var fresh = last !== "" && items.length && (!JSON.parse(last).length || items[0].id !== JSON.parse(last)[0].id);
      last = signature;
      list.textContent = "";
      items.forEach(function (item, index) {
        var row = document.createElement("li");
        if (fresh && index === 0) row.className = "board-news-new";
        var body = document.createElement("p");
        body.className = "entry-body";
        body.textContent = item.body;
        var meta = document.createElement("p");
        meta.className = "meta";
        meta.textContent = item.when + " · " + item.left;
        row.appendChild(body);
        row.appendChild(meta);
        list.appendChild(row);
      });
      box.hidden = !items.length;
    }

    function tick() {
      if (document.visibilityState !== "visible") return;
      fetch(url, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          failures = 0;
          render(Array.isArray(data.items) ? data.items : []);
          timer = setTimeout(tick, 5000);
        })
        .catch(function () {
          failures += 1;
          timer = setTimeout(tick, Math.min(300000, 5000 * Math.pow(2, failures)));
        });
    }

    // Lần hỏi đầu tiên chỉ vẽ lại tin máy chủ đã có sẵn, không nháy (vì last còn trống).
    document.addEventListener("visibilitychange", function () {
      clearTimeout(timer);
      if (document.visibilityState === "visible") timer = setTimeout(tick, 500);
    });
    timer = setTimeout(tick, 5000);
  }

  // Nút "Nghe bài này": chỉ khi khách bấm mới tạo trình phát chính thức của Spotify.
  // Khách không bấm thì trang không tải gì từ Spotify, nên Spotify không đặt được cookie.
  // Dùng một bộ nghe chung cho cả trang, vì cửa sổ dòng lệnh có thể chép lại dòng Đang nghe.
  function setupSpotifyPlayer() {
    document.querySelectorAll("[data-spotify-play]").forEach(function (button) {
      button.hidden = false;
    });
    document.addEventListener("click", function (event) {
      var close = event.target.closest && event.target.closest("[data-spotify-close]");
      if (close) {
        var opened = close.closest("[data-spotify-wrap]");
        opened.querySelector(".spotify-frame").remove();
        close.remove();
        opened.querySelector("[data-spotify-play]").hidden = false;
        opened.querySelector("[data-spotify-play]").focus();
        return;
      }
      var button = event.target.closest && event.target.closest("[data-spotify-play]");
      if (!button) return;
      var url = button.dataset.spotifyPlay;
      // Chỉ nhận trình phát của Spotify, đúng như CSP cho phép.
      if (url.indexOf("https://open.spotify.com/embed/track/") !== 0) return;
      var wrap = button.closest("[data-spotify-wrap]");
      var frame = document.createElement("iframe");
      frame.className = "spotify-frame";
      frame.src = url;
      frame.title = "Trình phát Spotify: " + (button.dataset.spotifyTitle || "bài đang nghe");
      frame.width = "100%";
      frame.height = "152";
      frame.setAttribute("allow", "autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture");
      frame.setAttribute("loading", "lazy");
      var shut = document.createElement("button");
      shut.type = "button";
      shut.className = "spotify-play-btn";
      shut.setAttribute("data-spotify-close", "");
      shut.textContent = "Đóng trình phát";
      button.hidden = true;
      wrap.appendChild(frame);
      wrap.appendChild(shut);
    });
  }

  // Ô Đang nghe: đổi bài là chữ đổi theo sau vài giây, không cần tải lại trang.
  // Trình duyệt chỉ hỏi máy chủ của trang, không gọi Spotify. Phần HTML do máy chủ dựng và đã escape.
  function setupListening() {
    var first = document.querySelector("[data-listening]");
    if (!first || !window.fetch) return;
    var url = first.dataset.listening;
    var failures = 0;
    var timer = null;

    function render(data) {
      var changed = false;
      // Cửa sổ dòng lệnh có thể chép lại dòng Đang nghe, nên tìm lại mọi ô mỗi lần.
      document.querySelectorAll("[data-listening]").forEach(function (box) {
        // Khách đang mở trình phát thì để yên, không cắt ngang bài họ đang nghe.
        if (box.dataset.listeningKey === data.key || box.querySelector(".spotify-frame")) return;
        box.dataset.listeningKey = data.key;
        box.innerHTML = data.html;
        box.querySelectorAll("[data-spotify-play]").forEach(function (button) {
          button.hidden = false;
        });
        box.classList.remove("listening-new");
        void box.offsetWidth;
        box.classList.add("listening-new");
        var body = box.closest(".term-body");
        if (body) body.classList.toggle("term-body-playing", data.playing);
        changed = true;
      });
      if (changed) document.dispatchEvent(new Event("listening-changed"));
    }

    function tick() {
      if (document.visibilityState !== "visible") return;
      fetch(url, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          failures = 0;
          render(data);
          timer = setTimeout(tick, 5000);
        })
        .catch(function () {
          failures += 1;
          timer = setTimeout(tick, Math.min(300000, 5000 * Math.pow(2, failures)));
        });
    }

    document.addEventListener("visibilitychange", function () {
      clearTimeout(timer);
      if (document.visibilityState === "visible") timer = setTimeout(tick, 500);
    });
    timer = setTimeout(tick, 5000);
  }

  // Sơ đồ trang ở chân trang: màn hình hẹp thì thu gọn từng nhóm, bấm tên nhóm để mở (như Apple.com).
  function setupDirectory() {
    var nav = document.querySelector("[data-directory]");
    if (!nav || !window.matchMedia("(max-width: 40rem)").matches) return;
    nav.querySelectorAll("details").forEach(function (group) {
      group.open = false;
    });
  }

  // Bảng lệnh Ctrl+K (học từ GitHub, Linear, Vercel) và phím tắt (học từ Gmail, YouTube).
  // Danh sách lấy từ /lenh.json một lần khi mở. Mọi chữ đi qua textContent, nên không thể thành HTML.
  function fold(text) {
    return String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
  }

  function typing(target) {
    return target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
  }

  function makeDialog(className, label) {
    var dialog = document.createElement("dialog");
    dialog.className = className;
    dialog.setAttribute("aria-label", label);
    // Bấm ra ngoài khung thì đóng.
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) dialog.close();
    });
    document.body.appendChild(dialog);
    return dialog;
  }

  function setupPalette() {
    var url = document.body.dataset.paletteUrl;
    if (!url || !window.fetch || typeof HTMLDialogElement === "undefined") return;
    var shortcuts = {};
    try {
      shortcuts = JSON.parse(document.body.dataset.shortcuts || "{}");
    } catch (error) {
      shortcuts = {};
    }
    var dialog = makeDialog("palette", "Tìm nhanh");
    var input = document.createElement("input");
    input.type = "search";
    input.className = "palette-input";
    input.placeholder = "Tìm trang, ghi chú, tài liệu...";
    input.setAttribute("aria-label", "Tìm nhanh");
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-controls", "palette-list");
    input.autocomplete = "off";
    var list = document.createElement("ul");
    list.className = "palette-list";
    list.id = "palette-list";
    list.setAttribute("role", "listbox");
    var foot = document.createElement("p");
    foot.className = "palette-foot";
    // Màn hình cảm ứng không có phím, nên chỉ cách đóng bảng.
    var touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    foot.textContent = touch ? "Chạm ra ngoài khung để đóng" : "↑↓ chọn · Enter mở · Esc đóng · ? xem phím tắt";
    dialog.append(input, list, foot);

    var items = [];
    var searchUrl = "/tim";
    var shown = [];
    var active = 0;
    var actions = [
      { title: "Đi dạo ngẫu nhiên một bài hoặc trang", hint: "phím g rồi r", kind: "Lệnh", url: "/ngau-nhien" },
      { title: "Đổi giao diện (tối, sáng)", hint: "phím t", kind: "Lệnh", run: function () { nextTheme(); } },
      { title: "Bật hoặc tắt chế độ đọc", hint: "tắt mưa và hiệu ứng", kind: "Lệnh", run: function () {
        setReader(!document.documentElement.classList.contains("reader"));
      } },
      { title: "Xem các phím tắt", hint: "phím ?", kind: "Lệnh", run: function () { openHelp(); } }
    ];

    function render() {
      var query = fold(input.value.trim());
      var words = query.split(/\s+/).filter(Boolean);
      shown = items.concat(actions).filter(function (item) {
        var hay = fold(item.title + " " + (item.hint || "") + " " + item.kind);
        return words.every(function (word) { return hay.indexOf(word) !== -1; });
      }).slice(0, 12);
      if (query) shown.push({ title: "Tìm \u201c" + input.value.trim() + "\u201d trong cả trang", hint: "Enter", kind: "Tìm",
        url: searchUrl + "?q=" + encodeURIComponent(input.value.trim()) });
      active = Math.min(active, Math.max(0, shown.length - 1));
      list.textContent = "";
      shown.forEach(function (item, index) {
        var row = document.createElement("li");
        row.id = "palette-item-" + index;
        row.setAttribute("role", "option");
        row.setAttribute("aria-selected", index === active ? "true" : "false");
        row.className = "palette-item" + (index === active ? " is-active" : "");
        var kind = document.createElement("span");
        kind.className = "palette-kind";
        kind.textContent = item.kind;
        var title = document.createElement("span");
        title.className = "palette-title";
        title.textContent = item.title;
        var hint = document.createElement("span");
        hint.className = "palette-hint";
        hint.textContent = item.hint || "";
        row.append(kind, title, hint);
        row.addEventListener("click", function () { choose(item); });
        row.addEventListener("mousemove", function () {
          if (active !== index) { active = index; render(); }
        });
        list.appendChild(row);
      });
      input.setAttribute("aria-activedescendant", shown.length ? "palette-item-" + active : "");
      var current = list.children[active];
      if (current && current.scrollIntoView) current.scrollIntoView({ block: "nearest" });
    }

    function choose(item) {
      if (!item) return;
      dialog.close();
      if (item.run) item.run();
      else window.location.href = item.url;
    }

    var loaded = false;
    function open() {
      if (dialog.open) return;
      input.value = "";
      active = 0;
      dialog.showModal();
      input.focus();
      render();
      if (loaded) return;
      loaded = true;
      fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (response) { return response.ok ? response.json() : { items: [] }; })
        .then(function (data) {
          items = Array.isArray(data.items) ? data.items : [];
          searchUrl = data.search || searchUrl;
          render();
        })
        .catch(function () { loaded = false; });
    }

    input.addEventListener("input", function () { active = 0; render(); });
    input.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!shown.length) return;
        active = (active + (event.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
        render();
      } else if (event.key === "Enter") {
        event.preventDefault();
        choose(shown[active]);
      }
    });

    // Bảng phím tắt.
    var help = makeDialog("palette shortcuts", "Phím tắt");
    var heading = document.createElement("p");
    heading.className = "palette-heading";
    heading.textContent = "Phím tắt";
    var table = document.createElement("dl");
    table.className = "shortcut-list";
    var rows = [["Ctrl K hoặc /", "Tìm nhanh"], ["t", "Đổi giao diện tối hoặc sáng (tự động theo máy: chọn trong nút ⚙)"], ["?", "Bảng này"]];
    // Phím ` mở dòng lệnh (static/terminal.js, chỉ có ở trang tiếng Việt).
    if (document.querySelector('script[src*="terminal.js"]')) rows.splice(2, 0, ["`", "Mở dòng lệnh (nút ›_ trên thanh trên cùng)"]);
    Object.keys(shortcuts).forEach(function (key) { rows.push(["g rồi " + key, shortcuts[key][1]]); });
    rows.forEach(function (row) {
      var term = document.createElement("dt");
      row[0].split(" ").forEach(function (part, index) {
        if (index) term.append(" ");
        if (part === "hoặc" || part === "rồi") term.append(part);
        else {
          var key = document.createElement("kbd");
          key.textContent = part;
          term.appendChild(key);
        }
      });
      var desc = document.createElement("dd");
      desc.textContent = row[1];
      table.append(term, desc);
    });
    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn btn-quiet";
    close.textContent = "Đóng";
    close.addEventListener("click", function () { help.close(); });
    help.append(heading, table, close);
    function openHelp() {
      if (!help.open) help.showModal();
    }

    var waitingForG = 0;
    document.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (dialog.open) dialog.close();
        else open();
        return;
      }
      if (typing(event.target) || event.ctrlKey || event.metaKey || event.altKey || dialog.open || help.open) return;
      if (waitingForG && Date.now() - waitingForG < 1200 && shortcuts[event.key]) {
        waitingForG = 0;
        window.location.href = shortcuts[event.key][0];
        return;
      }
      waitingForG = 0;
      if (event.key === "/") {
        event.preventDefault();
        open();
      } else if (event.key === "?") {
        openHelp();
      } else if (event.key === "g") {
        waitingForG = Date.now();
      } else if (event.key === "t") {
        nextTheme();
      }
    });

    var opener = document.querySelector("[data-palette-open]");
    if (opener) {
      opener.hidden = false;
      opener.addEventListener("click", open);
    }
    var hint = document.querySelector("[data-kbd-hint]");
    if (hint && window.matchMedia("(hover: hover)").matches) hint.hidden = false;
  }

  // Mục lục ghi chú dài: tô sáng mục đang đọc khi cuộn (học từ Notion, MDN).
  function setupToc() {
    var toc = document.querySelector("[data-toc]");
    if (!toc || !("IntersectionObserver" in window)) return;
    var links = Array.prototype.slice.call(toc.querySelectorAll("a"));
    var byId = {};
    links.forEach(function (link) { byId[link.getAttribute("href").slice(1)] = link; });
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        links.forEach(function (link) { link.removeAttribute("aria-current"); });
        var link = byId[entry.target.id];
        if (link) link.setAttribute("aria-current", "true");
      });
    }, { rootMargin: "0px 0px -70% 0px" });
    Object.keys(byId).forEach(function (id) {
      var heading = document.getElementById(id);
      if (heading) observer.observe(heading);
    });
  }

  // Cài trang như ứng dụng, đọc được khi mất mạng (static/sw.js). Chỉ chạy trên https hoặc máy thử.
  function setupOffline() {
    if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
      navigator.serviceWorker.register("/sw.js").catch(function () {
        // Không đăng ký được thì trang vẫn chạy như thường.
      });
    }
    var retry = document.querySelector("[data-retry]");
    if (retry) retry.addEventListener("click", function () { window.location.reload(); });
  }

  // Thông báo nhỏ ở cuối màn hình, tự tắt (ví dụ "Đã chép link").
  function toast(text, action, onAction) {
    var box = document.createElement("div");
    box.className = "toast";
    box.setAttribute("role", "status");
    var label = document.createElement("span");
    label.textContent = text;
    box.appendChild(label);
    if (action) {
      var button = document.createElement("button");
      button.type = "button";
      button.textContent = action;
      button.addEventListener("click", function () {
        box.remove();
        onAction();
      });
      box.appendChild(button);
    }
    document.body.appendChild(box);
    setTimeout(function () { box.remove(); }, action ? 9000 : 2600);
  }

  // Nút Chia sẻ (học từ Medium, YouTube): điện thoại mở bảng chia sẻ của máy, máy tính chép link.
  function setupShare() {
    document.querySelectorAll("[data-share]").forEach(function (button) {
      if (!navigator.share && !(navigator.clipboard && navigator.clipboard.writeText)) return;
      button.hidden = false;
      button.addEventListener("click", function () {
        var url = location.href.split("#")[0];
        if (navigator.share) {
          navigator.share({ title: button.dataset.shareTitle || document.title, url: url }).catch(function () {});
        } else {
          navigator.clipboard.writeText(url).then(function () { toast("Đã chép link, dán để gửi bạn bè."); });
        }
      });
    });
  }

  // Đọc tiếp từ chỗ cũ (học từ Kindle, Medium): ghi chú dài nhớ bạn đọc tới đâu, chỉ lưu trong trình duyệt.
  function setupResume() {
    var body = document.querySelector("[data-resume]");
    if (!body || body.offsetHeight < window.innerHeight * 1.5) return;
    var key = "doc-tiep:" + body.dataset.resume;
    var saved = parseFloat(recall(key) || "0");
    function progress() {
      var rect = body.getBoundingClientRect();
      return Math.min(1, Math.max(0, -rect.top / Math.max(1, rect.height - window.innerHeight)));
    }
    if (saved > 0.1 && saved < 0.95 && !location.hash) {
      toast("Bạn đã đọc " + Math.round(saved * 100) + "% ghi chú này.", "Đọc tiếp", function () {
        var rect = body.getBoundingClientRect();
        window.scrollTo({ top: window.scrollY + rect.top + saved * (rect.height - window.innerHeight), behavior: "smooth" });
      });
    }
    var timer = null;
    window.addEventListener("scroll", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var value = progress();
        remember(key, value > 0.95 ? "" : value.toFixed(3));
      }, 400);
    }, { passive: true });
  }

  // Nút Liên hệ ở góc và menu di động: bấm ra ngoài hoặc nhấn Esc thì đóng lại.
  // Điện thoại (CSS vẽ nút tròn 48 px, pages/vung-bam.css): cuộn xuống thì nút trượt đi cho khỏi che chữ, cuộn lên
  // thì hiện lại, sơ đồ trang hay chân trang tới chỗ nút thì ẩn. Đang mở bảng liên hệ thì luôn hiện.
  function setupCorner() {
    var corner = document.querySelector("[data-corner-contact]");
    var mobileNav = document.querySelector("[data-mobile-nav]");
    document.addEventListener("click", function (event) {
      if (corner && corner.open && !corner.contains(event.target)) corner.open = false;
      if (mobileNav && mobileNav.open && !mobileNav.contains(event.target)) mobileNav.open = false;
      // Bấm một mục trong menu cũng đóng menu, để quay lại trang (nút Back) không thấy menu còn mở.
      if (mobileNav && mobileNav.open && event.target.closest && event.target.closest(".mobile-nav-sheet a")) mobileNav.open = false;
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        if (corner && corner.open) {
          corner.open = false;
          corner.querySelector("summary").focus();
        }
        if (mobileNav && mobileNav.open) {
          mobileNav.open = false;
          mobileNav.querySelector("summary").focus();
        }
      }
    });
    if (!corner) return;
    var phone = window.matchMedia ? window.matchMedia("(max-width: 45rem)") : null;
    var directory = document.querySelector("[data-directory]");
    var footer = document.querySelector(".site-footer");
    var lastY = window.scrollY;
    var goingDown = false;
    var queued = false;
    // Chân trang đang hiện trên màn hình, hoặc sơ đồ trang đã lên tới dải 96 px cuối màn hình, chỗ nút đứng
    // (nút sẽ che dấu + mở nhóm).
    function nearFooter() {
      var height = window.innerHeight;
      var foot = footer && footer.getBoundingClientRect();
      if (foot && foot.top < height && foot.bottom > 0) return true;
      var map = directory && directory.getBoundingClientRect();
      return Boolean(map && map.top < height && map.bottom > height - 96);
    }
    function syncCorner() {
      queued = false;
      var hasSpotify = Boolean(document.querySelector(".spotify-frame"));
      corner.classList.toggle("is-hidden", hasSpotify);
      var y = window.scrollY;
      // Bỏ qua rung nhỏ (vài px) khi ngón tay chạm màn hình; gần đầu trang thì luôn hiện.
      if (Math.abs(y - lastY) > 6) {
        goingDown = y > lastY && y > 120;
        lastY = y;
      }
      var away = Boolean(phone && phone.matches && !corner.open && (goingDown || nearFooter()));
      corner.classList.toggle("is-away", away);
    }
    function queue() {
      if (queued) return;
      queued = true;
      window.requestAnimationFrame(syncCorner);
    }
    window.addEventListener("scroll", queue, { passive: true });
    window.addEventListener("resize", queue);
    corner.addEventListener("toggle", queue);
    document.addEventListener("click", function () { setTimeout(syncCorner, 30); });
    syncCorner();
  }

  // Bảng tuỳ chỉnh hiển thị: giao diện, màu nhấn, cỡ chữ, giảm chuyển động, âm thanh nhẹ.
  function setupDisplaySettings() {
    var openBtn = document.querySelector("[data-settings-open]");
    var dialog = document.querySelector("[data-settings-dialog]");
    if (!openBtn || !dialog || typeof dialog.showModal !== "function") return;
    openBtn.hidden = false;
    var closeBtn = dialog.querySelector("[data-settings-close]");

    function syncButtons() {
      var currentAccent = document.documentElement.dataset.accent || "indigo";
      dialog.querySelectorAll("[data-accent-choice]").forEach(function (btn) {
        btn.setAttribute("aria-pressed", btn.dataset.accentChoice === currentAccent ? "true" : "false");
      });
      var currentTheme = themeMode();
      dialog.querySelectorAll("[data-theme-choice]").forEach(function (btn) {
        btn.setAttribute("aria-pressed", btn.dataset.themeChoice === currentTheme ? "true" : "false");
      });
      var currentSize = document.documentElement.dataset.fontSize || "md";
      dialog.querySelectorAll("[data-fontsize-choice]").forEach(function (btn) {
        btn.setAttribute("aria-pressed", btn.dataset.fontsizeChoice === currentSize ? "true" : "false");
      });
      var motionBtn = dialog.querySelector("[data-motion-toggle]");
      if (motionBtn) {
        motionBtn.setAttribute("aria-pressed", document.documentElement.dataset.motion === "reduce" ? "true" : "false");
      }
      var soundBtn = dialog.querySelector("[data-sound-toggle]");
      if (soundBtn) {
        soundBtn.setAttribute("aria-pressed", soundOn() ? "true" : "false");
      }
    }

    openBtn.addEventListener("click", function () {
      syncButtons();
      if (!dialog.open) dialog.showModal();
    });
    if (closeBtn) closeBtn.addEventListener("click", function () { dialog.close(); });
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) dialog.close();
    });

    dialog.querySelectorAll("[data-accent-choice]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var val = btn.dataset.accentChoice;
        if (val === "indigo") {
          delete document.documentElement.dataset.accent;
          remember(ACCENT_KEY, "");
        } else {
          document.documentElement.dataset.accent = val;
          remember(ACCENT_KEY, val);
        }
        beep("key");
        syncButtons();
      });
    });

    dialog.querySelectorAll("[data-theme-choice]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        requestedTheme = "";
        setTheme(btn.dataset.themeChoice);
        beep("key");
        syncButtons();
      });
    });
    // Đổi bằng nút ở thanh trên cùng hay phím t trong lúc hộp đang mở thì nút trong hộp cũng đổi theo.
    document.addEventListener("theme-changed", syncButtons);

    dialog.querySelectorAll("[data-fontsize-choice]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var val = btn.dataset.fontsizeChoice;
        if (val === "md") {
          delete document.documentElement.dataset.fontSize;
          remember(FONTSIZE_KEY, "");
        } else {
          document.documentElement.dataset.fontSize = val;
          remember(FONTSIZE_KEY, val);
        }
        beep("key");
        syncButtons();
      });
    });

    var motionBtn = dialog.querySelector("[data-motion-toggle]");
    if (motionBtn) {
      motionBtn.addEventListener("click", function () {
        var next = document.documentElement.dataset.motion !== "reduce";
        if (next) document.documentElement.dataset.motion = "reduce";
        else delete document.documentElement.dataset.motion;
        remember(MOTION_KEY, next ? "1" : "");
        syncButtons();
      });
    }

    var soundBtn = dialog.querySelector("[data-sound-toggle]");
    if (soundBtn) {
      soundBtn.addEventListener("click", function () {
        var next = !soundOn();
        remember(SOUND_KEY, next ? "1" : "");
        if (next) beep("enter");
        syncButtons();
      });
    }
  }

  // Khung Trạng thái sống trên trang chủ + định vị thời tiết + thanh tiến trình Spotify.
  function setupStatusHub() {
    var hub = document.querySelector("[data-status-hub]");
    if (hub && window.fetch) {
      var url = hub.dataset.hubUrl || "/song.json";
      var geoBtn = hub.querySelector("[data-geo-weather]");
      var cityEl = hub.querySelector("[data-weather-city]");
      var weatherEl = hub.querySelector("[data-weather-main]");
      var clockEl = hub.querySelector("[data-hub-clock]");

      function applyWeather(w) {
        if (!w) return;
        if (cityEl && w.city) cityEl.textContent = w.city;
        if (weatherEl) {
          weatherEl.textContent = (typeof w.temp_c === "number" ? w.temp_c + "°C · " : "") + (w.desc || "");
        }
        // Dòng không khí, UV và mưa 2 giờ tới: theo vị trí vừa hỏi, thiếu số thì ẩn dòng.
        var detail = hub.querySelector("[data-weather-detail]");
        if (detail) {
          var detailText = detail.querySelector("[data-weather-detail-text]");
          var dot = detail.querySelector("[data-weather-aqi]");
          if (detailText) detailText.textContent = w.detail || "";
          if (dot) {
            var level = w.air && /^[a-z-]+$/.test(w.air.key || "") ? " hub-aqi-" + w.air.key : "";
            dot.className = "hub-aqi" + level;
          }
          detail.hidden = !w.detail;
        }
        var rain = hub.querySelector("[data-weather-rain]");
        if (rain) {
          rain.textContent = w.rain && w.rain.text ? w.rain.text : "";
          rain.hidden = !(w.rain && w.rain.text);
        }
      }

      // Ô Duolingo và YouTube: máy chủ vừa khởi động thì chưa có số, nên hỏi lại vài lần rồi ẩn ô nếu vẫn không có.
      function applyApps(apps, lastTry) {
        hub.querySelectorAll("[data-hub-app]").forEach(function (card) {
          var info = apps && apps[card.dataset.hubApp];
          if (!info) {
            if (lastTry && card.hasAttribute("data-pending")) card.hidden = true;
            return;
          }
          [["badge", "[data-hub-app-badge]"], ["value", "[data-hub-app-value]"], ["sub", "[data-hub-app-sub]"]].forEach(function (pair) {
            var el = card.querySelector(pair[1]);
            if (el) el.textContent = info[pair[0]] || "";
          });
          var link = card.querySelector("[data-hub-app-link]");
          if (link && /^https:\/\/www\.(duolingo|youtube)\.com\//.test(info.url || "")) link.href = info.url;
          card.removeAttribute("data-pending");
        });
      }

      function loadHub(attempt) {
        fetch(url + "?thoi-tiet=1", { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            if (!data) return;
            applyWeather(data.weather);
            if (clockEl && data.vn_time) clockEl.textContent = data.vn_time;
            applyApps(data.apps, attempt >= 2);
            if (attempt < 2 && hub.querySelector("[data-hub-app][data-pending]")) {
              setTimeout(function () { loadHub(attempt + 1); }, 4000);
            }
          })
          .catch(function () {});
      }
      loadHub(0);

      if (geoBtn && "geolocation" in navigator) {
        geoBtn.hidden = false;
        geoBtn.addEventListener("click", function () {
          geoBtn.disabled = true;
          geoBtn.textContent = "Đang lấy...";
          navigator.geolocation.getCurrentPosition(
            function (pos) {
              var lat = pos.coords.latitude.toFixed(2);
              var lon = pos.coords.longitude.toFixed(2);
              fetch(url + "?thoi-tiet=1&lat=" + encodeURIComponent(lat) + "&lon=" + encodeURIComponent(lon), {
                cache: "no-store",
                credentials: "same-origin",
                headers: { Accept: "application/json" }
              })
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (data) {
                  if (data && data.weather) applyWeather(data.weather);
                  geoBtn.textContent = "Đã cập nhật";
                })
                .catch(function () {
                  geoBtn.textContent = "TP.HCM";
                });
            },
            function () {
              geoBtn.textContent = "TP.HCM (mặc định)";
            },
            { timeout: 6000, maximumAge: 600000 }
          );
        });
      }
    }

    // Tăng nhẹ thanh tiến trình bài hát Spotify mỗi giây khi đang phát.
    setInterval(function () {
      if (document.visibilityState !== "visible") return;
      document.querySelectorAll("[data-spotify-progress] progress").forEach(function (bar) {
        var wrap = bar.closest("dd") || document;
        if (!wrap.querySelector(".eq-bars")) return;
        var val = Number(bar.value) || 0;
        var max = Number(bar.max) || 0;
        if (max > 0 && val + 1000 <= max) bar.value = val + 1000;
      });
    }, 1000);
  }

  // Thả tim trên Sổ lưu bút bằng AJAX, có hỗ trợ khi tắt JS.
  function setupGuestbookReactions() {
    if (!window.fetch) return;
    document.querySelectorAll("form[data-gb-like]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var btn = form.querySelector(".gb-react-btn");
        var countEl = form.querySelector("[data-gb-count]");
        if (btn && btn.disabled) return;
        if (btn) btn.disabled = true;
        fetch(form.action, {
          method: "POST",
          body: new FormData(form),
          credentials: "same-origin",
          headers: { Accept: "application/json" }
        })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            if (data && typeof data.likes === "number" && countEl) {
              countEl.textContent = String(data.likes);
              if (btn) btn.classList.add("is-liked");
              beep("enter");
            } else if (btn) {
              btn.disabled = false;
            }
          })
          .catch(function () {
            if (btn) btn.disabled = false;
          });
      });
    });
  }

  // Chế độ lật thẻ từng mốc trên trang Tổng kết năm (/nam).
  function setupYearStory() {
    var bar = document.querySelector("[data-year-story]");
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-year-card]"));
    if (!bar || cards.length < 2) return;
    bar.hidden = false;
    var index = -1;
    var label = bar.querySelector("[data-year-step-label]");
    var prevBtn = bar.querySelector("[data-year-prev]");
    var nextBtn = bar.querySelector("[data-year-next]");

    function focusCard(nextIdx) {
      index = (nextIdx + cards.length) % cards.length;
      cards.forEach(function (c, i) { c.classList.toggle("is-story-focus", i === index); });
      if (label) label.textContent = "Mốc " + (index + 1) + "/" + cards.length;
      if (cards[index].scrollIntoView) cards[index].scrollIntoView({ behavior: "smooth", block: "nearest" });
      beep("key");
    }

    if (prevBtn) prevBtn.addEventListener("click", function () { focusCard(index <= 0 ? cards.length - 1 : index - 1); });
    if (nextBtn) nextBtn.addEventListener("click", function () { focusCard(index + 1); });
  }

  // Rê chuột hoặc đưa phím Tab vào link [[...]] trong Vườn thì hiện khung xem trước.
  // Chữ xem trước có sẵn trong trang, không tải gì thêm.
  function setupPreviews() {
    var box = null;
    var hideTimer = null;

    function hide() {
      if (box) box.hidden = true;
    }

    function show(link) {
      if (!link.dataset.preview) return;
      clearTimeout(hideTimer);
      if (!box) {
        box = document.createElement("div");
        box.className = "link-preview";
        box.setAttribute("role", "tooltip");
        box.id = "link-preview";
        box.appendChild(document.createElement("strong"));
        box.appendChild(document.createElement("p"));
        document.body.appendChild(box);
      }
      box.firstChild.textContent = link.dataset.previewTitle || "";
      box.lastChild.textContent = link.dataset.preview;
      box.hidden = false;
      link.setAttribute("aria-describedby", "link-preview");
      var rect = link.getBoundingClientRect();
      var width = Math.min(320, window.innerWidth - 32);
      var left = Math.min(Math.max(16, rect.left), window.innerWidth - width - 16);
      box.style.width = width + "px";
      box.style.left = left + window.scrollX + "px";
      var below = rect.bottom + 8;
      var height = box.offsetHeight;
      var top = below + height > window.innerHeight && rect.top - height - 8 > 0 ? rect.top - height - 8 : below;
      box.style.top = top + window.scrollY + "px";
    }

    function target(event) {
      return event.target.closest && event.target.closest("a[data-preview]");
    }

    if (!window.matchMedia("(hover: hover)").matches) return;
    document.addEventListener("mouseover", function (event) {
      var link = target(event);
      if (link) show(link);
    });
    document.addEventListener("mouseout", function (event) {
      if (target(event)) hideTimer = setTimeout(hide, 120);
    });
    document.addEventListener("focusin", function (event) {
      var link = target(event);
      if (link) show(link);
      else hide();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") hide();
    });
    window.addEventListener("scroll", hide, { passive: true });
  }

  // Màn hình rộng: bấm link sang ghi chú khác thì ghi chú đó mở thành cột bên phải, thấy được đường mình đã đi.
  // Ghi chú liên quan đã có sẵn trong trang (thẻ <template>), nên không tải gì thêm.
  function setupStack() {
    var stack = document.querySelector("[data-garden-stack]");
    if (!stack) return;
    var wide = window.matchMedia("(min-width: 64rem)");

    function columns() {
      return Array.prototype.slice.call(stack.querySelectorAll("[data-note-col]"));
    }

    stack.addEventListener("click", function (event) {
      var close = event.target.closest("[data-close-col]");
      if (close) {
        var col = close.closest("[data-note-col]");
        var after = columns().slice(columns().indexOf(col));
        after.forEach(function (node) {
          node.remove();
        });
        stack.classList.toggle("is-stacked", columns().length > 1);
        return;
      }
      var link = event.target.closest("a[data-note]");
      if (!link || !wide.matches || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
      var slug = link.dataset.note;
      var open = columns().filter(function (node) {
        return node.dataset.noteCol === slug;
      })[0];
      if (open) {
        event.preventDefault();
        open.scrollIntoView({ behavior: "smooth", inline: "nearest", block: "nearest" });
        return;
      }
      var template = document.querySelector('template[data-note-template="' + slug + '"]');
      if (!template) return; // Không có sẵn thì mở trang như link thường.
      event.preventDefault();
      // Bỏ các cột nằm sau cột vừa bấm, rồi mở cột mới.
      var from = link.closest("[data-note-col]");
      var all = columns();
      all.slice(all.indexOf(from) + 1).forEach(function (node) {
        node.remove();
      });
      var col = template.content.firstElementChild.cloneNode(true);
      stack.appendChild(col);
      stack.classList.add("is-stacked");
      if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
      col.scrollIntoView({ behavior: "smooth", inline: "end", block: "nearest" });
      var heading = col.querySelector("h2");
      if (heading) {
        heading.setAttribute("tabindex", "-1");
        heading.focus({ preventScroll: true });
      }
    });
  }

  // Đồng hồ ở thanh cuối trang, luôn theo giờ Việt Nam.
  function setupClock() {
    var clock = document.querySelector("[data-clock]");
    // anim.js đã lo đồng hồ (số trượt khi đổi) thì thôi.
    if (!clock || !window.Intl || clock.dataset.live) return;
    var format = new Intl.DateTimeFormat("vi-VN", {
      timeZone: TIME_ZONE,
      hour: "2-digit",
      minute: "2-digit"
    });
    var update = function () {
      clock.textContent = "TP.HCM " + format.format(new Date());
    };
    update();
    clock.hidden = false;
    setInterval(update, 20000);
  }

  // Trang này nặng bao nhiêu, học từ Low-tech Magazine. Chỉ cộng số liệu trình duyệt đã có, không gửi đi đâu.
  function setupWeight() {
    var label = document.querySelector("[data-weight]");
    if (!label || !window.performance || !performance.getEntriesByType) return;
    window.addEventListener("load", function () {
      // Chờ mưa và ảnh tải xong rồi mới cộng.
      setTimeout(function () {
        var entries = performance.getEntriesByType("navigation").concat(performance.getEntriesByType("resource"));
        var bytes = entries.reduce(function (sum, entry) {
          return sum + (entry.transferSize || entry.encodedBodySize || 0);
        }, 0);
        if (!bytes) return;
        label.textContent = "Trang nặng " + Math.max(1, Math.round(bytes / 1024)) + " KB";
        label.hidden = false;
      }, 300);
    });
  }

  // Lãi kép: ghép lãi mỗi tháng, tiền góp vào cuối tháng. Tính bằng triệu đồng. Kết quả theo từng năm.
  function compound(start, monthly, rate, years) {
    var growth = 1 + rate / 100 / 12;
    var rows = [];
    for (var year = 1; year <= years; year++) {
      var months = year * 12;
      var factor = Math.pow(growth, months);
      rows.push({
        year: year,
        paid: start + monthly * months,
        total: start * factor + (rate > 0 ? monthly * (factor - 1) / (growth - 1) : monthly * months)
      });
    }
    return rows;
  }

  function compoundError(start, monthly, rate, years) {
    if (![start, monthly, rate, years].every(isFinite)) return "Bạn nhớ nhập đủ bốn con số nhé.";
    if (start < 0 || monthly < 0) return "Vốn và tiền góp không được âm.";
    if (start + monthly <= 0) return "Vốn và tiền góp không thể cùng bằng 0.";
    if (rate < 0 || rate > 100) return "Lãi suất phải từ 0 đến 100%/năm.";
    if (years < 1 || years > 60 || Math.floor(years) !== years) return "Số năm phải là số nguyên từ 1 đến 60.";
    return "";
  }

  function fullMoney(millions) {
    return Math.round(millions * 1000000).toLocaleString("vi-VN") + " đồng";
  }

  function doublingText(rate) {
    return (72 / rate).toLocaleString("vi-VN", { maximumFractionDigits: 1 }) + " năm";
  }

  // Vẽ ảnh bằng ký tự. Ký tự càng đậm là chỗ càng sáng, vì nền trang màu đen.
  var PORTRAIT_RAMP = " .:-=+*#%@";
  var PORTRAIT_COLS = 48;
  var PORTRAIT_ROWS = 29;

  function imageToCharacters(bitmap) {
    var canvas = document.createElement("canvas");
    canvas.width = PORTRAIT_COLS;
    canvas.height = PORTRAIT_ROWS;
    var context = canvas.getContext("2d");
    // Cắt ảnh thành hình vuông. Ảnh dọc thì lấy gần phía trên, vì mặt người thường ở đó.
    var side = Math.min(bitmap.width, bitmap.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(
      bitmap, (bitmap.width - side) / 2, (bitmap.height - side) * 0.15, side, side,
      0, 0, PORTRAIT_COLS, PORTRAIT_ROWS
    );
    var pixels = context.getImageData(0, 0, PORTRAIT_COLS, PORTRAIT_ROWS).data;
    var light = [];
    for (var at = 0; at < pixels.length; at += 4) {
      light.push(0.299 * pixels[at] + 0.587 * pixels[at + 1] + 0.114 * pixels[at + 2]);
    }
    // Kéo giãn độ tương phản, bỏ qua vài điểm sáng hoặc tối bất thường.
    var sorted = light.slice().sort(function (a, b) {
      return a - b;
    });
    var low = sorted[Math.floor(sorted.length * 0.02)];
    var high = sorted[Math.floor(sorted.length * 0.98)];
    var range = Math.max(high - low, 1);
    var levels = PORTRAIT_RAMP.length - 1;
    var values = light.map(function (value) {
      return Math.min(Math.max((value - low) / range, 0), 1) * levels;
    });
    // Chấm điểm kiểu cũ (Floyd-Steinberg): phần lệch khi làm tròn chia cho các ô bên cạnh.
    var lines = [];
    for (var row = 0; row < PORTRAIT_ROWS; row++) {
      var line = "";
      for (var col = 0; col < PORTRAIT_COLS; col++) {
        var here = row * PORTRAIT_COLS + col;
        var level = Math.min(Math.max(Math.round(values[here]), 0), levels);
        var spill = values[here] - level;
        line += PORTRAIT_RAMP.charAt(level);
        if (col + 1 < PORTRAIT_COLS) values[here + 1] += spill * 7 / 16;
        if (row + 1 < PORTRAIT_ROWS) {
          if (col > 0) values[here + PORTRAIT_COLS - 1] += spill * 3 / 16;
          values[here + PORTRAIT_COLS] += spill * 5 / 16;
          if (col + 1 < PORTRAIT_COLS) values[here + PORTRAIT_COLS + 1] += spill / 16;
        }
      }
      lines.push(line);
    }
    return lines.join("\n");
  }

  // Ảnh chỉ nằm trong trình duyệt. Ô chọn ảnh không có name nên không bao giờ được gửi đi cùng biểu mẫu.
  function setupPortrait() {
    var form = document.querySelector("[data-portrait]");
    if (!form) return;
    var file = form.querySelector('input[type="file"]');
    var field = form.querySelector('input[name="avatar"]');
    var preview = form.querySelector("[data-portrait-preview]");
    var save = form.querySelector('button[type="submit"]');

    function fail() {
      field.value = "";
      save.disabled = true;
      preview.hidden = false;
      preview.textContent = "Không đọc được ảnh này. Bạn thử ảnh khác nhé.";
    }

    file.addEventListener("change", function () {
      if (!file.files[0]) return;
      if (!window.createImageBitmap) return fail();
      createImageBitmap(file.files[0]).then(function (bitmap) {
        var art = imageToCharacters(bitmap);
        if (bitmap.close) bitmap.close();
        field.value = art;
        preview.textContent = art;
        preview.hidden = false;
        save.disabled = false;
      }).catch(fail);
    });
  }

  // Cửa sổ dòng lệnh ở trang chủ. Chạy hoàn toàn trong trình duyệt, không gửi gì về máy chủ.
  // Mọi chữ đều đi qua textContent, nên chữ người dùng gõ không thể thành HTML.
  function setupShell() {
    var form = document.querySelector("[data-shell]");
    var log = document.querySelector("[data-shell-log]");
    var scroller = document.querySelector("[data-shell-scroll]");
    if (!form || !log || !scroller) return;

    var input = form.querySelector("input");
    var chips = document.querySelector("[data-shell-chips]");
    var nowBlock = log.querySelector("[data-shell-now]");
    var dirs = {
      "dang-dien-ra": form.dataset.now,
      "doc-tin": form.dataset.reading,
      "so-luu-but": form.dataset.guestbook,
      "lien-he": form.dataset.contact,
      "may-chu": form.dataset.server,
      "nguon-tin": form.dataset.sources
    };
    if (form.dataset.notebook) dirs["ghi-chep"] = form.dataset.notebook;
    if (form.dataset.research) dirs["nghien-cuu"] = form.dataset.research;
    if (form.dataset.questions) dirs["cau-hoi"] = form.dataset.questions;
    if (form.dataset.weeks) dirs["doi-theo-tuan"] = form.dataset.weeks;
    if (form.dataset.garden) dirs["vuon"] = form.dataset.garden;
    if (form.dataset.uses) dirs["dung-gi"] = form.dataset.uses;
    dirs["trang"] = form.dataset.pages;
    dirs["thi-truong"] = form.dataset.market;
    if (form.dataset.library) dirs["thu-vien"] = form.dataset.library;
    if (form.dataset.diary) dirs["nhat-ky-may"] = form.dataset.diary;
    var info = {};
    try {
      info = JSON.parse(form.dataset.info || "{}");
    } catch (error) {
      info = {};
    }
    var files = ["dang-dien-ra.txt"];
    if (info.avatar) files.push("avatar.txt");
    // Tục ngữ dân gian, không vướng bản quyền.
    var fortunes = [
      "Có công mài sắt, có ngày nên kim.",
      "Đi một ngày đàng, học một sàng khôn.",
      "Thất bại là mẹ thành công.",
      "Tích tiểu thành đại.",
      "Buôn có bạn, bán có phường.",
      "Học thầy không tày học bạn.",
      "Một cây làm chẳng nên non, ba cây chụm lại nên hòn núi cao.",
      "Tiền nào của nấy.",
      "Có chí thì nên.",
      "Ăn quả nhớ kẻ trồng cây."
    ];
    var history = [];
    var historyAt = 0;

    function add(element) {
      log.appendChild(element);
      scroller.scrollTop = scroller.scrollHeight;
      return element;
    }

    function print(text, className) {
      var line = document.createElement("p");
      line.className = className || "term-line";
      line.textContent = text;
      return add(line);
    }

    function printRows(rows) {
      rows.forEach(function (row) {
        var line = document.createElement("p");
        line.className = "term-row";
        var key = document.createElement("span");
        key.className = "term-key";
        key.textContent = row[0];
        var text = document.createElement("span");
        text.textContent = row[1];
        line.appendChild(key);
        line.appendChild(text);
        add(line);
      });
    }

    function printPre(text) {
      return print(text, "term-pre");
    }

    function printDirs() {
      var line = document.createElement("p");
      line.className = "term-line term-links";
      Object.keys(dirs).forEach(function (name) {
        var link = document.createElement("a");
        link.href = dirs[name];
        link.textContent = name + "/";
        line.appendChild(link);
      });
      add(line);
    }

    function changeDir(target) {
      var name = (target || "~").replace(/^(~\/|\.\/|\/)/, "").replace(/\/$/, "");
      if (name === "" || name === "~" || name === "." || name === "..") {
        print("Bạn đang ở trang chủ rồi.");
      } else if (Object.prototype.hasOwnProperty.call(dirs, name)) {
        print("Đang chuyển tới " + name + "/ ...");
        window.location.href = dirs[name];
      } else {
        print("bash: cd: " + name + ": không có thư mục này. Gõ ls để xem.", "term-line term-err");
      }
    }

    function toggleRain() {
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        print("Máy của bạn đang bật giảm chuyển động, nên mưa đang tắt.");
        return;
      }
      var strong = document.body.classList.toggle("rain-strong");
      print(strong ? "Mưa đậm: bật. Gõ matrix lần nữa để tắt." : "Mưa đậm: tắt.");
    }

    // Trò săn lệnh. Các lệnh này nằm riêng, không ở trong commands, để Tab không gợi ý ra.
    var HUNT_KEY = "san-lenh";
    var huntSteps = [
      {
        line: "ls -a",
        clue: "File có dấu chấm ở đầu tên thì ls thường không thấy. Có một cờ giúp thấy hết.",
        run: function () {
          printDirs();
          print(".bi-mat   " + files.join("   "));
        }
      },
      {
        line: "cat .bi-mat",
        clue: "Bạn đã biết cách đọc một file. Giờ đọc file có dấu chấm vừa tìm được đi.",
        run: function () {
          print("Đọc được file này là bạn đã kiên nhẫn hơn nhiều người rồi. Vẫn còn lệnh nữa, gõ hunt để xem manh mối.");
        }
      },
      {
        line: "72",
        clue: "Dân tài chính có một quy tắc nhẩm nhanh: lấy một con số chia cho lãi suất là ra số năm tiền tăng gấp đôi. Gõ đúng con số đó.",
        run: function () {
          print("Đúng rồi, quy tắc 72. Lãi 6%/năm thì khoảng 12 năm tiền tăng gấp đôi. Tính kỹ hơn thì dùng lệnh lai-kep.");
        }
      },
      {
        line: "sudo make me a sandwich",
        clue: "Có một truyện tranh xkcd rất nổi tiếng về chữ sudo và một chiếc bánh kẹp. Gõ lại câu trong đó, bằng tiếng Anh.",
        run: function () {
          print("Được thôi. Bánh mì Sài Gòn của bạn đây, thêm pate, bớt ớt.");
        }
      },
      {
        line: "xinchao",
        clue: "Câu đầu tiên người Việt nói khi gặp nhau. Viết liền, không dấu.",
        run: function () {
          print("Xin chào! Cảm ơn bạn đã ghé và chịu khó gõ tới đây.");
        }
      }
    ];
    var HUNT_REWARD = "Bạn đã tìm đủ " + huntSteps.length + " lệnh bí mật! Để lại lời nhắn có mật mã SAN-LENH để mình biết có người tìm ra nhé: cd so-luu-but";
    var huntFound = [];
    // Trình duyệt chặn lưu trữ thì trò chơi vẫn chạy, chỉ là tải lại trang sẽ quên.
    try {
      var savedHunt = JSON.parse(localStorage.getItem(HUNT_KEY) || "[]");
      if (Array.isArray(savedHunt)) {
        huntFound = huntSteps.map(function (step) {
          return step.line;
        }).filter(function (line) {
          return savedHunt.indexOf(line) !== -1;
        });
      }
    } catch (error) {
      huntFound = [];
    }

    function markFound(step) {
      if (huntFound.indexOf(step.line) !== -1) return;
      huntFound.push(step.line);
      try {
        localStorage.setItem(HUNT_KEY, JSON.stringify(huntFound));
      } catch (error) {
        // Không lưu được thì thôi.
      }
      print("[Lệnh bí mật " + huntFound.length + "/" + huntSteps.length + "]", "term-cmd");
      if (huntFound.length === huntSteps.length) print(HUNT_REWARD);
    }

    // Trò đoán thị trường: máy chủ đưa 120 phiên giá đã giấu tên mã, khách đoán 20 phiên sau lên hay xuống.
    // Thành tích riêng của khách chỉ nằm trong trình duyệt này.
    var GAME_KEY = "tro-doan";
    var gameRound = null;
    var gameBusy = false;
    var gameScore = { plays: 0, hits: 0, streak: 0, best: 0 };
    try {
      var savedGame = JSON.parse(localStorage.getItem(GAME_KEY) || "{}");
      ["plays", "hits", "streak", "best"].forEach(function (key) {
        if (typeof savedGame[key] === "number" && isFinite(savedGame[key]) && savedGame[key] >= 0) gameScore[key] = Math.floor(savedGame[key]);
      });
    } catch (error) {
      // Không đọc được thì bắt đầu lại từ 0.
    }

    function vnNumber(value) {
      return value.toLocaleString("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    }

    // Vẽ đường giá bằng ký tự: mỗi cột một điểm, cột sau điểm cắt (nếu có) vẽ bằng ký tự khác.
    function gameChart(points, extra) {
      var all = points.concat(extra || []);
      var width = Math.min(all.length, scroller.clientWidth < 520 ? 34 : 64);
      var height = 9;
      var low = Math.min.apply(null, all);
      var high = Math.max.apply(null, all);
      var span = high - low || 1;
      var cutAt = Math.round((points.length - 1) / (all.length - 1 || 1) * (width - 1));
      var levels = [];
      for (var column = 0; column < width; column += 1) {
        var value = all[Math.round(column / (width - 1 || 1) * (all.length - 1))];
        levels.push(Math.round((value - low) / span * (height - 1)));
      }
      var lines = [];
      for (var row = height - 1; row >= 0; row -= 1) {
        var text = "";
        for (var index = 0; index < width; index += 1) {
          if (levels[index] === row) text += extra && index > cutAt ? "○" : "●";
          else if (extra && index === cutAt && row < levels[index]) text += "│";
          else text += " ";
        }
        var label = row === height - 1 ? vnNumber(high) : row === 0 ? vnNumber(low) : "";
        lines.push((label + "       ").slice(0, 7) + "┤" + text.replace(/\s+$/, ""));
      }
      return lines.join("\n");
    }

    function gameError(message) {
      gameBusy = false;
      print(message || "Chưa chơi được lúc này. Bạn thử lại sau một lát nhé.", "term-line term-err");
    }

    function gameStart() {
      if (!form.dataset.game || !window.fetch) return gameError("Trình duyệt này chưa chơi được trò đoán.");
      if (gameBusy) return;
      gameBusy = true;
      print("Đang ra đề...");
      fetch(form.dataset.game, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (response) {
          return response.json();
        })
        .then(function (data) {
          gameBusy = false;
          if (!data || !Array.isArray(data.points) || !data.token) return gameError(data && data.error);
          gameRound = data;
          printPre(gameChart(data.points));
          print("Một mã trong rổ VN30, " + data.points.length + " phiên liên tiếp trong 5 năm qua. Giá đã quy về 100 ở phiên đầu, tên mã được giấu.");
          print("Sau " + data.ahead + " phiên nữa, giá cao hơn hay thấp hơn điểm cuối? Gõ len hoặc xuong.", "term-cmd");
        })
        .catch(function () {
          gameError();
        });
    }

    function gameAnswer(guess) {
      if (!gameRound) return print("Chưa có ván nào. Gõ doan để chơi.");
      if (gameBusy) return;
      gameBusy = true;
      var round = gameRound;
      var body = new URLSearchParams();
      body.set("token", round.token);
      body.set("guess", guess);
      fetch(form.dataset.game, { method: "POST", body: body, credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (response) {
          return response.json();
        })
        .then(function (data) {
          gameBusy = false;
          if (!data || typeof data.right !== "boolean") return gameError(data && data.error);
          gameRound = null;
          gameScore.plays += 1;
          if (data.right) {
            gameScore.hits += 1;
            gameScore.streak += 1;
            gameScore.best = Math.max(gameScore.best, gameScore.streak);
          } else {
            gameScore.streak = 0;
          }
          try {
            localStorage.setItem(GAME_KEY, JSON.stringify(gameScore));
          } catch (error) {
            // Không lưu được thì thôi.
          }
          printPre(gameChart(round.points, data.after));
          // Chữ "lên", "xuống" đã nói chiều rồi, bỏ dấu + hay - của con số để khỏi thành "đi xuống -1,28%".
          print((data.right ? "Đúng rồi. " : "Trật rồi. ") + "Giá đi " + (data.went === "len" ? "lên" : "xuống") + " " + String(data.change).replace(/^[+-]/, "") + " sau " + round.ahead + " phiên.", data.right ? "term-cmd" : "term-line term-err");
          printRows([
            ["Mã", data.code + (data.name ? " · " + data.name : "")],
            ["Đoạn giá", data.from + " đến " + data.cut + ", chấm ngày " + data.end],
            ["Bạn", gameScore.hits + "/" + gameScore.plays + " ván đúng, chuỗi dài nhất " + gameScore.best],
            ["Mọi khách", data.totals && data.totals.plays ? data.totals.plays.toLocaleString("vi-VN") + " ván, đúng " + data.totals.rate + "%" : "bạn là người mở hàng"]
          ]);
          print("Đoán ngắn hạn thường chỉ quanh 50%, kể cả với người trong nghề. Gõ doan để chơi tiếp. Không phải lời khuyên đầu tư.");
        })
        .catch(function () {
          gameError();
        });
    }

    var commands = {
      help: function () {
        var rows = [
          ["whoami", "mình là ai"],
          ["ls", "các mục trên trang"],
          ["tree", "sơ đồ trang"],
          ["cd doc-tin", "đi tới một mục"],
          ["cat", "mình đang làm gì"]
        ];
        if (info.avatar) rows.push(["cat avatar.txt", "chân dung bằng chữ"]);
        printRows(rows.concat([
          ["neofetch", "tình trạng Mac Mini"],
          ["market", "VN-Index phiên gần nhất"],
          ["doan", "trò đoán thị trường: giá lên hay xuống?"],
          ["lai-kep", "tính lãi kép"],
          ["lam-phat", "tính sức mua sau lạm phát"],
          ["random", "đi dạo ngẫu nhiên một bài"],
          ["git log", "trang vừa thay đổi gì"],
          ["since", "các mốc thời gian"],
          ["hunt", "trò săn lệnh bí mật"],
          ["fortune", "một câu tục ngữ"],
          ["cowsay chào", "con bò nói hộ bạn"],
          ["date", "bây giờ ở Việt Nam"],
          ["matrix", "bật hoặc tắt mưa đậm"],
          ["tim lãi kép", "tìm trong cả trang"],
          ["reader", "bật hoặc tắt chế độ đọc"],
          ["sound on", "bật tiếng gõ phím (off để tắt)"],
          ["clear", "xoá màn hình"],
          ["Tab", "tự điền lệnh, Ctrl+L xoá màn hình"]
        ]));
      },
      whoami: function () {
        print("Hoàng Phúc. Sinh viên Quản trị Kinh doanh ở TP. Hồ Chí Minh, đang chuẩn bị học thạc sĩ Tài chính ở Anh.");
      },
      ls: function () {
        printDirs();
        print(files.join("   "));
      },
      cd: function (args) {
        changeDir(args[0]);
      },
      cat: function (args) {
        var name = (args[0] || "dang-dien-ra.txt").replace(/^(~\/|\.\/)/, "");
        if (name === "dang-dien-ra.txt") {
          if (nowBlock) add(nowBlock.cloneNode(true)).removeAttribute("data-shell-now");
        } else if (name === "avatar.txt" && info.avatar) {
          print(info.avatar, "term-pre term-art");
        } else {
          print("cat: " + name + ": không có file này. Gõ ls để xem.", "term-line term-err");
        }
      },
      doan: gameStart,
      len: function () {
        gameAnswer("len");
      },
      xuong: function () {
        gameAnswer("xuong");
      },
      hunt: function () {
        print("Có " + huntSteps.length + " lệnh giấu trong cửa sổ này, Tab không gợi ý đâu. Bạn đã tìm được " + huntFound.length + "/" + huntSteps.length + ".");
        var next = huntSteps.filter(function (step) {
          return huntFound.indexOf(step.line) === -1;
        })[0];
        print(next ? "Manh mối: " + next.clue : HUNT_REWARD);
      },
      "lai-kep": function (args) {
        var numbers = args.map(function (word) {
          return Number(word.replace(",", "."));
        });
        if (numbers.length !== 4) {
          print("Cách dùng: lai-kep 100 5 6 10");
          print("Nghĩa là vốn 100 triệu, góp 5 triệu mỗi tháng, lãi 6%/năm, trong 10 năm.");
          return;
        }
        var problem = compoundError(numbers[0], numbers[1], numbers[2], numbers[3]);
        if (problem) return print(problem, "term-line term-err");
        var rows = compound(numbers[0], numbers[1], numbers[2], numbers[3]);
        var last = rows[rows.length - 1];
        var lines = [
          ["Cuối kỳ có", fullMoney(last.total)],
          ["Đã bỏ vào", fullMoney(last.paid)],
          ["Tiền lãi", fullMoney(last.total - last.paid)]
        ];
        if (numbers[2] > 0) lines.push(["Gấp đôi sau", "khoảng " + doublingText(numbers[2]) + " (quy tắc 72)"]);
        printRows(lines);
        print("Chỉ là phép tính, chưa trừ thuế, phí, lạm phát. Không phải lời khuyên đầu tư.");
      },
      "lam-phat": function (args) {
        var numbers = args.map(function (word) {
          return Number(word.replace(",", "."));
        });
        if (numbers.length !== 3) {
          print("Cách dùng: lam-phat 1000 3.5 10");
          print("Nghĩa là 1.000 triệu đồng sau 10 năm với lạm phát 3,5%/năm.");
          return;
        }
        if (!numbers.every(isFinite) || numbers[0] <= 0 || numbers[1] < 0 || numbers[1] > 100 || numbers[2] < 1 || numbers[2] > 60) {
          return print("Số tiền > 0, lạm phát 0 đến 100%/năm, số năm từ 1 đến 60.", "term-line term-err");
        }
        var factor = Math.pow(1 + numbers[1] / 100, numbers[2]);
        printRows([
          ["Sức mua hôm nay", fullMoney(numbers[0] / factor)],
          ["Sức mua giảm", ((1 - 1 / factor) * 100).toLocaleString("vi-VN", { maximumFractionDigits: 1 }) + "%"],
          ["Cần có để bù lại", fullMoney(numbers[0] * factor)]
        ]);
      },
      random: function () {
        print("Đang chọn ngẫu nhiên một bài trên trang...");
        window.location.href = "/ngau-nhien";
      },
      date: function () {
        // Ghép giờ và ngày riêng: dateStyle "full" kèm timeStyle của vi-VN ra câu ngược "lúc 12:52 Thứ Hai, ...".
        var now = new Date();
        var time = new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(now);
        var day = new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" }).format(now);
        print(time + ", " + day);
      },
      uname: function () {
        print("Một chiếc Mac Mini ở nhà, bật 24/24.");
      },
      matrix: toggleRain,
      tim: function (args) {
        if (!args.length) return print("Cách dùng: tim lãi kép (không cần gõ dấu)");
        print("Đang tìm " + args.join(" ") + " ...");
        window.location.href = form.dataset.search + "?q=" + encodeURIComponent(args.join(" "));
      },
      reader: function () {
        var on = !document.documentElement.classList.contains("reader");
        setReader(on);
        print(on ? "Chế độ đọc: bật. Mưa và hiệu ứng đã tắt." : "Chế độ đọc: tắt.");
      },
      sound: function (args) {
        var choice = (args[0] || "").toLowerCase();
        if (choice !== "on" && choice !== "off") {
          print("Tiếng gõ phím đang " + (soundOn() ? "bật" : "tắt") + ". Gõ sound on hoặc sound off.");
          return;
        }
        remember(SOUND_KEY, choice === "on" ? "1" : "");
        print(choice === "on" ? "Đã bật tiếng gõ phím. Nhớ để âm lượng vừa phải nhé." : "Đã tắt tiếng gõ phím.");
        beep("enter");
      },
      neofetch: function () {
        var server = info.server;
        if (!server) return print("Chưa đọc được số liệu máy chủ.", "term-line term-err");
        print("phuc@mac-mini", "term-cmd");
        printRows([
          ["Máy", server.hardware],
          ["Đã chạy", server.uptime],
          ["Đang bận", server.busy + "% trên " + server.cores + " nhân"],
          ["Ổ đĩa", "đã dùng " + server.disk + "%"]
        ]);
      },
      market: function () {
        var quote = info.market;
        if (!quote) {
          print("Chưa lấy được VN-Index. Bạn thử lại sau một lát nhé.", "term-line term-err");
          return;
        }
        printRows([
          ["VN-Index", quote.value + " (" + quote.change + ")"],
          ["Phiên", quote.date],
          ["30 phiên", quote.spark]
        ]);
        print("Nguồn: VNDirect. Không phải lời khuyên đầu tư.");
      },
      tree: function () {
        var names = Object.keys(dirs);
        var lines = names.map(function (name, index) {
          return (index === names.length - 1 ? "└── " : "├── ") + name + "/";
        });
        printPre(["."].concat(lines).join("\n"));
      },
      git: function (args) {
        if (args[0] !== "log") {
          print("Mình chỉ biết git log thôi.", "term-line term-err");
          return;
        }
        printRows((info.changelog || []).map(function (entry) {
          return [entry.date, entry.text];
        }));
      },
      since: function () {
        printRows(info.since || []);
      },
      uptime: function () {
        if (!info.server) return print("Chưa đọc được số liệu máy chủ.", "term-line term-err");
        print("Máy đã chạy " + info.server.uptime + ". Xem 90 ngày qua: cd may-chu");
      },
      fortune: function () {
        print(fortunes[Math.floor(Math.random() * fortunes.length)]);
      },
      cowsay: function (args) {
        var text = args.join(" ").slice(0, 28) || "Mooo";
        var line = new Array(text.length + 3).join("-");
        printPre([
          " " + line,
          "< " + text + " >",
          " " + line,
          "        \\   ^__^",
          "         \\  (oo)\\_______",
          "            (__)\\       )\\/\\",
          "                ||----w |",
          "                ||     ||"
        ].join("\n"));
      },
      history: function () {
        if (!history.length) return print("Bạn chưa gõ lệnh nào.");
        printPre(history.map(function (line, index) {
          return (index + 1) + "  " + line;
        }).join("\n"));
      },
      curl: function () {
        print("Lệnh này dành cho Terminal trên máy bạn. Thử gõ: curl hoangphucle.com");
      },
      clear: function () {
        log.textContent = "";
      },
      sudo: function () {
        print("Bạn không có trong danh sách sudoers. Việc này sẽ được báo cáo. Đùa thôi.");
      },
      rm: function () {
        print("Thôi đừng bạn ơi, máy mình còn phải chạy.");
      },
      exit: function () {
        print("Không thoát được đâu. Nhưng bạn có thể để lại lời nhắn: cd so-luu-but");
      }
    };

    function run(line) {
      var words = line.trim().split(/\s+/);
      var name = words[0].toLowerCase();
      if (!name) return;
      print("$ " + line.trim(), "term-cmd");
      var typed = words.join(" ").toLowerCase();
      var secret = huntSteps.filter(function (step) {
        return step.line === typed;
      })[0];
      if (secret) {
        secret.run();
        markFound(secret);
      } else if (Object.prototype.hasOwnProperty.call(commands, name)) {
        commands[name](words.slice(1));
        beep("enter");
      } else {
        print("bash: " + words[0] + ": không tìm thấy lệnh. Gõ help để xem các lệnh.", "term-line term-err");
        beep("error");
      }
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var line = input.value;
      input.value = "";
      if (line.trim()) {
        history.push(line);
        historyAt = history.length;
        run(line);
      }
    });

    // Trả về false khi không điền được gì, để phím Tab vẫn chuyển sang ô khác như thường.
    function complete() {
      var typed = input.value.replace(/^\s+/, "");
      var parts = typed.split(/\s+/);
      var options, lead;
      if (parts.length === 1) {
        if (!parts[0]) return false;
        options = Object.keys(commands);
        lead = "";
      } else if (parts.length === 2 && parts[0] === "cd") {
        options = Object.keys(dirs);
        lead = "cd ";
      } else if (parts.length === 2 && parts[0] === "sound") {
        options = ["on", "off"];
        lead = "sound ";
      } else if (parts.length === 2 && parts[0] === "git") {
        options = ["log"];
        lead = "git ";
      } else if (parts.length === 2 && parts[0] === "cat") {
        options = files;
        lead = "cat ";
      } else {
        return false;
      }
      var prefix = parts[parts.length - 1].toLowerCase();
      var matches = options.filter(function (option) {
        return option.indexOf(prefix) === 0;
      }).sort();
      if (!matches.length) return false;
      if (matches.length === 1) {
        input.value = lead + matches[0] + (lead ? "" : " ");
        return true;
      }
      var shared = matches[0];
      matches.forEach(function (option) {
        while (option.indexOf(shared) !== 0) shared = shared.slice(0, -1);
      });
      input.value = lead + shared;
      // Đã điền hết phần chung rồi mà còn nhiều lựa chọn thì in ra cho người gõ chọn.
      if (shared === prefix) {
        print("$ " + typed, "term-cmd");
        print(matches.join("   "));
      }
      return true;
    }

    input.addEventListener("keydown", function (event) {
      if (event.key.length === 1 || event.key === "Backspace") beep("key");
      if (event.key === "Tab" && !event.shiftKey) {
        if (complete()) event.preventDefault();
        return;
      }
      if (event.ctrlKey && event.key.toLowerCase() === "l") {
        event.preventDefault();
        commands.clear();
        return;
      }
      if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
      event.preventDefault();
      historyAt += event.key === "ArrowUp" ? -1 : 1;
      historyAt = Math.min(Math.max(historyAt, 0), history.length);
      input.value = history[historyAt] || "";
    });

    if (chips) {
      chips.hidden = false;
      chips.addEventListener("click", function (event) {
        var command = event.target.dataset && event.target.dataset.run;
        if (command) run(command);
      });
    }

    // Bấm vào cửa sổ là gõ được luôn. Máy cảm ứng thì không, để bàn phím khỏi bật lên ngoài ý muốn.
    if (window.matchMedia("(hover: hover)").matches) {
      scroller.addEventListener("click", function (event) {
        if (!event.target.closest("a") && !String(window.getSelection())) input.focus();
      });
    }

    form.hidden = false;
  }

  // Bản đồ kết nối Vườn ghi chú (học từ Obsidian Publish, Quartz): kéo thả, rê chuột tô sáng liên kết, bấm mở bài.
  function setupGardenMap() {
    document.querySelectorAll("[data-garden-map]").forEach(function (box) {
      var canvas = box.querySelector("canvas");
      if (!canvas || !canvas.getContext) return;
      var data;
      try {
        data = JSON.parse(box.dataset.gardenMap || "{}");
      } catch (error) {
        return;
      }
      var rawNodes = Array.isArray(data.nodes) ? data.nodes : [];
      var rawEdges = Array.isArray(data.edges) ? data.edges : [];
      if (rawNodes.length < 2) return;
      box.hidden = false;

      var ctx = canvas.getContext("2d");
      var width = 0;
      var height = parseInt(canvas.getAttribute("height"), 10) || 260;
      var bySlug = {};
      var adj = {};
      var nodes = rawNodes.map(function (item, index) {
        var angle = (index / rawNodes.length) * Math.PI * 2;
        var node = {
          slug: item.slug,
          title: item.title,
          stage: item.stage,
          url: item.url,
          current: !!item.current,
          x: Math.cos(angle) * 70,
          y: Math.sin(angle) * 55,
          vx: 0,
          vy: 0,
          r: item.current ? 7 : item.stage === "evergreen" ? 6 : 5
        };
        bySlug[item.slug] = node;
        adj[item.slug] = {};
        return node;
      });
      var edges = [];
      rawEdges.forEach(function (pair) {
        var a = bySlug[pair[0]];
        var b = bySlug[pair[1]];
        if (a && b) {
          edges.push([a, b]);
          adj[a.slug][b.slug] = true;
          adj[b.slug][a.slug] = true;
        }
      });

      function resize() {
        // Lấy bề ngang phần ruột của khung (trừ viền và lề trong), không thì bản đồ tràn ra mép phải màn hình điện thoại.
        var style = window.getComputedStyle(box);
        var inner = box.clientWidth - (parseFloat(style.paddingLeft) || 0) - (parseFloat(style.paddingRight) || 0);
        width = Math.max(200, Math.floor(inner));
        var dpr = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = width * dpr;
        canvas.height = height * dpr;
        canvas.style.width = width + "px";
        canvas.style.height = height + "px";
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }

      resize();
      var cx = width / 2;
      var cy = height / 2;
      nodes.forEach(function (node, index) {
        if (node.current) {
          node.x = cx;
          node.y = cy;
        } else {
          var angle = (index / nodes.length) * Math.PI * 2;
          node.x = cx + Math.cos(angle) * Math.min(width, height) * 0.3;
          node.y = cy + Math.sin(angle) * Math.min(width, height) * 0.28;
        }
      });

      var hovered = null;
      var dragged = null;
      var downPos = null;
      var moved = false;

      function step() {
        cx = width / 2;
        cy = height / 2;
        for (var i = 0; i < nodes.length; i++) {
          for (var j = i + 1; j < nodes.length; j++) {
            var a = nodes[i];
            var b = nodes[j];
            var dx = b.x - a.x || 0.1;
            var dy = b.y - a.y || 0.1;
            var distSq = Math.max(120, dx * dx + dy * dy);
            var dist = Math.sqrt(distSq);
            var force = 1800 / distSq;
            var fx = (dx / dist) * force;
            var fy = (dy / dist) * force;
            a.vx -= fx;
            a.vy -= fy;
            b.vx += fx;
            b.vy += fy;
          }
        }
        edges.forEach(function (edge) {
          var a = edge[0];
          var b = edge[1];
          var dx = b.x - a.x;
          var dy = b.y - a.y;
          var dist = Math.sqrt(dx * dx + dy * dy) || 1;
          var pull = (dist - 95) * 0.035;
          var fx = (dx / dist) * pull;
          var fy = (dy / dist) * pull;
          a.vx += fx;
          a.vy += fy;
          b.vx -= fx;
          b.vy -= fy;
        });
        var energy = 0;
        var padX = 48;
        var padY = 26;
        nodes.forEach(function (node) {
          if (node === dragged) {
            node.vx = 0;
            node.vy = 0;
            return;
          }
          node.vx += (cx - node.x) * (node.current ? 0.04 : 0.012);
          node.vy += (cy - node.y) * (node.current ? 0.04 : 0.012);
          node.vx *= 0.78;
          node.vy *= 0.78;
          node.x = Math.max(padX, Math.min(width - padX, node.x + node.vx));
          node.y = Math.max(padY, Math.min(height - padY, node.y + node.vy));
          energy += Math.abs(node.vx) + Math.abs(node.vy);
        });
        return energy;
      }

      function draw() {
        var light = document.documentElement.dataset.theme === "light";
        ctx.clearRect(0, 0, width, height);
        edges.forEach(function (edge) {
          var a = edge[0];
          var b = edge[1];
          var active = hovered && (hovered === a || hovered === b);
          var dim = hovered && !active;
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.lineWidth = active ? 1.8 : 1;
          ctx.strokeStyle = light
            ? (active ? "rgba(0, 102, 204, 0.75)" : dim ? "rgba(0, 0, 0, 0.07)" : "rgba(0, 0, 0, 0.18)")
            : (active ? "rgba(90, 255, 122, 0.85)" : dim ? "rgba(90, 255, 122, 0.1)" : "rgba(90, 255, 122, 0.28)");
          ctx.stroke();
        });
        ctx.font = light ? "500 12px -apple-system, BlinkMacSystemFont, sans-serif" : "12px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        nodes.forEach(function (node) {
          var related = !hovered || hovered === node || adj[hovered.slug][node.slug];
          ctx.globalAlpha = related ? 1 : 0.3;
          ctx.beginPath();
          ctx.arc(node.x, node.y, node.r + (hovered === node ? 2 : 0), 0, Math.PI * 2);
          if (light) {
            ctx.fillStyle = node.stage === "evergreen" ? "#0066cc" : node.stage === "growing" ? "#3478f6" : "#86868b";
          } else {
            ctx.fillStyle = node.stage === "evergreen" ? "#5aff7a" : node.stage === "growing" ? "#9be8a8" : "#6d9174";
          }
          ctx.fill();
          if (node.current || hovered === node) {
            ctx.lineWidth = 2;
            ctx.strokeStyle = light ? "#1d1d1f" : "#e8ffe8";
            ctx.stroke();
          }
          var label = node.title.length > 26 ? node.title.slice(0, 25) + "…" : node.title;
          ctx.fillStyle = light ? "#1d1d1f" : "#d8f5dc";
          ctx.fillText(label, node.x, node.y + node.r + 5);
        });
        ctx.globalAlpha = 1;
      }

      // Chạy trước vài chục bước để bố cục ổn định ngay khi hiện ra.
      for (var k = 0; k < 120; k++) step();
      draw();

      var raf = 0;
      function animate() {
        raf = 0;
        var energy = step();
        draw();
        if (dragged || energy > 0.15) raf = requestAnimationFrame(animate);
      }

      function wake() {
        if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
          step();
          draw();
          return;
        }
        if (!raf) raf = requestAnimationFrame(animate);
      }

      function hit(clientX, clientY) {
        var rect = canvas.getBoundingClientRect();
        var x = clientX - rect.left;
        var y = clientY - rect.top;
        for (var i = nodes.length - 1; i >= 0; i--) {
          var dx = nodes[i].x - x;
          var dy = nodes[i].y - y;
          if (dx * dx + dy * dy <= 256) return { node: nodes[i], x: x, y: y };
        }
        return { node: null, x: x, y: y };
      }

      canvas.addEventListener("pointerdown", function (event) {
        var found = hit(event.clientX, event.clientY);
        if (!found.node) return;
        dragged = found.node;
        hovered = found.node;
        downPos = { x: found.x, y: found.y };
        moved = false;
        if (canvas.setPointerCapture) canvas.setPointerCapture(event.pointerId);
        wake();
      });

      canvas.addEventListener("pointermove", function (event) {
        var found = hit(event.clientX, event.clientY);
        if (dragged) {
          if (downPos && (Math.abs(found.x - downPos.x) > 5 || Math.abs(found.y - downPos.y) > 5)) moved = true;
          dragged.x = Math.max(40, Math.min(width - 40, found.x));
          dragged.y = Math.max(24, Math.min(height - 24, found.y));
          wake();
          return;
        }
        if (found.node !== hovered) {
          hovered = found.node;
          canvas.style.cursor = hovered ? "pointer" : "default";
          draw();
        }
      });

      function release() {
        if (dragged && !moved && dragged.url) {
          window.location.href = dragged.url;
        }
        dragged = null;
        downPos = null;
        wake();
      }

      canvas.addEventListener("pointerup", release);
      canvas.addEventListener("pointercancel", function () { dragged = null; downPos = null; draw(); });
      canvas.addEventListener("pointerleave", function () {
        if (!dragged && hovered) {
          hovered = null;
          canvas.style.cursor = "default";
          draw();
        }
      });
      window.addEventListener("resize", function () {
        resize();
        for (var n = 0; n < 30; n++) step();
        draw();
      });
      document.addEventListener("theme-changed", draw);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-counter-for]").forEach(function (counter) {
      var field = document.getElementById(counter.dataset.counterFor);
      if (!field) return;
      var update = function () {
        counter.textContent = field.value.length + "/" + field.maxLength;
      };
      update();
      field.addEventListener("input", update);
    });

    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (!window.confirm(form.dataset.confirm)) event.preventDefault();
      });
    });

    setupReader();
    setupTheme();
    setupDisplaySettings();
    setupPalette();
    setupToc();
    setupOffline();
    setupShare();
    setupResume();
    setupLiveBoard();
    setupSpotifyPlayer();
    setupListening();
    setupBoardNews();
    setupStatusHub();
    setupGuestbookReactions();
    setupYearStory();
    setupDirectory();
    setupCorner();
    setupPreviews();
    setupStack();
    setupGardenMap();
    setupClock();
    setupWeight();
    setupShell();
    setupPortrait();
    setupPresence();
    setupTimeMachine();
  });

  // Số người đang xem trang (chân trang). Trang báo về máy chủ khoảng 20 giây một lần, chỉ khi tab đang mở trước mắt.
  // Máy chủ chỉ giữ trong bộ nhớ 45 giây. Nhịp đầu tiên còn xác nhận lượt mở trang là người thật để được đếm
  // (loc_bot.py, xem trang Quyền riêng tư).
  function setupPresence() {
    var badge = document.querySelector("[data-presence]");
    if (!badge || !window.fetch) return;
    var english = Boolean(badge.dataset.presenceEn);
    // Mã ngẫu nhiên của lần mở trang này, để máy chủ xác nhận đúng lượt trong nhật ký dù nhịp đi bằng IP khác.
    var mark = badge.dataset.presenceMa || "";
    var timer = null;

    function show(data) {
      if (!data || typeof data.count !== "number" || data.count < 1) return;
      var others = (data.pages || []).slice(0, 3).map(function (page) {
        return page[0] + (page[1] > 1 ? " ×" + page[1] : "");
      }).join(", ");
      if (english) {
        badge.textContent = data.count === 1 ? "1 reader here (you)" : data.count + " readers here now";
      } else {
        badge.textContent = data.count === 1 ? "Đang xem: 1 người (là bạn)" : "Đang xem: " + data.count + " người";
      }
      badge.title = (english ? "Where: " : "Đang ở mục: ") + others;
      badge.hidden = false;
    }

    function ping() {
      if (document.hidden) return;
      fetch(badge.dataset.presence + "?o=" + encodeURIComponent(window.location.pathname) +
          (mark ? "&m=" + encodeURIComponent(mark) : ""), {
        cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" }
      }).then(function (response) {
        return response.ok ? response.json() : null;
      }).then(show).catch(function () {
        // Mất mạng thì bỏ qua, lần sau thử lại.
      });
    }

    ping();
    timer = window.setInterval(ping, 20000);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) ping();
    });
    window.addEventListener("pagehide", function () {
      window.clearInterval(timer);
    });
  }

  // Cỗ máy thời gian: kéo thanh trượt để nhảy tới một ngày. Không có JavaScript thì vẫn còn hai nút ngày trước, ngày sau.
  function setupTimeMachine() {
    var form = document.querySelector("[data-time-machine]");
    if (!form) return;
    var slider = form.querySelector("input[type=range]");
    var label = form.querySelector("[data-time-label]");
    var first = form.dataset.first.split("-").map(Number);

    function dayAt(offset) {
      var day = new Date(Date.UTC(first[0], first[1] - 1, first[2] + offset));
      var parts = [day.getUTCFullYear(), day.getUTCMonth() + 1, day.getUTCDate()].map(function (part) {
        return (part < 10 ? "0" : "") + part;
      });
      return { iso: parts.join("-"), text: parts[2] + "/" + parts[1] + "/" + parts[0] };
    }

    slider.addEventListener("input", function () {
      if (label) label.textContent = dayAt(Number(slider.value)).text;
    });
    slider.addEventListener("change", function () {
      window.location.href = form.dataset.base + dayAt(Number(slider.value)).iso;
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
    });
  }
})();
