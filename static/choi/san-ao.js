/* Sàn ảo (/choi/san-ao): bảng giá tự làm mới, ô đặt lệnh, danh mục và sổ lệnh. Không dùng innerHTML cho số liệu từ feed. */
(function () {
  "use strict";
  var root = document.querySelector("[data-sa]");
  if (!root || !window.fetch) return;

  var D = root.dataset;
  var hasAccount = D.account === "1";
  var FEE = 0.0015, SELL_TAX = 0.001, FUT_FEE = 20000, FUT_MULT = 100000, FUT_MARGIN = 0.17, OPEN_RATIO = 0.8;
  var state = { group: "vn30", base: "", rows: {}, selected: null, quote: null, open: D.open === "1", me: null,
    lastPrice: {}, timerBoard: 0, timerMe: 0, searchTimer: 0, labels: {} };
  var formats = {};

  function q(sel, box) { return (box || root).querySelector(sel); }
  function fmt(value, digits) {
    if (value === null || value === undefined || isNaN(value)) return "";
    var key = String(digits);
    if (!formats[key]) formats[key] = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    return formats[key].format(value);
  }
  function fmtUpTo(value, digits) {
    if (value === null || value === undefined || isNaN(value)) return "";
    var key = "u" + digits;
    if (!formats[key]) formats[key] = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 0, maximumFractionDigits: digits });
    return formats[key].format(value);
  }
  function money(value) { return fmt(Math.round(value), 0) + " đ"; }
  function isFuture(row) { return row && row.kind === "D"; }
  function priceText(price, row) {
    if (!price) return "";
    return isFuture(row) ? fmt(price, 1) : fmt(price / 1000, 2);
  }
  function priceTone(price, row) {
    if (!price || !row || !row.ref) return "";
    if (row.ceil && price >= row.ceil - 1e-9) return "board-ceil-text";
    if (row.floor && price <= row.floor + 1e-9) return "board-floor-text";
    if (price > row.ref + 1e-9) return "board-up-text";
    if (price < row.ref - 1e-9) return "board-down-text";
    return "board-ref-text";
  }
  function changeText(change, row) {
    if (change === null || change === undefined) return "";
    if (!change) return isFuture(row) ? fmt(0, 1) : fmt(0, 2);
    return (change > 0 ? "+" : "-") + priceText(Math.abs(change), row);
  }
  var el = Choi.el;
  function post(url, data) {
    return Choi.gui(url, D.csrf, data)
      .then(function (response) {
        return response.json().catch(function () { return { loi: "Trang trả lời lạ. Thử lại sau nhé." }; });
      })
      .catch(function () { return { loi: "Mất kết nối. Kiểm tra mạng rồi thử lại." }; });
  }
  function getJson(url) {
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } }).then(function (response) {
      if (response.status === 429) return { slow: true };
      return response.ok ? response.json() : null;
    }).catch(function () { return null; });
  }
  function say(box, text, bad) {
    if (!box) return;
    box.textContent = text || "";
    box.classList.toggle("board-down-text", !!bad);
  }

  /* --- Bảng giá --- */
  var tbody = q("[data-sa-rows]");
  var emptyBox = q("[data-sa-empty]");
  var baseBox = q("[data-sa-base-box]");
  var baseSelect = q("[data-sa-base]");
  var CELLS = [
    ["ref", "sa-tcs"], ["ceil", "sa-tcs"], ["floor", "sa-tcs"],
    ["b3", "sa-mua sa-c3"], ["bv3", "sa-mua sa-c3 sa-kl"], ["b2", "sa-mua sa-c2"], ["bv2", "sa-mua sa-c2 sa-kl"],
    ["b1", "sa-mua"], ["bv1", "sa-mua sa-c1v sa-kl"],
    ["last", "sa-khop"], ["chg", "sa-khop sa-chg"], ["pct", "sa-khop"],
    ["a1", "sa-ban"], ["av1", "sa-ban sa-c1v sa-kl"], ["a2", "sa-ban sa-c2"], ["av2", "sa-ban sa-c2 sa-kl"],
    ["a3", "sa-ban sa-c3"], ["av3", "sa-ban sa-c3 sa-kl"], ["vol", "sa-kl"]
  ];

  /* Cột riêng của từng nhóm, như bảng giá của công ty chứng khoán: [khoá, tên cột, chú thích khi rê chuột]. */
  var STOCK_EXTRA = [["high", "Cao", "Giá khớp cao nhất phiên"], ["low", "Thấp", "Giá khớp thấp nhất phiên"],
    ["fbuy", "NN mua", "Khối lượng nhà đầu tư nước ngoài mua"], ["fsell", "NN bán", "Khối lượng nhà đầu tư nước ngoài bán"]];
  var EXTRA = {
    vn30: STOCK_EXTRA,
    etf: STOCK_EXTRA,
    cw: [["basep", "Giá CS", "Giá cổ phiếu cơ sở (mã ghi dưới mã chứng quyền)"], ["strike", "Giá TH", "Giá thực hiện"],
      ["ratio", "Tỷ lệ", "Tỷ lệ chuyển đổi: số chứng quyền ứng với một cổ phiếu"], ["be", "Hòa vốn", "Giá cổ phiếu cơ sở để hòa vốn"],
      ["money", "Trạng thái", "ITM, ATM hay OTM"], ["lastday", "GD cuối", "Ngày giao dịch cuối cùng"], ["issuer", "TCPH", "Tổ chức phát hành"]],
    ps: [["high", "Cao", "Giá khớp cao nhất phiên"], ["low", "Thấp", "Giá khớp thấp nhất phiên"],
      ["oi", "KL mở", "Khối lượng mở (OI): số hợp đồng đang mở"], ["basis", "Độ lệch", "Giá hợp đồng trừ chỉ số VN30"],
      ["mat", "Đáo hạn", "Ngày đáo hạn"]],
    tp: [["avg", "Giá TB", "Giá khớp bình quân trong phiên"], ["high", "Cao", "Giá khớp cao nhất phiên"],
      ["low", "Thấp", "Giá khớp thấp nhất phiên"], ["name", "Tên trái phiếu", ""]],
    ma: STOCK_EXTRA.concat([["more", "Thông tin thêm", "Giá thực hiện của chứng quyền, độ lệch của phái sinh, sự kiện quyền của cổ phiếu"]])
  };
  var TEXT_CELLS = { name: 1, more: 1 };
  var NOTES = {
    vn30: "NN mua, NN bán: khối lượng nhà đầu tư nước ngoài mua và bán trong phiên. Bấm vào mã để xem room nước ngoài và sự kiện quyền như cổ tức.",
    etf: "NN mua, NN bán: khối lượng nhà đầu tư nước ngoài mua và bán trong phiên.",
    cw: "Bảng chứng quyền chỉ hiện giá mua và bán tốt nhất, bấm vào mã để xem ba mức. Giá TH là giá thực hiện. Tỷ lệ 2:1 nghĩa là 2 chứng quyền ứng với 1 cổ phiếu. Hòa vốn bằng giá TH cộng giá chứng quyền nhân tỷ lệ. " +
      "ITM: cổ phiếu cơ sở đang cao hơn giá TH, chứng quyền có giá trị nội tại. OTM: thấp hơn giá TH. TCPH là công ty chứng khoán phát hành. " +
      "Đây đều là chứng quyền mua kiểu châu Âu, đáo hạn được trả bằng tiền. Trên điện thoại, vuốt bảng sang trái để xem các cột này.",
    ps: "Độ lệch là giá hợp đồng trừ chỉ số VN30. KL mở là số hợp đồng còn mở. Hợp đồng qua ngày đáo hạn thì không hiện nữa. " +
      "Trên điện thoại, vuốt bảng sang trái để xem các cột này.",
    tp: "Bảng trái phiếu chỉ hiện giá mua và bán tốt nhất, bấm vào mã để xem ba mức. VPS chưa đưa lãi suất coupon và ngày đáo hạn của trái phiếu, nên bảng chỉ có tên trái phiếu. Giá TB là giá khớp bình quân trong phiên.",
    ma: "Thông tin thêm: giá thực hiện và trạng thái của chứng quyền, độ lệch của phái sinh, sự kiện quyền của cổ phiếu."
  };
  var headRow = q("[data-sa-head]");
  var noteBox = q("[data-sa-note]");
  function extras() { return EXTRA[state.group] || STOCK_EXTRA; }
  var boardTable = q(".sa-gia");
  function drawHead() {
    boardTable.dataset.nhom = state.group;
    Array.prototype.slice.call(headRow.querySelectorAll(".sa-them")).forEach(function (th) { th.remove(); });
    extras().forEach(function (col, index) {
      var th = el("th", "sa-them" + (index ? "" : " sa-them-dau") + (TEXT_CELLS[col[0]] ? " sa-chu" : ""), col[1]);
      th.scope = "col";
      if (col[2]) th.title = col[2];
      headRow.appendChild(th);
    });
  }
  drawHead();

  function dayText(iso) {
    if (!iso) return "";
    var parts = iso.split("-");
    return parts[2] + "/" + parts[1] + "/" + parts[0].slice(2);
  }
  /* Giá thực hiện và giá hòa vốn của chứng quyền có khi lẻ tới đồng (21,349 nghìn): giữ đủ ba số lẻ. */
  function exactPrice(value) {
    if (!value) return "";
    var thousand = value / 1000;
    return Math.abs(thousand * 100 - Math.round(thousand * 100)) > 1e-6 ? fmt(thousand, 3) : fmt(thousand, 2);
  }
  function ratioText(ratio) { return ratio ? fmtUpTo(ratio, 4) + ":1" : ""; }
  function toneVs(value, ref) {
    if (!value || !ref) return "";
    return value > ref + 1e-9 ? "board-up-text" : value < ref - 1e-9 ? "board-down-text" : "board-ref-text";
  }
  var MONEY_TONE = { ITM: "board-up-text", OTM: "board-down-text", ATM: "board-ref-text" };
  function basisText(row) {
    if (row.basis === undefined || row.basis === null) return "";
    return (row.basis > 0 ? "+" : row.basis < 0 ? "-" : "") + fmt(Math.abs(row.basis), 1);
  }
  function shortText(text, size) { return text && text.length > size ? text.slice(0, size - 1) + "…" : text || ""; }
  function moreText(row) {
    if (row.kind === "W") {
      return [row.base_price ? "CS " + row.underlying + " " + priceText(row.base_price, {}) : "", row.strike ? "TH " + exactPrice(row.strike) : "",
        ratioText(row.ratio), row.moneyness || ""].filter(Boolean).join(" · ");
    }
    if (row.kind === "D") {
      return ["KL mở " + fmt(row.open_interest || 0, 0), row.basis !== undefined ? "lệch " + basisText(row) : "",
        row.maturity ? "đáo hạn " + dayText(row.maturity) : ""].filter(Boolean).join(" · ");
    }
    if (row.kind === "T" || row.kind === "R") return row.name;
    return row.rights && row.rights.length ? shortText(row.rights[0], 80) : "";
  }
  /* Chữ và màu của một ô cột riêng. */
  function extraCell(key, row) {
    switch (key) {
      case "high": return [priceText(row.high, row), priceTone(row.high, row)];
      case "low": return [priceText(row.low, row), priceTone(row.low, row)];
      case "avg": return [priceText(row.avg, row), priceTone(row.avg, row)];
      case "fbuy": return [row.foreign_buy ? fmt(row.foreign_buy, 0) : "", ""];
      case "fsell": return [row.foreign_sell ? fmt(row.foreign_sell, 0) : "", ""];
      case "basep": return [row.base_price ? priceText(row.base_price, {}) : "", toneVs(row.base_price, row.base_ref)];
      case "strike": return [exactPrice(row.strike), ""];
      case "ratio": return [ratioText(row.ratio), ""];
      case "be": return [exactPrice(row.breakeven), ""];
      case "money": return [row.moneyness || "", MONEY_TONE[row.moneyness] || ""];
      case "lastday": return [dayText(row.last_day), ""];
      case "issuer": return [row.issuer || "", ""];
      case "oi": return [row.open_interest ? fmt(row.open_interest, 0) : "", ""];
      case "basis": return [basisText(row), row.basis > 0 ? "board-up-text" : row.basis < 0 ? "board-down-text" : ""];
      case "mat": return [dayText(row.maturity), ""];
      case "name": return [row.name || "", ""];
      case "more": return [moreText(row), ""];
    }
    return ["", ""];
  }

  function watchList() {
    try { return (JSON.parse(localStorage.getItem("san-ao-theo-doi") || "[]") || []).slice(0, 25); } catch (error) { return []; }
  }
  function saveWatch(list) {
    try { localStorage.setItem("san-ao-theo-doi", JSON.stringify(list.slice(0, 25))); } catch (error) { /* trình duyệt chặn thì thôi */ }
  }
  function myCodes() {
    var codes = watchList();
    if (state.me && state.me.money) state.me.money.positions.forEach(function (p) { if (codes.indexOf(p.code) < 0) codes.push(p.code); });
    return codes.slice(0, 40);
  }

  function buildRow(row) {
    var tr = el("tr");
    tr.dataset.code = row.code;
    var th = el("th");
    th.scope = "row";
    var button = el("button", "sa-ma-nut");
    button.type = "button";
    button.appendChild(el("span", "", row.label));
    /* Nhãn nhỏ dưới mã luôn thấy được khi vuốt bảng trên điện thoại: chứng quyền ghi kèm giá thực hiện, phái sinh ghi ngày đáo hạn. */
    var tag = row.kind === "W" ? "CW " + (row.underlying || "") + (row.strike ? " · TH " + exactPrice(row.strike) : "") :
      row.kind === "D" ? (row.maturity ? "Đáo hạn " + dayText(row.maturity).slice(0, 5) : "Phái sinh") : row.kind === "E" ? "ETF" :
      row.kind === "U" ? "Quỹ" : (row.kind === "T" || row.kind === "R") ? "Trái phiếu" : row.exchange;
    button.appendChild(el("span", "sa-nhan", tag));
    button.title = row.name;
    button.addEventListener("click", function () { select(row.code, true); });
    th.appendChild(button);
    tr.appendChild(th);
    CELLS.forEach(function (cell) {
      var td = el("td", cell[1]);
      td.dataset.c = cell[0];
      tr.appendChild(td);
    });
    extras().forEach(function (col, index) {
      var td = el("td", "sa-them" + (index ? "" : " sa-them-dau") + (TEXT_CELLS[col[0]] ? " sa-chu" : ""));
      td.dataset.c = "x-" + col[0];
      tr.appendChild(td);
    });
    return tr;
  }

  function setCell(tr, key, text, tone) {
    var td = tr.querySelector('[data-c="' + key + '"]');
    if (!td) return;
    if (td.textContent !== text) td.textContent = text;
    var base = td.className.split(" ").filter(function (name) { return name.indexOf("board-") !== 0; }).join(" ");
    td.className = tone ? base + " " + tone : base;
  }

  function flash(td, up) {
    td.classList.remove("tick-up", "tick-down");
    void td.offsetWidth;
    td.classList.add(up ? "tick-up" : "tick-down");
  }

  function fillRow(tr, row) {
    setCell(tr, "ref", priceText(row.ref, row), "board-ref-text");
    setCell(tr, "ceil", priceText(row.ceil, row), "board-ceil-text");
    setCell(tr, "floor", priceText(row.floor, row), "board-floor-text");
    [1, 2, 3].forEach(function (level) {
      var bid = row.bids[level - 1], ask = row.asks[level - 1];
      setCell(tr, "b" + level, bid ? priceText(bid.price, row) : "", bid ? priceTone(bid.price, row) : "");
      setCell(tr, "bv" + level, bid ? fmt(bid.volume, 0) : "", "");
      setCell(tr, "a" + level, ask ? priceText(ask.price, row) : "", ask ? priceTone(ask.price, row) : "");
      setCell(tr, "av" + level, ask ? fmt(ask.volume, 0) : "", "");
    });
    var tone = priceTone(row.last, row);
    setCell(tr, "last", priceText(row.last, row), tone);
    setCell(tr, "chg", changeText(row.change, row), tone);
    setCell(tr, "pct", row.percent === null ? "" : (row.percent > 0 ? "+" : "") + fmt(row.percent, 2) + "%", tone);
    setCell(tr, "vol", fmt(row.volume, 0), "");
    extras().forEach(function (col) {
      var cell = extraCell(col[0], row);
      setCell(tr, "x-" + col[0], cell[0], cell[1]);
    });
    var before = state.lastPrice[row.code];
    if (before && row.last && before !== row.last) flash(tr.querySelector('[data-c="last"]'), row.last > before);
    if (row.last) state.lastPrice[row.code] = row.last;
    tr.classList.toggle("sa-chon", state.selected === row.code);
  }

  function renderBoard(data) {
    var codes = data.rows.map(function (row) { return row.code; });
    Array.prototype.slice.call(tbody.children).forEach(function (tr) { if (codes.indexOf(tr.dataset.code) < 0) tr.remove(); });
    data.rows.forEach(function (row, index) {
      state.rows[row.code] = row;
      state.labels[row.label] = row.code;
      var tr = tbody.querySelector('tr[data-code="' + row.code + '"]');
      if (!tr) tr = buildRow(row);
      if (tbody.children[index] !== tr) tbody.insertBefore(tr, tbody.children[index] || null);
      fillRow(tr, row);
    });
    var empty = !data.rows.length;
    emptyBox.hidden = !empty;
    if (empty) {
      emptyBox.textContent = state.group === "ma" ? "Chưa có mã nào. Mã bạn đang giữ và mã bạn thêm vào danh sách sẽ hiện ở đây." :
        "Chưa lấy được giá lúc này. Trang sẽ thử lại sau ít giây.";
    }
    var note = NOTES[state.group] || "";
    if (state.group === "ps" && data.index) {
      note = "Chỉ số VN30 " + fmt(data.index.value, 2) + " (" + data.index.note + "). " + note;
    }
    noteBox.textContent = note;
    noteBox.hidden = !note;
    if (data.bases && baseSelect.options.length <= 1) {
      data.bases.forEach(function (base) { baseSelect.appendChild(new Option(base, base)); });
    }
    if (state.selected && state.rows[state.selected] && codes.indexOf(state.selected) >= 0) showQuote(state.rows[state.selected]);
    marketState(data.open, data.status, data.at);
  }

  function marketState(open, status, at) {
    state.open = !!open;
    var live = q("[data-sa-live]");
    live.textContent = open ? "đang giao dịch" : "ngoài giờ";
    live.classList.toggle("live-tag-past", !open);
    q("[data-sa-status]").textContent = status || "";
    if (at) q("[data-sa-at]").textContent = "Cập nhật lúc " + at + ".";
  }

  function boardUrl() {
    var url = D.board + "?nhom=" + encodeURIComponent(state.group);
    if (state.group === "cw" && state.base) url += "&cs=" + encodeURIComponent(state.base);
    if (state.group === "ma") url += "&ma=" + encodeURIComponent(myCodes().join(","));
    return url;
  }

  function loadBoard() {
    clearTimeout(state.timerBoard);
    if (document.hidden) { state.timerBoard = setTimeout(loadBoard, 3000); return; }
    var group = state.group;
    getJson(boardUrl()).then(function (data) {
      var wait = state.open ? 5000 : 30000;
      if (data && data.slow) wait = 15000;
      else if (data && group === state.group) renderBoard(data);
      if (state.selected && !state.rows[state.selected]) refreshSelected();
      else if (state.selected && group === state.group && data && data.rows &&
        !data.rows.some(function (row) { return row.code === state.selected; })) refreshSelected();
      state.timerBoard = setTimeout(loadBoard, wait);
    });
  }

  function refreshSelected() {
    var code = state.selected;
    if (!code) return;
    getJson(D.board + "?nhom=ma&ma=" + encodeURIComponent(code)).then(function (data) {
      if (!data || !data.rows || !data.rows.length || state.selected !== code) return;
      state.rows[code] = data.rows[0];
      showQuote(data.rows[0]);
    });
  }

  Array.prototype.forEach.call(root.querySelectorAll("[data-sa-group]"), function (button) {
    button.addEventListener("click", function () {
      state.group = button.dataset.saGroup;
      Array.prototype.forEach.call(root.querySelectorAll("[data-sa-group]"), function (other) {
        other.setAttribute("aria-pressed", other === button ? "true" : "false");
      });
      baseBox.hidden = state.group !== "cw";
      tbody.textContent = "";
      drawHead();
      emptyBox.hidden = true;
      loadBoard();
    });
  });
  baseSelect.addEventListener("change", function () {
    state.base = baseSelect.value;
    tbody.textContent = "";
    loadBoard();
  });

  /* --- Đặt lệnh --- */
  var form = q("[data-sa-order-form]");
  var codeInput = q("[data-sa-code-input]");
  var suggest = q("[data-sa-suggest]");
  var priceInput = q("[data-sa-price]");
  var qtyInput = q("[data-sa-qty]");
  var typeSelect = q("[data-sa-type]");
  var submit = q("[data-sa-submit]");
  var orderMsg = q("[data-sa-order-msg]");
  var estimate = q("[data-sa-estimate]");
  var info = q("[data-sa-info]");
  var watchButton = q("[data-sa-watch]");

  function side() { return form.querySelector('input[name="chieu"]:checked').value; }
  function parseNumber(text) {
    var clean = String(text || "").trim().replace(/\s/g, "");
    if (!clean) return NaN;
    if (/,/.test(clean)) clean = clean.replace(/\./g, "").replace(",", ".");
    return parseFloat(clean);
  }
  function parseQty(text) { return parseInt(String(text || "").replace(/[.,\s]/g, ""), 10); }

  function select(code, fromBoard) {
    var changed = state.selected !== code;
    state.selected = code;
    var row = state.rows[code];
    Array.prototype.forEach.call(tbody.children, function (tr) { tr.classList.toggle("sa-chon", tr.dataset.code === code); });
    if (row) {
      codeInput.value = row.label;
      showQuote(row);
      if (changed) {
        priceInput.value = priceText(row.last || row.ref, row).replace(/\./g, "");
        qtyInput.value = row.lot;
      }
    } else {
      refreshSelected();
    }
    updateWatch();
    updateEstimate();
    if (fromBoard && window.matchMedia("(max-width: 54rem)").matches) {
      q("[data-sa-order-box]").scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    }
  }

  function showQuote(row) {
    state.quote = row;
    info.hidden = false;
    q("[data-sa-info-label]").textContent = row.label;
    q("[data-sa-info-name]").textContent = row.name;
    var parts = [row.exchange, "lô " + fmt(row.lot, 0), "bước giá " + (isFuture(row) ? fmt(row.tick, 1) + " điểm" : fmt(row.tick, 0) + " đồng")];
    if (!row.mp) parts.push("chỉ nhận lệnh LO");
    q("[data-sa-info-meta]").textContent = parts.join(" · ");
    showDetails(row);
    ["ref", "ceil", "floor"].forEach(function (key) {
      var button = q('[data-sa-fill="' + key + '"]');
      button.textContent = priceText(row[key], row) || "?";
      button.dataset.price = priceText(row[key], row);
    });
    var last = q("[data-sa-info-last]");
    last.textContent = priceText(row.last, row) || "chưa có";
    last.className = priceTone(row.last, row);
    var depth = q("[data-sa-depth]");
    depth.textContent = "";
    for (var level = 0; level < 3; level += 1) {
      var tr = el("tr");
      [[row.bids[level], "volume"], [row.bids[level], "price"], [row.asks[level], "price"], [row.asks[level], "volume"]].forEach(function (pair) {
        var td = el("td");
        var lvl = pair[0];
        if (lvl && pair[1] === "price") {
          var button = el("button", "sa-gia-nut " + priceTone(lvl.price, row), priceText(lvl.price, row));
          button.type = "button";
          button.dataset.price = priceText(lvl.price, row);
          button.setAttribute("aria-label", "Đặt giá " + priceText(lvl.price, row));
          td.appendChild(button);
        } else if (lvl) {
          td.textContent = fmt(lvl.volume, 0);
        }
        tr.appendChild(td);
      });
      depth.appendChild(tr);
    }
    q("[data-sa-unit]").textContent = isFuture(row) ? "(điểm)" : "(nghìn đồng)";
    var mp = typeSelect.querySelector('option[value="MP"]');
    mp.disabled = !row.mp;
    if (!row.mp && typeSelect.value === "MP") typeSelect.value = "LO";
    updateEstimate();
  }

  /* Thông tin riêng của từng loại sản phẩm trong ô đặt lệnh. */
  var MONEY_TEXT = { ITM: "ITM, cao hơn giá thực hiện", ATM: "ATM, bằng giá thực hiện", OTM: "OTM, thấp hơn giá thực hiện" };
  function showDetails(row) {
    var list = [];
    function add(label, value, tone) { if (value) list.push([label, value, tone || ""]); }
    if (!isFuture(row)) {
      add("Mở cửa", priceText(row.open, row), priceTone(row.open, row));
      add("Giá TB", priceText(row.avg, row), priceTone(row.avg, row));
    }
    add("Cao", priceText(row.high, row), priceTone(row.high, row));
    add("Thấp", priceText(row.low, row), priceTone(row.low, row));
    add("Tổng KL", row.volume ? fmt(row.volume, 0) : "");
    if ("SEU".indexOf(row.kind) >= 0) {
      add("NN mua", row.foreign_buy !== undefined ? fmt(row.foreign_buy, 0) : "");
      add("NN bán", row.foreign_sell !== undefined ? fmt(row.foreign_sell, 0) : "");
      add("Room NN còn", row.room ? fmt(row.room, 0) : "");
    }
    if (row.kind === "W") {
      add("Cổ phiếu cơ sở", row.underlying ? row.underlying + (row.base_price ? " " + priceText(row.base_price, {}) : "") : "",
        toneVs(row.base_price, row.base_ref));
      add("Giá thực hiện", exactPrice(row.strike));
      add("Tỷ lệ chuyển đổi", ratioText(row.ratio));
      add("Giá hòa vốn", exactPrice(row.breakeven));
      add("Trạng thái", MONEY_TEXT[row.moneyness] || "", MONEY_TONE[row.moneyness]);
      add("Giá trị nội tại", row.intrinsic !== undefined ? money(row.intrinsic) : "");
      add("Giao dịch cuối", dayText(row.last_day));
      add("Đáo hạn", dayText(row.maturity));
      add("Tổ chức phát hành", row.issuer);
    }
    if (isFuture(row)) {
      add("Chỉ số VN30", row.index ? fmt(row.index, 2) : "");
      add("Độ lệch", basisText(row), row.basis > 0 ? "board-up-text" : row.basis < 0 ? "board-down-text" : "");
      add("KL mở (OI)", row.open_interest ? fmt(row.open_interest, 0) : "");
      add("Đáo hạn", row.maturity ? dayText(row.maturity) + (row.days_left >= 0 ? ", còn " + row.days_left + " ngày" : "") : "");
      var price = row.last || row.ref;
      add("Ký quỹ 1 hợp đồng", price ? money(price * FUT_MULT * FUT_MARGIN) : "");
    }
    var box = q("[data-sa-details]");
    box.textContent = "";
    list.forEach(function (item) {
      var div = el("div");
      div.appendChild(el("dt", "", item[0]));
      div.appendChild(el("dd", item[2], item[1]));
      box.appendChild(div);
    });
    box.hidden = !list.length;
    var rights = q("[data-sa-rights]");
    rights.textContent = "";
    (row.rights || []).forEach(function (text, index) {
      if (!index) rights.appendChild(el("strong", "", "Sự kiện quyền"));
      rights.appendChild(el("span", "sa-quyen-dong", text));
    });
    rights.hidden = !(row.rights && row.rights.length);
  }

  info.addEventListener("click", function (event) {
    var button = event.target.closest("[data-price]");
    if (!button || !button.dataset.price) return;
    priceInput.value = button.dataset.price.replace(/\./g, "");
    typeSelect.value = "LO";
    priceInput.disabled = false;
    updateEstimate();
  });

  function positionOf(code) {
    if (!state.me || !state.me.money) return null;
    return state.me.money.positions.filter(function (p) { return p.code === code; })[0] || null;
  }

  function unitPrice(row) {
    if (typeSelect.value === "MP") {
      var levels = side() === "mua" ? row.asks : row.bids;
      return levels.length ? levels[levels.length - 1].price : (row.last || row.ref);
    }
    var typed = parseNumber(priceInput.value);
    if (isNaN(typed)) return NaN;
    return isFuture(row) ? typed : typed * 1000;
  }

  function updateEstimate() {
    var row = state.quote;
    priceInput.disabled = typeSelect.value === "MP";
    submit.textContent = side() === "mua" ? "Đặt lệnh mua" : "Đặt lệnh bán";
    submit.classList.toggle("sa-gui-ban", side() === "ban");
    if (!row) { estimate.textContent = ""; return; }
    var price = unitPrice(row), qty = parseQty(qtyInput.value);
    if (!price || !qty) { estimate.textContent = ""; return; }
    var power = state.me && state.me.money ? state.me.money.power : null;
    var text;
    if (isFuture(row)) {
      var margin = price * qty * FUT_MULT * FUT_MARGIN;
      text = "Giá trị hợp đồng khoảng " + money(price * qty * FUT_MULT) + ", ký quỹ khoảng " + money(margin) + ", phí " + money(qty * FUT_FEE) + ".";
    } else if (side() === "mua") {
      text = "Cần khoảng " + money(price * qty * (1 + FEE)) + " (đã gồm phí " + money(price * qty * FEE) + ").";
    } else {
      text = "Nhận về khoảng " + money(price * qty * (1 - FEE - SELL_TAX)) + " (đã trừ phí và thuế " + money(price * qty * (FEE + SELL_TAX)) + ").";
      var held = positionOf(row.code);
      text += " Bán được: " + fmt(held ? held.sellable : 0, 0) + ".";
    }
    if (power !== null) text += " Sức mua còn " + money(Math.max(0, power)) + ".";
    if (typeSelect.value === "MP") text += " Lệnh MP tính theo giá xấu nhất trong ba mức đang chào.";
    estimate.textContent = text;
  }

  q("[data-sa-max]").addEventListener("click", function () {
    var row = state.quote;
    if (!row) { say(orderMsg, "Chọn mã trước đã.", true); return; }
    var price = unitPrice(row);
    var power = state.me && state.me.money ? Math.max(0, state.me.money.power) : 0;
    var count = 0;
    if (isFuture(row)) {
      var held = positionOf(row.code);
      var closing = held && ((held.qty > 0 && side() === "ban") || (held.qty < 0 && side() === "mua")) ? Math.abs(held.qty) : 0;
      count = closing + (price ? Math.floor(power / (price * FUT_MULT * FUT_MARGIN / OPEN_RATIO + FUT_FEE)) : 0);
      count = Math.min(count, 500);
    } else if (side() === "mua") {
      count = price ? Math.floor(power / (price * (1 + FEE)) / row.lot) * row.lot : 0;
      count = Math.min(count, 500000);
    } else {
      var have = positionOf(row.code);
      count = have ? Math.floor(have.sellable / row.lot) * row.lot : 0;
    }
    qtyInput.value = count > 0 ? String(count) : "";
    if (!count) say(orderMsg, side() === "mua" ? "Không đủ sức mua cho một lô ở giá này." : "Chưa có chứng khoán nào bán được.", true);
    updateEstimate();
  });

  function updateWatch() {
    if (!state.selected) { watchButton.hidden = true; return; }
    watchButton.hidden = false;
    var listed = watchList().indexOf(state.selected) >= 0;
    watchButton.textContent = listed ? "Bỏ khỏi danh sách Của bạn" : "Thêm vào danh sách Của bạn";
  }
  watchButton.addEventListener("click", function () {
    var list = watchList();
    var at = list.indexOf(state.selected);
    if (at >= 0) list.splice(at, 1); else list.unshift(state.selected);
    saveWatch(list);
    updateWatch();
    if (state.group === "ma") loadBoard();
  });

  ["input", "change"].forEach(function (name) {
    form.addEventListener(name, function (event) {
      if (event.target === codeInput) return;
      updateEstimate();
    });
  });

  codeInput.addEventListener("input", function () {
    var text = codeInput.value.trim().toUpperCase();
    clearTimeout(state.searchTimer);
    if (state.labels[text]) { select(state.labels[text], false); return; }
    if (text.length < 2) return;
    state.searchTimer = setTimeout(function () {
      getJson(D.search + "?q=" + encodeURIComponent(text)).then(function (data) {
        if (!data || !data.items) return;
        suggest.textContent = "";
        data.items.forEach(function (item) {
          state.labels[item.label] = item.code;
          var option = document.createElement("option");
          option.value = item.label;
          option.label = item.name + " · " + item.kind;
          suggest.appendChild(option);
        });
        var now = codeInput.value.trim().toUpperCase();
        if (state.labels[now]) select(state.labels[now], false);
      });
    }, 250);
  });
  codeInput.addEventListener("change", function () {
    var text = codeInput.value.trim().toUpperCase();
    if (state.labels[text]) select(state.labels[text], false);
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!hasAccount) { say(orderMsg, "Mở tài khoản ở trên trước đã.", true); return; }
    var row = state.quote;
    if (!row || !state.selected) { say(orderMsg, "Chọn một mã trên bảng giá hay gõ mã vào ô trên.", true); return; }
    submit.disabled = true;
    say(orderMsg, "Đang gửi lệnh…");
    var typed = parseNumber(priceInput.value);
    var price = typeSelect.value === "MP" || isNaN(typed) ? "" : String(typed);
    post(D.order, { ma: row.code, chieu: side(), kieu: typeSelect.value, gia: price, kl: qtyInput.value }).then(function (data) {
      submit.disabled = false;
      if (!data || data.loi) { say(orderMsg, (data && data.loi) || "Không đặt được lệnh.", true); return; }
      say(orderMsg, data.message);
      renderMe(data);
    });
  });

  /* --- Tài khoản, danh mục, sổ lệnh --- */
  var STATUS = { cho: "Chờ khớp", khop: "Đã khớp", huy: "Đã huỷ", het: "Hết hiệu lực" };

  function signed(value, text) { return (value > 0 ? "+" : value < 0 ? "-" : "") + text; }
  function tone(value) { return value > 0 ? "board-up-text" : value < 0 ? "board-down-text" : "board-ref-text"; }

  function renderMe(data) {
    if (!data || !data.account) return;
    state.me = data;
    var m = data.money;
    q("[data-sa-nav]").textContent = money(m.nav);
    var gain = q("[data-sa-gain]");
    gain.textContent = signed(m.gain, fmt(Math.abs(m.gain), 2) + "%");
    gain.appendChild(el("small", "", signed(m.nav - m.start, money(Math.abs(m.nav - m.start)))));
    gain.className = tone(m.nav - m.start);
    q("[data-sa-cash]").textContent = money(m.cash);
    q("[data-sa-power]").textContent = money(Math.max(0, m.power)) + (m.margin ? " · ký quỹ " + money(m.margin) : "");
    q("[data-sa-rank]").textContent = data.rank ? data.rank + "/" + data.players : "chưa có, cần một lệnh khớp";
    marketState(data.open, data.status);

    var posBody = q("[data-sa-positions]");
    posBody.textContent = "";
    m.positions.forEach(function (p) {
      var row = { kind: p.kind };
      var tr = el("tr");
      var th = el("th");
      th.scope = "row";
      var button = el("button", "sa-ma-nut", p.label);
      button.type = "button";
      button.addEventListener("click", function () {
        var sell = form.querySelector(p.qty > 0 ? 'input[value="ban"]' : 'input[value="mua"]');
        sell.checked = true;
        select(p.code, false);
        if (state.rows[p.code]) qtyInput.value = String(Math.abs(p.kind === "D" ? p.qty : p.sellable) || state.rows[p.code].lot);
        updateEstimate();
        q("[data-sa-order-box]").scrollIntoView({ block: "start" });
      });
      th.appendChild(button);
      tr.appendChild(th);
      var qtyText = p.kind === "D" ? (p.qty > 0 ? "Mua " : "Bán ") + fmt(Math.abs(p.qty), 0) : fmt(p.qty, 0);
      tr.appendChild(el("td", "", qtyText));
      tr.appendChild(el("td", "", fmt(p.sellable, 0)));
      tr.appendChild(el("td", "", priceText(p.avg, row)));
      tr.appendChild(el("td", "", priceText(p.price, row)));
      tr.appendChild(el("td", tone(p.pnl), signed(p.pnl, money(Math.abs(p.pnl))) + " · " + signed(p.pnl_pct, fmt(Math.abs(p.pnl_pct), 2) + "%")));
      posBody.appendChild(tr);
    });
    q("[data-sa-positions-box]").hidden = !m.positions.length;
    q("[data-sa-positions-empty]").hidden = !!m.positions.length;

    var orderBody = q("[data-sa-orders]");
    orderBody.textContent = "";
    data.orders.forEach(function (o) {
      var row = { kind: o.kind };
      var tr = el("tr");
      var when = (o.at || "").slice(11, 16);
      var day = (o.day || "").split("-").reverse().slice(0, 2).join("/");
      tr.appendChild(el("td", "", when + " " + day));
      tr.appendChild(el("td", "", o.label));
      var what = (o.side === "mua" ? "Mua " : "Bán ") + (o.type === "TT" ? "tất toán" : o.type + (o.price ? " " + priceText(o.price, row) : ""));
      tr.appendChild(el("td", o.side === "mua" ? "board-up-text" : "board-down-text", what));
      tr.appendChild(el("td", "", fmt(o.filled, 0) + "/" + fmt(o.qty, 0)));
      tr.appendChild(el("td", "", o.fill_price ? priceText(o.fill_price, row) : ""));
      var status = el("td", "sa-trang");
      var label = STATUS[o.status] || o.status;
      if (o.filled && o.filled < o.qty) label = o.status === "cho" ? "Khớp một phần, chờ tiếp" : "Khớp một phần";
      status.appendChild(document.createTextNode(label));
      if (o.status === "cho") {
        var cancel = el("button", "sa-huy", "Huỷ");
        cancel.type = "button";
        cancel.setAttribute("aria-label", "Huỷ lệnh " + what + " " + o.label);
        cancel.addEventListener("click", function () {
          cancel.disabled = true;
          post(D.cancel, { id: o.id }).then(function (reply) {
            if (!reply || reply.loi) { say(orderMsg, (reply && reply.loi) || "Không huỷ được.", true); cancel.disabled = false; return; }
            say(orderMsg, reply.message);
            renderMe(reply);
          });
        });
        status.appendChild(cancel);
      }
      if (o.note && (o.status !== "khop" || o.type === "TT")) status.appendChild(el("small", "", o.note));
      tr.appendChild(status);
      orderBody.appendChild(tr);
    });
    q("[data-sa-orders-box]").hidden = !data.orders.length;
    q("[data-sa-orders-empty]").hidden = !!data.orders.length;
    updateEstimate();
  }

  function loadMe() {
    clearTimeout(state.timerMe);
    if (!hasAccount) return;
    if (document.hidden) { state.timerMe = setTimeout(loadMe, 5000); return; }
    getJson(D.me).then(function (data) {
      if (data && data.account) renderMe(data);
      var busy = state.me && state.me.orders.some(function (o) { return o.status === "cho"; });
      state.timerMe = setTimeout(loadMe, data && data.slow ? 20000 : state.open ? (busy ? 4000 : 8000) : 30000);
    });
  }

  /* --- Mở, khôi phục, thoát tài khoản --- */
  var accountMsg = q("[data-sa-account-msg]");
  var newForm = q("[data-sa-new-form]");
  if (newForm) {
    newForm.addEventListener("submit", function (event) {
      event.preventDefault();
      var button = newForm.querySelector("button");
      button.disabled = true;
      post(D.new, { ten: newForm.elements.ten.value }).then(function (data) {
        button.disabled = false;
        if (!data || data.loi) { say(accountMsg, (data && data.loi) || "Không mở được tài khoản.", true); return; }
        var box = el("div", "sa-ma-moi");
        box.appendChild(el("p", "", "Đã mở tài khoản với 500.000.000 đ ảo. Mã khôi phục của bạn:"));
        box.appendChild(el("strong", "", data.code));
        box.appendChild(el("p", "meta", "Ghi lại mã này. Trình duyệt này tự nhớ tài khoản; sang máy khác hay lỡ xoá cookie thì dùng mã để vào lại. Ai có mã cũng vào được tài khoản, nên đừng đăng mã lên mạng."));
        var go = el("button", "btn", "Bắt đầu giao dịch");
        go.type = "button";
        go.addEventListener("click", function () { window.location.reload(); });
        box.appendChild(go);
        newForm.replaceWith(box);
        go.focus();
        var restore = q(".sa-khoi-phuc");
        if (restore) restore.hidden = true;
      });
    });
  }
  var restoreForm = q("[data-sa-restore-form]");
  if (restoreForm) {
    restoreForm.addEventListener("submit", function (event) {
      event.preventDefault();
      post(D.restore, { ma: restoreForm.elements.ma.value }).then(function (data) {
        if (!data || data.loi) { say(accountMsg, (data && data.loi) || "Không vào được tài khoản.", true); return; }
        window.location.reload();
      });
    });
  }
  var showCode = q("[data-sa-show-code]");
  if (showCode) {
    showCode.addEventListener("click", function () {
      var code = q("[data-sa-code]");
      code.hidden = !code.hidden;
      showCode.setAttribute("aria-expanded", code.hidden ? "false" : "true");
      showCode.textContent = code.hidden ? "Xem mã khôi phục" : "Ẩn mã";
    });
  }
  var leave = q("[data-sa-leave]");
  if (leave) {
    leave.addEventListener("click", function () {
      var code = q("[data-sa-code]").textContent;
      if (!window.confirm("Thoát tài khoản trên trình duyệt này? Muốn vào lại, bạn cần mã khôi phục " + code + ".")) return;
      post(D.leave, {}).then(function () { window.location.reload(); });
    });
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) { loadBoard(); loadMe(); }
  });

  updateEstimate();
  loadBoard();
  loadMe();
})();
