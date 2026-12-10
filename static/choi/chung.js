/* Hàm dùng chung của các trò trong Góc trò chơi (static/choi/*.js): gửi form kèm mã CSRF, đọc JSON, nhớ vào localStorage,
   tạo thẻ có chữ. Template nạp file này ngay trước script của trò, cùng defer nên chạy đúng thứ tự. Chỉ thêm window.Choi. */
(function () {
  "use strict";

  /* Gửi form POST kèm mã CSRF của trang. data là {tên: giá trị}. Trả về Promise của fetch. */
  function gui(url, csrf, data) {
    var body = new FormData();
    if (csrf) body.append("csrf_token", csrf);
    Object.keys(data || {}).forEach(function (key) { body.append(key, data[key]); });
    return fetch(url, { method: "POST", body: body, credentials: "same-origin", headers: { Accept: "application/json" } });
  }

  /* Như gui() nhưng đọc luôn JSON. Máy chủ trả mã lỗi thì Promise bị từ chối bằng câu "loi" của máy chủ. */
  function guiJson(url, csrf, data) {
    return gui(url, csrf, data).then(function (response) {
      return response.json().then(function (json) {
        if (!response.ok) throw new Error(json.loi || "Lỗi");
        return json;
      });
    });
  }

  /* nho(khóa) đọc lại, nho(khóa, giá trị) ghi (dạng JSON). Trình duyệt chặn lưu (cửa sổ ẩn danh...) thì trả null, không báo lỗi. */
  function nho(key, value) {
    try {
      if (value === undefined) return JSON.parse(localStorage.getItem(key) || "null");
      localStorage.setItem(key, JSON.stringify(value));
    } catch (error) {
      return null;
    }
    return null;
  }

  /* Tạo thẻ có lớp và chữ. Chữ luôn đặt bằng textContent, không bao giờ thành HTML. */
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  window.Choi = { gui: gui, guiJson: guiJson, nho: nho, el: el };
})();
