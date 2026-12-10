// Hiệu ứng "wow" cho hoangphucle.com. Chỉ chạy khi người xem không bật giảm chuyển động hay chế độ đọc
// (main.tsx kiểm tra trước khi gọi). Không có file này thì trang vẫn đầy đủ chữ và link.
//
// - Chữ giải mã kiểu Matrix (giao diện tối) hoặc chữ hiện dần có nhoè (giao diện sáng).
// - Ô ở trang chủ bay lên, phóng to dần khi cuộn tới; nghiêng theo chuột, có đốm sáng theo chuột.
// - Nút bị "hút" nhẹ về phía chuột. Quầng sáng đi theo chuột ở nền trang.
// - Thanh tiến độ đọc ở mép trên. Cửa sổ dòng lệnh "khởi động" từng dòng. Gạch dưới tiêu đề tự vẽ.
//
// Mọi chữ thật vẫn nằm trong trang cho trình đọc màn hình. Phần chữ nhảy múa chỉ là bản sao aria-hidden.

import { animate, scroll } from "motion";
import { sangOwns } from "./motion/sang";

// Giao diện sáng Studio và nền tối Studio Đêm dùng chung hiệu ứng chữ hiện dần; nền Terminal dùng chữ nhảy.
const light = () => document.documentElement.dataset.theme === "light" || !!document.documentElement.dataset.dem;
const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
const GLYPHS = "01<>/\\|{}[]#$%&*+=?!~^ABCDEFXZ";

// --- Chữ: giải mã (tối) hoặc hiện dần (sáng) ---

function shadowCopy(element: HTMLElement) {
  // Giữ chữ thật cho trình đọc màn hình, vẽ hiệu ứng trên một bản sao bị ẩn khỏi trình đọc.
  if (element.dataset.wow) return null;
  element.dataset.wow = "1";
  const text = element.textContent || "";
  if (!text.trim() || element.children.length) return null;
  const real = document.createElement("span");
  real.className = "sr-only";
  real.textContent = text;
  const fake = document.createElement("span");
  fake.setAttribute("aria-hidden", "true");
  element.textContent = "";
  element.append(real, fake);
  return { text, real, fake };
}

function restore(element: HTMLElement, text: string) {
  element.textContent = text;
}

export function scramble(element: HTMLElement, duration = 900) {
  const copy = shadowCopy(element);
  if (!copy) return;
  const { text, fake } = copy;
  const start = performance.now();
  const step = (now: number) => {
    const progress = Math.min(1, (now - start) / duration);
    // Chữ được "giải" dần từ trái sang phải; phần chưa giải là ký tự ngẫu nhiên.
    const solved = Math.floor(progress * text.length);
    let out = text.slice(0, solved);
    for (let i = solved; i < text.length; i++) {
      out += text[i] === " " ? " " : GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
    }
    fake.textContent = out;
    if (progress < 1) requestAnimationFrame(step);
    else restore(element, text);
  };
  requestAnimationFrame(step);
}

export function riseWords(element: HTMLElement, delay = 0) {
  const copy = shadowCopy(element);
  if (!copy) return;
  const { text, fake } = copy;
  const words = text.split(/(\s+)/);
  const spans: HTMLElement[] = [];
  words.forEach((word) => {
    if (/^\s+$/.test(word)) {
      fake.append(word);
      return;
    }
    const span = document.createElement("span");
    span.className = "wow-word";
    span.textContent = word;
    span.style.opacity = "0";
    fake.append(span);
    spans.push(span);
  });
  const animations = spans.map((span, index) =>
    animate(
      span,
      { opacity: [0, 1], transform: ["translateY(0.45em)", "translateY(0)"], filter: ["blur(8px)", "blur(0px)"] },
      { duration: 0.7, delay: delay + index * 0.06, ease: [0.22, 1, 0.36, 1] },
    ),
  );
  Promise.all(animations).then(() => restore(element, text));
}

function textEffect(element: HTMLElement, delay = 0) {
  if (light()) riseWords(element, delay);
  else window.setTimeout(() => scramble(element), delay * 1000);
}

function setupHeadlines() {
  // Trang chủ: câu giới thiệu. Trang khác: tiêu đề lớn của trang.
  document.querySelectorAll<HTMLElement>(".tagline, main h1:not(.banner)").forEach((element, index) => {
    textEffect(element, 0.15 + index * 0.1);
  });
  // Giao diện sáng: tên lớn ở trang chủ cũng hiện dần.
  const name = document.querySelector<HTMLElement>(".banner .sr-only");
  if (name && light()) {
    animate(name, { opacity: [0, 1], transform: ["translateY(24px) scale(0.98)", "none"], filter: ["blur(12px)", "blur(0px)"] },
      { duration: 1.1, ease: [0.22, 1, 0.36, 1] });
  }
}

// --- Ô ở trang chủ: bay lên khi cuộn tới, nghiêng và có đốm sáng theo chuột ---

function whenVisible(elements: HTMLElement[], callback: (element: HTMLElement, index: number) => void) {
  // Hiện cả phần bị cuộn vượt qua (bấm End), để không ô nào kẹt ở trạng thái ẩn.
  const waiting = new Set(elements);
  let order = 0;
  const check = () => {
    const line = window.innerHeight * 0.9;
    waiting.forEach((element) => {
      if (element.getBoundingClientRect().top < line) {
        waiting.delete(element);
        callback(element, order++);
      }
    });
    if (!waiting.size) window.removeEventListener("scroll", onScroll);
  };
  let pending = false;
  const onScroll = () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      check();
    });
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  check();
}

function setupTiles(skip: Skip) {
  const tiles = Array.from(document.querySelectorAll<HTMLElement>(".tile"));
  if (!tiles.length) return;
  const fold = window.innerHeight;
  // Bản giao diện sáng thử nghiệm tự lo việc ô hiện dần (motion/sang.ts), ở đây chỉ còn hiệu ứng chữ.
  const below = skip("reveal") ? [] : tiles.filter((tile) => tile.getBoundingClientRect().top >= fold);
  below.forEach((tile) => {
    tile.style.transform = "translateY(28px) scale(0.97)";
  });
  let lastShown = 0;
  whenVisible(below, (tile) => {
    // Nhiều ô cùng vào màn hình thì nối đuôi nhau một chút.
    const now = performance.now();
    const delay = Math.max(0, lastShown + 90 - now) / 1000;
    lastShown = now + delay * 1000;
    animate(tile, { opacity: [0.68, 1], transform: ["translateY(28px) scale(0.97)", "translateY(0px) scale(1)"] },
      { type: "spring", stiffness: 140, damping: 22, delay }).then(() => {
      tile.style.removeProperty("opacity");
      tile.style.removeProperty("transform");
      tile.style.removeProperty("filter");
    });
    const title = tile.querySelector<HTMLElement>(".tile-title");
    if (title) textEffect(title, delay + 0.15);
  });
  // Ô đã thấy sẵn lúc mở trang: chữ tiêu đề vẫn chạy hiệu ứng.
  tiles.filter((tile) => !below.includes(tile)).forEach((tile, index) => {
    const title = tile.querySelector<HTMLElement>(".tile-title");
    if (title) textEffect(title, 0.4 + index * 0.12);
  });
}

function setupSpotlight(skip: Skip) {
  if (!finePointer) return;
  document.querySelectorAll<HTMLElement>(".tile, .hub-card, .admin-card, .stat-grid > div, .now-row").forEach((card) => {
    card.classList.add("wow-spot");
    const tilt = card.classList.contains("tile") && !skip("tilt");
    card.addEventListener("pointermove", (event) => {
      const rect = card.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width;
      const y = (event.clientY - rect.top) / rect.height;
      card.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
      card.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
      if (tilt) {
        card.style.transform = `perspective(900px) rotateX(${((0.5 - y) * 6).toFixed(2)}deg) rotateY(${((x - 0.5) * 8).toFixed(2)}deg) translateY(-2px)`;
      }
    });
    card.addEventListener("pointerleave", () => {
      card.style.removeProperty("--mx");
      card.style.removeProperty("--my");
      if (tilt) animate(card, { transform: "perspective(900px) rotateX(0deg) rotateY(0deg) translateY(0px)" },
        { type: "spring", stiffness: 200, damping: 18 });
    });
  });
}

// --- Nút bị "hút" về phía chuột ---

function setupMagnetic() {
  if (!finePointer) return;
  document.querySelectorAll<HTMLElement>(".btn, .theme-toggle, .corner-contact summary").forEach((button) => {
    button.addEventListener("pointermove", (event) => {
      const rect = button.getBoundingClientRect();
      const dx = event.clientX - (rect.left + rect.width / 2);
      const dy = event.clientY - (rect.top + rect.height / 2);
      button.style.transform = `translate(${(dx * 0.18).toFixed(1)}px, ${(dy * 0.28).toFixed(1)}px)`;
    });
    button.addEventListener("pointerleave", () => {
      animate(button, { transform: "translate(0px, 0px)" }, { type: "spring", stiffness: 300, damping: 14 });
    });
  });
}

// --- Quầng sáng đi theo chuột ở nền trang ---

function setupAura() {
  if (!finePointer) return;
  const aura = document.createElement("div");
  aura.className = "wow-aura";
  aura.setAttribute("aria-hidden", "true");
  document.body.prepend(aura);
  let x = window.innerWidth / 2;
  let y = window.innerHeight / 3;
  let tx = x;
  let ty = y;
  let running = false;
  const tick = () => {
    // Đuổi theo chuột chậm hơn một chút, nhìn mềm như có quán tính.
    x += (tx - x) * 0.12;
    y += (ty - y) * 0.12;
    aura.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    if (Math.abs(tx - x) + Math.abs(ty - y) > 0.5) requestAnimationFrame(tick);
    else running = false;
  };
  window.addEventListener("pointermove", (event) => {
    tx = event.clientX;
    ty = event.clientY;
    aura.classList.add("is-on");
    if (!running) {
      running = true;
      requestAnimationFrame(tick);
    }
  }, { passive: true });
  document.addEventListener("pointerleave", () => aura.classList.remove("is-on"));
}

// --- Thanh tiến độ đọc ở mép trên ---

function setupProgress() {
  if (document.documentElement.scrollHeight < window.innerHeight * 1.8) return;
  const bar = document.createElement("div");
  bar.className = "wow-progress";
  bar.setAttribute("aria-hidden", "true");
  document.body.append(bar);
  scroll(animate(bar, { transform: ["scaleX(0)", "scaleX(1)"] }, { ease: "linear" }));
}

// --- Cửa sổ dòng lệnh "khởi động" từng dòng ---

function setupTerminalBoot() {
  const lines = Array.from(document.querySelectorAll<HTMLElement>("[data-shell-log] > *"));
  lines.forEach((line, index) => {
    animate(line, { opacity: [0, 1], transform: ["translateX(-6px)", "translateX(0)"] },
      { duration: 0.35, delay: 0.55 + index * 0.18, ease: "easeOut" });
  });
  const chips = Array.from(document.querySelectorAll<HTMLElement>("[data-shell-chips] button"));
  chips.forEach((chip, index) => {
    animate(chip, { opacity: [0, 1], transform: ["translateY(6px)", "translateY(0)"] },
      { duration: 0.3, delay: 0.9 + lines.length * 0.18 + index * 0.06 });
  });
}

// --- Gạch dưới tiêu đề tự vẽ khi cuộn tới ---

function setupHeadingLines() {
  const headings = Array.from(document.querySelectorAll<HTMLElement>("main h2:not(.tile-title)"));
  headings.forEach((heading) => heading.classList.add("wow-line"));
  whenVisible(headings, (heading) => window.setTimeout(() => heading.classList.add("is-drawn"), 120));
}

// Bản giao diện sáng thử nghiệm (data-sang, xem motion/sang.ts) có thể tắt vài hiệu ứng ở đây.
// Không có data-sang thì sangOwns luôn trả false, mọi hiệu ứng chạy như cũ.
type Skip = (effect: string) => boolean;

export function setupWow(run: (step: () => void) => void, skip: Skip = sangOwns) {
  run(setupHeadlines);
  run(() => setupTiles(skip));
  run(() => setupSpotlight(skip));
  if (!skip("magnetic")) run(setupMagnetic);
  if (!skip("aura")) run(setupAura);
  run(setupProgress);
  run(setupTerminalBoot);
  run(setupHeadingLines);
  document.documentElement.classList.add("wow-live");
}
