// Danh sách mã theo dõi của khách: lưu ngay trong trình duyệt (localStorage, khoá "theo-doi"), không cần tài khoản.
// Nút ☆ có data-theo-doi="MÃ" ở trang từng mã và Bộ lọc cổ phiếu. Trang Thị trường có khung #theo-doi
// (data-gia trỏ tới /thi-truong/theo-doi.json) hiện giá các mã đã chọn. Máy chủ chỉ nhận mã khi hỏi giá, không lưu.
(() => {
  const KEY = "theo-doi";
  const MAX = 20;
  const CODE = /^[A-Z0-9]{3,10}$/;

  const read = () => {
    try {
      const list = JSON.parse(localStorage.getItem(KEY) || "[]");
      return Array.isArray(list) ? list.filter((code) => typeof code === "string" && CODE.test(code)).slice(0, MAX) : [];
    } catch (error) {
      return [];
    }
  };
  const save = (list) => {
    try {
      localStorage.setItem(KEY, JSON.stringify(list));
      return true;
    } catch (error) {
      return false; // Trình duyệt chặn lưu (chế độ ẩn danh cũ): nút vẫn bấm được nhưng không nhớ.
    }
  };

  const paint = (button, on) => {
    const code = button.dataset.theoDoi;
    button.setAttribute("aria-pressed", on ? "true" : "false");
    button.title = on ? `Bỏ theo dõi ${code}` : `Theo dõi ${code}`;
    const star = button.querySelector("[aria-hidden]");
    if (star) star.textContent = on ? "★" : "☆";
    const words = button.querySelector("[data-chu]");
    if (words) words.textContent = on ? "Đang theo dõi" : "Theo dõi";
  };

  const buttons = Array.from(document.querySelectorAll("[data-theo-doi]"));
  const note = document.querySelector("[data-theo-doi-bao]");
  buttons.forEach((button) => {
    if (!CODE.test(button.dataset.theoDoi || "")) return;
    paint(button, read().includes(button.dataset.theoDoi));
    button.hidden = false;
    button.addEventListener("click", () => {
      const code = button.dataset.theoDoi;
      let list = read();
      const on = !list.includes(code);
      if (on && list.length >= MAX) {
        if (note) note.textContent = `Danh sách đã đủ ${MAX} mã. Bỏ bớt một mã ở trang Thị trường rồi thêm lại.`;
        return;
      }
      list = on ? [...list, code] : list.filter((item) => item !== code);
      save(list);
      buttons.filter((other) => other.dataset.theoDoi === code).forEach((other) => paint(other, on));
      if (note) note.textContent = on ? `Đã thêm ${code} vào danh sách theo dõi ở trang Thị trường.` : `Đã bỏ ${code}.`;
    });
  });

  // Khung "Mã bạn theo dõi" ở trang Thị trường.
  const box = document.getElementById("theo-doi");
  if (!box || !box.dataset.gia) return;
  const body = box.querySelector("tbody");
  const meta = box.querySelector("[data-theo-doi-phien]");

  const cell = (text, className) => {
    const td = document.createElement("td");
    td.textContent = text || "";
    if (className) td.className = className;
    return td;
  };

  const draw = (rows, day) => {
    body.replaceChildren();
    rows.forEach((row) => {
      const tr = document.createElement("tr");
      const th = document.createElement("th");
      th.scope = "row";
      const link = document.createElement("a");
      link.href = row.url;
      link.textContent = row.code;
      th.append(link);
      if (row.name) {
        const name = document.createElement("span");
        name.className = "loc-ten";
        name.textContent = row.name;
        th.append(name);
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "td-bo";
      remove.textContent = "Bỏ";
      remove.setAttribute("aria-label", `Bỏ theo dõi ${row.code}`);
      remove.addEventListener("click", () => {
        save(read().filter((item) => item !== row.code));
        tr.remove();
        if (!body.children.length) box.hidden = true;
      });
      const last = document.createElement("td");
      last.append(remove);
      const dir = ["up", "down", "ref"].includes(row.dir) ? row.dir : "ref";
      tr.append(th, cell(row.close || "chưa có giá"), cell(row.pct, `board-${dir}-text`), cell(row.floor, "board-hide-sm"), last);
      body.append(tr);
    });
    if (meta) meta.textContent = day ? `Giá phiên ${day}, nghìn đồng. Danh sách lưu trên trình duyệt này.` : "";
    box.hidden = !rows.length;
  };

  const load = () => {
    const list = read();
    if (!list.length) {
      box.hidden = true;
      return;
    }
    fetch(`${box.dataset.gia}?ma=${encodeURIComponent(list.join(","))}`, { headers: { Accept: "application/json" } })
      .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
      .then((data) => draw(Array.isArray(data.rows) ? data.rows : [], data.day || ""))
      .catch(() => {});
  };
  load();
  // Giá đổi chậm hơn bảng VN30 (phiên mới nhất, 5 phút một lần), nên chỉ hỏi lại mỗi phút khi tab đang mở.
  setInterval(() => {
    if (!document.hidden) load();
  }, 60000);
})();
