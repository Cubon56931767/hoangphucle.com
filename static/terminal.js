/* Dòng lệnh gõ được ở đầu mỗi trang của hoangphucle.com.

   Bấm (hay chạm) nút "›_" trên thanh trên cùng, hoặc nhấn phím ` (dấu huyền, cạnh số 1) khi không gõ trong ô nào,
   là mở một khung gõ lệnh ở đầu trang, ngay dưới thanh trên cùng. Gõ help để xem các lệnh. Esc để đóng.

   - Lệnh chạy trong trình duyệt, chữ bạn gõ không gửi về máy chủ. Danh sách trang lấy từ /lenh.json (giống bảng
     Ctrl+K), số liệu Mac Mini và thời tiết từ /song.json (giống khung Trạng thái sống ở trang chủ), tóm tắt bài cho
     lệnh cat từ /lenh/cat.json (dong_lenh.py).
   - Mọi chữ in ra đều đi qua textContent, nên chữ khách gõ hay chữ từ máy chủ không thể thành HTML.
   - Lệnh đã gõ nhớ trong sessionStorage của trình duyệt (tự xoá khi đóng tab), không gửi đi đâu.
   - Trang chủ đã có cửa sổ dòng lệnh riêng (static/site.js), nên ở đó bấm nút ›_ hay phím ` chỉ đưa con trỏ vào ô đó.
   - Phần đầu file là các hàm thuần: tách lệnh, tự điền bằng Tab, so khớp không cần dấu, gợi ý lệnh gần đúng.
     Chúng chạy được trong Node để kiểm thử (tests/test_terminal.py), nên không đụng tới trang. */
(function () {
  "use strict";

  // ===== Hàm thuần =====

  // Bỏ dấu tiếng Việt và viết thường, để "Thời tiết", "thoi tiet" và "THOI TIET" so được với nhau.
  function fold(text) {
    return String(text == null ? "" : text).normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
  }

  // Tên lệnh để so: không dấu, bỏ gạch nối, gạch dưới và khoảng trắng ("thoi-tiet", "thoitiet", "thời tiết" là một).
  function squash(text) {
    return fold(text).replace(/[\s_-]+/g, "");
  }

  // Các lệnh. name là tên chính, alias là các tên khác gõ cũng được. hidden: lệnh giấu, help và Tab không nhắc tới.
  var COMMANDS = [
    { name: "help", alias: ["tro-giup", "?", "h", "man", "huong-dan"], usage: "help", about: "các lệnh gõ được" },
    { name: "ls", alias: ["dir", "liet-ke"], usage: "ls", about: "các mục chính (ls -a: mọi trang, ls phan-tich: các bài)" },
    { name: "cd", alias: ["di", "vao", "mo", "open", "go"], usage: "cd ve-re", about: "đi tới một trang, Tab để tự điền" },
    { name: "cat", alias: ["doc", "xem", "less", "more"], usage: "cat lam-phat", about: "tóm tắt một bài phân tích hay ghi chú" },
    { name: "tim", alias: ["search", "find", "grep"], usage: "tim lãi kép", about: "tìm trong cả trang" },
    { name: "ngau-nhien", alias: ["random", "shuf"], usage: "ngau-nhien", about: "đi dạo ngẫu nhiên một bài" },
    { name: "whoami", alias: ["gioi-thieu", "about"], usage: "whoami", about: "mình là ai" },
    { name: "may-mini", alias: ["neofetch", "uptime", "top", "htop", "may-chu"], usage: "may-mini",
      about: "chiếc Mac Mini chạy trang này đang ra sao" },
    { name: "thoi-tiet", alias: ["weather", "troi"], usage: "thoi-tiet", about: "thời tiết TP.HCM lúc này" },
    { name: "ngay", alias: ["date", "time", "gio", "bay-gio"], usage: "ngay", about: "bây giờ ở Việt Nam" },
    { name: "theme", alias: ["giao-dien"], usage: "theme", about: "đổi giao diện tối hay sáng (theme sang, theme toi)" },
    { name: "history", alias: ["lich-su"], usage: "history", about: "các lệnh bạn đã gõ" },
    { name: "pwd", alias: ["o-dau"], usage: "pwd", about: "bạn đang ở trang nào" },
    { name: "echo", alias: ["noi"], usage: "echo xin chào", about: "nhắc lại câu bạn gõ" },
    { name: "clear", alias: ["cls", "xoa"], usage: "clear", about: "xoá màn hình (Ctrl+L)" },
    { name: "exit", alias: ["quit", "q", "thoat", "dong", ":q", ":wq", "logout", "close"], usage: "exit",
      about: "đóng khung này (Esc)" },
    { name: "sudo", alias: ["su", "doas"], hidden: true },
    { name: "rm", alias: ["rmdir", "del"], hidden: true },
    { name: "ca-phe", alias: ["coffee", "cafe", "caphe"], hidden: true },
    { name: "vim", alias: ["vi", "nano", "emacs"], hidden: true },
    { name: "xin-chao", alias: ["hello", "hi", "chao", "alo"], hidden: true },
    { name: "ping", alias: [], hidden: true },
    { name: "42", alias: [], hidden: true }
  ];

  var BY_NAME = {};
  COMMANDS.forEach(function (command) {
    [command.name].concat(command.alias).forEach(function (word) {
      BY_NAME[squash(word)] = command.name;
    });
  });

  // Tên chính của lệnh, hoặc "" khi không có lệnh nào tên như vậy.
  function lookup(word) {
    var key = squash(word);
    return key && Object.prototype.hasOwnProperty.call(BY_NAME, key) ? BY_NAME[key] : "";
  }

  // Các chữ gõ được ở đầu dòng mà không phải lệnh giấu: để gợi ý khi gõ sai và để tự điền.
  function visibleNames() {
    var names = [];
    COMMANDS.forEach(function (command) {
      if (!command.hidden) names.push(command.name);
    });
    return names;
  }

  function suggestionWords() {
    var words = [];
    COMMANDS.forEach(function (command) {
      if (command.hidden) return;
      [command.name].concat(command.alias).forEach(function (word) {
        if (squash(word).length >= 2) words.push(word);
      });
    });
    return words;
  }

  // Tách một dòng: chữ đầu (đúng như khách gõ), tên chính của lệnh, và các chữ phía sau.
  // Gõ tách "thoi tiet" hay "tro giup" cũng nhận ra, vì hai chữ đầu ghép lại là tên một lệnh.
  function parse(line) {
    var raw = String(line == null ? "" : line).replace(/\s+/g, " ").trim();
    if (!raw) return { raw: "", word: "", name: "", args: [] };
    var words = raw.split(" ");
    var name = lookup(words[0]);
    if (!name && words.length > 1 && lookup(words[0] + words[1])) {
      return { raw: raw, word: words[0] + " " + words[1], name: lookup(words[0] + words[1]), args: words.slice(2) };
    }
    return { raw: raw, word: words[0], name: name, args: words.slice(1) };
  }

  // Số lần thêm, bớt, thay hay đổi chỗ hai chữ cạnh nhau để biến a thành b.
  function distance(a, b) {
    a = String(a);
    b = String(b);
    var rows = [];
    for (var i = 0; i <= a.length; i++) {
      rows.push([i]);
      for (var j = 1; j <= b.length; j++) {
        if (i === 0) {
          rows[i].push(j);
          continue;
        }
        var cost = a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1;
        var value = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost);
        if (i > 1 && j > 1 && a.charAt(i - 1) === b.charAt(j - 2) && a.charAt(i - 2) === b.charAt(j - 1)) {
          value = Math.min(value, rows[i - 2][j - 2] + 1);
        }
        rows[i].push(value);
      }
    }
    return rows[a.length][b.length];
  }

  // Chữ gần với chữ gõ sai nhất trong words, hoặc "" khi không chữ nào đủ gần.
  function suggest(word, words) {
    var typed = squash(word);
    if (!typed) return "";
    var bestWord = "";
    var bestGap = Infinity;
    (words || suggestionWords()).forEach(function (candidate) {
      var target = squash(candidate);
      var gap = distance(typed, target);
      // Gõ thiếu phần đuôi ("thoi" cho "thoi-tiet") cũng tính là gần.
      if (typed.length >= 3 && target.indexOf(typed) === 0) gap = Math.min(gap, 1);
      if (gap < bestGap) {
        bestGap = gap;
        bestWord = candidate;
      }
    });
    // Chữ ngắn chỉ cho sai một chữ, để "vere" không bị gợi ý thành "more".
    var limit = typed.length < 2 ? 0 : typed.length <= 6 ? 1 : 2;
    return bestGap <= limit ? bestWord : "";
  }

  // Các chữ của query có xuất hiện lần lượt trong text không ("vmb" trong "vemaybayre").
  function inOrder(query, text) {
    var at = 0;
    for (var i = 0; i < text.length && at < query.length; i++) {
      if (text.charAt(i) === query.charAt(at)) at++;
    }
    return at === query.length;
  }

  var DATED = /^\d{4}-\d{2}-\d{2}-/;

  // Mức khớp (0 tới 100) của chữ gõ với một trang hay một bài { name: "ve-re", title: "Vé máy bay rẻ" }.
  // Không cần dấu, gõ một phần, gõ tắt hay gõ sai một hai chữ vẫn tìm ra. 0 là không khớp.
  function score(query, item) {
    var q = fold(query).replace(/^~?\.?\/+/, "").replace(/\/+$/, "").replace(/\s+/g, " ").trim();
    if (!q || q === "~") return 0;
    var slug = q.replace(/ /g, "-");
    var name = fold(item.name);
    var title = fold(item.title);
    // Bài phân tích có ngày ở đầu tên (2026-11-16-lam-phat): so cả phần sau ngày.
    var bare = name.replace(DATED, "");
    if (name === slug || bare === slug || title === q) return 100;
    if (name.indexOf(slug) === 0) return 90;
    if (bare !== name && bare.indexOf(slug) === 0) return 88;
    if (title.indexOf(q) === 0) return 85;
    var words = q.split(/[\s/-]+/).filter(Boolean);
    var titleWords = title.split(/[^a-z0-9]+/).filter(Boolean).concat(name.split(/[^a-z0-9]+/));
    if (words.every(function (word) {
      return titleWords.some(function (part) { return part.indexOf(word) === 0; });
    })) return 75;
    if (name.indexOf(slug) !== -1 || title.indexOf(q) !== -1) return 65;
    var short = squash(q);
    if (short.length >= 2 && inOrder(short, squash(bare))) return 45;
    if (short.length >= 2 && inOrder(short, squash(title))) return 40;
    if (slug.length >= 4) {
      var gap = Math.min(distance(slug, name), distance(slug, bare));
      if (gap <= (slug.length <= 6 ? 1 : 2)) return 30 - gap;
    }
    return 0;
  }

  // Trang hay bài khớp, khớp nhất trước. Bằng điểm thì tên ngắn hơn trước, rồi giữ thứ tự cũ.
  function rank(query, items) {
    return (items || []).map(function (item, index) {
      return { item: item, score: score(query, item), index: index };
    }).filter(function (entry) {
      return entry.score > 0;
    }).sort(function (a, b) {
      return b.score - a.score || a.item.name.length - b.item.name.length || a.index - b.index;
    });
  }

  function best(query, items) {
    var found = rank(query, items)[0];
    return found ? found.item : null;
  }

  function sharedStart(words) {
    var shared = words[0] || "";
    words.forEach(function (word) {
      while (word.indexOf(shared) !== 0) shared = shared.slice(0, -1);
    });
    return shared;
  }

  function fill(head, typed, names, tail) {
    names = names.filter(function (name, index) {
      return names.indexOf(name) === index;
    }).sort();
    if (names.length === 1) return { value: head + names[0] + tail, options: [] };
    var shared = sharedStart(names);
    if (shared.length > typed.length) return { value: head + shared, options: [] };
    return { value: head + typed, options: names };
  }

  // Tự điền khi bấm Tab. sources: { commands: [tên lệnh], pages: [trang], posts: [bài] }.
  // Trả về { value: dòng mới, options: các lựa chọn để in ra khi còn nhiều }. value giữ nguyên là không điền được gì.
  function complete(line, sources) {
    var text = String(line == null ? "" : line);
    var lead = text.replace(/^\s+/, "");
    sources = sources || {};
    var split = /^(\S+)\s+(.*)$/.exec(lead);
    if (!split) {
      var typed = fold(lead);
      if (!typed) return { value: text, options: [] };
      var names = (sources.commands || visibleNames()).filter(function (name) {
        return fold(name).indexOf(typed) === 0;
      });
      return names.length ? fill("", typed, names, " ") : { value: text, options: [] };
    }
    var command = lookup(split[1]);
    var rest = split[2];
    var items = null;
    if (command === "cd") items = sources.pages;
    else if (command === "cat") items = sources.posts;
    else if (command === "ls") items = [{ name: "-a", title: "" }, { name: "phan-tich", title: "" }, { name: "vuon", title: "" }];
    else if (command === "theme") items = [{ name: "sang", title: "" }, { name: "toi", title: "" }];
    if (!items || !items.length) return { value: text, options: [] };
    var head = split[1] + " ";
    var prefix = fold(rest).replace(/\s+/g, "-");
    function startingWith(cut) {
      return items.map(function (item) {
        return cut ? item.name.replace(DATED, "") : item.name;
      }).filter(function (name) {
        return fold(name).indexOf(prefix) === 0;
      });
    }
    // Bài phân tích có ngày ở đầu tên: điền phần sau ngày cho gọn (cat và cd vẫn hiểu), trừ khi khách gõ cả ngày.
    var full = startingWith(false);
    var short = startingWith(true);
    if (full.length && /^\d/.test(prefix)) return fill(head, prefix, full, "");
    if (short.length) return fill(head, prefix, short, "");
    if (full.length) return fill(head, prefix, full, "");
    if (!prefix) return { value: text, options: [] };
    var ranked = rank(rest, items);
    if (!ranked.length) return { value: text, options: [] };
    if (ranked.length === 1 || ranked[0].score > ranked[1].score) return { value: head + ranked[0].item.name, options: [] };
    return { value: text, options: ranked.slice(0, 8).map(function (entry) { return entry.item.name; }) };
  }

  // Đường dẫn trong trang (bắt đầu bằng một dấu /), hoặc "" khi là địa chỉ lạ (trang khác, javascript:...).
  function safeUrl(url) {
    var text = String(url == null ? "" : url).trim();
    return /^\/(?![/\\])[^\s\\]*$/.test(text) ? text : "";
  }

  // "/ve-re" thành "ve-re", "/vi-mo/asean" thành "vi-mo/asean", trang chủ thành "~".
  function slugOf(url) {
    var path = String(url == null ? "" : url).split(/[?#]/)[0].replace(/^https?:\/\/[^/]+/, "");
    return path.replace(/^\/+|\/+$/g, "") || "~";
  }

  // Trang (mục "Trang" của /lenh.json) thành { name, title, url, about }. Bỏ địa chỉ lạ và trang trùng tên.
  function pagesFrom(items) {
    var seen = {};
    var pages = [];
    (items || []).forEach(function (item) {
      if (!item || item.kind !== "Trang") return;
      var url = safeUrl(item.url);
      var name = slugOf(url);
      if (!url || seen[name]) return;
      seen[name] = true;
      pages.push({ name: name, title: String(item.title || name), url: url, about: String(item.hint || "") });
    });
    return pages;
  }

  // Bài phân tích và ghi chú Vườn trong /lenh.json thành { name: slug, title, url, kind: "phan-tich" | "vuon", hint }.
  function postsFrom(items) {
    var posts = [];
    (items || []).forEach(function (item) {
      var url = safeUrl(item && item.url);
      var match = /^\/(phan-tich|vuon)\/([a-z0-9-]+)$/.exec(url);
      if (!match) return;
      posts.push({ name: match[2], title: String(item.title || match[2]), url: url, kind: match[1],
        hint: String(item.hint || "") });
    });
    return posts;
  }

  // Bài đang mở, nếu trang này là một bài phân tích hay ghi chú: { kind, slug }.
  function postAt(path) {
    var match = /^\/(phan-tich|vuon)\/([a-z0-9-]+)\/?$/.exec(String(path || ""));
    return match ? { kind: match[1], slug: match[2] } : null;
  }

  // Trang cha: "/phan-tich/bai-x" thành "/phan-tich", "/ve-re" thành "/".
  function parentPath(path) {
    var parts = String(path || "/").split(/[?#]/)[0].split("/").filter(Boolean);
    parts.pop();
    return "/" + parts.join("/");
  }

  // Đường dẫn hiện trên thanh tiêu đề và trước mỗi lệnh, như trong Terminal: "~", "~/ve-re".
  function displayPath(path) {
    var text = String(path || "/");
    try {
      text = decodeURIComponent(text);
    } catch (error) {
      // Địa chỉ mã hoá hỏng thì hiện nguyên như vậy.
    }
    text = text.replace(/\/+$/, "");
    return text ? "~" + text : "~";
  }

  // Thanh ngang bằng chữ cho phần trăm: bar(40, 10) là "████░░░░░░".
  function bar(percent, width) {
    width = width || 10;
    var value = Math.max(0, Math.min(100, Number(percent) || 0));
    var full = Math.round(value / 100 * width);
    return new Array(full + 1).join("█") + new Array(width - full + 1).join("░");
  }

  var helpers = {
    fold: fold, squash: squash, COMMANDS: COMMANDS, lookup: lookup, visibleNames: visibleNames,
    suggestionWords: suggestionWords, parse: parse, distance: distance, suggest: suggest, score: score, rank: rank,
    best: best, complete: complete, safeUrl: safeUrl, slugOf: slugOf, pagesFrom: pagesFrom, postsFrom: postsFrom,
    postAt: postAt, parentPath: parentPath, displayPath: displayPath, bar: bar
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = helpers;
  }
  if (typeof window === "undefined" || typeof document === "undefined" || !document.querySelector) return;

  // ===== Phần chạy trên trang =====

  var TIME_ZONE = "Asia/Ho_Chi_Minh";
  var HISTORY_KEY = "dong-lenh-lich-su";
  var REOPEN_KEY = "dong-lenh-mo-lai";
  var HISTORY_MAX = 50;
  var OFFLINE = "Chưa tải được danh sách bài, có thể bạn đang mất mạng. Bạn thử lại sau nhé.";
  var LOG_MAX = 120;
  var LIVE_SECONDS = 20;
  var PANEL_ID = "dong-lenh";
  var INPUT_ID = "dong-lenh-o";
  var me = document.currentScript;
  var urls = {
    index: safeUrl(me && me.dataset.index) || "/lenh.json",
    cat: safeUrl(me && me.dataset.cat) || "/lenh/cat.json",
    live: safeUrl(me && me.dataset.live) || "/song.json",
    search: "/tim",
    random: "/ngau-nhien",
    // Lệnh ping: một file nhỏ luôn hỏi thẳng máy chủ (không để trình duyệt hay Cloudflare giữ lâu, app.py).
    ping: "/sw.js"
  };
  var hover = window.matchMedia && window.matchMedia("(hover: hover)").matches;

  // sessionStorage có thể bị chặn (ẩn danh, trình duyệt khoá). Khi đó chỉ là không nhớ được lệnh cũ.
  function load(key) {
    try {
      return window.sessionStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function save(key, value) {
    try {
      if (value == null) window.sessionStorage.removeItem(key);
      else window.sessionStorage.setItem(key, value);
    } catch (error) {
      // Không lưu được thì thôi.
    }
  }

  function typing(target) {
    return target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  var opener = null;
  var panel = null;
  var log = null;
  var scroller = null;
  var input = null;
  var title = null;
  var greeted = false;
  var past = [];
  var historyAt = 0;
  var draft = "";
  var index = { pages: [], posts: [], loaded: false };
  var indexWait = null;
  var liveData = null;
  var liveAt = 0;

  try {
    past = JSON.parse(load(HISTORY_KEY) || "[]").filter(function (line) {
      return typeof line === "string";
    }).slice(-HISTORY_MAX);
  } catch (error) {
    past = [];
  }
  historyAt = past.length;

  // Danh sách trang có sẵn trong chính trang (thanh menu, sơ đồ trang ở cuối), dùng ngay khi /lenh.json chưa tải xong
  // hay khi mất mạng.
  function pagesInDocument() {
    var items = [];
    document.querySelectorAll(".site-nav a[href], .directory a[href], .mobile-nav-sheet a[href]").forEach(function (link) {
      items.push({ kind: "Trang", title: link.textContent.replace(/\s+/g, " ").trim(), url: link.getAttribute("href") });
    });
    return pagesFrom(items);
  }

  function mergePages(first, second) {
    var seen = {};
    return first.concat(second).filter(function (page) {
      if (seen[page.name]) return false;
      seen[page.name] = true;
      return true;
    });
  }

  function loadIndex() {
    if (index.loaded) return Promise.resolve(index);
    if (indexWait) return indexWait;
    if (!window.fetch) return Promise.resolve(index);
    indexWait = fetch(urls.index, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        return response.ok ? response.json() : Promise.reject(new Error(String(response.status)));
      })
      .then(function (data) {
        var items = data && Array.isArray(data.items) ? data.items : [];
        index.pages = mergePages(pagesFrom(items), index.pages);
        index.posts = postsFrom(items);
        urls.search = safeUrl(data && data.search) || urls.search;
        index.loaded = true;
        indexWait = null;
        return index;
      })
      .catch(function () {
        indexWait = null;
        return index;
      });
    return indexWait;
  }

  function loadLive() {
    if (liveData && Date.now() - liveAt < LIVE_SECONDS * 1000) return Promise.resolve(liveData);
    if (!window.fetch) return Promise.resolve(null);
    return fetch(urls.live, { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } })
      .then(function (response) {
        return response.ok ? response.json() : null;
      })
      .then(function (data) {
        if (data) {
          liveData = data;
          liveAt = Date.now();
        }
        return data;
      })
      .catch(function () {
        return null;
      });
  }

  // ----- In ra màn hình -----

  function scrollDown() {
    if (scroller) scroller.scrollTop = scroller.scrollHeight;
  }

  function add(box, node) {
    box.appendChild(node);
    scrollDown();
    return node;
  }

  function say(box, text, kind) {
    return add(box, el("p", "tty-line" + (kind ? " tty-" + kind : ""), text));
  }

  function link(text, url) {
    var target = safeUrl(url);
    if (!target) return el("span", "", text);
    var anchor = el("a", "", text);
    anchor.href = target;
    return anchor;
  }

  // Một dòng gồm chữ thường và link: parts là [chữ, { text, url }, ...].
  function sayParts(box, parts, kind) {
    var line = el("p", "tty-line" + (kind ? " tty-" + kind : ""));
    parts.forEach(function (part) {
      line.appendChild(typeof part === "string" ? document.createTextNode(part) : link(part.text, part.url));
    });
    return add(box, line);
  }

  function cell(tag, text, url) {
    var node = el(tag);
    text = text == null ? "" : String(text);
    if (url) node.appendChild(link(text, url));
    else node.textContent = text;
    return node;
  }

  // Bảng hai cột. Mỗi dòng là [khoá, giá trị], hoặc { key, value, keyUrl, valueUrl } khi một cột là link.
  function rows(box, list) {
    var table = el("dl", "tty-rows");
    list.forEach(function (row) {
      var item = Array.isArray(row) ? { key: row[0], value: row[1] } : row;
      table.append(cell("dt", item.key, item.keyUrl), cell("dd", item.value, item.valueUrl));
    });
    return add(box, table);
  }

  // Hình vẽ bằng chữ: máy đọc màn hình đọc câu tả thay cho hình.
  function art(box, picture, description) {
    var block = el("pre", "tty-pre", picture);
    block.setAttribute("aria-hidden", "true");
    add(box, block);
    if (description) add(box, el("p", "sr-only", description));
  }

  function block() {
    var box = el("div", "tty-block");
    log.appendChild(box);
    while (log.children.length > LOG_MAX) log.removeChild(log.firstElementChild);
    return box;
  }

  function echo(box, line) {
    var row = el("p", "tty-line tty-cmd");
    row.append(el("span", "tty-ps", displayPath(window.location.pathname) + "$"), document.createTextNode(" " + line));
    add(box, row);
  }

  // ----- Đi tới trang khác -----

  // keepOpen: đi bằng cd thì trang mới mở sẵn khung dòng lệnh, gõ tiếp được như trong Terminal.
  // tim và ngau-nhien thì không, để khách đọc trang mới cho thoải mái.
  function go(box, url, label, keepOpen) {
    var target = safeUrl(url);
    if (!target) return say(box, "Không mở được địa chỉ này.", "err");
    if (target === window.location.pathname + window.location.search) {
      return say(box, "Bạn đang ở " + label + " rồi.");
    }
    say(box, "Đang tới " + label + " ...", "dim");
    if (keepOpen) save(REOPEN_KEY, "1");
    window.location.href = target;
  }

  // ----- Các lệnh -----

  var MAC = [
    "  .----------------.",
    "  |                |",
    "  |  mac mini   o  |",
    "  '----------------'"
  ].join("\n");

  var COFFEE = [
    "     _____________",
    "    | o   .  o  . |",
    "    |  .  o   .  o|",
    "    |▒▒▒▒▒▒▒▒▒▒▒▒▒|",
    "    |▓▓▓▓▓▓▓▓▓▓▓▓▓|",
    "     \\___________/"
  ].join("\n");

  var WAVE = [
    "   \\o/",
    "    |    chào bạn!",
    "   / \\"
  ].join("\n");

  function vnNow() {
    var now = new Date();
    var time = new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(now);
    var day = new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" }).format(now);
    return time + ", " + day;
  }

  function pageTitle() {
    return document.title.split(" · ")[0].trim() || "trang này";
  }

  var handlers = {
    help: function (box) {
      rows(box, COMMANDS.filter(function (command) {
        return !command.hidden;
      }).map(function (command) {
        return [command.usage, command.about];
      }));
      say(box, "Không cần gõ dấu: thời tiết, thoi-tiet hay thoitiet đều được. Còn vài lệnh giấu kín, bạn thử đoán xem.", "dim");
    },

    ls: function (box, args) {
      var what = fold(args.join(" "));
      if (!what) {
        var shown = {};
        var parts = [];
        document.querySelectorAll(".site-nav a[href]").forEach(function (anchor) {
          var url = safeUrl(anchor.getAttribute("href"));
          var name = slugOf(url);
          if (!url || name === "~" || shown[name]) return;
          shown[name] = true;
          if (parts.length) parts.push("  ");
          parts.push({ text: name + "/", url: url });
        });
        if (parts.length) sayParts(box, parts, "links");
        say(box, "Mọi trang: ls -a. Các bài: ls phan-tich, ls vuon. Đi tới một trang: cd <tên>.", "dim");
        return;
      }
      loadIndex().then(function (data) {
        if (/^-?-?(a|la|al|l|all)$/.test(what) || what === "trang" || what === "moi-trang") {
          rows(box, data.pages.map(function (page) {
            // Thư mục có dấu / ở cuối như trong Terminal, file (feed.xml) thì không.
            var key = page.name === "~" || page.name.indexOf(".") !== -1 ? page.name : page.name + "/";
            return { key: key, keyUrl: page.url, value: page.title };
          }));
          say(box, data.pages.length + " trang. Gõ cd <tên> để tới, Tab để tự điền.", "dim");
          return;
        }
        var kind = /^(phan-?tich|bai|pt)\/?$/.test(what) ? "phan-tich" : /^(vuon|ghi-?chu)\/?$/.test(what) ? "vuon" : "";
        if (!kind) {
          say(box, "ls: không có mục “" + args.join(" ") + "”. Thử ls -a, ls phan-tich hay ls vuon.", "err");
          return;
        }
        var posts = data.posts.filter(function (post) { return post.kind === kind; });
        if (!posts.length) {
          say(box, data.loaded ? "Mục này chưa có bài nào." : OFFLINE, "dim");
          return;
        }
        // Cột trái là ngày đăng (bài phân tích) hay độ chín (ghi chú), cột phải là tiêu đề, bấm được.
        rows(box, posts.slice(0, 20).map(function (post) {
          var date = /(\d{2}\/\d{2}\/\d{4})/.exec(post.hint);
          return { key: date ? date[1] : post.hint || "·", value: post.title, valueUrl: post.url };
        }));
        say(box, (posts.length > 20 ? "Còn " + (posts.length - 20) + " bài nữa. " : "") +
          "Gõ cat <tên bài> để đọc tóm tắt, Tab để tự điền.", "dim");
      });
    },

    cd: function (box, args) {
      var query = args.join(" ").trim();
      if (!query || query === "~" || query === "/" || query === "~/") return go(box, "/", "trang chủ", true);
      if (query === "-") {
        say(box, "Quay lại trang trước ...", "dim");
        save(REOPEN_KEY, "1");
        window.history.back();
        return;
      }
      if (query === ".") return say(box, "Bạn đang ở " + pageTitle() + " rồi.");
      if (query === ".." || query === "../") {
        var up = parentPath(window.location.pathname);
        return go(box, up, up === "/" ? "trang chủ" : displayPath(up), true);
      }
      loadIndex().then(function (data) {
        var page = rank(query, data.pages)[0];
        var post = rank(query, data.posts)[0];
        // Trang ưu tiên hơn bài, trừ khi tên bài khớp hẳn hơn.
        var found = page && (!post || page.score >= post.score) ? page.item : post ? post.item : null;
        if (!found) {
          var guess = suggest(query, data.pages.map(function (item) { return item.name; }));
          say(box, "cd: không thấy trang “" + query + "”." + (guess ? " Có phải bạn muốn tới " + guess + "?" : " Gõ ls -a để xem mọi trang."), "err");
          return;
        }
        go(box, found.url, found.title, true);
      });
    },

    cat: function (box, args) {
      var query = args.join(" ").trim();
      if (!query) {
        var here = postAt(window.location.pathname);
        if (here) return summary(box, here.kind, here.slug, null);
        say(box, "Cách dùng: cat <tên bài>, ví dụ cat lam-phat. Xem các bài: ls phan-tich, ls vuon.");
        return;
      }
      loadIndex().then(function (data) {
        var found = best(query, data.posts);
        if (!found && !data.loaded) return say(box, OFFLINE, "err");
        if (!found) {
          sayParts(box, ["cat: không thấy bài nào tên “" + query + "”. Thử tìm trong cả trang: ",
            { text: "tim " + query, url: urls.search + "?q=" + encodeURIComponent(query) }], "err");
          return;
        }
        summary(box, found.kind, found.name, found);
      });
    },

    tim: function (box, args) {
      var query = args.join(" ").trim();
      if (!query) return say(box, "Cách dùng: tim lãi kép (không cần gõ dấu).");
      go(box, urls.search + "?q=" + encodeURIComponent(query), "trang Tìm kiếm");
    },

    "ngau-nhien": function (box) {
      go(box, urls.random, "một trang ngẫu nhiên");
    },

    whoami: function (box) {
      say(box, "Mình là Hoàng Phúc, sinh viên ngành Quản trị Kinh doanh (Chương trình Chất lượng cao) ở Phân hiệu " +
        "Trường Đại học Ngoại thương tại TP. Hồ Chí Minh.");
      say(box, "Mình quan tâm tới tài chính và thị trường, và thích tự dựng những món nhỏ chạy trên một chiếc Mac Mini " +
        "ở nhà, như chính trang này.");
      sayParts(box, ["Mình đang làm gì: ", { text: "cd dang-dien-ra", url: "/dang-dien-ra" }, ". Còn bạn là visitor, khách quý của trang."], "dim");
    },

    "may-mini": function (box) {
      var wait = say(box, "Đang hỏi Mac Mini ...", "dim");
      loadLive().then(function (data) {
        wait.remove();
        var server = data && data.server;
        var busy = server && Number(server.busy);
        var disk = server && Number(server.disk);
        if (!server || !isFinite(busy) || !isFinite(disk)) {
          say(box, "Chưa đọc được số liệu của Mac Mini. Bạn thử lại sau ít phút nhé.", "err");
          return;
        }
        art(box, MAC, "");
        rows(box, [
          ["Máy", server.hardware],
          ["Đã chạy", server.uptime],
          ["Đang bận", bar(busy, 8) + " " + busy + "%" + (server.cores ? " trên " + server.cores + " nhân" : "")],
          ["Ổ đĩa", bar(disk, 8) + " đã dùng " + disk + "%"]
        ]);
        sayParts(box, ["Lịch sử 90 ngày: ", { text: "cd may-chu", url: "/may-chu" }], "dim");
      });
    },

    "thoi-tiet": function (box) {
      var wait = say(box, "Đang xem trời ...", "dim");
      loadLive().then(function (data) {
        wait.remove();
        var weather = data && data.weather;
        var temp = weather && weather.temp_c;
        if (!weather || temp === null || temp === undefined || !isFinite(Number(temp))) {
          say(box, "Mình chưa có số thời tiết lúc này. Bạn thử lại sau ít phút nhé.");
          return;
        }
        rows(box, [
          ["Nơi", weather.city || "TP.HCM"],
          ["Nhiệt độ", Number(temp).toLocaleString("vi-VN", { maximumFractionDigits: 1 }) + "°C"],
          ["Trời", weather.desc || ""]
        ]);
        say(box, "Số của Open-Meteo, máy chủ hỏi khoảng 15 phút một lần.", "dim");
      });
    },

    ngay: function (box) {
      say(box, vnNow() + " (giờ Việt Nam)");
    },

    theme: function (box, args) {
      var light = document.documentElement.dataset.theme === "light";
      var want = fold(args[0] || "");
      var target = /^(sang|light|studio)$/.test(want) ? "light" : /^(toi|dark|terminal)$/.test(want) ? "dark" : light ? "dark" : "light";
      var names = { light: "sáng (Studio)", dark: "tối (Studio Đêm)" };
      if ((target === "light") === light) return say(box, "Trang đang ở giao diện " + names[target] + " rồi.");
      var toggle = document.querySelector("[data-theme-toggle]");
      if (toggle) {
        // Bấm hộ nút đổi giao diện ở thanh menu (static/site.js), để lựa chọn được nhớ như khi bấm tay.
        // Toạ độ là chỗ ô gõ lệnh: hiệu ứng vòng tròn loang ra từ đây.
        var spot = input.getBoundingClientRect();
        toggle.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true,
          clientX: Math.round(spot.left + 24), clientY: Math.round(spot.top + spot.height / 2) }));
      } else if (target === "light") {
        document.documentElement.dataset.theme = "light";
      } else {
        delete document.documentElement.dataset.theme;
      }
      say(box, "Đã đổi sang giao diện " + names[target] + ". Gõ theme lần nữa để đổi lại.");
    },

    history: function (box) {
      if (past.length < 2) return say(box, "Bạn mới gõ lệnh này thôi.");
      rows(box, past.slice(-20).map(function (line, at, list) {
        return [String(past.length - list.length + at + 1), line];
      }));
    },

    pwd: function (box) {
      say(box, displayPath(window.location.pathname) + "  (" + pageTitle() + ")");
    },

    echo: function (box, args) {
      say(box, args.join(" "));
    },

    clear: function () {
      log.textContent = "";
    },

    exit: function () {
      close(true);
    },

    sudo: function (box, args) {
      var rest = parse(args.join(" "));
      if (rest.name === "rm") return handlers.rm(box, rest.args);
      say(box, "sudo: khách quý thì được mời trà, còn quyền root thì chiếc Mac Mini giữ riêng rồi. Thử lệnh khác nhé.");
    },

    rm: function (box, args) {
      var flags = args.join(" ");
      if (/-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r/i.test(flags) && /(^|\s)(\/|\/\*|~|\*)(\s|$)/.test(flags)) {
        say(box, "rm: ối, khoan đã! Xoá sạch từ gốc thì Mac Mini mất việc, còn mình mất trang.", "err");
        say(box, "Lệnh này đã được gói lại cẩn thận, cất vào ngăn kéo khoá ba lớp. Gõ ca-phe cho bình tĩnh nhé.");
        return;
      }
      say(box, "rm: ở đây chỉ đọc thôi bạn ơi, không xoá được gì đâu. Mọi thứ vẫn nằm yên chỗ cũ.");
    },

    "ca-phe": function (box) {
      art(box, COFFEE, "Hình một ly cà phê sữa đá vẽ bằng chữ.");
      say(box, "Một ly cà phê sữa đá cho bạn, ít đường nhiều đá. Mac Mini thì chỉ uống điện, ngày đêm không nghỉ.");
    },

    vim: function (box, args, parsed) {
      if (/^vim?$/.test(fold(parsed.word))) {
        say(box, "Mở vim thì dễ, thoát ra mới khó. Ở đây cho đỡ khổ: gõ exit hay bấm Esc là xong.");
        return;
      }
      sayParts(box, [fold(parsed.word) + ": trang này chỉ cho đọc, không cho sửa. Muốn góp ý thì ghé ",
        { text: "Liên hệ", url: "/lien-he" }, " nhé."]);
    },

    "xin-chao": function (box) {
      art(box, WAVE, "Một người que vẫy tay chào.");
      sayParts(box, ["Rất vui vì bạn ghé qua. Muốn để lại vài dòng thì ghé ", { text: "Sổ lưu bút", url: "/so-luu-but" }, "."]);
    },

    ping: function (box) {
      var wait = say(box, "Đang gõ cửa Mac Mini ...", "dim");
      var start = window.performance ? performance.now() : Date.now();
      fetch(urls.ping, { method: "HEAD", cache: "no-store", credentials: "same-origin" })
        .then(function () {
          var spent = Math.max(1, Math.round((window.performance ? performance.now() : Date.now()) - start));
          wait.textContent = "pong: Mac Mini trả lời sau " + spent + " ms, tính cả đường đi qua Cloudflare.";
          wait.className = "tty-line";
        })
        .catch(function () {
          wait.textContent = "Không nghe tiếng trả lời. Có thể bạn đang mất mạng.";
          wait.className = "tty-line tty-err";
        });
    },

    "42": function (box) {
      say(box, "42 là đáp án rồi. Còn câu hỏi thì mình vẫn đang tìm, có khi nó nằm ở trang Câu hỏi.");
    }
  };

  function summary(box, kind, slug, fallback) {
    var wait = say(box, "Đang mở bài ...", "dim");
    var address = urls.cat + "?loai=" + encodeURIComponent(kind) + "&slug=" + encodeURIComponent(slug);
    fetch(address, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        return response.ok ? response.json() : Promise.reject(new Error(String(response.status)));
      })
      .then(function (data) {
        wait.remove();
        say(box, data.title, "head");
        if (data.meta) say(box, data.kind + " · " + data.meta + (data.lang === "en" ? " · bài tiếng Anh" : ""), "dim");
        if (data.summary) say(box, data.summary);
        sayParts(box, [{ text: "Đọc cả bài", url: data.url }, " (" + displayPath(data.url) + ")"]);
      })
      .catch(function () {
        wait.remove();
        if (fallback) {
          say(box, fallback.title, "head");
          sayParts(box, [{ text: "Đọc cả bài", url: fallback.url }, " (chưa lấy được tóm tắt)"]);
        } else {
          say(box, "cat: chưa mở được bài này. Bạn thử lại sau nhé.", "err");
        }
      });
  }

  // Lệnh không có: gợi ý lệnh gần đúng, hoặc chỉ ra trang cùng tên nếu khách gõ thẳng tên trang.
  function unknown(box, parsed) {
    var page = rank(parsed.raw, index.pages)[0];
    var guess = suggest(parsed.word);
    if (page && page.score >= (guess ? 90 : 85)) {
      sayParts(box, ["Không có lệnh “" + parsed.word + "”, nhưng có trang " + page.item.title + ". Gõ ",
        { text: "cd " + page.item.name, url: page.item.url }, " để tới đó."], "err");
      return;
    }
    say(box, "Không có lệnh “" + parsed.word + "”." + (guess ? " Có phải bạn muốn gõ " + guess + "?" : " Gõ help để xem các lệnh."), "err");
  }

  function remember(line) {
    if (past[past.length - 1] !== line) past.push(line);
    past = past.slice(-HISTORY_MAX);
    historyAt = past.length;
    draft = "";
    save(HISTORY_KEY, JSON.stringify(past));
  }

  function run(line) {
    var text = String(line == null ? "" : line).slice(0, 200);
    var box = block();
    echo(box, text);
    var parsed = parse(text);
    if (!parsed.raw) return;
    remember(parsed.raw);
    if (!parsed.name) return unknown(box, parsed);
    handlers[parsed.name](box, parsed.args, parsed);
    scrollDown();
  }

  // ----- Khung dòng lệnh -----

  function greet(reopened) {
    var box = block();
    if (reopened) {
      say(box, "Đã tới " + pageTitle() + ". Gõ tiếp, hoặc " + (hover ? "Esc" : "bấm Đóng") + " để đóng.", "dim");
      return;
    }
    say(box, "Chào bạn, đây là dòng lệnh của trang. Gõ help để xem các lệnh, hoặc thử cd thi-truong, may-mini. " +
      "Không cần gõ dấu.", "dim");
  }

  function build() {
    panel = el("section", "tty");
    panel.id = PANEL_ID;
    panel.hidden = true;
    panel.setAttribute("aria-label", "Dòng lệnh");

    var head = el("div", "tty-bar");
    var dots = el("span", "tty-dots");
    dots.setAttribute("aria-hidden", "true");
    title = el("span", "tty-title");
    var shut = el("button", "tty-close", "Đóng");
    shut.type = "button";
    shut.title = "Đóng dòng lệnh (Esc)";
    shut.setAttribute("aria-label", "Đóng dòng lệnh");
    shut.addEventListener("click", function () { close(true); });
    head.append(dots, title, shut);

    scroller = el("div", "tty-body");
    log = el("div", "tty-log");
    log.setAttribute("role", "log");
    log.setAttribute("aria-live", "polite");
    log.setAttribute("aria-label", "Kết quả lệnh");
    scroller.appendChild(log);

    var form = el("form", "tty-form");
    form.setAttribute("role", "search");
    form.setAttribute("aria-label", "Gõ lệnh");
    var label = el("label", "tty-ps1");
    label.htmlFor = INPUT_ID;
    var sign = el("span", "", "$");
    sign.setAttribute("aria-hidden", "true");
    label.append(sign, el("span", "sr-only", "Gõ lệnh, ví dụ help"));
    input = el("input", "tty-input");
    input.id = INPUT_ID;
    input.type = "text";
    input.maxLength = 200;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.setAttribute("autocapitalize", "none");
    input.setAttribute("autocorrect", "off");
    input.setAttribute("enterkeyhint", "go");
    input.placeholder = "gõ help rồi Enter";
    form.append(label, input);

    var foot = el("div", "tty-foot");
    var chips = el("div", "tty-chips");
    chips.setAttribute("aria-label", "Lệnh hay dùng");
    chips.setAttribute("role", "group");
    ["help", "ls", "whoami", "may-mini", "thoi-tiet"].forEach(function (name) {
      var chip = el("button", "", name);
      chip.type = "button";
      chip.dataset.run = name;
      chips.appendChild(chip);
    });
    var tip = el("p", "tty-tip", "Tab tự điền · ↑↓ lệnh cũ · Esc đóng");
    foot.append(chips, tip);

    panel.append(head, scroller, form, foot);

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var line = input.value;
      input.value = "";
      run(line);
    });

    chips.addEventListener("click", function (event) {
      var chip = event.target.closest("button[data-run]");
      if (!chip) return;
      run(chip.dataset.run);
      // Máy cảm ứng: không đưa con trỏ vào ô gõ, để bàn phím khỏi bật lên che kết quả.
      if (hover) input.focus();
    });

    panel.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        event.preventDefault();
        close(true);
      }
    });

    input.addEventListener("keydown", onKey);

    // Bấm vào vùng chữ là gõ được luôn (trừ khi bấm link hay đang bôi đen chữ để chép).
    if (hover) {
      scroller.addEventListener("click", function (event) {
        if (!event.target.closest("a") && !String(window.getSelection ? window.getSelection() : "")) input.focus();
      });
    }
  }

  function onKey(event) {
    if (event.isComposing) return;
    if (event.key === "Tab" && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey) {
      var result = complete(input.value, { commands: visibleNames(), pages: index.pages, posts: index.posts });
      if (result.value !== input.value || result.options.length) {
        // Còn nhiều lựa chọn thì in ra cho khách chọn. Không điền được gì thì để Tab chuyển ô như thường.
        event.preventDefault();
        input.value = result.value;
        if (result.options.length) {
          var box = block();
          echo(box, input.value);
          say(box, result.options.join("   "));
        }
      }
      if (!index.loaded) loadIndex();
      return;
    }
    if (event.ctrlKey && !event.metaKey && !event.altKey) {
      var key = event.key.toLowerCase();
      if (key === "l") {
        event.preventDefault();
        log.textContent = "";
        return;
      }
      // Ctrl+C khi không bôi đen chữ: bỏ dòng đang gõ, như trong Terminal.
      if (key === "c" && input.selectionStart === input.selectionEnd) {
        event.preventDefault();
        var cut = block();
        echo(cut, input.value + "^C");
        input.value = "";
        return;
      }
    }
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    if (!past.length) return;
    event.preventDefault();
    if (historyAt === past.length) draft = input.value;
    historyAt += event.key === "ArrowUp" ? -1 : 1;
    historyAt = Math.min(Math.max(historyAt, 0), past.length);
    input.value = historyAt === past.length ? draft : past[historyAt];
    var end = input.value.length;
    input.setSelectionRange(end, end);
  }

  function homeShell() {
    var shellInput = document.querySelector("[data-shell] input");
    var form = shellInput && shellInput.closest("[data-shell]");
    return shellInput && form && !form.hidden ? shellInput : null;
  }

  // Dòng "visitor@hoangphucle.com:~$ ..." đầu tiên của trang, nếu nó đang hiện. Hai giao diện Studio đều giấu
  // dòng này (legacy.css), khi đó khung mở ở đầu <main>, ngay dưới thanh trên cùng.
  function shownPrompt() {
    var lines = document.querySelectorAll("main .prompt");
    for (var i = 0; i < lines.length; i++) {
      if (!lines[i].closest(".tty") && lines[i].getClientRects().length) return lines[i];
    }
    return null;
  }

  function place() {
    var prompt = shownPrompt();
    if (prompt) {
      if (prompt.nextElementSibling !== panel) prompt.insertAdjacentElement("afterend", panel);
      return;
    }
    var main = document.getElementById("main") || document.querySelector("main");
    if (main && main.firstElementChild !== panel) main.insertBefore(panel, main.firstChild);
  }

  function open(reopened) {
    // Trang chủ đã có cửa sổ dòng lệnh: đưa con trỏ vào đó, không mở thêm khung thứ hai.
    var shell = homeShell();
    if (shell) {
      shell.focus();
      if (shell.scrollIntoView) shell.scrollIntoView({ block: "nearest" });
      return;
    }
    if (!panel) build();
    place();
    if (!panel.isConnected) return;
    title.textContent = "visitor@hoangphucle.com: " + displayPath(window.location.pathname);
    panel.hidden = false;
    if (opener) opener.setAttribute("aria-expanded", "true");
    if (!greeted) {
      greeted = true;
      greet(reopened);
    }
    // Đưa con trỏ vào ô ngay trong lúc bấm: điện thoại chỉ bật bàn phím khi việc này nằm trong chính cú chạm.
    input.focus();
    if (panel.scrollIntoView) panel.scrollIntoView({ block: "nearest" });
    loadIndex();
  }

  function close(returnFocus) {
    if (!panel || panel.hidden) return;
    panel.hidden = true;
    if (opener) opener.setAttribute("aria-expanded", "false");
    if (returnFocus && opener) opener.focus();
  }

  // Nút "›_" nhỏ trên thanh trên cùng, cạnh nút đổi giao diện, ở mọi khổ màn hình (trước đây là viên "Dòng lệnh"
  // nằm trên tiêu đề mỗi trang, tốn nguyên một hàng trên điện thoại). Script này tạo nút, nên không có JavaScript
  // thì không có nút: dòng lệnh cần JavaScript mới chạy. Kiểu nút ở frontend/styles/pages/menu-gon.css.
  function addOpener() {
    var header = document.querySelector(".site-header");
    if (!header || header.querySelector(".tty-header-btn")) return null;
    var button = el("button", "tty-header-btn");
    button.type = "button";
    button.setAttribute("aria-label", "Mở dòng lệnh");
    button.title = "Mở dòng lệnh";
    button.setAttribute("aria-keyshortcuts", "`");
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", PANEL_ID);
    var icon = el("span", "tty-header-icon", "›_");
    icon.setAttribute("aria-hidden", "true");
    button.appendChild(icon);
    header.insertBefore(button, header.querySelector("[data-theme-toggle]"));
    button.addEventListener("click", function () {
      if (panel && !panel.hidden) close(true);
      else open();
    });
    return button;
  }

  function setup() {
    // Vừa đi từ dòng lệnh sang trang này bằng cd: mở sẵn khung để gõ tiếp. Đọc một lần rồi xoá, kể cả khi trang
    // này không có dòng lệnh, để trang sau không tự mở ngoài ý muốn.
    var reopen = load(REOPEN_KEY);
    if (reopen) save(REOPEN_KEY, null);
    // cd - quay về trang cũ mà trình duyệt giữ sẵn (không tải lại): trang đó giữ nguyên khung như lúc rời đi.
    window.addEventListener("pageshow", function (event) {
      if (event.persisted) save(REOPEN_KEY, null);
    });
    // Trang không có thanh trên cùng hay không có <main> (trang trình chiếu) thì không có dòng lệnh.
    if (!document.querySelector("main")) return;
    opener = addOpener();
    if (!opener) return;
    index.pages = pagesInDocument();

    // Phím ` mở khung (hay đưa con trỏ vào khung đang mở), khi khách không đang gõ trong ô nào và không có hộp nào đang mở.
    document.addEventListener("keydown", function (event) {
      if (event.key !== "`" || event.ctrlKey || event.metaKey || event.altKey || event.isComposing || event.defaultPrevented) return;
      if (typing(event.target) || document.querySelector("dialog[open]")) return;
      event.preventDefault();
      if (panel && !panel.hidden) input.focus();
      else open();
    });

    if (reopen && !homeShell()) open(true);
  }

  var started = false;
  function start() {
    if (started) return;
    started = true;
    setup();
  }
  if (document.readyState === "complete") start();
  else {
    // site.js dựng menu và nút đổi giao diện lúc DOMContentLoaded. Chạy sau nó để dùng lại được.
    document.addEventListener("DOMContentLoaded", start);
    window.addEventListener("load", start);
  }
})();
