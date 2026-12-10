// Hiệu ứng chuyển động cho hoangphucle.com, dựng từ AnimateUI (animate-ui.com) và Motion.
//
// Trang vẫn do Flask và Jinja vẽ sẵn. File này chỉ "gắn thêm" hiệu ứng vào vài chỗ nhỏ,
// nên không có JavaScript thì trang vẫn đủ chữ, đủ link.
// Người xem bật "giảm chuyển động" thì file này không làm gì cả.
//
// Sửa xong thì build lại: cd frontend && npm run build. Kết quả nằm ở static/anim.js.

import * as React from "react";
import { createRoot } from "react-dom/client";
import { animate } from "motion";
import { Highlight, HighlightItem } from "@animate-ui/react/primitives/effects/highlight";
import { CountingNumber } from "@animate-ui/react/primitives/texts/counting-number";
import { SlidingNumber } from "@animate-ui/react/primitives/texts/sliding-number";
import { ShimmeringText } from "@animate-ui/react/primitives/texts/shimmering";
import { setupWow } from "./wow";
import { sangOwns, setupSang } from "./motion/sang";
import { setupDem } from "./motion/dem";
import { setupBangChay } from "./bang-chay";

const TIME_ZONE = "Asia/Ho_Chi_Minh";
// Chế độ đọc (nút ở chân trang, hoặc lệnh reader) cũng tắt hết hiệu ứng.
const reduce =
  window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
  document.documentElement.classList.contains("reader") ||
  document.documentElement.dataset.motion === "reduce";

// Menu: một ô sáng trượt theo chuột từ mục này sang mục khác.
function setupNav() {
  const nav = document.querySelector<HTMLElement>(".site-nav");
  if (!nav) return;
  const links = Array.from(nav.querySelectorAll<HTMLAnchorElement>(":scope > a")).map((link, index) => ({
    key: String(index),
    href: link.getAttribute("href") || "#",
    label: link.textContent || "",
    current: link.getAttribute("aria-current") === "page",
  }));
  if (!links.length) return;

  nav.classList.add("site-nav-live");
  createRoot(nav).render(
    <Highlight
      controlledItems
      hover
      className="nav-glow"
      transition={{ type: "spring", stiffness: 420, damping: 36 }}
    >
      {links.map((link) => (
        // as="a": mỗi mục vẫn là một thẻ <a> nằm thẳng trong <nav>, nên CSS cho điện thoại giữ nguyên.
        <HighlightItem
          key={link.key}
          value={link.key}
          as="a"
          href={link.href}
          aria-current={link.current ? "page" : undefined}
        >
          <span className="nav-label">{link.label}</span>
        </HighlightItem>
      ))}
    </Highlight>,
  );
}

// Đồng hồ ở cuối trang: số giờ, số phút trượt lên khi đổi.
function vnTime() {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date());
  const pick = (type: string) => Number(parts.find((part) => part.type === type)?.value || 0);
  return { hour: pick("hour"), minute: pick("minute") };
}

function TwoDigits({ value }: { value: number }) {
  return (
    <span className="clock-digits">
      {value < 10 ? "0" : null}
      <SlidingNumber number={value} initiallyStable />
    </span>
  );
}

function Clock() {
  const [time, setTime] = React.useState(vnTime);
  React.useEffect(() => {
    const timer = window.setInterval(() => setTime(vnTime()), 5000);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <>
      TP.HCM <TwoDigits value={time.hour} />:<TwoDigits value={time.minute} />
    </>
  );
}

function setupClock() {
  const clock = document.querySelector<HTMLElement>("[data-clock]");
  if (!clock || !window.Intl) return;
  // site.js thấy dấu này thì để đồng hồ cho file này lo.
  clock.dataset.live = "1";
  clock.hidden = false;
  createRoot(clock).render(<Clock />);
}

// Số liệu đếm dần lên khi cuộn tới. Chỉ đếm số nguyên đầu tiên trong ô, phần chữ giữ nguyên.
// Không đặt lề âm cho inView: ô sát mép dưới màn hình sẽ đứng ở số 0 dù khách đang nhìn thấy nó.
function setupCounters() {
  document.querySelectorAll<HTMLElement>("[data-count]").forEach((cell) => {
    const text = cell.textContent || "";
    const match = text.match(/^(\D*?)(\d+)(.*)$/s);
    if (!match) return;
    const [, before, digits, after] = match;
    const number = Number(digits);
    if (!Number.isFinite(number) || number > 1e9) return;
    createRoot(cell).render(
      <>
        {before}
        <CountingNumber number={number} inView />
        {after}
      </>,
    );
  });
}

// Nhãn "đang phát" của Spotify: ánh sáng chạy qua từng chữ.
// site.js thay ô Đang nghe khi đổi bài, nên phải dừng hiệu ứng của nhãn cũ rồi gắn cho nhãn mới.
const liveRoots = new Map<HTMLElement, ReturnType<typeof createRoot>>();

function setupLiveTags() {
  liveRoots.forEach((root, tag) => {
    if (tag.isConnected) return;
    root.unmount();
    liveRoots.delete(tag);
  });
  document.querySelectorAll<HTMLElement>(".live-tag:not(.live-tag-past):not(.live-tag-miss)").forEach((tag) => {
    if (liveRoots.has(tag)) return;
    const text = (tag.textContent || "").trim();
    if (!text) return;
    const root = createRoot(tag);
    root.render(
      <ShimmeringText text={text} duration={1.4} color="var(--accent-deep)" shimmeringColor="var(--bright)" />,
    );
    liveRoots.set(tag, root);
  });
}

// Phần nằm dưới màn hình lúc mới mở trang thì hiện dần lên khi cuộn tới.
// Phần đã thấy sẵn thì để yên, để khỏi nháy.
const REVEAL = [
  // Các ô ở trang chủ có hiệu ứng riêng trong wow.ts.
  "main > section:not(.tiles)",
  "main > h2",
  ".fresh-col",
  ".entries > li",
  ".reading-list > li",
  ".stat-grid > div",
  ".now-list > .now-row",
  ".facts > li",
  ".uptime-grid",
  ".wrap-grid > div",
].join(",");

function setupReveal() {
  const fold = window.innerHeight;
  const seen = new Set<Element>();
  document.querySelectorAll<HTMLElement>(REVEAL).forEach((element) => {
    // Đã có cha đang chờ hiện thì thôi, để khỏi hai lớp mờ chồng nhau.
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (seen.has(parent)) return;
    }
    if (element.getBoundingClientRect().top < fold) return;
    seen.add(element);
    element.style.transform = "translateY(14px)";
  });

  if (!seen.size) return;

  const show = (element: HTMLElement) => {
    seen.delete(element);
    animate(
      element,
      { opacity: [0.65, 1], transform: ["translateY(14px)", "translateY(0px)"] },
      { type: "spring", stiffness: 260, damping: 30 },
    ).then(() => {
      element.style.removeProperty("opacity");
      element.style.removeProperty("transform");
    });
  };

  // Hiện mọi phần đã cuộn tới, kể cả phần bị cuộn vượt qua (bấm End, bấm link #...),
  // để không phần nào bị kẹt ở trạng thái mờ.
  let waiting = false;
  const check = () => {
    waiting = false;
    const line = window.innerHeight * 0.92;
    seen.forEach((element) => {
      if (element.getBoundingClientRect().top < line) show(element);
    });
    if (!seen.size) {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    }
  };
  const onScroll = () => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(check);
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll, { passive: true });
  check();
}

function run(step: () => void) {
  try {
    step();
  } catch (error) {
    // Một hiệu ứng hỏng thì các phần khác vẫn chạy, trang vẫn đọc được.
    console.warn("anim.js:", error);
  }
}

// Bảng giá chạy: số tự nhảy và nút ẩn chạy cả khi giảm chuyển động (CSS lo phần chạy hay đứng yên).
run(setupBangChay);

if (!reduce) {
  run(setupClock);
  run(setupNav);
  run(setupCounters);
  run(setupLiveTags);
  document.addEventListener("listening-changed", () => run(setupLiveTags));
  // Bản giao diện sáng thử nghiệm (data-sang) tự lo việc hiện dần. Không có data-sang thì như cũ.
  if (!sangOwns("reveal")) run(setupReveal);
  setupWow(run);
  document.documentElement.classList.add("anim-live");
}

// Ba bản giao diện sáng để chọn (frontend/src/motion/sang.ts). Không có data-sang trên thẻ html thì không làm gì.
run(setupSang);
// Nền tối Studio Đêm: bầu trời có sao, cực quang trôi (frontend/src/motion/dem.ts). Giảm chuyển động thì đứng yên.
run(setupDem);
