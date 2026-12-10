// Ba bản giao diện sáng thử nghiệm để chủ trang chọn: A "Studio", B "Nhật báo", C "Bento".
//
// Chỉ chạy khi trang đang ở giao diện sáng VÀ thẻ html có data-sang="a" | "b" | "c".
// Không có data-sang thì file này không làm gì, trang chạy y như trước.
//
// - Phần trang trí do file này thêm (hình SVG nhỏ trong ô, dải giá chạy) đều aria-hidden hoặc có nhãn riêng.
//   CSS ẩn sẵn chúng (sang-chung.css), từng bản tự bật phần mình dùng, nên đổi sang giao diện tối là tự biến mất.
// - Hiện dần khi cuộn: nội dung chỉ bị ẩn khi html có lớp sang-live do chính file này đặt,
//   nên JavaScript lỗi hay chạy chậm thì chữ vẫn hiện đủ.
// - Người xem bật giảm chuyển động hoặc chế độ đọc: không có chuyển động nào, chỉ còn dải giá đứng yên (bản B).
// - Vòng lặp (cực quang, dải giá, hình nhỏ) dừng khi tab bị ẩn hoặc khi phần tử nằm ngoài màn hình.

type Sang = "a" | "b" | "c";

const root = document.documentElement;
const SANGS: Sang[] = ["a", "b", "c"];
const reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

export function activeSang(): Sang | null {
  // Nền tối Studio Đêm (data-dem) dùng cùng bố cục và hiệu ứng với bản sáng.
  if (root.dataset.theme !== "light" && !root.dataset.dem) return null;
  const value = root.dataset.sang as Sang | undefined;
  return value && SANGS.includes(value) ? value : null;
}

function calm() {
  return reduceQuery.matches || root.classList.contains("reader") || root.dataset.motion === "reduce";
}

// Hiệu ứng có sẵn trong main.tsx và wow.ts mà từng bản tự lo (reveal) hoặc không dùng (bản B không nghiêng ô,
// không hút nút, không có quầng sáng; bản C dùng đốm sáng viền thay cho ô nghiêng).
const OWNS: Record<Sang, string[]> = {
  a: ["reveal"],
  b: ["reveal", "tilt", "magnetic", "aura"],
  c: ["reveal", "tilt", "aura"],
};

export function sangOwns(effect: string) {
  const sang = activeSang();
  return !!sang && OWNS[sang].includes(effect);
}

const done = new Set<string>();
function once(key: string, step: () => void) {
  if (done.has(key)) return;
  done.add(key);
  try {
    step();
  } catch (error) {
    console.warn("sang.ts:", key, error);
  }
}

// --- Dừng vòng lặp khi không ai xem ---

const offscreen = "IntersectionObserver" in window
  ? new IntersectionObserver((entries) => {
    entries.forEach((entry) => entry.target.classList.toggle("sang-ngoai", !entry.isIntersecting));
  })
  : null;

function setupIdle() {
  const onVisible = () => root.classList.toggle("sang-nghi", document.hidden);
  document.addEventListener("visibilitychange", onVisible);
  onVisible();
  // Cuộn xa khỏi đầu trang: cực quang (bản A) mờ đi và đứng yên.
  let far = false;
  let waiting = false;
  const check = () => {
    waiting = false;
    const now = window.scrollY > window.innerHeight * 0.9;
    if (now !== far) {
      far = now;
      root.classList.toggle("sang-xa", far);
    }
  };
  window.addEventListener("scroll", () => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(check);
  }, { passive: true });
  check();
}

// --- Hiện dần khi cuộn tới ---

const REVEAL = [
  "main > section:not(.tiles):not(.status-hub):not(.fresh):not(.hero):not(.board-section)",
  "main > h2",
  "main > ol",
  ".tiles > .tile",
  ".status-hub > .hub-card",
  ".fresh > .fresh-col",
  ".board-section > *",
  ".pt-noi-bat",
  ".pt-danh-sach > .pt-muc",
  ".pt-noi-dung > :is(h2, .bang-cuon, figure, blockquote)",
  ".now-list > .now-row",
  ".guest-grid > *",
  ".cv-section",
  ".stat-grid > div",
  ".wrap-grid > div",
  ".world-card",
  ".directory",
].join(",");

function setupReveal() {
  if (!("IntersectionObserver" in window)) return;
  const fold = window.innerHeight * 0.98;
  const chosen = new Set<Element>();
  const waiting: HTMLElement[] = [];
  document.querySelectorAll<HTMLElement>(REVEAL).forEach((element) => {
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (chosen.has(parent)) return;
    }
    chosen.add(element);
    if (element.getBoundingClientRect().top < fold) return;
    element.classList.add("sang-an");
    waiting.push(element);
  });
  if (!waiting.length) return;

  // Lề trên rất lớn: phần bị cuộn vượt qua (bấm End, bấm link #...) cũng tính là đã thấy, không bị kẹt ẩn.
  const observer = new IntersectionObserver((entries) => {
    let order = 0;
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const element = entry.target as HTMLElement;
      observer.unobserve(element);
      const delay = Math.min(order++, 6) * 70;
      element.style.transitionDelay = `${delay}ms`;
      element.classList.add("sang-hien");
      let finished = false;
      const finish = () => {
        if (finished) return;
        finished = true;
        element.classList.remove("sang-an", "sang-hien");
        element.style.removeProperty("transition-delay");
      };
      element.addEventListener("transitionend", (event) => {
        if (event.target === element && event.propertyName === "transform") finish();
      });
      window.setTimeout(finish, 1400 + delay);
    });
  }, { rootMargin: "100000px 0px -6% 0px" });
  waiting.forEach((element) => observer.observe(element));
}

// --- Số đếm dần khi cuộn tới ---

const COUNT = ".board-index-value, [data-hub-market], .stat-grid dd, .wrap-number";
const NUMBER = /^([^\d]*?)(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(.*)$/s;

function countUp(element: HTMLElement) {
  if (element.children.length) return;
  const text = element.textContent || "";
  const match = text.match(NUMBER);
  if (!match) return;
  const [, before, digits, after] = match;
  const decimals = digits.includes(",") ? digits.split(",")[1].length : 0;
  const value = Number(digits.replace(/\./g, "").replace(",", "."));
  if (!Number.isFinite(value) || (value < 10 && !decimals)) return;
  const format = new Intl.NumberFormat("vi-VN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    useGrouping: digits.includes("."),
  });
  // Chữ thật cho trình đọc màn hình, số chạy nằm ở bản sao aria-hidden (giống wow.ts).
  const real = document.createElement("span");
  real.className = "sr-only";
  real.textContent = text;
  const fake = document.createElement("span");
  fake.setAttribute("aria-hidden", "true");
  element.textContent = "";
  element.append(real, fake);
  const start = performance.now();
  const duration = 1100;
  const step = (now: number) => {
    // site.js thay số mới vào ô (bảng giá tự cập nhật): bản sao không còn trong ô thì thôi, giữ số mới.
    if (!element.contains(fake)) return;
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    fake.textContent = before + format.format(value * eased) + after;
    if (progress < 1) requestAnimationFrame(step);
    else element.textContent = text;
  };
  requestAnimationFrame(step);
}

function setupCounts() {
  if (!("IntersectionObserver" in window)) return;
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      observer.unobserve(entry.target);
      countUp(entry.target as HTMLElement);
    });
  }, { rootMargin: "0px 0px -10% 0px" });
  document.querySelectorAll<HTMLElement>(COUNT).forEach((element) => observer.observe(element));
}

// --- Hình SVG nhỏ trong các ô ở trang chủ (bản A và C; bản B chỉ giữ biểu đồ của ô Thị trường) ---

const ART: Record<string, string> = {
  market:
    '<path class="sang-art-vung" d="M4 74 L24 66 L44 70 L64 50 L84 56 L104 36 L124 42 L144 20 L156 24 L156 96 L4 96 Z"/>' +
    '<path class="sang-art-luoi" d="M4 96 H156 M4 72 H156 M4 48 H156 M4 24 H156"/>' +
    '<path class="sang-art-duong" pathLength="1" d="M4 74 L24 66 L44 70 L64 50 L84 56 L104 36 L124 42 L144 20 L156 24"/>' +
    '<circle class="sang-art-cham" cx="144" cy="20" r="4.5"/>',
  garden:
    '<path class="sang-art-duong" pathLength="1" d="M30 70 L72 32 L118 52 L140 22 M72 32 L84 80 L118 52 M30 70 L84 80"/>' +
    '<circle class="sang-art-khoi" cx="30" cy="70" r="7"/><circle class="sang-art-khoi" cx="72" cy="32" r="9"/>' +
    '<circle class="sang-art-khoi" cx="118" cy="52" r="7"/><circle class="sang-art-cham" cx="140" cy="22" r="5"/>' +
    '<circle class="sang-art-khoi" cx="84" cy="80" r="6"/>',
  cv:
    '<rect class="sang-art-khoi sang-art-sau" x="52" y="14" width="76" height="84" rx="8"/>' +
    '<rect class="sang-art-giay" x="34" y="6" width="76" height="88" rx="8"/>' +
    '<circle class="sang-art-cham" cx="52" cy="26" r="7"/>' +
    '<path class="sang-art-duong" pathLength="1" d="M66 23 H98 M66 31 H88 M46 48 H98 M46 58 H92 M46 68 H98 M46 78 H80"/>',
  library:
    '<rect class="sang-art-khoi" x="26" y="26" width="16" height="70" rx="3"/>' +
    '<rect class="sang-art-giay" x="46" y="16" width="20" height="80" rx="3"/>' +
    '<rect class="sang-art-khoi" x="70" y="34" width="14" height="62" rx="3"/>' +
    '<rect class="sang-art-cham sang-art-nghieng" x="90" y="22" width="18" height="74" rx="3"/>' +
    '<path class="sang-art-luoi" d="M14 96 H146"/>',
  meet:
    '<rect class="sang-art-giay" x="22" y="10" width="116" height="84" rx="10"/>' +
    '<path class="sang-art-luoi" d="M22 30 H138"/>' +
    '<g class="sang-art-o">' +
    [0, 1, 2, 3, 4].map((col) => [0, 1, 2].map((row) =>
      `<rect class="sang-art-khoi" x="${32 + col * 21}" y="${38 + row * 18}" width="14" height="11" rx="3"/>`).join("")).join("") +
    "</g>" +
    '<rect class="sang-art-cham" x="74" y="56" width="14" height="11" rx="3"/>',
  search:
    '<rect class="sang-art-giay" x="12" y="30" width="136" height="40" rx="20"/>' +
    '<circle class="sang-art-duong-tron" cx="36" cy="50" r="8"/><path class="sang-art-duong-tron" d="M42 56 L48 62"/>' +
    '<path class="sang-art-luoi" d="M60 50 H112"/>' +
    '<rect class="sang-art-cham sang-art-nhay" x="116" y="41" width="3" height="18" rx="1.5"/>',
};

function addTileArt() {
  document.querySelectorAll<HTMLElement>(".tile").forEach((tile) => {
    if (tile.querySelector(".sang-art")) return;
    const key = Array.from(tile.classList).find((name) => name.startsWith("tile-") && name !== "tile-wide")?.slice(5);
    const art = key && ART[key];
    if (!art) return;
    const holder = document.createElement("div");
    // Chuỗi SVG viết sẵn ở trên, không có dữ liệu từ khách hay máy chủ.
    holder.innerHTML = `<svg class="sang-art sang-art-${key}" viewBox="0 0 160 100" aria-hidden="true" focusable="false">${art}</svg>`;
    const svg = holder.firstElementChild;
    if (!svg) return;
    tile.classList.add("co-sang-art");
    tile.append(svg);
    offscreen?.observe(svg);
  });
}

// --- Bản B: dải giá VN30 chạy chậm dưới thanh menu ---

type View = { cells?: Record<string, string>; states?: Record<string, string>; codes?: string[] };

async function addTicker() {
  const path = window.location.pathname;
  if (path.startsWith("/admin") || path === "/en" || path.startsWith("/en/")) return;
  const header = document.querySelector(".site-header");
  if (!header || document.querySelector(".sang-ticker")) return;
  let view: View;
  try {
    const response = await fetch("/thi-truong.json", { headers: { Accept: "application/json" }, cache: "no-store" });
    if (!response.ok) return;
    view = await response.json();
  } catch {
    return;
  }
  const cells = view.cells || {};
  const states = view.states || {};
  const items: Array<[string, string, string, string]> = [];
  if (cells["i:value"]) items.push(["VN30", cells["i:value"], cells["i:change"] || "", states.i || "flat"]);
  (view.codes || []).forEach((code) => {
    const price = cells[`s:${code}:price`];
    if (price) items.push([code, price, cells[`s:${code}:percent`] || "", states[`s:${code}`] || "ref"]);
  });
  if (items.length < 3) return;

  const ticker = document.createElement("a");
  ticker.className = "sang-ticker";
  ticker.href = "/thi-truong";
  ticker.setAttribute("aria-label", "Bảng giá VN30. Bấm để xem bảng đầy đủ.");
  const label = document.createElement("span");
  label.className = "sang-ticker-nhan";
  label.setAttribute("aria-hidden", "true");
  const day = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", weekday: "long", day: "2-digit", month: "2-digit",
  }).format(new Date());
  label.textContent = day.charAt(0).toUpperCase() + day.slice(1);
  const frame = document.createElement("span");
  frame.className = "sang-ticker-khung";
  frame.setAttribute("aria-hidden", "true");
  const track = document.createElement("span");
  track.className = "sang-ticker-chay";
  // Hai bản nối đuôi nhau để dải chạy vòng không bị hở.
  for (let copy = 0; copy < 2; copy++) {
    items.forEach(([name, value, change, state]) => {
      const item = document.createElement("span");
      item.className = `sang-ticker-muc sang-gia-${state}`;
      const code = document.createElement("b");
      code.textContent = name;
      const number = document.createElement("span");
      number.textContent = value;
      const move = document.createElement("i");
      move.textContent = change;
      item.append(code, " ", number, " ", move);
      track.append(item);
    });
  }
  frame.append(track);
  ticker.append(label, frame);
  header.after(ticker);
  offscreen?.observe(ticker);
}

// --- Bản C: đốm sáng và viền sáng đi theo chuột trên thẻ, lưới chấm ở đầu trang sáng lên quanh chuột ---

const GLOW = [
  ".tile", ".hub-card", ".fresh-col", ".about", ".board-news", ".pt-noi-bat", ".pt-muc", ".now-row", ".gb-card",
  ".cv-section", ".pt-o-thi-truong", ".stat-grid > div",
].join(",");

function follow(element: HTMLElement, xName: string, yName: string) {
  let frame = 0;
  let x = 0;
  let y = 0;
  element.addEventListener("pointermove", (event) => {
    const rect = element.getBoundingClientRect();
    x = event.clientX - rect.left;
    y = event.clientY - rect.top;
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      element.style.setProperty(xName, `${x.toFixed(0)}px`);
      element.style.setProperty(yName, `${y.toFixed(0)}px`);
    });
  }, { passive: true });
}

function setupGlow() {
  document.querySelectorAll<HTMLElement>(GLOW).forEach((card) => {
    card.classList.add("sang-glow");
    follow(card, "--sx", "--sy");
  });
  const hero = document.querySelector<HTMLElement>(".hero");
  if (hero) {
    hero.classList.add("sang-hero-sang");
    follow(hero, "--hx", "--hy");
  }
}

// --- Khởi động, và chạy lại khi khách đổi giao diện hay bật tắt giảm chuyển động ---

function refresh() {
  const sang = activeSang();
  root.classList.toggle("sang-live", !!sang && !calm());
  if (!sang) return;
  once("art", addTileArt);
  if (sang === "b") once("ticker", () => void addTicker());
  if (calm()) return;
  once("idle", setupIdle);
  once("reveal", setupReveal);
  once("count", setupCounts);
  if (sang === "c" && finePointer) once("glow", setupGlow);
}

export function setupSang() {
  refresh();
  new MutationObserver(refresh).observe(root, {
    attributes: true,
    attributeFilter: ["data-theme", "data-sang", "data-dem", "data-motion", "class"],
  });
}
