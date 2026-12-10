/* Phòng mô hình (/mo-hinh): tính lại tại chỗ khi khách sửa số.
 * Không có file này trang vẫn đủ: mỗi mô hình là một form GET, bấm "Tính lại" là máy chủ tính.
 * Có file này: khách ngừng gõ một chút thì hỏi máy chủ bản JSON của trang (cùng phép tính trong mo_hinh.py),
 * rồi thay phần kết quả và dòng ghi nguồn. JavaScript không tự tính gì nên hai bên không bao giờ lệch nhau. */
(function () {
  "use strict";
  var forms = Array.prototype.slice.call(document.querySelectorAll("form[data-mh-form]"));
  if (!forms.length || !window.fetch || !window.URLSearchParams) return;
  var path = forms[0].getAttribute("action").split("#")[0];
  var timer = 0;
  var turn = 0;

  // Mỗi tham số lấy từ form sở hữu nó; bản sao ẩn (data-mh-ban-sao) ở form khác bỏ qua.
  function params() {
    var found = new URLSearchParams();
    forms.forEach(function (form) {
      Array.prototype.forEach.call(form.elements, function (field) {
        if (field.name && !field.disabled && !field.hasAttribute("data-mh-ban-sao")) found.append(field.name, field.value);
      });
    });
    return found;
  }

  function apply(data) {
    var parts = data.parts || {};
    Object.keys(parts).forEach(function (key) {
      var box = document.querySelector('[data-mh-thay="' + key + '"]');
      if (box && box.innerHTML !== parts[key]) box.innerHTML = parts[key];
    });
    var values = data.values || {};
    Object.keys(values).forEach(function (name) {
      Array.prototype.forEach.call(document.getElementsByName(name), function (field) {
        if (field !== document.activeElement && field.value !== values[name]) field.value = values[name];
      });
    });
  }

  function run() {
    var mine = ++turn;
    var query = params();
    var shown = path + "?" + query.toString();
    query.append("dang", "json");
    fetch(path + "?" + query.toString(), { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error(String(response.status));
        return response.json();
      })
      .then(function (data) {
        if (mine !== turn) return; // Đã có lượt hỏi mới hơn.
        apply(data);
        try {
          history.replaceState(null, "", shown + location.hash);
        } catch (error) {
          /* Không đổi được địa chỉ thì thôi, kết quả vẫn đúng. */
        }
      })
      .catch(function () {
        /* Mất mạng hay máy chủ bận: giữ kết quả cũ, nút Tính lại vẫn dùng được. */
      });
  }

  function later(wait) {
    window.clearTimeout(timer);
    timer = window.setTimeout(run, wait);
  }

  forms.forEach(function (form) {
    form.addEventListener("input", function () { later(400); });
    form.addEventListener("change", function () { later(60); });
  });
})();
