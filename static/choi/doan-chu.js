/* Đoán chữ kinh tế mỗi ngày (/choi/doan-chu, tro_choi.daily_puzzle). Chạy hẳn trong trình duyệt; kết quả lưu localStorage. */
(function () {
  "use strict";
  var root = document.querySelector("[data-dc]");
  if (!root) return;
  var TRIES = 6;
  var secret;
  try {
    secret = JSON.parse(decodeURIComponent(escape(atob(root.dataset.secret))));
  } catch (e) { return; }
  var answerWords = secret.words;
  var answer = answerWords.join("");
  var pattern = answerWords.map(function (w) { return w.length; });
  var grid = root.querySelector("[data-dc-grid]");
  var form = root.querySelector("[data-dc-form]");
  var input = form.querySelector("input");
  var msg = root.querySelector("[data-dc-msg]");
  var done = root.querySelector("[data-dc-done]");
  var KEY = "doan-chu-" + root.dataset.day;
  var STATS = "doan-chu-thong-ke";

  var store = Choi.nho;

  function fold(text) {
    return String(text).toLowerCase().replace(/đ/g, "d").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z]/g, "");
  }

  // Chấm kiểu Wordle: đúng chỗ trước, rồi chữ có mặt (đếm số lần còn lại để không tô vàng thừa).
  function score(guess) {
    var result = new Array(answer.length).fill("khong");
    var left = {};
    for (var i = 0; i < answer.length; i++) {
      if (guess[i] === answer[i]) result[i] = "dung";
      else left[answer[i]] = (left[answer[i]] || 0) + 1;
    }
    for (var j = 0; j < answer.length; j++) {
      if (result[j] !== "dung" && left[guess[j]]) { result[j] = "co"; left[guess[j]] -= 1; }
    }
    return result;
  }

  var state = store(KEY) || { guesses: [], finished: false, won: false };
  var WORDS = { dung: "đúng chỗ", co: "có trong đáp án, sai chỗ", khong: "không có" };

  function draw() {
    grid.innerHTML = "";
    for (var row = 0; row < TRIES; row++) {
      var guess = state.guesses[row];
      var marks = guess ? score(guess) : null;
      var line = document.createElement("div");
      line.className = "dc-hang";
      var index = 0;
      pattern.forEach(function (size) {
        var word = document.createElement("span");
        word.className = "dc-tu";
        for (var k = 0; k < size; k++, index++) {
          var cell = document.createElement("span");
          var letter = guess ? guess[index].toUpperCase() : "";
          cell.className = "dc-o-chu" + (marks ? " dc-" + marks[index] : "");
          cell.textContent = letter;
          if (marks) cell.setAttribute("aria-label", "Chữ " + letter + ", " + WORDS[marks[index]]);
          word.appendChild(cell);
        }
        line.appendChild(word);
      });
      if (guess) line.setAttribute("aria-label", "Lần " + (row + 1));
      grid.appendChild(line);
    }
    if (state.finished) finish();
  }

  function finish() {
    form.hidden = true;
    done.hidden = false;
    root.querySelector("[data-dc-answer]").textContent = secret.term;
    msg.textContent = state.won ? "Chính xác! Bạn đoán ra sau " + state.guesses.length + " lần." : "Hết lượt rồi. Mai có câu mới nhé.";
    var stats = store(STATS) || { played: 0, won: 0, streak: 0, best: 0, last: "" };
    root.querySelector("[data-dc-stats]").textContent = "Đã chơi " + stats.played + " ngày, thắng " + stats.won + ", chuỗi hiện tại " + stats.streak + ", dài nhất " + stats.best + ".";
  }

  function record(won) {
    var stats = store(STATS) || { played: 0, won: 0, streak: 0, best: 0, last: "" };
    if (stats.last === root.dataset.day) return;
    var yesterday = new Date(root.dataset.day + "T00:00:00");
    yesterday.setDate(yesterday.getDate() - 1);
    var y = yesterday.getFullYear() + "-" + String(yesterday.getMonth() + 1).padStart(2, "0") + "-" + String(yesterday.getDate()).padStart(2, "0");
    stats.played += 1;
    if (won) { stats.won += 1; stats.streak = stats.last === y ? stats.streak + 1 : 1; stats.best = Math.max(stats.best, stats.streak); }
    else stats.streak = 0;
    stats.last = root.dataset.day;
    store(STATS, stats);
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (state.finished) return;
    var guess = fold(input.value);
    if (guess.length !== answer.length) {
      msg.textContent = "Đáp án có " + answer.length + " chữ cái (" + pattern.join(" + ") + "), bạn đang gõ " + guess.length + ".";
      return;
    }
    state.guesses.push(guess);
    if (guess === answer) { state.finished = true; state.won = true; record(true); }
    else if (state.guesses.length >= TRIES) { state.finished = true; record(false); }
    else msg.textContent = "Còn " + (TRIES - state.guesses.length) + " lần.";
    store(KEY, state);
    input.value = "";
    draw();
  });

  root.querySelector("[data-dc-share]").addEventListener("click", function () {
    var squares = { dung: "🟩", co: "🟨", khong: "⬛" };
    var lines = state.guesses.map(function (g) {
      var marks = score(g), out = "", index = 0;
      pattern.forEach(function (size, w) { if (w) out += " "; for (var k = 0; k < size; k++, index++) out += squares[marks[index]]; });
      return out;
    });
    var text = "Đoán chữ kinh tế #" + root.dataset.number + " " + (state.won ? state.guesses.length : "X") + "/6\n" + lines.join("\n") + "\nhoangphucle.com/choi/doan-chu";
    var copied = root.querySelector("[data-dc-copied]");
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () { copied.textContent = "Đã chép."; }, function () { copied.textContent = text; });
    else copied.textContent = text;
  });

  draw();
})();
