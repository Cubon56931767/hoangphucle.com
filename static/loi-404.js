/* Trò chơi nhỏ ở trang 404: nhặt lại đường dẫn. Đi cùng templates/loi_404.html, loi_404.py và
   frontend/styles/pages/loi-404.css. Chỉ trang 404 nạp file này. Không có JavaScript thì phần trò chơi ẩn đi,
   trang vẫn còn đủ gợi ý và các link chính.

   Cách chơi: địa chỉ khách gõ vỡ thành từng chữ rơi từ trên xuống. Chiếc Mac Mini [·] ở đáy chạy qua lại hứng
   đúng chữ còn thiếu theo thứ tự. Hứng nhầm chữ khác là thành lỗi gõ, phải hứng dấu < (phím xoá) để xoá.
   Gom đủ một đường dẫn thì được thưởng và sang đường dẫn kế tiếp. Mỗi ván 60 giây.
   Máy bật giảm chuyển động (của máy hay trong Tuỳ chỉnh hiển thị): chữ không tự rơi, mỗi bước khách đi là một
   nhịp, mỗi ván 150 bước.

   Phần đầu (core) là các phép tính thuần, không đụng tới trang, để kiểm thử bằng Node (tests/test_loi_404.py).
   Lưới chỉ dùng chữ ASCII và dấu · (có sẵn trong font mono của trang), để các cột luôn thẳng hàng. */
(function () {
  "use strict";

  var COLS = 21;
  var ROWS = 12;
  // Chế độ từng bước: bàn thấp hơn, để chữ không phải rơi quá nhiều bước mới tới tay.
  var STEP_ROWS = 8;
  var ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789/-";
  var UNDO = "<";
  var TYPOS_MAX = 3;
  var PATH_BONUS = 50;

  // Số ngẫu nhiên có hạt giống (mulberry32): cùng hạt giống thì cùng một ván, kiểm thử lặp lại được.
  function makeRng(seed) {
    var value = (seed >>> 0) || 1;
    return function () {
      value = (value + 0x6d2b79f5) >>> 0;
      var mixed = Math.imul(value ^ (value >>> 15), 1 | value);
      mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
      return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
    };
  }

  // Đường dẫn để chơi: chữ thường không dấu, chỉ chữ, số, / và -. Quá dài thì lấy đoạn cuối. Không hợp lệ thì "".
  function cleanTarget(text) {
    var folded = String(text || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
    var kept = folded.replace(/[^a-z0-9/-]/g, "").replace(/\/{2,}/g, "/").replace(/\/+$/, "");
    if (kept.charAt(0) !== "/") kept = "/" + kept;
    if (kept.length > 16) {
      kept = "/" + kept.split("/").pop().replace(/^\d{4}-\d{2}-\d{2}-/, "").slice(0, 15).replace(/^-+|-+$/g, "");
    }
    return kept.length >= 2 ? kept : "";
  }

  function targetsFrom(list) {
    var seen = {};
    var found = [];
    (list || []).concat(["/phan-tich", "/thi-truong", "/vuon", "/so-luu-but"]).forEach(function (item) {
      var clean = cleanTarget(item);
      if (clean && !seen[clean]) {
        seen[clean] = true;
        found.push(clean);
      }
    });
    return found;
  }

  function newGame(options) {
    options = options || {};
    var targets = targetsFrom(options.targets);
    return {
      cols: options.cols || COLS,
      rows: options.rows || (options.stepMode ? STEP_ROWS : ROWS),
      stepMode: !!options.stepMode,
      targets: targets,
      targetIndex: 0,
      target: targets[0],
      pos: 0,
      typed: [],
      x: Math.floor((options.cols || COLS) / 2),
      items: [],
      score: 0,
      combo: 0,
      level: 0,
      paths: 0,
      ticks: 0,
      clock: 0,
      timeLeft: options.roundMs || 60000,
      stepsLeft: options.roundSteps || 150,
      over: false
    };
  }

  // Thứ khách cần hứng lúc này: dấu xoá khi đang có lỗi gõ, không thì chữ kế tiếp của đường dẫn.
  function wanted(state) {
    return state.typed.length ? UNDO : state.target.charAt(state.pos);
  }

  // Mac Mini rộng 3 ô, đứng giữa ở cột x. Chữ ở hàng cuối và nằm trong 3 ô đó là hứng được.
  function overlaps(itemX, playerX) {
    return Math.abs(itemX - playerX) <= 1;
  }

  function clampX(state, x) {
    return Math.max(1, Math.min(state.cols - 2, x));
  }

  // Nhịp rơi nhanh dần sau mỗi đường dẫn gom xong.
  function tickMs(level) {
    return Math.max(120, 210 - level * 20);
  }

  // Mỗi mấy nhịp thì rơi thêm một chữ: hai nhịp một chữ, từ đường dẫn thứ tư thì nhịp nào cũng rơi.
  function spawnEvery(level) {
    return level >= 3 ? 1 : 2;
  }

  // Điểm cho một chữ đúng: 10, cứ 5 chữ đúng liền nhau thì nhân thêm một, tối đa gấp 4.
  function pointsFor(combo) {
    return 10 * Math.min(4, 1 + Math.floor(Math.max(0, combo - 1) / 5));
  }

  function betterBest(best, score) {
    var old = Math.max(0, parseInt(best, 10) || 0);
    return score > old ? score : old;
  }

  // Một chữ rơi vào Mac Mini. Trả về sự kiện để trang báo cho khách.
  function catchChar(state, ch) {
    if (state.typed.length) {
      if (ch === UNDO) {
        state.typed.pop();
        state.score += 2;
        return { kind: "xoa", ch: ch, points: 2 };
      }
      if (state.typed.length < TYPOS_MAX) state.typed.push(ch);
      state.combo = 0;
      return { kind: "sai", ch: ch, points: 0 };
    }
    if (ch === state.target.charAt(state.pos)) {
      state.pos += 1;
      state.combo += 1;
      var points = pointsFor(state.combo);
      state.score += points;
      if (state.pos >= state.target.length) {
        var done = state.target;
        state.score += PATH_BONUS;
        state.paths += 1;
        state.level += 1;
        state.targetIndex = (state.targetIndex + 1) % state.targets.length;
        state.target = state.targets[state.targetIndex];
        state.pos = 0;
        // Chữ của đường dẫn cũ còn đang rơi thì dọn đi, đường dẫn mới bắt đầu sạch sẽ.
        state.items = [];
        return { kind: "xong", ch: ch, points: points + PATH_BONUS, path: done, next: state.target };
      }
      return { kind: "dung", ch: ch, points: points };
    }
    if (ch === UNDO) return { kind: "trong", ch: ch, points: 0 };
    state.typed.push(ch);
    state.combo = 0;
    return { kind: "sai", ch: ch, points: 0 };
  }

  // Hứng mọi chữ đang nằm ở hàng cuối, ngay trên Mac Mini.
  function collect(state) {
    var events = [];
    var bottom = state.rows - 1;
    var kept = [];
    var items = state.items;
    state.items = kept;
    for (var index = 0; index < items.length; index++) {
      var item = items[index];
      if (item.y === bottom && overlaps(item.x, state.x)) {
        var before = state.items;
        var event = catchChar(state, item.ch);
        events.push(event);
        // catchChar dọn sạch chữ khi xong một đường dẫn: các chữ còn lại trong lượt này cũng bỏ.
        if (state.items !== before) return events;
      } else {
        kept.push(item);
      }
    }
    return events;
  }

  function pickChar(state, rng) {
    var need = wanted(state);
    var roll = rng();
    if (roll < 0.55) return need;
    if (roll < 0.6) return UNDO;
    var pool = ALPHABET.replace(need, "");
    // Chữ nhiễu hay lấy từ chính đường dẫn, để khách phải nhìn kỹ thứ tự.
    if (rng() < 0.5) pool = state.target.split("").filter(function (ch) { return ch !== need; }).join("") || pool;
    return pool.charAt(Math.floor(rng() * pool.length));
  }

  function spawn(state, rng) {
    var tries = 0;
    var x;
    do {
      x = Math.floor(rng() * state.cols);
      tries += 1;
    } while (tries < 6 && state.items.some(function (item) { return item.x === x && item.y < 2; }));
    var item = { x: x, y: 0, ch: pickChar(state, rng) };
    state.items.push(item);
    return item;
  }

  // Một nhịp: mọi chữ rơi xuống một hàng, chữ chạm đáy mà không ai hứng thì mất, rồi có thể rơi thêm chữ mới.
  function tick(state, rng) {
    var events = [];
    state.ticks += 1;
    var need = wanted(state);
    state.items = state.items.filter(function (item) {
      item.y += 1;
      if (item.y >= state.rows) {
        if (item.ch === need) {
          state.combo = 0;
          events.push({ kind: "lo", ch: item.ch, points: 0 });
        }
        return false;
      }
      return true;
    });
    events = events.concat(collect(state));
    if ((state.ticks - 1) % spawnEvery(state.level) === 0 || !state.items.length) spawn(state, rng);
    return events;
  }

  // Chế độ thường: thời gian trôi ms mili giây. Đủ một nhịp thì chữ rơi một hàng.
  function advance(state, ms, rng) {
    var events = [];
    if (state.over) return events;
    var left = Math.max(0, Math.min(ms, state.timeLeft));
    state.timeLeft -= left;
    state.clock += left;
    while (state.clock >= tickMs(state.level)) {
      state.clock -= tickMs(state.level);
      events = events.concat(tick(state, rng));
    }
    if (state.timeLeft <= 0) state.over = true;
    return events;
  }

  // Khách bước sang trái (-1), phải (1) hay đứng yên (0). Chế độ thường thì chỉ di chuyển rồi hứng.
  function move(state, dir) {
    if (state.over) return [];
    state.x = clampX(state, state.x + dir);
    return collect(state);
  }

  // Chế độ từng bước (giảm chuyển động): mỗi bước của khách là một nhịp rơi.
  function step(state, dir, rng) {
    if (state.over) return [];
    var events = move(state, dir).concat(tick(state, rng));
    state.stepsLeft -= 1;
    if (state.stepsLeft <= 0) state.over = true;
    return events;
  }

  // Lưới để vẽ: ROWS hàng, mỗi ô là [chữ, loại]. Loại: "" ô trống, "can" chữ cần hứng, "xoa" dấu xoá (luôn một màu
  // riêng, cần hay không), "nhieu" chữ khác, "may" Mac Mini.
  function grid(state) {
    var rows = [];
    var need = wanted(state);
    for (var y = 0; y < state.rows; y++) {
      var row = [];
      for (var x = 0; x < state.cols; x++) row.push([" ", ""]);
      rows.push(row);
    }
    var bottom = rows[state.rows - 1];
    bottom[state.x - 1] = ["[", "may"];
    bottom[state.x] = ["·", "may"];
    bottom[state.x + 1] = ["]", "may"];
    state.items.forEach(function (item) {
      if (item.y < 0 || item.y >= state.rows || item.x < 0 || item.x >= state.cols) return;
      if (item.y === state.rows - 1 && overlaps(item.x, state.x)) return;
      var kind = item.ch === UNDO ? "xoa" : item.ch === need ? "can" : "nhieu";
      rows[item.y][item.x] = [item.ch, kind];
    });
    return rows;
  }

  // Màn hình chờ: các chữ của đường dẫn nằm rải rác như vừa rơi vỡ. Đứng yên, không chuyển động.
  function scatter(state, rng) {
    var chars = state.target.split("");
    state.items = chars.map(function (ch, index) {
      return { x: Math.floor(rng() * state.cols), y: 1 + ((index * 3 + Math.floor(rng() * 3)) % (state.rows - 3)), ch: ch };
    });
    return state;
  }

  var core = {
    COLS: COLS, ROWS: ROWS, STEP_ROWS: STEP_ROWS, ALPHABET: ALPHABET, UNDO: UNDO, TYPOS_MAX: TYPOS_MAX, PATH_BONUS: PATH_BONUS,
    makeRng: makeRng, cleanTarget: cleanTarget, targetsFrom: targetsFrom, newGame: newGame, wanted: wanted,
    overlaps: overlaps, clampX: clampX, tickMs: tickMs, pointsFor: pointsFor, betterBest: betterBest,
    catchChar: catchChar, collect: collect, spawn: spawn, tick: tick, advance: advance, move: move, step: step,
    grid: grid, scatter: scatter
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = core;
    return;
  }
  if (typeof document === "undefined") return;

  // --- Phần trên trang ---

  var BEST_KEY = "loi-404-ky-luc";
  var docRoot = document.documentElement;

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
      // Trình duyệt chặn lưu (cửa sổ ẩn danh...) thì chỉ là không nhớ được kỷ lục.
    }
  }

  function escapeChar(ch) {
    return ch === "<" ? "&lt;" : ch === ">" ? "&gt;" : ch === "&" ? "&amp;" : ch;
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
  else setup();

  function setup() {
    var box = document.querySelector("[data-l404]");
    if (!box) return;
    var board = box.querySelector("[data-l404-ban]");
    var screen = box.querySelector("[data-l404-luoi]");
    var scoreBox = box.querySelector("[data-l404-diem]");
    var bestBox = box.querySelector("[data-l404-ky-luc]");
    var leftBox = box.querySelector("[data-l404-con]");
    var targetBox = box.querySelector("[data-l404-muc]");
    var flashBox = box.querySelector("[data-l404-nhay]");
    var news = box.querySelector("[data-l404-tin]");
    var howTo = box.querySelector("[data-l404-cach-choi]");
    var startButton = box.querySelector("[data-l404-bat-dau]");
    var pauseButton = box.querySelector("[data-l404-tam-dung]");
    var leftButton = box.querySelector("[data-l404-trai]");
    var rightButton = box.querySelector("[data-l404-phai]");
    var stayButton = box.querySelector("[data-l404-dung-yen]");
    if (!board || !screen || !targetBox || !startButton || !pauseButton || !leftButton || !rightButton) return;

    var targets = [];
    try {
      targets = JSON.parse(box.getAttribute("data-l404-dich") || "[]");
    } catch (error) {
      targets = [];
    }
    var motionQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
    function calm() {
      return (motionQuery && motionQuery.matches) || docRoot.getAttribute("data-motion") === "reduce";
    }

    var rng = makeRng(Date.now() % 4294967296);
    var state = scatter(newGame({ targets: targets }), makeRng(404));
    var playing = false;
    var paused = false;
    var frame = 0;
    var last = 0;
    var drawn = "";
    var flashTimer = 0;
    var endedAt = 0;
    var best = betterBest(recall(BEST_KEY), 0);

    function setHowTo(stepMode) {
      if (!howTo) return;
      howTo.textContent = stepMode
        ? "Máy bạn đang bật giảm chuyển động, nên chữ chỉ rơi khi bạn đi một bước. Mỗi ván 150 bước. "
          + "Phím ← → (hoặc A, D) để đi, phím ↓ (hoặc S) để đứng yên một nhịp. Điện thoại: chạm nút ◀ ↓ ▶."
        : "Mỗi ván 60 giây. Phím ← → (hoặc A, D) để đi, phím cách để bắt đầu hay tạm dừng. "
          + "Điện thoại: chạm nút ◀ ▶ hoặc chạm hai nửa bàn chơi.";
      if (stayButton) stayButton.hidden = !stepMode;
    }

    function say(text) {
      if (news) news.textContent = text;
    }

    function flash(text, kind) {
      if (!flashBox) return;
      flashBox.textContent = text;
      flashBox.className = "l404-nhay l404-nhay-" + kind;
      window.clearTimeout(flashTimer);
      flashTimer = window.setTimeout(function () { flashBox.textContent = ""; }, 900);
    }

    function drawTarget() {
      var parts = [];
      var done = state.target.slice(0, state.pos);
      var rest = state.target.slice(state.pos);
      if (done) parts.push('<span class="l404-da">' + done.split("").map(escapeChar).join("") + "</span>");
      if (state.typed.length) parts.push('<span class="l404-sai">' + state.typed.map(escapeChar).join("") + "</span>");
      if (state.typed.length) {
        parts.push('<span class="l404-can-xoa" title="Hứng dấu &lt; để xoá">&lt;</span>');
        parts.push('<span class="l404-con-lai">' + rest.split("").map(escapeChar).join("") + "</span>");
      } else {
        parts.push('<span class="l404-ke">' + escapeChar(rest.charAt(0)) + "</span>");
        parts.push('<span class="l404-con-lai">' + rest.slice(1).split("").map(escapeChar).join("") + "</span>");
      }
      targetBox.innerHTML = parts.join("");
    }

    function draw(force) {
      var left = state.stepMode ? state.stepsLeft + " bước" : Math.ceil(state.timeLeft / 1000) + " giây";
      var key = [state.ticks, state.x, state.score, state.pos, state.typed.length, state.target, left, state.items.length].join("|");
      if (!force && key === drawn) return;
      drawn = key;
      var lines = grid(state).map(function (row) {
        var html = "";
        var open = null;
        row.forEach(function (cell) {
          if (cell[1] !== open) {
            if (open) html += "</span>";
            if (cell[1]) html += '<span class="l404-o-' + cell[1] + '">';
            open = cell[1] || null;
          }
          html += escapeChar(cell[0]);
        });
        if (open) html += "</span>";
        return html;
      });
      lines.push('<span class="l404-dat">' + new Array(state.cols + 1).join("-") + "</span>");
      screen.innerHTML = lines.join("\n");
      if (scoreBox) scoreBox.textContent = String(state.score);
      if (bestBox) bestBox.textContent = String(Math.max(best, state.score));
      if (leftBox) leftBox.textContent = left;
      drawTarget();
    }

    function react(events) {
      events.forEach(function (event) {
        if (event.kind === "dung") flash("+" + event.points, "dung");
        else if (event.kind === "xoa") flash("đã xoá", "xoa");
        else if (event.kind === "sai") flash("gõ nhầm " + event.ch, "sai");
        else if (event.kind === "lo") flash("lỡ mất " + event.ch, "lo");
        else if (event.kind === "trong") flash("chưa có gì để xoá", "lo");
        else if (event.kind === "xong") {
          flash("+" + event.points, "xong");
          say("Xong " + event.path + ", cộng " + PATH_BONUS + " điểm thưởng. Tiếp theo: " + event.next + ".");
        }
      });
    }

    function stopLoop() {
      if (frame) window.cancelAnimationFrame(frame);
      frame = 0;
    }

    function loop(now) {
      frame = 0;
      if (!playing || paused) return;
      var elapsed = last ? Math.min(100, Math.max(0, now - last)) : 0;
      last = now;
      react(advance(state, elapsed, rng));
      draw(false);
      if (state.over) finish();
      else frame = window.requestAnimationFrame(loop);
    }

    function finish() {
      playing = false;
      paused = false;
      endedAt = Date.now();
      stopLoop();
      var record = state.score > best && state.score > 0;
      best = betterBest(best, state.score);
      if (record) remember(BEST_KEY, String(best));
      draw(true);
      pauseButton.disabled = true;
      pauseButton.textContent = "Tạm dừng";
      startButton.textContent = "Chơi lại";
      var how = state.stepMode ? "Hết lượt!" : "Hết giờ!";
      say(how + " Bạn gom được " + state.paths + " đường dẫn, " + state.score + " điểm." + (record ? " Kỷ lục mới!" : "")
        + " Bấm Chơi lại để thử ván nữa.");
    }

    function begin() {
      stopLoop();
      state = newGame({ targets: targets, stepMode: calm() });
      setHowTo(state.stepMode);
      playing = true;
      paused = false;
      last = 0;
      startButton.textContent = "Chơi lại";
      pauseButton.disabled = state.stepMode;
      pauseButton.textContent = "Tạm dừng";
      // Rơi sẵn một chữ để bàn chơi không trống lúc đầu.
      spawn(state, rng);
      draw(true);
      say("Bắt đầu! Gom lại " + state.target + ".");
      board.focus({ preventScroll: true });
      if (!state.stepMode) frame = window.requestAnimationFrame(loop);
    }

    function setPaused(on, why) {
      if (!playing || state.stepMode || paused === on) return;
      paused = on;
      pauseButton.textContent = on ? "Tiếp tục" : "Tạm dừng";
      box.classList.toggle("l404-tam-dung", on);
      if (on) {
        stopLoop();
        say(why || "Tạm dừng. Bấm Tiếp tục hoặc phím cách để chơi tiếp.");
      } else {
        last = 0;
        say("Chơi tiếp nào.");
        board.focus({ preventScroll: true });
        frame = window.requestAnimationFrame(loop);
      }
    }

    // Vừa hết ván mà khách còn đang chạm bàn chơi hay nút: chờ một giây rồi mới cho bắt đầu ván mới.
    function ready() {
      return Date.now() - endedAt > 1000;
    }

    function go(dir) {
      if (!playing) {
        if (ready()) begin();
        return;
      }
      if (paused) return;
      var events = state.stepMode ? step(state, dir, rng) : move(state, dir);
      react(events);
      draw(false);
      if (state.over) finish();
    }

    board.addEventListener("keydown", function (event) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      var key = event.key;
      var handled = true;
      // Phím mũi tên chỉ để đi trong ván. Bắt đầu ván bằng phím cách, Enter hay nút, để lỡ giữ phím lúc hết ván
      // cũng không vô tình mở ván mới.
      if (key === "ArrowLeft" || key === "a" || key === "A") {
        if (playing) go(-1);
      } else if (key === "ArrowRight" || key === "d" || key === "D") {
        if (playing) go(1);
      }
      else if ((key === "ArrowDown" || key === "s" || key === "S") && playing && state.stepMode) go(0);
      else if (key === " " || key === "Spacebar" || key === "Enter") {
        if (!playing) {
          if (ready()) begin();
        } else setPaused(!paused);
      } else if ((key === "Escape" || key === "p" || key === "P") && playing) setPaused(!paused);
      else handled = false;
      if (handled) {
        // Phím của trò chơi không được tới phím tắt chung của trang (t đổi giao diện, / tìm nhanh...).
        event.preventDefault();
        event.stopPropagation();
      } else if (playing && key.length === 1) {
        // Đang chơi mà lỡ bấm chữ khác: cũng không để nó đổi giao diện hay mở bảng tìm giữa ván.
        event.stopPropagation();
      }
    });

    board.addEventListener("pointerdown", function (event) {
      if (event.button && event.button !== 0) return;
      if (!playing) {
        if (ready()) begin();
        return;
      }
      var edge = board.getBoundingClientRect();
      go(event.clientX < edge.left + edge.width / 2 ? -1 : 1);
    });

    leftButton.addEventListener("click", function () { go(-1); });
    rightButton.addEventListener("click", function () { go(1); });
    if (stayButton) stayButton.addEventListener("click", function () { go(0); });
    startButton.addEventListener("click", begin);
    pauseButton.addEventListener("click", function () { setPaused(!paused); });

    // Chuyển tab hay thu nhỏ cửa sổ thì dừng ván, đồng hồ không chạy khi khách không nhìn.
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) setPaused(true, "Tạm dừng vì bạn rời tab. Bấm Tiếp tục khi sẵn sàng.");
    });

    setHowTo(calm());
    box.hidden = false;
    draw(true);
  }
})();
