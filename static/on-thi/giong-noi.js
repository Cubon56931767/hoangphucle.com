/* Nền tảng cho app Ôn IELTS khi chạy trên hoangphucle.com, thay cho window.claude của artifact.
   - Giọng đọc (tts): Web Speech API của trình duyệt (speechSynthesis), giọng tiếng Anh có sẵn trên máy. Không gửi gì đi.
   - Nhận giọng nói (dictation): SpeechRecognition của trình duyệt nếu có (Chrome, Safari, Edge). Trình duyệt tự xử lý;
     Chrome gửi tiếng nói tới máy chủ của Google để đổi thành chữ, nên trang ghi rõ điều đó cạnh nút micro.
   - Không có lưu đồng bộ (db) và chấm bài bằng Claude (sample): trả null, app tự lưu trên trình duyệt và ẩn nút chấm.
   Cùng cách gọi với artifact: otNenTang.use(tên) trả Promise. */
(function () {
  "use strict";

  var synth = window.speechSynthesis || null;
  var Recognition = window.SpeechRecognition || window.webkitSpeechRecognition || null;

  function englishVoices() {
    if (!synth) return [];
    var all = synth.getVoices().filter(function (v) { return /^en[-_]/i.test(v.lang) || v.lang === "en"; });
    // Ưu tiên giọng Anh, Mỹ, Úc có sẵn trên máy (không cần mạng).
    all.sort(function (a, b) { return (b.localService ? 1 : 0) - (a.localService ? 1 : 0); });
    return all;
  }

  var voiceSlots = {};
  function voiceFor(name) {
    var voices = englishVoices();
    if (!voices.length) return null;
    if (!(name in voiceSlots)) voiceSlots[name] = Object.keys(voiceSlots).length;
    return voices[voiceSlots[name] % voices.length];
  }

  function makeTts() {
    if (!synth || typeof window.SpeechSynthesisUtterance !== "function") return null;
    var listeners = [];
    var token = 0;
    function setState(state) { listeners.forEach(function (fn) { try { fn({ state: state }); } catch (e) {} }); }
    return {
      onState: function (fn) { listeners.push(fn); },
      stop: function () { token += 1; synth.cancel(); setState("idle"); },
      speak: function (items, opts) {
        var list = Array.isArray(items) ? items : [Object.assign({ text: String(items) }, opts || {})];
        var mine = ++token;
        synth.cancel();
        return new Promise(function (resolve) {
          var index = 0;
          function next() {
            if (mine !== token || index >= list.length) { if (mine === token) setState("idle"); resolve(); return; }
            var item = list[index++];
            var say = new window.SpeechSynthesisUtterance(String(item.text || ""));
            say.lang = "en-GB";
            var voice = voiceFor(item.voice || "mac-dinh");
            if (voice) { say.voice = voice; say.lang = voice.lang; }
            say.rate = Number(item.rate) || 1;
            say.onend = next;
            say.onerror = next;
            synth.speak(say);
          }
          setState("speaking");
          next();
        });
      }
    };
  }

  function makeDictation() {
    if (!Recognition) return null;
    var partial = [], final = [], state = [];
    var rec = null;
    function emit(list, value) { list.forEach(function (fn) { try { fn(value); } catch (e) {} }); }
    return {
      onPartial: function (fn) { partial.push(fn); },
      onFinal: function (fn) { final.push(fn); },
      onState: function (fn) { state.push(fn); },
      start: function () {
        rec = new Recognition();
        rec.lang = "en-GB";
        rec.continuous = true;
        rec.interimResults = true;
        rec.onresult = function (event) {
          var interim = "";
          for (var i = event.resultIndex; i < event.results.length; i++) {
            var text = event.results[i][0].transcript;
            if (event.results[i].isFinal) emit(final, { text: text.trim() });
            else interim += text;
          }
          emit(partial, { text: interim });
        };
        rec.onstart = function () { emit(state, { state: "listening" }); };
        rec.onend = function () { emit(state, { state: "idle" }); };
        rec.onerror = function () { emit(state, { state: "idle" }); };
        rec.start();
        return Promise.resolve();
      },
      stop: function () { if (rec) rec.stop(); return Promise.resolve(); }
    };
  }

  // Danh sách giọng của Chrome tới sau một nhịp; gọi trước để lần bấm Nghe đầu tiên đã có giọng.
  if (synth) { synth.getVoices(); if ("onvoiceschanged" in synth) synth.onvoiceschanged = function () {}; }

  var tts = makeTts();
  var dictation = makeDictation();
  window.otNenTang = {
    use: function (name) {
      if (name === "tts") return Promise.resolve(tts);
      if (name === "dictation") return Promise.resolve(dictation);
      return Promise.resolve(null);
    }
  };
})();
