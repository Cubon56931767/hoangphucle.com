// Studio Đêm: lớp hiệu ứng riêng của nền tối hiện đại (data-dem trên thẻ html, không ở giao diện sáng, không ở chế độ đọc).
//
// - Bầu trời phía sau trang (.dem-troi, aria-hidden): ba mảng cực quang trôi chậm, lưới chấm mờ, một vệt sáng chiếu từ trên
//   xuống (đều là CSS ở styles/themes/dem-a.css), và bầu sao vẽ bằng canvas: sao lấp lánh, nhích nhẹ theo chuột,
//   thỉnh thoảng có sao băng. Cuộn xuống thì bầu trời dịu dần (biến --dem-cuon) để phần chữ dễ đọc.
// - Đã cuộn khỏi đầu trang: thẻ html có lớp dem-da-cuon, thanh menu sáng viền hơn.
// - Giảm chuyển động (máy hay nút trong Tuỳ chỉnh hiển thị): bầu trời đứng yên, sao vẽ một lần, không có sao băng.
// - Tab bị ẩn: vòng vẽ dừng hẳn. Đổi sang giao diện sáng hay Terminal: gỡ hết, không để lại gì.

const root = document.documentElement;
const reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

type Star = { x: number; y: number; r: number; a: number; speed: number; phase: number; depth: number; color: string };
type Meteor = { x: number; y: number; vx: number; vy: number; born: number; life: number };

const COLORS = ["255, 255, 255", "205, 202, 255", "170, 240, 252", "252, 214, 236"];

function active() {
  return !!root.dataset.dem && root.dataset.theme !== "light" && !root.classList.contains("reader");
}

function calm() {
  return reduceQuery.matches || root.dataset.motion === "reduce";
}

// Mức đã cuộn tính theo chiều cao màn hình, tối đa 1,5.
function scrolled() {
  return Math.min(window.scrollY / Math.max(window.innerHeight, 1), 1.5);
}

function buildSky() {
  const sky = document.createElement("div");
  sky.className = "dem-troi";
  sky.setAttribute("aria-hidden", "true");
  for (const name of ["dem-cq dem-cq-1", "dem-cq dem-cq-2", "dem-cq dem-cq-3", "dem-luoi", "dem-den"]) {
    const part = document.createElement("span");
    part.className = name;
    sky.append(part);
  }
  const canvas = document.createElement("canvas");
  canvas.className = "dem-sao";
  sky.append(canvas);
  document.body.prepend(sky);
  return { sky, canvas };
}

function startStars(canvas: HTMLCanvasElement, still: boolean) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return () => {};
  let width = 0;
  let height = 0;
  let stars: Star[] = [];
  let meteor: Meteor | null = null;
  let nextMeteor = performance.now() + 5000 + Math.random() * 7000;
  let frame = 0;
  let last = 0;
  let mouseX = 0;
  let mouseY = 0;
  let easeX = 0;
  let easeY = 0;

  function makeStars() {
    const count = Math.min(240, Math.round((width * height) / (finePointer ? 6500 : 10000)));
    stars = Array.from({ length: count }, () => ({
      x: Math.random(),
      // Dày ở phía trên, thưa dần xuống dưới.
      y: Math.pow(Math.random(), 1.7),
      r: 0.35 + Math.random() * Math.random() * 1.35,
      a: 0.3 + Math.random() * 0.65,
      speed: 0.5 + Math.random() * 1.8,
      phase: Math.random() * Math.PI * 2,
      depth: 0.2 + Math.random() * 0.8,
      color: COLORS[Math.random() < 0.8 ? 0 : 1 + Math.floor(Math.random() * 3)],
    }));
  }

  function resize() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx!.setTransform(ratio, 0, 0, ratio, 0, 0);
    makeStars();
    if (still) draw(0);
  }

  function drawMeteor(now: number) {
    if (!meteor && now > nextMeteor) {
      const fromRight = Math.random() < 0.7;
      meteor = {
        x: width * (fromRight ? 0.45 + Math.random() * 0.6 : Math.random() * 0.5),
        y: height * Math.random() * 0.3,
        vx: (fromRight ? -1 : 1) * (0.9 + Math.random() * 0.5),
        vy: 0.42 + Math.random() * 0.25,
        born: now,
        life: 900 + Math.random() * 500,
      };
    }
    if (!meteor) return;
    const age = (now - meteor.born) / meteor.life;
    if (age >= 1) {
      meteor = null;
      nextMeteor = now + 7000 + Math.random() * 11000;
      return;
    }
    const travel = (now - meteor.born) * 0.9;
    const headX = meteor.x + meteor.vx * travel;
    const headY = meteor.y + meteor.vy * travel;
    const tail = 140;
    const tailX = headX - meteor.vx * tail;
    const tailY = headY - meteor.vy * tail;
    const fade = Math.sin(age * Math.PI);
    const line = ctx!.createLinearGradient(headX, headY, tailX, tailY);
    line.addColorStop(0, `rgba(255, 255, 255, ${(0.95 * fade).toFixed(3)})`);
    line.addColorStop(0.3, `rgba(196, 190, 255, ${(0.45 * fade).toFixed(3)})`);
    line.addColorStop(1, "rgba(196, 190, 255, 0)");
    ctx!.strokeStyle = line;
    ctx!.lineWidth = 1.4;
    ctx!.lineCap = "round";
    ctx!.beginPath();
    ctx!.moveTo(headX, headY);
    ctx!.lineTo(tailX, tailY);
    ctx!.stroke();
  }

  function draw(now: number) {
    ctx!.clearRect(0, 0, width, height);
    const dim = 1 - Math.min(scrolled(), 1) * 0.55;
    easeX += (mouseX - easeX) * 0.05;
    easeY += (mouseY - easeY) * 0.05;
    const lift = window.scrollY * 0.03;
    for (const star of stars) {
      const twinkle = still ? 0.85 : 0.6 + 0.4 * Math.sin((now / 1000) * star.speed + star.phase);
      const alpha = star.a * twinkle * (1 - star.y * 0.7) * dim;
      if (alpha < 0.03) continue;
      const x = star.x * width + easeX * star.depth * 16;
      const y = star.y * height * 0.92 + easeY * star.depth * 10 - lift * star.depth;
      ctx!.fillStyle = `rgba(${star.color}, ${alpha.toFixed(3)})`;
      ctx!.beginPath();
      ctx!.arc(x, y, star.r, 0, Math.PI * 2);
      ctx!.fill();
      // Vài ngôi sao to có quầng mờ.
      if (star.r > 1.25) {
        ctx!.fillStyle = `rgba(${star.color}, ${(alpha * 0.18).toFixed(3)})`;
        ctx!.beginPath();
        ctx!.arc(x, y, star.r * 3.2, 0, Math.PI * 2);
        ctx!.fill();
      }
    }
    if (!still) drawMeteor(now);
  }

  function loop(now: number) {
    frame = requestAnimationFrame(loop);
    // 30 hình mỗi giây là đủ mượt cho sao, đỡ tốn pin.
    if (now - last < 33) return;
    last = now;
    draw(now);
  }

  function onPointer(event: PointerEvent) {
    mouseX = event.clientX / Math.max(width, 1) - 0.5;
    mouseY = event.clientY / Math.max(height, 1) - 0.5;
  }

  function onVisibility() {
    cancelAnimationFrame(frame);
    if (!document.hidden) frame = requestAnimationFrame(loop);
  }

  function onScroll() {
    if (still) draw(0);
  }

  resize();
  window.addEventListener("resize", resize, { passive: true });
  if (still) {
    window.addEventListener("scroll", onScroll, { passive: true });
  } else {
    if (finePointer) window.addEventListener("pointermove", onPointer, { passive: true });
    document.addEventListener("visibilitychange", onVisibility);
    frame = requestAnimationFrame(loop);
  }
  return () => {
    cancelAnimationFrame(frame);
    window.removeEventListener("resize", resize);
    window.removeEventListener("scroll", onScroll);
    window.removeEventListener("pointermove", onPointer);
    document.removeEventListener("visibilitychange", onVisibility);
  };
}

let state = "";
let sky: HTMLElement | null = null;
let stopStars: (() => void) | null = null;
let waiting = false;

function onScroll() {
  if (waiting) return;
  waiting = true;
  requestAnimationFrame(() => {
    waiting = false;
    if (sky) sky.style.setProperty("--dem-cuon", scrolled().toFixed(3));
    root.classList.toggle("dem-da-cuon", window.scrollY > 24);
  });
}

function teardown() {
  stopStars?.();
  stopStars = null;
  sky?.remove();
  sky = null;
  window.removeEventListener("scroll", onScroll);
  root.classList.remove("dem-co-troi", "dem-da-cuon");
}

function refresh() {
  const next = !active() ? "tat" : calm() ? "yen" : "dong";
  if (next === state) return;
  state = next;
  teardown();
  if (next === "tat") return;
  const built = buildSky();
  sky = built.sky;
  stopStars = startStars(built.canvas, next === "yen");
  root.classList.add("dem-co-troi");
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
}

export function setupDem() {
  refresh();
  new MutationObserver(refresh).observe(root, {
    attributes: true,
    attributeFilter: ["data-theme", "data-dem", "data-motion", "class"],
  });
  reduceQuery.addEventListener?.("change", refresh);
}
