/* Làm Thống đốc một ngày (/choi/thong-doc): mô hình vĩ mô rất đơn giản chạy hẳn trong trình duyệt, 12 quý. */
(function () {
  "use strict";
  var root = document.querySelector("[data-td]");
  if (!root) return;
  var QUARTERS = 12;
  var SHOCKS = [
    { name: "Fed tăng lãi suất thêm 0,5 điểm", fed: 0.5, fx: 2.0 },
    { name: "Giá dầu thế giới vọt lên", lp: 0.7, tt: -0.2 },
    { name: "Xuất khẩu bùng nổ nhờ đơn hàng mới", tt: 0.5, fx: -1.5, dt: 0.3 },
    { name: "Thị trường bất động sản gặp khó", tt: -0.7 },
    { name: "Mùa màng bội thu, giá lương thực giảm", lp: -0.4 },
    { name: "Dòng vốn ngoại rút khỏi thị trường mới nổi", fx: 2.5, dt: -0.2 },
    { name: "FDI giải ngân kỷ lục", tt: 0.3, fx: -1.0, dt: 0.2 }
  ];
  var s, log;

  function fresh() {
    return { q: 0, lp: 3.5, tt: 6.5, ls: 4.5, fed: 4.0, fx: 0, dt: 3.2, diem: 0, het: false, tin: "Quý đầu nhiệm kỳ. Kinh tế đang ổn, bạn chọn hướng điều hành." };
  }
  function noise(size) { return (Math.random() - 0.5) * 2 * size; }
  function f1(v) { return Number(v).toLocaleString("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 }); }
  function f2(v) { return Number(v).toLocaleString("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }

  function goals(st) {
    return [
      { name: "Lạm phát", value: f1(st.lp) + "%", ok: st.lp < 4.5, goal: "dưới 4,5%" },
      { name: "Tăng trưởng", value: f1(st.tt) + "%", ok: st.tt > 6, goal: "trên 6%" },
      { name: "Đồng tiền mất giá", value: f1(st.fx) + "%/năm", ok: st.fx <= 3, goal: "không quá 3%" },
      { name: "Dự trữ ngoại hối", value: f1(st.dt) + " tháng", ok: st.dt >= 3, goal: "từ 3 tháng nhập khẩu" },
      { name: "Lãi suất điều hành", value: f2(st.ls) + "%", ok: null, goal: "Fed " + f2(st.fed) + "%" }
    ];
  }

  function draw() {
    var box = root.querySelector("[data-td-stats]");
    box.innerHTML = "";
    box.appendChild(Choi.el("p", "td-quy", s.het ? "Hết nhiệm kỳ" : "Quý " + (s.q + 1) + "/" + QUARTERS + ", điểm " + s.diem + "/" + (s.q * 4)));
    goals(s).forEach(function (g) {
      var card = Choi.el("p", "td-o" + (g.ok === true ? " td-dat" : g.ok === false ? " td-truot" : ""));
      card.appendChild(Choi.el("span", "td-ten", g.name));
      card.appendChild(Choi.el("strong", "", g.value));
      card.appendChild(Choi.el("span", "td-muc", (g.ok === true ? "Đạt, " : g.ok === false ? "Chưa đạt, " : "") + g.goal));
      box.appendChild(card);
    });
    root.querySelector("[data-td-news]").textContent = s.tin;
    root.querySelector("[data-td-form] button[type=submit]").disabled = s.het;
  }

  function step(rateMove, fxChoice, liquidity) {
    var shock = Math.random() < 0.4 ? SHOCKS[Math.floor(Math.random() * SHOCKS.length)] : null;
    var liq = liquidity === "bom" ? 1 : liquidity === "hut" ? -1 : 0;
    s.ls = Math.max(0.5, s.ls + rateMove);
    if (shock && shock.fed) s.fed += shock.fed;
    var gap = (s.ls - s.lp) - 1.5;
    var pressure = 0.8 * (s.lp - 3) - 1.0 * (s.ls - s.fed - 0.5) + (shock && shock.fx || 0) + noise(0.6);
    var fx;
    if (fxChoice === "ban") { fx = pressure * 0.35; s.dt -= Math.max(0, pressure) * 0.18 + 0.1; }
    else if (fxChoice === "mua") { fx = pressure + 1.2; s.dt += 0.3; }
    else fx = pressure;
    s.dt += (shock && shock.dt || 0) + noise(0.05);
    var tt = s.tt * 0.6 + 6.5 * 0.4 - 0.5 * gap + 0.45 * liq + (shock && shock.tt || 0) + noise(0.25);
    var lp = s.lp * 0.7 + 3.5 * 0.3 + 0.25 * (s.tt - 6.5) - 0.35 * gap + 0.3 * liq + 0.08 * Math.max(fx, 0) + (shock && shock.lp || 0) + noise(0.15);
    s.tt = tt; s.lp = lp; s.fx = fx; s.q += 1;
    var met = goals(s).filter(function (g) { return g.ok === true; }).length;
    s.diem += met;
    s.tin = (shock ? "Tin quý này: " + shock.name + ". " : "Quý này yên ả. ") + "Bạn đạt " + met + "/4 mục tiêu.";
    log.unshift("Quý " + s.q + ": lãi suất " + f2(s.ls) + "%, lạm phát " + f1(s.lp) + "%, tăng trưởng " + f1(s.tt) + "%, " + (shock ? shock.name.toLowerCase() : "không có cú sốc") + ".");
    if (s.dt < 1.5) { s.het = true; s.tin = "Dự trữ ngoại hối cạn dưới 1,5 tháng nhập khẩu: khủng hoảng tỷ giá, bạn phải từ chức sớm. Điểm " + s.diem + "."; }
    else if (s.lp > 9) { s.het = true; s.tin = "Lạm phát vượt 9%: Quốc hội yêu cầu thay Thống đốc. Điểm " + s.diem + "."; }
    else if (s.q >= QUARTERS) {
      s.het = true;
      var share = s.diem / (QUARTERS * 4);
      s.tin = "Hết nhiệm kỳ với " + s.diem + "/" + (QUARTERS * 4) + " điểm. " + (share >= 0.8 ? "Một Thống đốc xuất sắc, thị trường tin bạn." : share >= 0.55 ? "Điều hành vững, còn vài quý chòng chành." : "Nhiệm kỳ nhiều sóng gió. Thử lại với nhịp điều chỉnh nhẹ hơn?");
    }
  }

  function render() {
    draw();
    var list = root.querySelector("[data-td-log]");
    list.innerHTML = "";
    log.slice(0, 12).forEach(function (line) { var li = document.createElement("li"); li.textContent = line; list.appendChild(li); });
  }

  root.querySelector("[data-td-form]").addEventListener("submit", function (event) {
    event.preventDefault();
    if (s.het) return;
    var form = event.target;
    step(Number(form.lai.value), form.tg.value, form.tk.value);
    render();
  });
  root.querySelector("[data-td-reset]").addEventListener("click", function () { s = fresh(); log = []; render(); });
  s = fresh(); log = [];
  render();
})();
