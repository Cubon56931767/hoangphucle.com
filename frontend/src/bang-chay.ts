// Bảng giá chạy dưới thanh menu: số tự nhảy, nút ẩn, tốc độ chạy đều.
//
// Phần vẽ sẵn ở máy chủ: templates/_bang_chay.html (dữ liệu từ bang_chay.py). Không có JavaScript thì dải vẫn có
// số lúc mở trang và vẫn chạy (chạy bằng CSS, frontend/styles/pages/bang-chay.css). File này chỉ thêm:
// - hỏi /bang-chay.json mỗi `refresh` giây, chỉ khi tab đang mở và dải đang nằm trong màn hình; lỗi thì chờ lâu dần;
// - thay đúng chữ đã đổi, ô đổi số nháy nhẹ (máy giảm chuyển động thì không nháy);
// - nút × để ẩn dải, nhớ trong localStorage. Bật lại trong hộp Tuỳ chỉnh hiển thị (nút ⚙).
// Mọi chữ đi qua textContent, không dùng innerHTML. Chỉ gọi chính trang này (CSP connect-src 'self').
// Không chạy theo biến `reduce` của main.tsx: tự nhảy số và nút ẩn không phải hiệu ứng chuyển động.

type Item = {
  key: string;
  label: string;
  note: string;
  value: string;
  change: string;
  direction: string;
  word: string;
  as_of: string;
  href: string;
};

type Tape = { items: Item[]; live: boolean; status: string; refresh: number };

// site.js đọc cùng khoá này ngay trong <head> để dải bị ẩn không kịp hiện ra rồi mới mất.
const HIDE_KEY = "an-bang-chay";
const SPEED = 40; // điểm ảnh mỗi giây
const MIN_REFRESH = 15;
const MAX_WAIT = 300;
const FIELDS = ["label", "note", "value", "change", "spoken"] as const;
const root = document.documentElement;

function remember(hidden: boolean) {
  try {
    if (hidden) localStorage.setItem(HIDE_KEY, "1");
    else localStorage.removeItem(HIDE_KEY);
  } catch (error) {
    // Trình duyệt chặn localStorage (cửa sổ ẩn danh): vẫn ẩn được, chỉ là không nhớ cho lần sau.
  }
}

function spoken(item: Item) {
  return item.word ? `${item.word} ${item.change.replace(/^[+-]/, "")}` : item.change;
}

function priceNumber(text: string) {
  const value = parseFloat(text.replace(/\./g, "").replace(",", ".").replace(/[^0-9.+-]/g, ""));
  return Number.isFinite(value) ? value : null;
}

function safeHref(href: unknown) {
  // Chỉ nhận đường dẫn trong trang (/thi-truong...). Mọi thứ khác về trang Thị trường.
  return typeof href === "string" && /^\/(?!\/)/.test(href) ? href : "/thi-truong";
}

function span(className: string, field: string, text: string) {
  const element = document.createElement("span");
  element.className = className;
  element.dataset.f = field;
  element.textContent = text;
  return element;
}

function itemLink(item: Item, moving: boolean) {
  const link = document.createElement("a");
  link.className = "bc-o";
  link.href = safeHref(item.href);
  link.dataset.bcKey = item.key;
  link.dataset.dir = item.direction;
  if (moving) link.tabIndex = -1;
  const change = span("bc-doi", "change", item.change);
  if (!moving) change.setAttribute("aria-hidden", "true");
  const parts = [span("bc-ten", "label", item.label), span("bc-ghi", "note", item.note), span("bc-gia", "value", item.value), change];
  if (!moving) parts.push(span("sr-only", "spoken", spoken(item)));
  parts.forEach((part, index) => {
    if (index) link.append(" ");
    link.append(part);
  });
  return link;
}

function fill(list: HTMLElement, items: Item[], moving: boolean) {
  list.replaceChildren(
    ...items.map((item) => {
      const row = document.createElement("li");
      row.append(itemLink(item, moving));
      return row;
    }),
  );
}

function flash(link: HTMLElement, before: string, after: string) {
  const old = priceNumber(before);
  const fresh = priceNumber(after);
  const kind = old === null || fresh === null || old === fresh ? "bc-nhay" : fresh > old ? "bc-nhay-len" : "bc-nhay-xuong";
  link.classList.remove("bc-nhay", "bc-nhay-len", "bc-nhay-xuong");
  void link.offsetWidth; // Đọc lại kích thước để hiệu ứng chạy lại từ đầu.
  link.classList.add(kind);
}

// Tốc độ chạy đều SPEED điểm ảnh mỗi giây, dù dải dài hay ngắn. Không có JavaScript thì CSS dùng thời gian mặc định.
function setupSpeed(bar: HTMLElement) {
  const track = bar.querySelector<HTMLElement>("[data-bc-track]");
  if (!track) return () => {};
  let width = 0;
  const measure = () => {
    const copy = track.firstElementChild as HTMLElement | null;
    const next = copy ? copy.getBoundingClientRect().width : 0;
    // Đổi thời gian giữa chừng làm dải nhảy một chút, nên chỉ đổi khi độ dài đổi đáng kể.
    if (!next || Math.abs(next - width) < width * 0.02) return;
    width = next;
    track.style.setProperty("--bc-thoi-gian", `${Math.max(12, Math.round(width / SPEED))}s`);
  };
  measure();
  if ("ResizeObserver" in window) {
    new ResizeObserver(measure).observe(track);
  } else {
    window.addEventListener("resize", measure, { passive: true });
  }
  return measure;
}

function setupHide(bar: HTMLElement) {
  const button = bar.querySelector<HTMLButtonElement>("[data-bc-hide]");
  const dialog = document.querySelector<HTMLElement>("[data-settings-dialog]");
  const choices: HTMLButtonElement[] = [];

  const sync = () => {
    const hidden = root.dataset.bangChay === "an";
    choices.forEach((choice) => choice.setAttribute("aria-pressed", String((choice.dataset.bcChoice === "an") === hidden)));
  };
  const setHidden = (hidden: boolean) => {
    if (hidden) root.dataset.bangChay = "an";
    else delete root.dataset.bangChay;
    remember(hidden);
    sync();
    document.dispatchEvent(new Event("bang-chay-changed"));
  };

  if (dialog) {
    // Thêm lựa chọn vào hộp Tuỳ chỉnh hiển thị, chỉ ở trang có dải.
    const group = document.createElement("div");
    group.className = "settings-group";
    group.dataset.bcSetting = "";
    const label = document.createElement("span");
    label.className = "settings-label";
    label.id = "bc-setting-label";
    label.textContent = "Bảng giá chạy";
    const row = document.createElement("div");
    row.className = "seg-row";
    row.setAttribute("role", "group");
    row.setAttribute("aria-labelledby", label.id);
    [["hien", "Hiện"], ["an", "Ẩn"]].forEach(([value, text]) => {
      const choice = document.createElement("button");
      choice.type = "button";
      choice.className = "seg-btn";
      choice.dataset.bcChoice = value;
      choice.textContent = text;
      choice.addEventListener("click", () => setHidden(value === "an"));
      choices.push(choice);
      row.append(choice);
    });
    group.append(label, row);
    // Đặt ngay sau nhóm Hiệu ứng. Hộp đổi cấu trúc thì thêm vào cuối, không lỗi.
    const effects = dialog.querySelector("[data-motion-toggle]")?.closest(".settings-group");
    if (effects) effects.after(group);
    else dialog.append(group);
    sync();
  }

  if (button) {
    button.hidden = false;
    button.addEventListener("click", () => {
      setHidden(true);
      // Nút vừa bấm biến mất cùng dải: đưa con trỏ bàn phím về nút ⚙, nơi bật lại được.
      const settings = document.querySelector<HTMLElement>("[data-settings-open]:not([hidden])");
      if (settings) settings.focus();
    });
  }
}

function setupRefresh(bar: HTMLElement, measure: () => void) {
  const url = bar.dataset.bangChay;
  const list = bar.querySelector<HTMLElement>("[data-bc-list]");
  const track = bar.querySelector<HTMLElement>("[data-bc-track]");
  const status = bar.querySelector<HTMLElement>("[data-bc-status]");
  if (!url || !list || !track || !window.fetch) return;
  let every = Math.max(MIN_REFRESH, parseInt(bar.dataset.refresh || "", 10) || 60);
  let failures = 0;
  let timer = 0;
  let busy = false;
  let onScreen = true;
  let dueAt = Date.now() + every * 1000;

  const active = () => document.visibilityState === "visible" && onScreen && root.dataset.bangChay !== "an";

  const schedule = (seconds: number) => {
    window.clearTimeout(timer);
    dueAt = Date.now() + seconds * 1000;
    if (active()) timer = window.setTimeout(tick, seconds * 1000);
  };

  // Tab hiện lại, dải cuộn vào màn hình, hay vừa bật lại: hỏi ngay nếu đã tới hạn, chưa thì chờ phần còn lại.
  const resume = () => {
    window.clearTimeout(timer);
    if (!active() || busy) return;
    timer = window.setTimeout(tick, Math.max(1000, dueAt - Date.now()));
  };

  const keysOf = () => Array.from(list.querySelectorAll<HTMLElement>("[data-bc-key]"), (link) => link.dataset.bcKey).join(",");

  function apply(data: Tape) {
    if (!data || !Array.isArray(data.items)) return;
    every = Math.max(MIN_REFRESH, Number(data.refresh) || every);
    bar.dataset.live = data.live ? "1" : "0";
    if (status && typeof data.status === "string" && status.textContent !== data.status) status.textContent = data.status;
    // Máy chủ tạm không có số nào: giữ số đang hiện (đã ghi giờ ở máy chủ), không làm dải trống hay giật trang.
    if (!data.items.length) return;
    const items = data.items.filter((item) => item && typeof item.key === "string" && typeof item.value === "string");
    if (items.map((item) => item.key).join(",") !== keysOf()) {
      // Có ô mới hoặc mất ô (vừa có giá vàng, mã tăng nhất đổi chỗ...): dựng lại cả ba bản. Chiều cao dải không đổi.
      fill(list, items, false);
      track.querySelectorAll<HTMLElement>(".bc-day").forEach((copy) => fill(copy, items, true));
      measure();
      return;
    }
    const byKey = new Map(items.map((item) => [item.key, item]));
    bar.querySelectorAll<HTMLElement>("[data-bc-key]").forEach((link) => {
      const item = byKey.get(link.dataset.bcKey || "");
      if (!item) return;
      const text: Record<string, string> = {
        label: item.label, note: item.note || "", value: item.value, change: item.change || "", spoken: spoken(item),
      };
      const before = link.querySelector<HTMLElement>('[data-f="value"]')?.textContent || "";
      const beforeChange = link.querySelector<HTMLElement>('[data-f="change"]')?.textContent || "";
      FIELDS.forEach((field) => {
        const part = link.querySelector<HTMLElement>(`[data-f="${field}"]`);
        if (part && part.textContent !== text[field]) part.textContent = text[field];
      });
      if (link.dataset.dir !== item.direction) link.dataset.dir = item.direction;
      const href = safeHref(item.href);
      if (link.getAttribute("href") !== href) link.setAttribute("href", href);
      if (before !== item.value || beforeChange !== (item.change || "")) flash(link, before, item.value);
    });
  }

  function tick() {
    if (!active()) return; // resume() gọi lại khi tab hiện hay dải vào màn hình.
    busy = true;
    fetch(url as string, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data: Tape) => {
        failures = 0;
        apply(data);
        busy = false;
        schedule(every);
      })
      .catch(() => {
        // Lỗi liên tiếp thì chờ lâu dần, tối đa 5 phút, như trang Thị trường.
        failures += 1;
        busy = false;
        schedule(Math.min(MAX_WAIT, every * 2 ** failures));
      });
  }

  bar.addEventListener("animationend", (event) => {
    const target = event.target as HTMLElement;
    if (target.classList) target.classList.remove("bc-nhay", "bc-nhay-len", "bc-nhay-xuong");
  });
  document.addEventListener("visibilitychange", resume);
  document.addEventListener("bang-chay-changed", resume);
  if ("IntersectionObserver" in window) {
    // Dải bị ẩn (nút ×, chế độ đọc) hay đã cuộn khuất: không hỏi số, dừng chạy cho đỡ tốn máy.
    new IntersectionObserver((entries) => {
      onScreen = entries[entries.length - 1].isIntersecting;
      bar.classList.toggle("bc-khuat", !onScreen);
      resume();
    }).observe(bar);
  }
  schedule(every);
}

export function setupBangChay() {
  const bar = document.querySelector<HTMLElement>("[data-bang-chay]");
  if (!bar) return;
  setupHide(bar);
  const measure = setupSpeed(bar);
  setupRefresh(bar, measure);
}
