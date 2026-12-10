/* Gõ tiếng Việt nhanh (/choi/go-phim): đo từ mỗi phút và tỉ lệ ký tự đúng trên 5 câu. */
(function () {
  "use strict";
  var root = document.querySelector("[data-gp]");
  if (!root) return;
  var all = JSON.parse(root.dataset.sentences || "[]");
  var target = root.querySelector("[data-gp-target]");
  var input = root.querySelector("[data-gp-input]");
  var stats = root.querySelector("[data-gp-stats]");
  var done = root.querySelector("[data-gp-done]");
  var ROUNDS = 5;
  var order, index, startAt, typedChars, rightChars, result;

  function nfc(text) { return String(text).normalize("NFC"); }

  function reset() {
    order = all.slice().sort(function () { return Math.random() - 0.5; }).slice(0, ROUNDS);
    index = 0; startAt = 0; typedChars = 0; rightChars = 0; result = null;
    done.hidden = true; input.disabled = false; input.value = "";
    show();
    input.focus();
  }

  function show() {
    target.textContent = order[index] || "";
    stats.textContent = "Câu " + (index + 1) + "/" + order.length;
  }

  function compare(typed, goal) {
    var right = 0;
    for (var i = 0; i < typed.length; i++) if (typed[i] === goal[i]) right++;
    return right;
  }

  input.addEventListener("input", function () {
    if (!startAt) startAt = Date.now();
    var typed = nfc(input.value);
    var goal = nfc(order[index]);
    if (typed.length >= goal.length || /\n$/.test(input.value)) {
      typed = typed.replace(/\n$/, "");
      typedChars += goal.length;
      rightChars += compare(typed, goal);
      index++;
      input.value = "";
      if (index >= order.length) return finish();
      show();
    }
  });

  function finish() {
    var minutes = (Date.now() - startAt) / 60000;
    var words = order.join(" ").split(/\s+/).length;
    var wpm = Math.round(words / Math.max(minutes, 0.05));
    var accuracy = Math.round(rightChars / Math.max(typedChars, 1) * 100);
    result = { wpm: Math.min(wpm, 200), accuracy: accuracy };
    input.disabled = true;
    done.hidden = false;
    root.querySelector("[data-gp-result]").textContent = result.wpm + " từ mỗi phút, đúng " + accuracy + "% ký tự";
    stats.textContent = "Xong 5 câu.";
  }

  root.querySelector("[data-gp-save-form]").addEventListener("submit", function (event) {
    event.preventDefault();
    if (!result) return;
    var msg = root.querySelector("[data-gp-msg]");
    Choi.gui(root.dataset.save, root.dataset.csrf, { wpm: result.wpm, chinh_xac: result.accuracy, ten: event.target.ten.value })
      .then(function (r) { return r.json(); }).then(function (data) {
      msg.textContent = data.loi || (data.tot_nhat ? "Đã lưu " + data.diem + " điểm. Tải lại trang để xem bảng." : "Đã lưu. Lần tốt nhất tuần của bạn vẫn cao hơn.");
    }).catch(function () { msg.textContent = "Chưa lưu được, thử lại sau nhé."; });
  });
  root.querySelector("[data-gp-again]").addEventListener("click", reset);
  if (!all.length) { target.textContent = "Chưa có câu nào để gõ."; input.disabled = true; return; }
  reset();
})();
