/* Bộ dựng giao diện nhỏ thay cho runtime của canvas Design, chạy được dưới CSP 'self'
   (không eval, không gán thuộc tính style bằng chữ: style đặt qua el.style.cssText). */
(function () {
  'use strict';
  var LO = /\{\{\s*([\w$.]+)\s*\}\}/g;
  var MOT = /^\s*\{\{\s*([\w$.]+)\s*\}\}\s*$/;

  function tra(pham_vi, duong) {
    var p = duong.split('.'), v = pham_vi;
    for (var i = 0; i < p.length; i++) {
      if (v == null) return undefined;
      v = v[p[i]];
    }
    return v;
  }
  function chu(pham_vi, s) {
    return s.replace(LO, function (_, d) { var v = tra(pham_vi, d); return v == null ? '' : String(v); });
  }
  function giaTri(pham_vi, s) {
    var m = s.match(MOT);
    return m ? tra(pham_vi, m[1]) : chu(pham_vi, s);
  }

  var SU_KIEN = { 'data-su-kien-click': 'click', 'data-su-kien-change': 'input', 'data-su-kien-input': 'input', 'data-su-kien-keydown': 'keydown' };

  function dung(nut, pham_vi, ra) {
    if (nut.nodeType === 3) { ra.push(document.createTextNode(chu(pham_vi, nut.nodeValue))); return; }
    if (nut.nodeType !== 1) return;
    var ten = nut.localName;
    var con = nut.localName === 'template' ? nut.content.childNodes : nut.childNodes;
    if (ten === 'sc-for') {
      var ds = giaTri(pham_vi, nut.getAttribute('list')) || [];
      var as = nut.getAttribute('as') || 'item';
      for (var i = 0; i < ds.length; i++) {
        var pv = Object.create(pham_vi); pv[as] = ds[i];
        for (var j = 0; j < con.length; j++) dung(con[j], pv, ra);
      }
      return;
    }
    if (ten === 'sc-if') {
      if (giaTri(pham_vi, nut.getAttribute('value'))) for (var k = 0; k < con.length; k++) dung(con[k], pham_vi, ra);
      return;
    }
    var el = nut.namespaceURI && nut.namespaceURI !== 'http://www.w3.org/1999/xhtml'
      ? document.createElementNS(nut.namespaceURI, nut.tagName)
      : document.createElement(ten);
    for (var a = 0; a < nut.attributes.length; a++) {
      var at = nut.attributes[a], n = at.name, lc = n.toLowerCase();
      if (lc.indexOf('hint-') === 0) continue;
      var v = giaTri(pham_vi, at.value);
      if (SU_KIEN[lc]) { if (typeof v === 'function') el.addEventListener(SU_KIEN[lc], v); continue; }
      if (lc === 'style') { el.style.cssText = v == null ? '' : String(v); continue; }
      if (lc === 'value' && ten === 'input') { el.value = v == null ? '' : String(v); continue; }
      if (v === false || v == null) continue;
      el.setAttribute(n, v === true ? '' : String(v));
    }
    var ben_trong = [];
    for (var c = 0; c < con.length; c++) dung(con[c], pham_vi, ben_trong);
    for (var b = 0; b < ben_trong.length; b++) el.appendChild(ben_trong[b]);
    ra.push(el);
  }

  function DCMini(props) { this.props = props || {}; this.state = {}; }
  DCMini.prototype.setState = function (vao) {
    var moi = typeof vao === 'function' ? vao(this.state, this.props) : vao;
    this.state = Object.assign({}, this.state, moi);
    this._ve();
  };
  DCMini.prototype._ve = function () {
    var goc = this._goc, dang = document.activeElement, id = dang && dang.id, chon = null;
    if (id && dang.selectionStart != null) chon = [dang.selectionStart, dang.selectionEnd];
    var ra = [];
    for (var i = 0; i < this._khuon.length; i++) dung(this._khuon[i], this.renderVals(), ra);
    goc.replaceChildren.apply(goc, ra);
    if (id) {
      var lai = document.getElementById(id);
      if (lai) { lai.focus(); if (chon && lai.setSelectionRange) try { lai.setSelectionRange(chon[0], chon[1]); } catch (e) {} }
    }
    var cu = this._cur;
    this._cur = this.state.cur;
    if (cu !== undefined && cu !== this.state.cur) {
      var main = goc.querySelector('main');
      if (main && main.getBoundingClientRect().top < 0) main.scrollIntoView();
    }
  };
  DCMini.gan = function (Lop, goc) {
    var tai_lieu = new DOMParser().parseFromString('<!doctype html><body>' + window.MAU_TRANG, 'text/html');
    var obj = new Lop({});
    obj._goc = goc;
    obj._khuon = Array.prototype.slice.call(tai_lieu.body.childNodes);
    obj._ve();
    if (obj.componentDidMount) obj.componentDidMount();
  };
  window.DCMini = DCMini;
})();
