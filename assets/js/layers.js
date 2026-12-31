/* Composites: a zoom from a wing to its fibers, and one fiber to pull on. */
import { GRID, breakCell } from "./cell.js";
import { NIGHT, SUN, TAU, calm, clamp, fit, gsap, mix, pause, ramp, sequence, ScrollTrigger } from "./kit.js";

const CARBON = "#17181c";
const PALE = "#d5d7de";

/* The zoom: every picture is drawn inside a small square of the one before, and
   the square grows until it fills the window. Units are half the long side. */

const SQUARE = 0.045; // half the square, when a picture first fills the window

function wing(context) {
  context.fillStyle = CARBON;
  context.fillRect(-1.2, -1.2, 2.4, 2.4);
  context.save();
  context.rotate(-0.2);
  context.beginPath();
  context.moveTo(-0.98, 0.32);
  context.bezierCurveTo(-0.6, 0.06, 0.3, -0.2, 0.94, -0.3);
  context.lineTo(1.0, -0.24);
  context.bezierCurveTo(0.96, -0.14, 0.9, -0.08, 0.84, -0.06);
  context.lineTo(0.05, 0.2);
  context.lineTo(-0.72, 0.52);
  context.closePath();
  context.fillStyle = PALE;
  context.fill();
  context.clip();
  context.strokeStyle = "#a9adb9";
  context.lineWidth = 0.004;
  for (let i = 0; i < 15; i += 1) {
    context.beginPath();
    context.moveTo(-0.9 + i * 0.13, -0.5);
    context.lineTo(-0.78 + i * 0.13, 0.6);
    context.stroke();
  }
  for (const lift of [0.045, 0.16]) {
    context.beginPath();
    context.moveTo(-0.9, 0.36 + lift);
    context.bezierCurveTo(-0.5, 0.1 + lift, 0.3, -0.16 + lift, 0.98, -0.26 + lift * 0.4);
    context.stroke();
  }
  context.restore();
}

function plies(context) {
  context.fillStyle = "#22242b";
  context.fillRect(-1.2, -1.2, 2.4, 2.4);
  const tones = ["#d5d7de", "#8f94a3", "#b9bdc9", "#747988"];
  const lines = ["#aeb2bf", "#70758a", "#9297a6", "#5a5f6e"];
  for (let i = 5; i >= -5; i -= 1) {
    const kind = ((i % 4) + 4) % 4;
    context.save();
    context.translate(0, i * 0.17);
    // One ply seen from above and in front, with its edge.
    context.transform(1, -0.16, 0.9, 0.5, 0, 0);
    context.beginPath();
    context.rect(-0.95, -0.42, 1.9, 0.84);
    context.fillStyle = tones[kind];
    context.fill();
    context.clip();
    context.rotate([0, Math.PI / 4, Math.PI / 2, -Math.PI / 4][kind]);
    context.strokeStyle = lines[kind];
    context.lineWidth = 0.009;
    context.beginPath();
    for (let k = -60; k <= 60; k += 1) {
      context.moveTo(-1.6, k * 0.028);
      context.lineTo(1.6, k * 0.028);
    }
    context.stroke();
    context.restore();
  }
}

const jitter = sequence(41);
const SPOTS = Array.from({ length: 15 * 15 }, (_, i) => [
  (i % 15) - 7, Math.floor(i / 15) - 7, 0.05 * (jitter() - 0.5), 0.05 * (jitter() - 0.5), jitter(),
]);
function fibers(context) {
  context.fillStyle = "#3a3d49";
  context.fillRect(-1.2, -1.2, 2.4, 2.4);
  const pitch = 0.18;
  for (const [i, j, dx, dy, tone] of SPOTS) {
    const middle = i === 0 && j === 0;
    context.fillStyle = tone > 0.5 ? PALE : "#c3c6d0";
    context.beginPath();
    context.arc(
      (i + (middle ? 0 : dx)) * pitch, (j + (middle ? 0 : dy)) * pitch,
      pitch * 0.4, 0, TAU,
    );
    context.fill();
  }
}

export function startZoom(section) {
  const canvas = section.querySelector("[data-zoom-canvas]");
  const names = [...section.querySelectorAll("[data-zoom-name]")];
  const scenes = [wing, plies, fibers];
  const state = { depth: 0 };
  const grow = Math.log(1 / SQUARE);

  const draw = ({ width, height, context }) => {
    if (!width) return;
    const half = Math.max(width, height) / 2;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    const first = Math.min(scenes.length - 1, Math.floor(state.depth));
    for (let i = first; i < Math.min(scenes.length, first + 2); i += 1) {
      const size = half * Math.exp((state.depth - i) * grow);
      context.save();
      context.translate(width / 2, height / 2);
      if (i > first) {
        // The square that marks where we go next, and what is inside it.
        const edge = Math.max(2.5, Math.min(9, size * 0.05));
        context.fillStyle = SUN;
        context.fillRect(-size - edge, -size - edge, 2 * (size + edge), 2 * (size + edge));
        context.beginPath();
        context.rect(-size, -size, 2 * size, 2 * size);
        context.clip();
      }
      context.scale(size, size);
      scenes[i](context);
      context.restore();
    }
    // The last square picks out one fiber.
    const mark = ramp(state.depth, 2.02, 2.16);
    if (mark > 0) {
      const size = half * Math.exp((state.depth - 2) * grow) * 0.09;
      context.strokeStyle = SUN;
      context.globalAlpha = mark;
      context.lineWidth = clamp(size * 0.09, 4, 12);
      context.strokeRect(width / 2 - size, height / 2 - size, 2 * size, 2 * size);
      context.globalAlpha = 1;
    }
  };
  const box = fit(canvas, draw);
  if (calm) return { state };

  const timeline = gsap.timeline({
    defaults: { ease: "none" },
    scrollTrigger: {
      trigger: section,
      start: "top top",
      end: "bottom bottom",
      scrub: 0.5,
    },
    onUpdate: () => draw(box),
  });
  timeline.to(state, { depth: 1, duration: 0.36, ease: "power1.inOut" }, 0.07);
  timeline.to(state, { depth: 2, duration: 0.33, ease: "power1.inOut" }, 0.47);
  timeline.to(state, { depth: 2.45, duration: 0.14, ease: "power1.inOut" }, 0.84);
  timeline.to({}, { duration: 0.02 }, 0.98);
  const spans = [[0, 0.3], [0.38, 0.68], [0.74, 1]];
  names.forEach((name, i) => {
    const [from, to] = spans[i];
    timeline.fromTo(
      name,
      { opacity: i ? 0 : 1, xPercent: i ? 20 : 0 },
      { opacity: 1, xPercent: 0, duration: 0.05, ease: "power2.out" },
      from,
    );
    if (to < 1) timeline.to(name, { opacity: 0, xPercent: -20, duration: 0.05, ease: "power2.in" }, to);
  });
  return { state };
}

/* One fiber, pulled ------------------------------------------------------------ */

export function startCell(section) {
  const slider = section.querySelector("[data-cell-slider]");
  const number = section.querySelector("[data-cell-stiffness]");
  const most = Number(slider.max);
  let seed = 17;
  let cell = null;
  let now = null;
  let touched = false;
  // Damage starts early and then slows, so give the start more of the slider.
  const pull = (value) => cell.last * (value / most) ** 1.9;

  const drawPicture = ({ width, height, context }) => {
    if (!width || !now) return;
    context.fillStyle = "#23252c";
    context.fillRect(0, 0, width, height);
    const pitch = width / GRID;
    for (let i = 0; i < GRID * GRID; i += 1) {
      const hurt = now.damage[i];
      context.fillStyle = cell.kind[i]
        ? PALE
        : hurt > 0.02
          ? gsap.utils.interpolate("#5a5640", SUN, clamp(hurt * 1.05, 0, 1))
          : "#3a3d49";
      context.fillRect((i % GRID) * pitch + 0.5, Math.floor(i / GRID) * pitch + 0.5, pitch - 1, pitch - 1);
    }
  };

  const drawCurve = ({ width, height, context }) => {
    if (!width || !now) return;
    context.clearRect(0, 0, width, height);
    const value = Number(slider.value);
    const x = (v) => 11 + (v / most) * (width - 22);
    const y = (left) => 11 + (1 - left) * (height - 22);
    const line = (to) => {
      context.beginPath();
      for (let v = 0; v <= to; v += 0.5) context.lineTo(x(v), y(cell.at(pull(v)).left));
      context.stroke();
    };
    context.lineJoin = "round";
    context.lineCap = "round";
    context.lineWidth = 7;
    context.strokeStyle = "#363945";
    line(most);
    context.strokeStyle = SUN;
    line(value);
    context.fillStyle = "#ffffff";
    context.beginPath();
    context.arc(x(value), y(now.left), 9, 0, TAU);
    context.fill();
  };

  const picture = fit(section.querySelector("[data-cell-canvas]"), drawPicture);
  const curve = fit(section.querySelector("[data-cell-curve]"), drawCurve);
  const show = () => {
    if (!cell) return;
    now = cell.at(pull(Number(slider.value)));
    number.textContent = `${Math.round(now.left * 100)}%`;
    slider.setAttribute("aria-valuetext", `${Math.round((slider.value / most) * 100)}%, stiffness left ${number.textContent}`);
    drawPicture(picture);
    drawCurve(curve);
  };
  /* Break a new cell, a few milliseconds at a time. The latest request wins. */
  let request = 0;
  const renew = async () => {
    request += 1;
    const mine = request;
    const work = breakCell(sequence(seed));
    for (;;) {
      const until = performance.now() + 7;
      let part = work.next();
      while (!part.done && performance.now() < until) part = work.next();
      if (part.done) {
        cell = part.value;
        show();
        return true;
      }
      await pause();
      if (mine !== request) return false;
    }
  };
  let ready = null;
  const first = () => (ready ??= renew());

  slider.value = calm ? most * 0.6 : 0;
  number.textContent = "100%";
  new IntersectionObserver(
    ([entry], observer) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      first();
    },
    { rootMargin: "150% 0px" },
  ).observe(section);
  section.querySelector("[data-cell-load]").hidden = false;
  const sweep = () => {
    const state = { value: 0 };
    return gsap.to(state, {
      value: most,
      duration: 3.6,
      ease: "sine.inOut",
      onUpdate() {
        if (touched) {
          this.kill();
          return;
        }
        slider.value = state.value;
        show();
      },
    });
  };
  slider.addEventListener("input", () => {
    touched = true;
    show();
  });
  section.querySelector("[data-cell-new]").addEventListener("click", async () => {
    seed += 14;
    ready = renew();
    const done = await ready;
    if (calm || !done) return;
    touched = false;
    sweep();
  });
  if (!calm) {
    ScrollTrigger.create({
      trigger: section.querySelector(".cell-flow"),
      start: "top 60%",
      once: true,
      onEnter: () => {
        first().then((done) => {
          if (done && !touched) sweep();
        });
      },
    });
  }
  return { get state() { return now && { left: now.left, damage: now.damage, kind: cell.kind }; } };
}
