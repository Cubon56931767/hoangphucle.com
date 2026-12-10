/* Tài liệu tham khảo (/tham-khao). Phần đầu là định dạng trích dẫn (chạy được cả trong Node để kiểm thử),
   phần sau là giao diện: dự án lưu trong localStorage "tham-khao", máy chủ không giữ gì.
   Dữ liệu mỗi nguồn là CSL-JSON. Trường bắt đầu bằng "_" là của trang (_nguon, _luu_y, _id). */
(function () {
  "use strict";

  // ---------- Định dạng ----------

  var THANG_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December"];
  var THANG_MLA = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  var THANG_IEEE = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec."];

  function s(v) { return v == null ? "" : String(v).trim(); }
  function nguoi(c, vai) { return (c[vai] || []).filter(function (p) { return p && (s(p.family) || s(p.literal)); }); }
  function ngay(c, khoa) {
    var d = c[khoa || "issued"];
    var p = d && d["date-parts"] && d["date-parts"][0];
    return p && p[0] ? p.map(function (x) { return parseInt(x, 10); }) : null;
  }
  function nam(c) { var d = ngay(c); return d ? String(d[0]) : ""; }
  function ketThucDau(t) { return /[.?!]$/.test(t); }
  function cham(t) { t = s(t); return !t || ketThucDau(t) ? t : t + "."; }
  function trang(p) { return s(p).replace(/\s*-+\s*/g, "–"); }
  function nhieuTrang(p) { return /[–,]/.test(trang(p)); }
  function doiLink(c) { return s(c.DOI) ? "https://doi.org/" + s(c.DOI) : ""; }
  function thuTu(n) {
    n = parseInt(n, 10);
    if (!n) return "";
    var d = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" })[n % 10] || "th";
    return n + d;
  }
  function chuDau(given, cach) {
    // "John Andrew" -> "J.A." (Harvard), "J. A." (APA, IEEE). "Jean-Paul" -> "J.-P.". Đã là "J. A." thì giữ.
    return s(given).split(/\s+/).filter(Boolean).map(function (w) {
      return w.split("-").map(function (part) { return part ? part.charAt(0).toUpperCase() + "." : ""; }).join("-");
    }).join(cach);
  }
  function laNhom(p) { return !!s(p.literal) && !s(p.family); }
  function ho(p) { return laNhom(p) ? s(p.literal) : s(p.family); }

  // Mỗi kiểu trả về danh sách đoạn [chữ, nghiêng]. B là bộ gom đoạn.
  function B() { this.d = []; }
  B.prototype.t = function (text) { if (text) this.d.push([String(text), false]); return this; };
  B.prototype.i = function (text) { if (text) this.d.push([String(text), true]); return this; };
  B.prototype.xong = function () {
    // Gộp đoạn liền nhau cùng kiểu, bỏ khoảng trắng đôi.
    var out = [];
    this.d.forEach(function (seg) {
      var last = out[out.length - 1];
      if (last && last[1] === seg[1]) last[0] += seg[0]; else out.push([seg[0], seg[1]]);
    });
    out.forEach(function (seg) { seg[0] = seg[0].replace(/ {2,}/g, " "); });
    if (out.length) out[out.length - 1][0] = out[out.length - 1][0].replace(/\s+$/, "");
    return out;
  };

  function noi(list, va, phay) {
    // ["A","B","C"] -> "A, B va C" (phay: có dấu phẩy trước "va" khi từ ba người).
    if (list.length <= 1) return list.join("");
    if (list.length === 2) return list[0] + (phay === "luon" ? ", " : " ") + va + " " + list[1];
    return list.slice(0, -1).join(", ") + (phay ? ", " : " ") + va + " " + list[list.length - 1];
  }

  function laWeb(c) { return c.type === "webpage" || c.type === "post-weblog" || c.type === "post"; }
  function laBao(c) { return c.type === "article-newspaper" || c.type === "article-magazine"; }
  function laTapChi(c) { return c.type === "article-journal"; }
  function laChuong(c) { return c.type === "chapter" || c.type === "paper-conference" || c.type === "entry-encyclopedia"; }

  // ----- Harvard (Cite Them Right) -----

  function tenHarvard(p) { return laNhom(p) ? ho(p) : ho(p) + (s(p.given) ? ", " + chuDau(p.given, "") : ""); }
  function nhomHarvard(ds) {
    if (ds.length >= 4) return tenHarvard(ds[0]) + " et al.";
    return noi(ds.map(tenHarvard), "and", false);
  }
  function ngayDai(d) { return d && d.length >= 3 ? d[2] + " " + THANG_EN[d[1] - 1] + " " + d[0] : ""; }
  function ngayThangHarvard(d) { return d && d.length >= 2 ? (d[2] ? d[2] + " " : "") + THANG_EN[d[1] - 1] : ""; }

  function harvard(c, hau) {
    var b = new B(), tg = nguoi(c, "author"), bt = nguoi(c, "editor");
    var y = (nam(c) || "no date") + (hau || "");
    var title = s(c.title), cont = s(c["container-title"]);
    var dauTen = true;
    if (tg.length) b.t(nhomHarvard(tg) + " ");
    else if (bt.length && !laChuong(c)) b.t(nhomHarvard(bt) + (bt.length > 1 ? " (eds) " : " (ed.) "));
    else dauTen = false;
    if (!dauTen) {
      if (laTapChi(c) || laBao(c) || laChuong(c)) b.t("'" + title + "' ");
      else b.i(title).t(" ");
    }
    b.t("(" + y + ") ");
    var noiXb = s(c["publisher-place"]), nxb = s(c.publisher);
    var xb = noiXb && nxb ? noiXb + ": " + nxb : nxb || noiXb;
    var ed = s(c.edition) && s(c.edition) !== "1" ? (/^\d+$/.test(s(c.edition)) ? thuTu(c.edition) + " edn." : s(c.edition)) : "";
    if (laTapChi(c)) {
      if (dauTen) b.t("'" + title + "', ");
      b.i(cont);
      var vi = s(c.volume) + (s(c.issue) ? "(" + s(c.issue) + ")" : "");
      if (vi) b.t(", " + vi);
      if (s(c.page)) b.t(", " + (nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
      b.t(". ");
    } else if (laBao(c)) {
      if (dauTen) b.t("'" + title + "', ");
      b.i(cont);
      var nb = ngayThangHarvard(ngay(c));
      if (nb) b.t(", " + nb);
      if (s(c.page)) b.t(", " + (nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
      b.t(". ");
    } else if (laChuong(c)) {
      if (dauTen) b.t("'" + title + "', ");
      b.t("in ");
      if (bt.length) b.t(nhomHarvard(bt) + (bt.length > 1 ? " (eds) " : " (ed.) "));
      b.i(cont || "[Tên sách hoặc kỷ yếu]");
      b.t(". ");
      if (ed) b.t(ed + " ");
      if (xb) b.t(xb);
      if (s(c.page)) b.t((xb ? ", " : "") + (nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
      if (xb || s(c.page)) b.t(". ");
    } else if (c.type === "article" && cont) {
      if (dauTen) b.t("'" + title + "', ");
      b.i(cont).t(" [Preprint]. ");
    } else {
      if (dauTen) b.i(title).t(ketThucDau(title) ? " " : ". ");
      if (ed) b.t(ed + " ");
      if (c.type === "thesis") b.t(cham(s(c.genre) || "Thesis") + " ");
      if (!laWeb(c) && xb) b.t(cham(xb) + " ");
    }
    var link = doiLink(c);
    if (link) b.t("Available at: " + link + ".");
    else if (s(c.URL)) {
      b.t("Available at: " + s(c.URL));
      var tc = ngay(c, "accessed");
      b.t(tc ? " (Accessed: " + ngayDai(tc) + ")." : ".");
    }
    return b.xong();
  }

  // ----- APA 7 -----

  function tenAPA(p) { return laNhom(p) ? ho(p) : ho(p) + (s(p.given) ? ", " + chuDau(p.given, " ") : ""); }
  function nhomAPA(ds) {
    var t = ds.map(tenAPA);
    if (t.length > 20) return t.slice(0, 19).join(", ") + ", . . . " + t[t.length - 1];
    if (t.length === 1) return t[0];
    return t.slice(0, -1).join(", ") + ", & " + t[t.length - 1];
  }
  function bienTapAPA(ds) {
    var t = ds.map(function (p) { return laNhom(p) ? ho(p) : (s(p.given) ? chuDau(p.given, " ") + " " : "") + ho(p); });
    var ten = t.length <= 2 ? t.join(" & ") : t.slice(0, -1).join(", ") + ", & " + t[t.length - 1];
    return ten + (ds.length > 1 ? " (Eds.)" : " (Ed.)");
  }

  function apa(c, hau) {
    var b = new B(), tg = nguoi(c, "author"), bt = nguoi(c, "editor");
    var d = ngay(c), title = s(c.title), cont = s(c["container-title"]);
    var y = d ? String(d[0]) + (hau || "") : "n.d." + (hau ? "-" + hau : "");
    if ((laWeb(c) || laBao(c)) && d && d.length >= 2) y += ", " + THANG_EN[d[1] - 1] + (d[2] ? " " + d[2] : "");
    var nghieng = !(laTapChi(c) || laBao(c) || laChuong(c));
    var dauTen = true;
    if (tg.length) b.t(cham(nhomAPA(tg)) + " ");
    else if (bt.length && !laChuong(c)) b.t(nhomAPA(bt) + (bt.length > 1 ? " (Eds.). " : " (Ed.). "));
    else dauTen = false;
    if (!dauTen) { if (nghieng) b.i(title).t(ketThucDau(title) ? " " : ". "); else b.t(cham(title) + " "); }
    b.t("(" + y + "). ");
    var ed = s(c.edition) && s(c.edition) !== "1" ? (/^\d+$/.test(s(c.edition)) ? thuTu(c.edition) + " ed." : s(c.edition)) : "";
    var nxb = s(c.publisher);
    if (laTapChi(c)) {
      if (dauTen) b.t(cham(title) + " ");
      b.i(cont);
      if (s(c.volume)) b.t(", ").i(s(c.volume));
      if (s(c.issue)) b.t("(" + s(c.issue) + ")");
      if (s(c.page)) b.t(", " + trang(c.page));
      b.t(". ");
    } else if (laBao(c)) {
      if (dauTen) b.t(cham(title) + " ");
      b.i(cont);
      if (s(c.page)) b.t(", " + trang(c.page));
      b.t(". ");
    } else if (laChuong(c)) {
      if (dauTen) b.t(cham(title) + " ");
      b.t("In ");
      if (bt.length) b.t(bienTapAPA(bt) + ", ");
      b.i(cont || "[Tên sách hoặc kỷ yếu]");
      var ngoac = [];
      if (ed) ngoac.push(ed);
      if (s(c.page)) ngoac.push((nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
      if (ngoac.length) b.t(" (" + ngoac.join(", ") + ")");
      b.t(". ");
      if (nxb) b.t(cham(nxb) + " ");
    } else {
      if (dauTen) b.i(title);
      var phu = [];
      if (ed) phu.push(ed);
      if (s(c.number) && c.type === "report") phu.push("Report No. " + s(c.number));
      if (phu.length) b.t(" (" + phu.join(", ") + ")");
      if (c.type === "thesis") b.t(" [" + (s(c.genre) || "Thesis") + (nxb ? ", " + nxb : "") + "]");
      if (c.type === "dataset") b.t(" [Data set]");
      if (dauTen) b.t(ketThucDau(title) && !phu.length && c.type !== "thesis" && c.type !== "dataset" ? " " : ". ");
      var ten0 = tg.length ? ho(tg[0]) : "";
      if (laWeb(c) && cont && cont !== ten0) b.t(cham(cont) + " ");
      else if (!laWeb(c) && c.type !== "thesis" && nxb && nxb !== ten0) b.t(cham(nxb) + " ");
      else if (c.type === "article" && cont) b.t(cham(cont) + " ");
    }
    var link = doiLink(c) || s(c.URL);
    if (link) b.t(link);
    return b.xong();
  }

  // ----- MLA 9 -----

  function tenDau(p) { return laNhom(p) ? ho(p) : ho(p) + (s(p.given) ? ", " + s(p.given) : ""); }
  function tenXuoi(p) { return laNhom(p) ? ho(p) : (s(p.given) ? s(p.given) + " " : "") + ho(p); }
  function nhomMLA(ds) {
    if (ds.length >= 3) return tenDau(ds[0]) + ", et al.";
    if (ds.length === 2) return tenDau(ds[0]) + ", and " + tenXuoi(ds[1]);
    return tenDau(ds[0]);
  }
  function ngayMLA(d) {
    if (!d) return "";
    if (d.length >= 3) return d[2] + " " + THANG_MLA[d[1] - 1] + " " + d[0];
    if (d.length === 2) return THANG_MLA[d[1] - 1] + " " + d[0];
    return String(d[0]);
  }
  function boGiaoThuc(u) { return s(u).replace(/^https?:\/\//, ""); }

  function mla(c) {
    var b = new B(), tg = nguoi(c, "author"), bt = nguoi(c, "editor");
    var title = s(c.title), cont = s(c["container-title"]), d = ngay(c), nxb = s(c.publisher);
    var trich = laTapChi(c) || laBao(c) || laChuong(c) || laWeb(c);
    if (tg.length) b.t(cham(nhomMLA(tg)) + " ");
    else if (bt.length && !laChuong(c)) b.t(nhomMLA(bt) + (bt.length > 1 ? ", editors. " : ", editor. "));
    if (trich) b.t("“" + cham(title) + "” ");
    else b.i(title).t(ketThucDau(title) ? " " : ". ");
    var phan = [];
    var ed = s(c.edition) && s(c.edition) !== "1" ? (/^\d+$/.test(s(c.edition)) ? thuTu(c.edition) + " ed." : s(c.edition)) : "";
    if (trich && cont) b.i(cont);
    if (!trich && cont && c.type === "article") phan.push(cont);
    if (laChuong(c) && bt.length) phan.push("edited by " + noi(bt.map(tenXuoi), "and", true));
    if (ed) phan.push(ed);
    if (s(c.volume)) phan.push("vol. " + s(c.volume));
    if (s(c.issue)) phan.push("no. " + s(c.issue));
    var ten0 = tg.length ? ho(tg[0]) : "";
    if (nxb && !laTapChi(c) && !laBao(c) && nxb !== cont && nxb !== ten0) phan.push(nxb);
    if (d) phan.push(ngayMLA(d));
    if (s(c.page)) phan.push((nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
    var link = doiLink(c) || boGiaoThuc(c.URL);
    if (link) phan.push(link);
    if (phan.length) b.t((trich && cont ? ", " : "") + phan.join(", ") + ".");
    else if (trich && cont) b.t(".");
    var tc = ngay(c, "accessed");
    if (laWeb(c) && tc && !d) b.t(" Accessed " + ngayMLA(tc) + ".");
    return b.xong();
  }

  // ----- Chicago (tác giả, năm), bản 17 -----

  function nhomChicago(ds) {
    var list = ds.length > 10 ? ds.slice(0, 7) : ds;
    var t = list.map(function (p, i) { return i === 0 ? tenDau(p) : tenXuoi(p); });
    if (ds.length > 10) return t.join(", ") + ", et al";
    if (t.length === 2) return t[0] + ", and " + t[1];
    return noi(t, "and", true);
  }

  function chicago(c, hau) {
    var b = new B(), tg = nguoi(c, "author"), bt = nguoi(c, "editor");
    var title = s(c.title), cont = s(c["container-title"]), d = ngay(c), nxb = s(c.publisher), noiXb = s(c["publisher-place"]);
    var y = (d ? String(d[0]) : "n.d.") + (hau ? (d ? "" : "-") + hau : "");
    var trich = laTapChi(c) || laBao(c) || laChuong(c) || laWeb(c);
    var dauTen = true;
    if (tg.length) b.t(cham(nhomChicago(tg)) + " ");
    else if (bt.length && !laChuong(c)) b.t(nhomChicago(bt) + (bt.length > 1 ? ", eds. " : ", ed. "));
    else dauTen = false;
    if (!dauTen) { if (trich) b.t("“" + cham(title) + "” "); else b.i(title).t(ketThucDau(title) ? " " : ". "); }
    b.t(cham(y) + " ");
    if (dauTen) { if (trich) b.t("“" + cham(title) + "” "); else b.i(title).t(ketThucDau(title) ? " " : ". "); }
    var xb = noiXb && nxb ? noiXb + ": " + nxb : nxb || noiXb;
    var ed = s(c.edition) && s(c.edition) !== "1" ? (/^\d+$/.test(s(c.edition)) ? thuTu(c.edition) + " ed." : s(c.edition)) : "";
    if (laTapChi(c)) {
      b.i(cont);
      if (s(c.volume)) b.t(" " + s(c.volume));
      if (s(c.issue)) b.t(" (" + s(c.issue) + ")");
      if (s(c.page)) b.t(": " + trang(c.page));
      b.t(". ");
    } else if (laBao(c) || laWeb(c)) {
      if (laBao(c)) b.i(cont); else if (cont) b.t(cont);
      if (d && d.length >= 2) b.t((cont ? ", " : "") + THANG_EN[d[1] - 1] + (d[2] ? " " + d[2] : "") + ", " + d[0]);
      if (cont || (d && d.length >= 2)) b.t(". ");
    } else if (laChuong(c)) {
      b.t("In ").i(cont || "[Tên sách hoặc kỷ yếu]");
      if (bt.length) b.t(", edited by " + noi(bt.map(tenXuoi), "and", true));
      if (s(c.page)) b.t(", " + trang(c.page));
      b.t(". ");
      if (xb) b.t(cham(xb) + " ");
    } else {
      if (ed) b.t(ed + " ");
      if (c.type === "thesis") b.t(cham((s(c.genre) || "Thesis") + (nxb ? ", " + nxb : "")) + " ");
      else if (xb) b.t(cham(xb) + " ");
    }
    var link = doiLink(c);
    if (link) b.t(link + ".");
    else if (s(c.URL)) {
      var tc = ngay(c, "accessed");
      if (laWeb(c) && tc && !(d && d.length >= 2)) b.t("Accessed " + THANG_EN[tc[1] - 1] + " " + tc[2] + ", " + tc[0] + ". ");
      b.t(s(c.URL) + ".");
    }
    return b.xong();
  }

  // ----- IEEE -----

  function tenIEEE(p) { return laNhom(p) ? ho(p) : (s(p.given) ? chuDau(p.given, " ") + " " : "") + ho(p); }
  function nhomIEEE(ds) {
    if (ds.length >= 7) return tenIEEE(ds[0]) + " et al.";
    var t = ds.map(tenIEEE);
    if (t.length === 2) return t[0] + " and " + t[1];
    return noi(t, "and", true);
  }
  function ngayIEEE(d) {
    if (!d) return "";
    if (d.length >= 3) return THANG_IEEE[d[1] - 1] + " " + d[2] + ", " + d[0];
    if (d.length === 2) return THANG_IEEE[d[1] - 1] + " " + d[0];
    return String(d[0]);
  }

  function ieee(c, hau, so) {
    var b = new B(), tg = nguoi(c, "author"), bt = nguoi(c, "editor");
    var title = s(c.title), cont = s(c["container-title"]), d = ngay(c), nxb = s(c.publisher), noiXb = s(c["publisher-place"]);
    if (so) b.t("[" + so + "] ");
    if (tg.length) b.t(nhomIEEE(tg) + ", ");
    else if (bt.length && !laChuong(c)) b.t(nhomIEEE(bt) + (bt.length > 1 ? ", Eds., " : ", Ed., "));
    var ed = s(c.edition) && s(c.edition) !== "1" ? (/^\d+$/.test(s(c.edition)) ? thuTu(c.edition) + " ed." : s(c.edition)) : "";
    var phan = [];
    if (laTapChi(c) || laBao(c)) {
      b.t("“" + title + ",” ").i(cont);
      if (s(c.volume)) phan.push("vol. " + s(c.volume));
      if (s(c.issue)) phan.push("no. " + s(c.issue));
      if (s(c.page)) phan.push((nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
      if (d) phan.push(ngayIEEE(d));
      if (s(c.DOI)) phan.push("doi: " + s(c.DOI));
      b.t((phan.length ? ", " + phan.join(", ") : "") + ".");
      if (!s(c.DOI) && s(c.URL)) b.t(" [Online]. Available: " + s(c.URL));
    } else if (laChuong(c)) {
      b.t("“" + title + ",” in ").i(cont || "[Tên sách hoặc kỷ yếu]");
      if (bt.length) phan.push(nhomIEEE(bt) + (bt.length > 1 ? ", Eds" : ", Ed"));
      if (ed) phan.push(ed);
      var dau = phan.length ? ", " + phan.join(", ") : "";
      phan = [];
      if (c.type === "paper-conference") {
        if (d) phan.push(String(d[0]));
      } else if (noiXb || nxb) {
        dau += ". " + (noiXb && nxb ? noiXb + ": " + nxb : nxb || noiXb);
        if (d) phan.push(String(d[0]));
      } else if (d) phan.push(String(d[0]));
      if (s(c.page)) phan.push((nhieuTrang(c.page) ? "pp. " : "p. ") + trang(c.page));
      if (s(c.DOI)) phan.push("doi: " + s(c.DOI));
      b.t(dau + (phan.length ? ", " + phan.join(", ") : "") + ".");
    } else if (laWeb(c)) {
      b.t("“" + title + ".” ");
      if (cont) b.t(cham(cont) + " ");
      var tc = ngay(c, "accessed");
      if (tc) b.t("Accessed: " + ngayIEEE(tc) + ". ");
      if (s(c.URL)) b.t("[Online]. Available: " + s(c.URL));
    } else {
      if (c.type === "report" || c.type === "thesis") {
        b.t("“" + title + ",” ");
        var p2 = [];
        if (c.type === "thesis") p2.push(s(c.genre) || "Thesis");
        if (nxb) p2.push(nxb);
        if (noiXb) p2.push(noiXb);
        if (s(c.number)) p2.push("Rep. " + s(c.number));
        if (d) p2.push(ngayIEEE(d));
        b.t(p2.join(", ") + ".");
      } else {
        b.i(title);
        if (ed) b.t(", " + ed.replace(/\.$/, ""));
        var xb = noiXb && nxb ? noiXb + ": " + nxb : nxb || noiXb;
        if (c.type === "article" && cont) xb = cont;
        b.t(xb ? ". " + xb + (d ? ", " + d[0] : "") + "." : (d ? ", " + d[0] : "") + ".");
      }
      if (s(c.DOI)) b.t(" doi: " + s(c.DOI) + ".");
      else if (s(c.URL)) b.t(" [Online]. Available: " + s(c.URL));
    }
    return b.xong();
  }

  // ----- Trích trong bài -----

  function trongBai(kieu, c, hau, so) {
    var tg = nguoi(c, "author");
    if (!tg.length && !laChuong(c)) tg = nguoi(c, "editor");
    var d = ngay(c), y = d ? String(d[0]) : "";
    var tenNgan = s(c.title).split(/[:.?]/)[0].split(/\s+/).slice(0, 5).join(" ");
    var ai;
    if (kieu === "ieee") return [["[" + (so || 1) + "]", false]];
    if (!tg.length) {
      ai = null;
    } else if (kieu === "harvard") {
      ai = tg.length >= 4 ? ho(tg[0]) + " et al." : noi(tg.map(ho), "and", false);
    } else if (kieu === "apa") {
      ai = tg.length >= 3 ? ho(tg[0]) + " et al." : tg.map(ho).join(" & ");
    } else if (kieu === "mla") {
      ai = tg.length >= 3 ? ho(tg[0]) + " et al." : tg.map(ho).join(" and ");
    } else {
      ai = tg.length >= 4 ? ho(tg[0]) + " et al." : noi(tg.map(ho), "and", true);
    }
    var b = new B();
    b.t("(");
    if (ai) b.t(ai); else if (laTapChi(c) || laBao(c) || laChuong(c) || laWeb(c) && kieu !== "harvard") b.t("“" + tenNgan + "”"); else b.i(tenNgan);
    if (kieu === "mla") return b.t(")").xong();
    var namTxt = kieu === "harvard" ? (y || "no date") : (y || "n.d.");
    if (hau) namTxt += (y ? "" : "-") + hau;
    b.t((kieu === "chicago" ? " " : ", ") + namTxt + ")");
    return b.xong();
  }

  var KIEU = { harvard: harvard, apa: apa, mla: mla, chicago: chicago, ieee: ieee };

  function khoaXep(c) {
    var tg = nguoi(c, "author");
    if (!tg.length && !laChuong(c)) tg = nguoi(c, "editor");
    var ten = tg.length ? tg.map(function (p) { return ho(p) + " " + s(p.given); }).join(" ") : s(c.title).replace(/^(the|a|an)\s+/i, "");
    return ten.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  // Định dạng cả danh sách: xếp theo ABC (IEEE giữ thứ tự thêm), thêm a, b, c khi cùng tác giả cùng năm.
  function dinhDangDanhSach(kieu, ds) {
    var list = ds.map(function (c, i) { return { c: c, i: i }; });
    if (kieu !== "ieee") {
      list.sort(function (a, b) {
        var ka = khoaXep(a.c), kb = khoaXep(b.c);
        if (ka !== kb) return ka < kb ? -1 : 1;
        var ya = nam(a.c) || "0", yb = nam(b.c) || "0";
        if (ya !== yb) return ya < yb ? -1 : 1;
        var ta = s(a.c.title).toLowerCase(), tb = s(b.c.title).toLowerCase();
        return ta < tb ? -1 : ta > tb ? 1 : 0;
      });
    }
    var dem = {};
    list.forEach(function (x) {
      var k = khoaTrung(x.c);
      dem[k] = (dem[k] || 0) + 1;
    });
    var da = {};
    return list.map(function (x, n) {
      var k = khoaTrung(x.c), hau = "";
      if (kieu !== "ieee" && kieu !== "mla" && dem[k] > 1) {
        da[k] = (da[k] || 0) + 1;
        hau = "abcdefghijklmnopqrstuvwxyz".charAt((da[k] - 1) % 26);
      }
      return {
        nguon: x.c, goc: x.i,
        doan: KIEU[kieu](x.c, hau, n + 1),
        trongBai: trongBai(kieu, x.c, hau, n + 1),
      };
    });
  }
  function khoaTrung(c) {
    var tg = nguoi(c, "author");
    return tg.map(function (p) { return ho(p).toLowerCase(); }).join("|") + "#" + (nam(c) || "nd");
  }

  // ----- BibTeX, RIS -----

  var LOAI_BIB = { "article-journal": "article", article: "misc", book: "book", chapter: "incollection",
    "paper-conference": "inproceedings", report: "techreport", thesis: "phdthesis", webpage: "online",
    "article-newspaper": "article", "article-magazine": "article", dataset: "misc" };
  function bibChu(t) { return s(t).replace(/[\\{}]/g, "").replace(/([&%$#_])/g, "\\$1"); }
  function khongDau(t) {
    return s(t).replace(/đ/g, "d").replace(/Đ/g, "D").normalize("NFD").replace(/[^A-Za-z0-9]/g, "");
  }
  function khoaBib(c, daCo) {
    var tg = nguoi(c, "author").concat(nguoi(c, "editor"));
    var dau = tg.length ? ho(tg[0]).split(/\s+/)[0] : "";
    var tu = (s(c.title).match(/[\p{L}\p{N}]{4,}/u) || [""])[0];
    var goc = ((khongDau(dau) || "nguon") + (nam(c) || "nd") + khongDau(tu)).toLowerCase();
    var k = goc, n = 0;
    while (daCo[k]) { n += 1; k = goc + "abcdefghijklmnopqrstuvwxyz".charAt((n - 1) % 26); }
    daCo[k] = true;
    return k;
  }
  function bibtex(ds) {
    var daCo = {};
    return ds.map(function (c) {
      var loai = LOAI_BIB[c.type] || "misc";
      var ten = function (vai) {
        return nguoi(c, vai).map(function (p) {
          return laNhom(p) ? "{" + bibChu(p.literal) + "}" : bibChu(p.family) + (s(p.given) ? ", " + bibChu(p.given) : "");
        }).join(" and ");
      };
      var khung = { article: "journal", incollection: "booktitle", inproceedings: "booktitle" }[loai];
      if (!khung && (loai === "misc" || loai === "online") && s(c["container-title"])) khung = "howpublished";
      var truong = [["author", ten("author")], ["editor", ten("editor")], ["title", s(c.title) ? "{" + bibChu(c.title) + "}" : ""],
        [khung, bibChu(c["container-title"])], ["year", nam(c)], ["volume", bibChu(c.volume)], ["number", bibChu(c.issue || c.number)],
        ["pages", trang(c.page).replace(/–/g, "--")], ["edition", bibChu(c.edition)],
        [loai === "techreport" ? "institution" : loai === "phdthesis" ? "school" : "publisher", bibChu(c.publisher)],
        ["address", bibChu(c["publisher-place"])], ["isbn", s(c.ISBN)], ["doi", s(c.DOI)], ["url", s(c.DOI) ? "" : s(c.URL)]];
      var tc = ngay(c, "accessed");
      if (loai === "online" && tc) truong.push(["urldate", tc.map(function (x) { return x < 10 ? "0" + x : x; }).join("-")]);
      return "@" + loai + "{" + khoaBib(c, daCo) + ",\n" + truong.filter(function (f) { return f[0] && f[1]; })
        .map(function (f) { return "  " + f[0] + " = {" + f[1] + "}"; }).join(",\n") + "\n}\n";
    }).join("\n");
  }
  var LOAI_RIS = { "article-journal": "JOUR", book: "BOOK", chapter: "CHAP", "paper-conference": "CPAPER", webpage: "ELEC",
    report: "RPRT", thesis: "THES", dataset: "DATA", "article-newspaper": "NEWS", "article-magazine": "MGZN", article: "GEN" };
  function ris(ds) {
    return ds.map(function (c) {
      var r = ["TY  - " + (LOAI_RIS[c.type] || "GEN")];
      nguoi(c, "author").forEach(function (p) { r.push("AU  - " + (laNhom(p) ? ho(p) : ho(p) + (s(p.given) ? ", " + s(p.given) : ""))); });
      nguoi(c, "editor").forEach(function (p) { r.push("ED  - " + (laNhom(p) ? ho(p) : ho(p) + (s(p.given) ? ", " + s(p.given) : ""))); });
      var add = function (k, v) { if (s(v)) r.push(k + "  - " + s(v)); };
      add("TI", c.title);
      add(c.type === "article-journal" ? "JO" : "T2", c["container-title"]);
      var d = ngay(c);
      if (d) add("DA", [d[0], d[1] || "", d[2] || ""].map(function (x) { return x && x < 10 ? "0" + x : x; }).join("/"));
      add("PY", nam(c));
      add("VL", c.volume); add("IS", c.issue);
      var p = trang(c.page).split("–");
      add("SP", p[0]); if (p[1]) add("EP", p[1]);
      add("PB", c.publisher); add("CY", c["publisher-place"]); add("ET", c.edition);
      add("SN", c.ISBN); add("DO", c.DOI); add("UR", c.URL || doiLink(c));
      r.push("ER  - ");
      return r.join("\r\n");
    }).join("\r\n\r\n") + "\r\n";
  }

  // Thiếu gì thì nói rõ, để người dùng tự kiểm tra ở nguồn gốc chứ không đoán.
  function canhBao(c) {
    var w = [];
    if (!s(c.title)) w.push("Chưa có tên tài liệu.");
    if (!nguoi(c, "author").length && !(nguoi(c, "editor").length && !laChuong(c))) w.push("Chưa có tác giả. Nếu nguồn đúng là không ghi tác giả thì để trống, hoặc ghi tên tổ chức.");
    if (!ngay(c)) w.push("Chưa có năm: trích dẫn sẽ ghi “no date” hay “n.d.”.");
    if (laTapChi(c) && !s(c["container-title"])) w.push("Chưa có tên tạp chí.");
    if (laTapChi(c) && !s(c.page) && !s(c.DOI)) w.push("Chưa có số trang.");
    if (laChuong(c) && !s(c["container-title"])) w.push("Chưa có tên sách hay kỷ yếu chứa chương này.");
    if ((c.type === "book" || c.type === "report") && !s(c.publisher)) w.push("Chưa có nhà xuất bản.");
    if (laWeb(c) && !s(c.URL)) w.push("Trang web cần đường link.");
    if (laWeb(c) && s(c.URL) && !ngay(c, "accessed")) w.push("Chưa có ngày truy cập.");
    if (s(c._luu_y)) w.push(s(c._luu_y));
    return w;
  }

  function sangChu(doan) { return doan.map(function (d) { return d[0]; }).join(""); }
  function thoatHtml(t) {
    return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function sangHtml(doan) {
    return doan.map(function (d) { return d[1] ? "<i>" + thoatHtml(d[0]) + "</i>" : thoatHtml(d[0]); }).join("");
  }

  var API = { dinhDangDanhSach: dinhDangDanhSach, trongBai: trongBai, bibtex: bibtex, ris: ris, canhBao: canhBao,
    sangChu: sangChu, sangHtml: sangHtml, KIEU: KIEU };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  if (typeof document === "undefined") return;

  // ---------- Giao diện ----------

  var goc = document.querySelector("[data-tk]");
  if (!goc) return;
  var KHOA = "tham-khao";
  var csrf = goc.getAttribute("data-csrf");
  var $ = function (sel, el) { return (el || goc).querySelector(sel); };
  var $$ = function (sel, el) { return Array.prototype.slice.call((el || goc).querySelectorAll(sel)); };

  function maMoi() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 7); }
  function homNay() { var d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()]; }

  function docKho() {
    var kho;
    try { kho = JSON.parse(localStorage.getItem(KHOA) || "null"); } catch (e) { kho = null; }
    if (!kho || !Array.isArray(kho.du_an) || !kho.du_an.length) {
      kho = { v: 1, hien: "", du_an: [{ id: maMoi(), ten: "Dự án đầu tiên", kieu: "harvard", nguon: [] }] };
    }
    if (!kho.du_an.some(function (d) { return d.id === kho.hien; })) kho.hien = kho.du_an[0].id;
    return kho;
  }
  var kho = docKho();
  function luu() {
    try { localStorage.setItem(KHOA, JSON.stringify(kho)); }
    catch (e) { baoLoi("Trình duyệt không cho lưu (có thể đang ở chế độ ẩn danh hay đầy bộ nhớ). Hãy xuất file để giữ danh sách."); }
  }
  function duAn() { return kho.du_an.filter(function (d) { return d.id === kho.hien; })[0]; }

  // Đã đăng nhập (tài khoản LaTeX Editor): dự án nằm ở máy chủ, mỗi việc gọi một API rồi vẽ lại theo bản máy chủ trả về.
  var mayChu = goc.getAttribute("data-dang-nhap") === "1";
  var API_GOC = "/tham-khao/api/du-an";
  var khoMay = null;
  if (mayChu) {
    khoMay = kho;
    kho = { v: 1, hien: localStorage.getItem(KHOA + "-hien") || "", du_an: [] };
  }
  function goi(duong, du_lieu) {
    var body = new FormData();
    body.append("csrf_token", csrf);
    Object.keys(du_lieu || {}).forEach(function (k) { body.append(k, du_lieu[k]); });
    return fetch(duong, { method: "POST", body: body, credentials: "same-origin" })
      .then(function (r) { return r.json().catch(function () { return { loi: "Máy chủ trả lời lạ. Thử lại sau nhé." }; }); },
        function () { return { loi: "Mất kết nối. Thử lại sau nhé." }; })
      .then(function (data) {
        if (data.loi) { baoLoi(data.loi); throw new Error(data.loi); }
        baoLoi("");
        return data;
      });
  }
  function datDuAn(d) {
    var co = false;
    kho.du_an = kho.du_an.map(function (x) { if (x.id === d.id) { co = true; return d; } return x; });
    if (!co) kho.du_an.push(d);
    veHet();
    return d;
  }
  function chonHien(id) {
    kho.hien = id;
    if (mayChu) { try { localStorage.setItem(KHOA + "-hien", id); } catch (e) { /* bỏ qua */ } } else luu();
  }
  function choSua() { return !mayChu || (duAn() && duAn().quyen !== "xem"); }
  function napMay(imLang) {
    return fetch(API_GOC, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (data) {
      if (data.loi) { if (!imLang) baoLoi(data.loi); return; }
      if (!data.du_an.length) {
        if (imLang) return;
        return goi(API_GOC + "/tao", { ten: "Dự án đầu tiên", kieu: "harvard" }).then(function (r) {
          kho.du_an = [r.du_an]; chonHien(r.du_an.id); veHet();
        }, function () {});
      }
      kho.du_an = data.du_an;
      if (!duAn()) chonHien(kho.du_an[0].id);
      veHet();
    }, function () { if (!imLang) baoLoi("Mất kết nối. Thử lại sau nhé."); });
  }

  var oLoi = $("[data-tk-loi]");
  function baoLoi(text) { oLoi.hidden = !text; oLoi.querySelector("p").textContent = text || ""; }
  var oBao = $("[data-tk-bao]");
  var henBao;
  function bao(text) {
    oBao.textContent = text; oBao.hidden = false;
    clearTimeout(henBao); henBao = setTimeout(function () { oBao.hidden = true; }, 2600);
  }

  // --- Dự án ---
  var chonDuAn = $("[data-tk-du-an]"), chonKieu = $("[data-tk-kieu]");
  function veDuAn() {
    chonDuAn.innerHTML = "";
    kho.du_an.forEach(function (d) {
      var o = document.createElement("option");
      o.value = d.id; o.textContent = d.ten + " (" + d.nguon.length + ")" +
        (mayChu && d.quyen !== "chu" && d.chu ? ", của " + d.chu.ten_dang_nhap : "");
      if (d.id === kho.hien) o.selected = true;
      chonDuAn.appendChild(o);
    });
    if (!duAn()) return;
    chonKieu.value = duAn().kieu || "harvard";
    var sua = choSua(), chu = !mayChu || duAn().quyen === "chu";
    chonKieu.disabled = !sua;
    $("[data-tk-du-an-ten]").hidden = !sua;
    $("[data-tk-du-an-xoa]").textContent = chu ? "Xoá dự án" : "Rời dự án";
    $("[data-tk-nhap-tay]").disabled = !sua;
    $("[data-tk-nhap]").disabled = !sua;
    veChiaSe();
  }
  chonDuAn.addEventListener("change", function () { chonHien(chonDuAn.value); veHet(); });
  chonKieu.addEventListener("change", function () {
    if (mayChu) { goi(API_GOC + "/" + duAn().id + "/sua", { kieu: chonKieu.value }).then(function (r) { datDuAn(r.du_an); }, veHet); return; }
    duAn().kieu = chonKieu.value; luu(); veHet();
  });
  $("[data-tk-du-an-moi]").addEventListener("click", function () {
    var ten = (window.prompt("Tên dự án mới (ví dụ: tên môn học hay bài luận):", "") || "").trim();
    if (!ten) return;
    if (mayChu) {
      goi(API_GOC + "/tao", { ten: ten.slice(0, 80), kieu: duAn() ? duAn().kieu : "harvard" })
        .then(function (r) { chonHien(r.du_an.id); datDuAn(r.du_an); }, function () {});
      return;
    }
    var d = { id: maMoi(), ten: ten.slice(0, 80), kieu: duAn().kieu || "harvard", nguon: [] };
    kho.du_an.push(d); kho.hien = d.id; luu(); veHet();
  });
  $("[data-tk-du-an-ten]").addEventListener("click", function () {
    var ten = (window.prompt("Đổi tên dự án:", duAn().ten) || "").trim();
    if (!ten) return;
    if (mayChu) {
      goi(API_GOC + "/" + duAn().id + "/sua", { ten: ten.slice(0, 80), kieu: duAn().kieu })
        .then(function (r) { datDuAn(r.du_an); }, function () {});
      return;
    }
    duAn().ten = ten.slice(0, 80); luu(); veHet();
  });
  $("[data-tk-du-an-xoa]").addEventListener("click", function () {
    var d = duAn();
    if (mayChu) {
      var roi = d.quyen !== "chu";
      var hoi = roi ? "Rời dự án \u201c" + d.ten + "\u201d? Chủ dự án có thể mời bạn lại."
        : "Xoá dự án \u201c" + d.ten + "\u201d và " + d.nguon.length + " tài liệu trong đó" +
          (d.thanh_vien.length ? ", cả với những người cùng làm" : "") + "? Nên xuất file sao lưu trước.";
      if (!window.confirm(hoi)) return;
      goi(API_GOC + "/" + d.id + "/xoa").then(function () {
        kho.du_an = kho.du_an.filter(function (x) { return x.id !== d.id; });
        if (kho.du_an.length) { chonHien(kho.du_an[0].id); veHet(); } else napMay();
      }, function () {});
      return;
    }
    if (!window.confirm("Xoá dự án \u201c" + d.ten + "\u201d và " + d.nguon.length + " tài liệu trong đó? Nên xuất file sao lưu trước.")) return;
    kho.du_an = kho.du_an.filter(function (x) { return x.id !== d.id; });
    if (!kho.du_an.length) kho.du_an.push({ id: maMoi(), ten: "Dự án đầu tiên", kieu: d.kieu, nguon: [] });
    kho.hien = kho.du_an[0].id; luu(); veHet();
  });

  // --- Chia sẻ (chỉ khi đăng nhập) ---
  var chiaSe = $("[data-tk-chia-se]");
  function veChiaSe() {
    if (!chiaSe) return;
    var d = duAn();
    chiaSe.hidden = !mayChu || !d;
    if (chiaSe.hidden) return;
    var chu = d.quyen === "chu";
    $("[data-tk-moi]", chiaSe).hidden = !chu;
    $("[data-tk-chi-xem]", chiaSe).hidden = d.quyen !== "xem";
    $("[data-tk-so-nguoi]", chiaSe).textContent = d.thanh_vien.length ? " (" + (d.thanh_vien.length + 1) + " người)" : "";
    var ds = $("[data-tk-thanh-vien]", chiaSe);
    ds.innerHTML = "";
    var dong = function (text, nut) {
      var li = document.createElement("li");
      li.textContent = text;
      if (nut) li.appendChild(nut);
      ds.appendChild(li);
    };
    if (d.chu) dong(d.chu.ten_hien + " (" + d.chu.ten_dang_nhap + "), chủ dự án" + (chu ? ", là bạn" : ""));
    d.thanh_vien.forEach(function (t) {
      var nut = null;
      if (chu) {
        nut = document.createElement("button");
        nut.type = "button"; nut.className = "btn btn-quiet"; nut.textContent = "Bỏ";
        nut.setAttribute("aria-label", "Bỏ " + t.ten_dang_nhap + " khỏi dự án");
        nut.addEventListener("click", function () {
          goi(API_GOC + "/" + d.id + "/chia-se", { ten_dang_nhap: t.ten_dang_nhap, bo: "1" })
            .then(function (r) { datDuAn(r.du_an); }, function () {});
        });
      }
      dong(t.ten_hien + " (" + t.ten_dang_nhap + "), " + (t.quyen === "xem" ? "chỉ xem" : "được sửa") + " ", nut);
    });
  }
  if (chiaSe) {
    $("[data-tk-moi]", chiaSe).addEventListener("submit", function (e) {
      e.preventDefault();
      var f = e.target;
      var ten = f.elements.ten_dang_nhap.value.trim();
      if (!ten) return;
      goi(API_GOC + "/" + duAn().id + "/chia-se", { ten_dang_nhap: ten, quyen: f.elements.quyen.value })
        .then(function (r) { f.reset(); datDuAn(r.du_an); bao("Đã mời. Người đó thấy dự án khi mở trang này."); }, function () {});
    });
  }

  // --- Danh sách ---
  var dsEl = $("[data-tk-ds]"), trongEl = $("[data-tk-trong]"), demEl = $("[data-tk-dem]");
  var hienTai = [];
  function veDanhSach() {
    var d = duAn();
    if (!d) return;
    var kieu = d.kieu || "harvard";
    hienTai = dinhDangDanhSach(kieu, d.nguon);
    dsEl.innerHTML = "";
    trongEl.hidden = d.nguon.length > 0;
    demEl.textContent = d.nguon.length ? d.nguon.length + " tài liệu" : "";
    dsEl.classList.toggle("tk-ds-so", kieu === "ieee");
    hienTai.forEach(function (x) {
      var li = document.createElement("li");
      li.className = "tk-muc";
      var p = document.createElement("p");
      p.className = "tk-trich";
      p.innerHTML = sangHtml(x.doan);
      li.appendChild(p);
      var phu = document.createElement("p");
      phu.className = "tk-phu meta";
      phu.innerHTML = "Trong bài: <span class=\"tk-trong-bai\">" + sangHtml(x.trongBai) + "</span>" +
        (x.nguon._nguon ? " · Nguồn dữ liệu: " + thoatHtml(x.nguon._nguon) : " · Nhập tay");
      li.appendChild(phu);
      var w = canhBao(x.nguon);
      if (w.length) {
        var ul = document.createElement("ul");
        ul.className = "tk-canh-bao";
        w.forEach(function (t) { var l = document.createElement("li"); l.textContent = t; ul.appendChild(l); });
        li.appendChild(ul);
      }
      var nut = document.createElement("p");
      nut.className = "tk-nut";
      nut.innerHTML = "<button type=\"button\" class=\"btn btn-quiet\" data-viec=\"chep\">Sao chép</button>" +
        "<button type=\"button\" class=\"btn btn-quiet\" data-viec=\"chep-trong\">Chép trích trong bài</button>" +
        (choSua() ? "<button type=\"button\" class=\"btn btn-quiet\" data-viec=\"sua\">Sửa</button>" +
        "<button type=\"button\" class=\"btn btn-quiet\" data-viec=\"xoa\">Xoá</button>" : "");
      nut.addEventListener("click", function (e) {
        var v = e.target.getAttribute("data-viec");
        if (v === "chep") chep([x.doan]);
        else if (v === "chep-trong") chep([x.trongBai]);
        else if (v === "sua") moSua(x.nguon, false);
        else if (v === "xoa") {
          var xong = function () {
            bao("Đã xoá. Bấm Hoàn tác nếu lỡ tay.");
            hoanTac = x.nguon;
            $("[data-tk-hoan-tac]").hidden = false;
          };
          if (mayChu) {
            goi(API_GOC + "/" + d.id + "/nguon/" + x.nguon._id + "/xoa").then(function (r) { datDuAn(r.du_an); xong(); }, function () {});
            return;
          }
          d.nguon = d.nguon.filter(function (c) { return c._id !== x.nguon._id; });
          luu(); veHet(); xong();
        }
      });
      li.appendChild(nut);
      dsEl.appendChild(li);
    });
    $$("[data-tk-can-ds]").forEach(function (b) { b.disabled = !d.nguon.length; });
  }
  var hoanTac = null;
  $("[data-tk-hoan-tac]").addEventListener("click", function () {
    if (hoanTac) {
      var c = hoanTac; hoanTac = null;
      if (mayChu) themNhieu([c], "Đã khôi phục.");
      else { duAn().nguon.push(c); luu(); veHet(); }
    }
    $("[data-tk-hoan-tac]").hidden = true;
  });

  function veHet() { veDuAn(); veDanhSach(); veKetQua(); }

  function them(c) {
    if (!choSua()) { baoLoi("Bạn chỉ có quyền xem dự án này."); return; }
    var moi = JSON.parse(JSON.stringify(c));
    if (s(moi.URL) && !moi.DOI && !ngay(moi, "accessed")) moi.accessed = { "date-parts": [homNay()] };
    themNhieu([moi], "Đã thêm vào \u201c" + duAn().ten + "\u201d.");
  }
  function themNhieu(ds, loiBao) {
    if (mayChu) {
      var gui = ds.map(function (c) { var o = {}; Object.keys(c).forEach(function (k) { if (k !== "_id") o[k] = c[k]; }); return o; });
      return goi(API_GOC + "/" + duAn().id + "/nguon/them", { du_lieu: JSON.stringify(gui) })
        .then(function (r) { datDuAn(r.du_an); bao(loiBao); return true; }, function () { return false; });
    }
    ds.forEach(function (c) { c._id = maMoi(); duAn().nguon.push(c); });
    luu(); veHet(); bao(loiBao);
    return Promise.resolve(true);
  }

  // --- Sao chép ---
  function chep(ds) {
    var html = ds.map(function (d) { return "<p>" + sangHtml(d) + "</p>"; }).join("");
    var text = ds.map(sangChu).join("\n");
    var xong = function () { bao("Đã sao chép. Dán vào Word, Google Docs sẽ giữ chữ nghiêng."); };
    if (navigator.clipboard && window.ClipboardItem) {
      navigator.clipboard.write([new ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([text], { type: "text/plain" }),
      })]).then(xong, function () { chepChu(text, xong); });
    } else chepChu(text, xong);
  }
  function chepChu(text, xong) {
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(xong, function () { baoLoi("Trình duyệt không cho sao chép."); });
    else baoLoi("Trình duyệt không cho sao chép.");
  }

  // --- Tra ---
  var formTra = $("[data-tk-tra]"), kqEl = $("[data-tk-kq]"), dangTra = $("[data-tk-dang-tra]");
  var ketQua = null;
  formTra.addEventListener("submit", function (e) {
    e.preventDefault();
    var q = formTra.q.value.trim();
    if (!q) return;
    baoLoi(""); dangTra.hidden = false; ketQua = null; veKetQua();
    var body = new FormData();
    body.append("q", q); body.append("csrf_token", csrf);
    fetch(formTra.action, { method: "POST", body: body, credentials: "same-origin" })
      .then(function (r) { return r.json().catch(function () { return { loi: "Máy chủ trả lời lạ. Thử lại sau nhé." }; }); })
      .then(function (data) {
        dangTra.hidden = true;
        if (data.loi) { baoLoi(data.loi); return; }
        ketQua = data; veKetQua();
      }, function () { dangTra.hidden = true; baoLoi("Mất kết nối. Thử lại sau nhé."); });
  });

  function theKetQua(c, kieu) {
    var li = document.createElement("li");
    li.className = "tk-kq-the";
    var p = document.createElement("p");
    p.className = "tk-trich";
    p.innerHTML = sangHtml(KIEU[kieu](c, "", 1));
    li.appendChild(p);
    var m = document.createElement("p");
    m.className = "meta";
    m.textContent = "Nguồn dữ liệu: " + (c._nguon || "?") + (c._luu_y ? " · " + c._luu_y : "");
    li.appendChild(m);
    var nut = document.createElement("p");
    nut.className = "tk-nut";
    var a = document.createElement("button");
    a.type = "button"; a.className = "btn"; a.textContent = "Thêm";
    a.addEventListener("click", function () { them(c); });
    var b = document.createElement("button");
    b.type = "button"; b.className = "btn btn-quiet"; b.textContent = "Sửa rồi thêm";
    b.addEventListener("click", function () { moSua(c, true); });
    nut.appendChild(a); nut.appendChild(b);
    if (c._isbn_goi_y) {
      var i = document.createElement("button");
      i.type = "button"; i.className = "btn btn-quiet"; i.textContent = "Tra theo ISBN " + c._isbn_goi_y;
      i.addEventListener("click", function () { formTra.q.value = c._isbn_goi_y; formTra.requestSubmit(); });
      nut.appendChild(i);
    }
    li.appendChild(nut);
    return li;
  }
  function veKetQua() {
    kqEl.innerHTML = "";
    kqEl.hidden = !ketQua;
    if (!ketQua) return;
    var kieu = duAn() ? duAn().kieu || "harvard" : "harvard";
    var nhom = ketQua.kieu === "mot" ? [["Tìm thấy", [ketQua.nguon]]]
      : [["Bài báo, chương sách (Crossref)", ketQua.bai || []], ["Sách (Open Library)", ketQua.sach || []]];
    nhom.forEach(function (g) {
      if (!g[1].length) return;
      var h = document.createElement("h3"); h.textContent = g[0]; kqEl.appendChild(h);
      var ol = document.createElement("ol"); ol.className = "tk-kq-ds";
      g[1].forEach(function (c) { ol.appendChild(theKetQua(c, kieu)); });
      kqEl.appendChild(ol);
    });
    if (ketQua.chua_hoi_duoc && ketQua.chua_hoi_duoc.length) {
      var w = document.createElement("p"); w.className = "meta";
      w.textContent = "Chưa hỏi được: " + ketQua.chua_hoi_duoc.join(", ") + ".";
      kqEl.appendChild(w);
    }
    if (ketQua.kieu === "nhieu" && !(ketQua.bai || []).length && !(ketQua.sach || []).length) {
      var e = document.createElement("p"); e.className = "empty";
      e.textContent = "Không thấy kết quả. Thử DOI, ISBN, hay nhập tay.";
      kqEl.appendChild(e);
    }
    var dong = document.createElement("button");
    dong.type = "button"; dong.className = "btn btn-quiet"; dong.textContent = "Đóng kết quả";
    dong.addEventListener("click", function () { ketQua = null; veKetQua(); });
    kqEl.appendChild(dong);
  }

  // --- Sửa, nhập tay ---
  var hop = $("[data-tk-sua]"), formSua = $("[data-tk-sua-form]");
  var dangSua = null, laMoi = false;
  var TRUONG = ["title", "container-title", "volume", "issue", "page", "edition", "publisher", "publisher-place", "DOI",
    "URL", "ISBN", "genre", "number"];
  function dongNguoi(vai, p) {
    var li = document.createElement("li");
    li.className = "tk-nguoi";
    li.innerHTML = "<input type=\"text\" maxlength=\"120\" placeholder=\"Họ (Family name)\" aria-label=\"Họ\" data-ho>" +
      "<input type=\"text\" maxlength=\"120\" placeholder=\"Tên, tên đệm (Given name)\" aria-label=\"Tên, tên đệm\" data-ten>" +
      "<label class=\"tk-nhom\"><input type=\"checkbox\" data-nhom> Tổ chức</label>" +
      "<button type=\"button\" class=\"btn btn-quiet\" data-bo aria-label=\"Bỏ người này\">Bỏ</button>";
    var hoEl = li.querySelector("[data-ho]"), tenEl = li.querySelector("[data-ten]"), nhomEl = li.querySelector("[data-nhom]");
    if (p) {
      if (laNhom(p)) { hoEl.value = p.literal; nhomEl.checked = true; tenEl.disabled = true; }
      else { hoEl.value = s(p.family); tenEl.value = s(p.given); }
    }
    nhomEl.addEventListener("change", function () { tenEl.disabled = nhomEl.checked; hoEl.placeholder = nhomEl.checked ? "Tên tổ chức" : "Họ (Family name)"; });
    li.querySelector("[data-bo]").addEventListener("click", function () { li.remove(); });
    $("[data-tk-" + vai + "]", formSua).appendChild(li);
  }
  $$("[data-tk-them-nguoi]", formSua).forEach(function (b) {
    b.addEventListener("click", function () { dongNguoi(b.getAttribute("data-tk-them-nguoi"), null); });
  });
  function hienTruong() {
    var loai = formSua.elements.type.value;
    $$("[data-cho]", formSua).forEach(function (el) {
      el.hidden = el.getAttribute("data-cho").split(" ").indexOf(loai) < 0;
    });
  }
  formSua.elements.type.addEventListener("change", hienTruong);
  function datNgay(ten, d) {
    formSua.elements[ten + "_nam"].value = d && d[0] ? d[0] : "";
    formSua.elements[ten + "_thang"].value = d && d[1] ? d[1] : "";
    formSua.elements[ten + "_ngay"].value = d && d[2] ? d[2] : "";
  }
  function layNgay(ten) {
    var y = parseInt(formSua.elements[ten + "_nam"].value, 10), m = parseInt(formSua.elements[ten + "_thang"].value, 10), d = parseInt(formSua.elements[ten + "_ngay"].value, 10);
    if (!(y >= 1000 && y <= 2100)) return null;
    var out = [y];
    if (m >= 1 && m <= 12) { out.push(m); if (d >= 1 && d <= 31) out.push(d); }
    return { "date-parts": [out] };
  }
  function moSua(c, moi) {
    dangSua = c; laMoi = moi;
    formSua.reset();
    formSua.elements.type.value = c.type && formSua.elements.type.querySelector("option[value=\"" + c.type + "\"]") ? c.type : (c.type ? "article" : "article-journal");
    TRUONG.forEach(function (k) { if (formSua.elements[k]) formSua.elements[k].value = s(c[k]); });
    $("[data-tk-author]", formSua).innerHTML = ""; $("[data-tk-editor]", formSua).innerHTML = "";
    nguoi(c, "author").forEach(function (p) { dongNguoi("author", p); });
    nguoi(c, "editor").forEach(function (p) { dongNguoi("editor", p); });
    if (!nguoi(c, "author").length) dongNguoi("author", null);
    datNgay("issued", ngay(c));
    datNgay("accessed", ngay(c, "accessed") || (moi && !c.DOI ? homNay() : null));
    $("[data-tk-sua-tieu-de]").textContent = moi ? (c._nguon ? "Sửa rồi thêm" : "Nhập tay") : "Sửa tài liệu";
    hienTruong();
    if (hop.showModal) hop.showModal(); else hop.setAttribute("open", "");
    formSua.elements.title.focus();
  }
  $("[data-tk-nhap-tay]").addEventListener("click", function () { moSua({ type: "book" }, true); });
  $("[data-tk-huy]").addEventListener("click", function () { hop.close ? hop.close() : hop.removeAttribute("open"); });
  formSua.addEventListener("submit", function (e) {
    e.preventDefault();
    var c = { type: formSua.elements.type.value };
    ["_nguon", "_id"].forEach(function (k) { if (dangSua[k]) c[k] = dangSua[k]; });
    TRUONG.forEach(function (k) {
      var el = formSua.elements[k];
      if (el && !el.closest("[hidden]") && el.value.trim()) c[k] = el.value.trim();
    });
    if (c.DOI) c.DOI = c.DOI.replace(/^(https?:\/\/(dx\.)?doi\.org\/|doi:\s*)/i, "");
    ["author", "editor"].forEach(function (vai) {
      var box = $("[data-tk-" + vai + "]", formSua);
      if (box.closest("[hidden]")) return;
      var ds = $$(".tk-nguoi", box).map(function (li) {
        var h = li.querySelector("[data-ho]").value.trim(), t = li.querySelector("[data-ten]").value.trim();
        if (!h) return null;
        if (li.querySelector("[data-nhom]").checked) return { literal: h };
        return t ? { family: h, given: t } : { family: h };
      }).filter(Boolean);
      if (ds.length) c[vai] = ds;
    });
    var iss = layNgay("issued"); if (iss) c.issued = iss;
    var acc = layNgay("accessed"); if (acc && c.URL) c.accessed = acc;
    if (!c.title) { formSua.elements.title.focus(); return; }
    if (laMoi) { delete c._id; them(c); }
    else if (mayChu) {
      goi(API_GOC + "/" + duAn().id + "/nguon/" + dangSua._id + "/sua", { du_lieu: JSON.stringify(c) })
        .then(function (r) { datDuAn(r.du_an); bao("Đã lưu."); }, function () {});
    } else {
      var d = duAn();
      d.nguon = d.nguon.map(function (x) { return x._id === dangSua._id ? c : x; });
      luu(); veHet(); bao("Đã lưu.");
    }
    hop.close ? hop.close() : hop.removeAttribute("open");
  });

  // --- Xuất ---
  function taiVe(ten, text, loai) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: loai }));
    a.download = ten;
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  function tenFile() {
    var ten = duAn().ten.replace(/đ/g, "d").replace(/Đ/g, "D").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    return ten.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50) || "tai-lieu-tham-khao";
  }
  function tieuDe() {
    var k = duAn().kieu;
    return k === "harvard" ? "Reference list" : k === "mla" ? "Works Cited" : "References";
  }
  $("[data-tk-chep-het]").addEventListener("click", function () { chep(hienTai.map(function (x) { return x.doan; })); });
  $("[data-tk-bib]").addEventListener("click", function () { taiVe(tenFile() + ".bib", bibtex(duAn().nguon), "application/x-bibtex"); });
  $("[data-tk-chep-bib]").addEventListener("click", function () {
    chepChu(bibtex(duAn().nguon), function () { bao("Đã chép BibTeX. Dán vào file .bib trong LaTeX Editor."); });
  });
  $("[data-tk-ris]").addEventListener("click", function () { taiVe(tenFile() + ".ris", ris(duAn().nguon), "application/x-research-info-systems"); });
  $("[data-tk-txt]").addEventListener("click", function () {
    taiVe(tenFile() + ".txt", tieuDe() + "\n\n" + hienTai.map(function (x) { return sangChu(x.doan); }).join("\n\n") + "\n", "text/plain;charset=utf-8");
  });
  function cslSach(ds) {
    return ds.map(function (c) {
      var o = {}; Object.keys(c).forEach(function (k) { if (k.charAt(0) !== "_") o[k] = c[k]; }); o.id = c._id; return o;
    });
  }
  $("[data-tk-json]").addEventListener("click", function () {
    taiVe(tenFile() + ".json", JSON.stringify(cslSach(duAn().nguon), null, 2), "application/json");
  });
  // Tải một lần mọi dự án (cả dự án được mời), để mang sang nền tảng khác hay giữ làm bản sao lưu.
  function ngayFile() { var d = homNay(); return d[0] + "-" + ("0" + d[1]).slice(-2) + "-" + ("0" + d[2]).slice(-2); }
  function moiNguon() { return kho.du_an.reduce(function (a, d) { return a.concat(d.nguon); }, []); }
  $("[data-tk-tat-ca]").addEventListener("click", function () {
    var goiFile = { dinh_dang: "tham-khao-du-an", phien_ban: 1, tai_ve: ngayFile(), du_an: kho.du_an.map(function (d) {
      return { ten: d.ten, kieu: d.kieu || "harvard", nguon: cslSach(d.nguon) };
    }) };
    taiVe("tham-khao-tat-ca-" + ngayFile() + ".json", JSON.stringify(goiFile, null, 2), "application/json");
  });
  $("[data-tk-tat-ca-bib]").addEventListener("click", function () {
    taiVe("tham-khao-tat-ca-" + ngayFile() + ".bib", bibtex(moiNguon()), "application/x-bibtex");
  });
  $("[data-tk-tat-ca-ris]").addEventListener("click", function () {
    taiVe("tham-khao-tat-ca-" + ngayFile() + ".ris", ris(moiNguon()), "application/x-research-info-systems");
  });
  var formWord = $("[data-tk-word]");
  $("[data-tk-word-nut]").addEventListener("click", function () {
    formWord.du_lieu.value = JSON.stringify({ tieu_de: tieuDe(), treo: duAn().kieu !== "ieee", muc: hienTai.map(function (x) { return x.doan; }) });
    formWord.ten.value = tenFile();
    formWord.submit();
  });
  var nhapFile = $("[data-tk-nhap-file]");
  function locNhap(ds) {
    var moi = [];
    (Array.isArray(ds) ? ds : []).slice(0, 500).forEach(function (c) {
      if (!c || typeof c !== "object" || !s(c.title)) return;
      var o = {};
      ["type", "title", "container-title", "volume", "issue", "page", "edition", "publisher", "publisher-place", "DOI", "URL",
        "ISBN", "genre", "number", "author", "editor", "issued", "accessed"].forEach(function (k) { if (c[k] != null) o[k] = c[k]; });
      o._nguon = "File nhập";
      moi.push(o);
    });
    return moi;
  }
  // File "tải tất cả dự án": mỗi dự án trong file thành một dự án mới ở đây.
  function nhapTatCa(dsDuAn) {
    var viec = Promise.resolve(true), so = 0;
    dsDuAn.slice(0, 50).forEach(function (d) {
      if (!d || typeof d !== "object") return;
      var ten = String(d.ten || "Dự án nhập").slice(0, 80), kieu = KIEU[d.kieu] ? d.kieu : "harvard", nguon = locNhap(d.nguon);
      viec = viec.then(function (ok) {
        if (!ok) return false;
        so += 1;
        if (!mayChu) {
          var moi = { id: maMoi(), ten: ten, kieu: kieu, nguon: [] };
          kho.du_an.push(moi); kho.hien = moi.id;
          return themNhieu(nguon, "Đã nhập.");
        }
        return goi(API_GOC + "/tao", { ten: ten, kieu: kieu }).then(function (r) {
          chonHien(r.du_an.id); datDuAn(r.du_an);
          return nguon.length ? themNhieu(nguon, "Đã nhập \u201c" + ten + "\u201d.") : true;
        }, function () { return false; });
      });
    });
    viec.then(function (ok) { luuNeuCan(); veHet(); if (ok) bao("Đã nhập " + so + " dự án."); });
  }
  function luuNeuCan() { if (!mayChu) luu(); }
  $("[data-tk-nhap]").addEventListener("click", function () { nhapFile.click(); });
  nhapFile.addEventListener("change", function () {
    var f = nhapFile.files[0];
    if (!f) return;
    if (f.size > 2000000) { baoLoi("File lớn quá (tối đa 2 MB)."); return; }
    f.text().then(function (t) {
      var ds;
      try { ds = JSON.parse(t); } catch (e) { baoLoi("File không phải CSL-JSON."); return; }
      if (ds && ds.dinh_dang === "tham-khao-du-an" && Array.isArray(ds.du_an)) { nhapTatCa(ds.du_an); nhapFile.value = ""; return; }
      if (!Array.isArray(ds)) ds = ds && Array.isArray(ds.items) ? ds.items : null;
      if (!ds) { baoLoi("File không phải CSL-JSON (cần một danh sách)."); return; }
      var moi = locNhap(ds);
      nhapFile.value = "";
      if (moi.length) themNhieu(moi, "Đã nhập " + moi.length + " tài liệu.");
    });
  });

  // Đã đăng nhập mà trình duyệt còn danh sách dùng trước khi có tài khoản: mời chuyển vào tài khoản.
  var hopChuyen = $("[data-tk-chuyen]");
  if (mayChu && hopChuyen && khoMay && !khoMay.da_chuyen) {
    var soCu = khoMay.du_an.reduce(function (n, d) { return n + d.nguon.length; }, 0);
    if (soCu) {
      var nutChuyen = hopChuyen.querySelector("button");
      hopChuyen.hidden = false;
      nutChuyen.textContent = "Chuyển " + soCu + " tài liệu đang lưu trên trình duyệt này vào tài khoản";
      nutChuyen.addEventListener("click", function () {
        nutChuyen.disabled = true;
        var viec = Promise.resolve();
        khoMay.du_an.filter(function (d) { return d.nguon.length; }).forEach(function (d) {
          viec = viec.then(function () {
            return goi(API_GOC + "/tao", { ten: d.ten, kieu: d.kieu || "harvard" }).then(function (r) {
              chonHien(r.du_an.id); datDuAn(r.du_an);
              return themNhieu(d.nguon.slice(0, 500), "Đã chuyển \u201c" + d.ten + "\u201d.").then(function (ok) {
                if (!ok) throw new Error("chuyen");
              });
            });
          });
        });
        viec.then(function () {
          khoMay.da_chuyen = true;
          try { localStorage.setItem(KHOA, JSON.stringify(khoMay)); } catch (e) { /* bỏ qua */ }
          hopChuyen.hidden = true;
        }, function () { nutChuyen.disabled = false; });
      });
    }
  }

  if (mayChu) {
    napMay();
    // Người cùng làm thêm hay sửa nguồn: hỏi lại máy chủ khi quay lại thẻ, và nửa phút một lần (trừ lúc đang mở hộp sửa).
    var hoiLai = function () { if (!document.hidden && !hop.open) napMay(true); };
    document.addEventListener("visibilitychange", hoiLai);
    setInterval(hoiLai, 30000);
  } else {
    veHet();
  }
})();
