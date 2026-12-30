/* Research page: the topic filter and one small drawing per research area.
   Everything on the page is readable without this file. */
import { DotRenderer, UNIT, WaveField, mixColor, readColor } from "./field.js";

const root = document.documentElement;
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

/* Topic filter ------------------------------------------------------------- */

function startTopics(bar) {
  const buttons = [...bar.querySelectorAll("[data-topic]")];
  const status = bar.querySelector("[data-topics-status]");
  const entries = [...document.querySelectorAll("[data-tags]")];
  const sections = [...document.querySelectorAll("[data-topic-section]")];
  const unfiltered = [...document.querySelectorAll("[data-unfiltered]")];
  const names = new Set(buttons.map((button) => button.dataset.topic));
  let chosen = null;

  const apply = () => {
    let shown = 0;
    for (const entry of entries) {
      const match = !chosen || entry.dataset.tags.split("|").includes(chosen);
      entry.hidden = !match;
      shown += match;
      // An entry that was waiting below the fold may now be on screen.
      entry.classList.remove("reveal", "is-shown");
    }
    for (const section of sections) {
      section.hidden = !section.querySelector("[data-tags]:not([hidden])");
    }
    for (const section of unfiltered) section.hidden = Boolean(chosen);
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.topic === chosen));
    }
    for (const tag of document.querySelectorAll(".tag")) {
      tag.classList.toggle("is-chosen", tag.textContent === chosen);
    }
    status.textContent = chosen
      ? `Showing ${shown} entries about ${chosen}. Select it again to show everything.`
      : "";
  };

  const choose = (topic) => {
    chosen = topic === chosen ? null : topic;
    apply();
    if (calm) return;
    for (const entry of entries) {
      if (entry.hidden) continue;
      entry.animate(
        [{ opacity: 0.2, transform: "translateY(0.5rem)" }, { opacity: 1, transform: "none" }],
        { duration: 280, easing: "ease-out" },
      );
    }
  };

  for (const button of buttons) {
    button.addEventListener("click", () => choose(button.dataset.topic));
  }

  // Tags that lead somewhere become buttons; the rest stay as labels.
  for (const label of document.querySelectorAll("[data-tags] .tag")) {
    if (!names.has(label.textContent)) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "tag";
    button.textContent = label.textContent;
    button.addEventListener("click", () => {
      choose(label.textContent);
      bar.scrollIntoView({ block: "nearest" });
    });
    label.replaceWith(Object.assign(document.createElement("li"), { className: "tag-item" }));
    document.querySelector(".tag-item:empty").append(button);
  }
  bar.hidden = false;
}

/* Drawings ----------------------------------------------------------------- */

const TAU = Math.PI * 2;
const ease = (t) => t * t * (3 - 2 * t);

/* A repeatable random sequence, so every visit draws the same picture. */
const sequence = (seed) => () => {
  seed = (seed * 16807) % 2147483647;
  return seed / 2147483647;
};

const line = (context, points) => {
  context.beginPath();
  points.forEach(([x, y], index) => (index ? context.lineTo(x, y) : context.moveTo(x, y)));
  context.stroke();
};

const disc = (context, x, y, r) => {
  context.beginPath();
  context.arc(x, y, r, 0, TAU);
  context.fill();
};

const figures = {
  /* The start of training: seven notes go round the delay line, and each output
     comes back ten steps later as an input. */
  narx: (canvas) => {
    const notes = [0, 0, 4, 4, 5, 5, 4, null, null, null];
    return plane(canvas, 0, 9, (context, width, height, t, css) => {
      const [x0, x1, y0, y1] = [width * 0.06, width * 0.94, height * 0.24, height * 0.76];
      const r = (y1 - y0) / 2;
      const straight = x1 - x0 - 2 * r;
      const around = 2 * straight + TAU * r;
      // A point at a fraction of the loop, starting where the output leaves.
      const place = (part) => {
        let s = (((part % 1) + 1) % 1) * around;
        if (s < straight) return [x1 - r - s, y1, 0, 1];
        s -= straight;
        if (s < Math.PI * r) {
          const angle = Math.PI / 2 + s / r;
          return [x0 + r + r * Math.cos(angle), y0 + r + r * Math.sin(angle), Math.cos(angle), Math.sin(angle)];
        }
        s -= Math.PI * r;
        if (s < straight) return [x0 + r + s, y0, 0, -1];
        const angle = -Math.PI / 2 + (s - straight) / r;
        return [x1 - r + r * Math.cos(angle), y0 + r + r * Math.sin(angle), Math.cos(angle), Math.sin(angle)];
      };
      context.strokeStyle = css.line;
      context.lineWidth = 1.5;
      context.beginPath();
      context.roundRect(x0, y0, x1 - x0, y1 - y0, r);
      context.stroke();
      // Ten taps, each one step further back.
      for (let d = 0; d < notes.length; d += 1) {
        const [x, y, nx, ny] = place((d + 0.5) / notes.length);
        line(context, [[x - nx * 7, y - ny * 7], [x + nx * 7, y + ny * 7]]);
      }
      const step = t * notes.length;
      const shift = Math.floor(step) + ease(Math.min(1, (step % 1) * 1.6));
      notes.forEach((note, i) => {
        const [x, y] = place((shift - i - 0.5) / notes.length);
        if (note === null) {
          context.fillStyle = css.surface;
          disc(context, x, y, 4);
          context.stroke();
          return;
        }
        context.fillStyle = css.accent;
        disc(context, x, y, 6 + note * 1.3);
      });
    });
  },

  /* A pulse spreads, then retraces itself: the same engine as the home page. */
  reversible(canvas) {
    const STEPS = 150;
    let field;
    let renderer;
    return {
      still: 0.3,
      seconds: 7,
      size(width, height) {
        const cols = Math.round(width / 5);
        const rows = Math.round((height / width) * cols);
        field = new WaveField(cols, rows);
        const drop = new Int32Array(cols * rows);
        for (let i = 0; i < drop.length; i += 1) {
          const r = Math.hypot((i % cols) - cols * 0.34, Math.floor(i / cols) - rows * 0.5);
          drop[i] = Math.round(UNIT * 2.6 * Math.exp(-(r * r) / 7));
        }
        field.load(drop);
        renderer ??= new DotRenderer(canvas, cols, rows, { latticeAlpha: 0.4 });
        renderer.reshape(cols, rows);
        renderer.resize(width, height);
      },
      draw(t, colors) {
        const forward = t < 0.5;
        field.seek(Math.round(STEPS * ease(forward ? t * 2 : 2 - t * 2)));
        const crest = forward ? colors.accent : colors.rewind;
        renderer.draw(field.now, UNIT * 0.62, {
          crest,
          trough: mixColor(crest, colors.tint, 0.5),
          lattice: colors.faint,
        });
      },
    };
  },

  /* A window reads a fibre microstructure; a network traces its response. */
  surrogate: (canvas) => {
    const fibres = [];
    const random = sequence(11);
    for (let tries = 0; tries < 4000 && fibres.length < 46; tries += 1) {
      const [x, y] = [random(), random()];
      if (fibres.every((f) => Math.hypot(f[0] - x, f[1] - y) > 0.128)) fibres.push([x, y]);
    }
    // Stiff at first, then progressively softer as damage grows.
    const response = (s) => 1.32 * s * Math.exp(-((s / 0.62) ** 2.6)) + 0.14 * s;
    return plane(canvas, 0.62, 7, (context, width, height, t, css) => {
      const pad = 18;
      const side = height - pad * 2;
      context.save();
      context.beginPath();
      context.rect(pad, pad, side, side);
      context.clip();
      context.fillStyle = css.wash;
      context.fillRect(pad, pad, side, side);
      context.fillStyle = css.soft;
      for (const [x, y] of fibres) disc(context, pad + x * side, pad + y * side, side * 0.05);
      context.restore();

      const cells = 5;
      const at = Math.min(cells * cells - 1, Math.floor(t * cells * cells));
      const window_ = side / cells;
      context.fillStyle = css.accentClear;
      context.strokeStyle = css.accent;
      context.lineWidth = 2;
      const [wx, wy] = [pad + (at % cells) * window_, pad + Math.floor(at / cells) * window_];
      context.fillRect(wx, wy, window_, window_);
      context.strokeRect(wx, wy, window_, window_);

      const [x0, x1, y0, y1] = [pad + side + 34, width - pad, height - pad, pad];
      const place = (s) => [x0 + s * (x1 - x0), y0 - (response(s) / 0.62) * (y0 - y1)];
      context.strokeStyle = css.line;
      context.lineWidth = 1.5;
      line(context, [[x0, y1], [x0, y0], [x1, y0]]);
      context.strokeStyle = css.soft;
      line(context, Array.from({ length: 60 }, (_, i) => place(i / 59)));
      context.fillStyle = css.accent;
      const shown = Math.floor(t * 17);
      for (let i = 0; i <= shown && i <= 16; i += 1) disc(context, ...place(i / 16), 3.4);
    });
  },

  /* Descent across a valley. Arrows are gradients from the backward pass. */
  adjoint: (canvas) => {
    const slope = ([x, y]) => [2 * 0.16 * x + 0.1 * y, 2 * 0.95 * y + 0.1 * x];
    const path = [[-3.4, 0.72]];
    for (let i = 0; i < 26; i += 1) {
      const [x, y] = path[i];
      const [gx, gy] = slope([x, y]);
      path.push([x - 0.74 * gx, y - 0.74 * gy]);
    }
    return plane(canvas, 0.7, 7, (context, width, height, t, css) => {
      const unit = height / 3.1;
      const place = ([x, y]) => [width * 0.6 + x * unit * (width / height / 3.1), height / 2 + y * unit];
      const stretch = unit * (width / height / 3.1);
      context.lineWidth = 1.2;
      for (let ring = 1; ring < 9; ring += 1) {
        context.strokeStyle = css.line;
        const level = 0.045 * ring * ring;
        line(context, Array.from({ length: 73 }, (_, i) => {
          const angle = (i / 72) * TAU;
          const [c, s] = [Math.cos(angle), Math.sin(angle)];
          const r = Math.sqrt(level / (0.16 * c * c + 0.95 * s * s + 0.1 * c * s));
          return [width * 0.6 + r * c * stretch, height / 2 + r * s * unit];
        }));
      }
      const reach = t * (path.length - 1);
      const last = Math.floor(reach);
      const points = path.slice(0, last + 1);
      if (last < path.length - 1) {
        const f = ease(reach - last);
        points.push(path[last].map((value, k) => value + (path[last + 1][k] - value) * f));
      }
      context.strokeStyle = css.accent;
      context.lineWidth = 2;
      context.lineJoin = "round";
      line(context, points.map(place));
      context.strokeStyle = css.rewind;
      for (const point of path.slice(0, last + 1)) {
        const [gx, gy] = slope(point);
        const [x, y] = place(point);
        line(context, [[x, y], [x + gx * stretch * 0.24, y + gy * unit * 0.24]]);
      }
      context.fillStyle = css.accent;
      for (const point of path.slice(0, last + 1)) disc(context, ...place(point), 3);
      disc(context, ...place(points[points.length - 1]), 5);
    });
  },

  /* A bridge deck vibrating, with sensor points and a damage index below. */
  monitoring: (canvas) => {
    const sensors = 15;
    const damaged = 9;
    return plane(canvas, 0.13, 8, (context, width, height, t, css) => {
      const [x0, x1, deck] = [34, width - 34, height * 0.4];
      const shape = (s) => {
        const phase = t * TAU;
        return (
          Math.sin(Math.PI * s) * Math.sin(phase * 3) * 0.62 +
          Math.sin(2 * Math.PI * s) * Math.sin(phase * 7) * 0.42 +
          Math.sin(3 * Math.PI * s) * Math.sin(phase * 12) * 0.16
        );
      };
      const place = (s) => [x0 + s * (x1 - x0), deck + shape(s) * height * 0.2];
      context.strokeStyle = css.line;
      context.lineWidth = 1.5;
      context.setLineDash([4, 5]);
      line(context, [[x0, deck], [x1, deck]]);
      context.setLineDash([]);
      context.fillStyle = css.soft;
      for (const x of [x0, x1]) {
        context.beginPath();
        context.moveTo(x, deck + 3);
        context.lineTo(x - 8, deck + 17);
        context.lineTo(x + 8, deck + 17);
        context.fill();
      }
      context.strokeStyle = css.accent;
      context.lineWidth = 3;
      line(context, Array.from({ length: 80 }, (_, i) => place(i / 79)));

      const base = height - 16;
      for (let i = 0; i < sensors; i += 1) {
        const s = (i + 1) / (sensors + 1);
        const [x, y] = place(s);
        const index = 0.16 + 0.84 * Math.exp(-((i - damaged) ** 2) / 1.1);
        const known = 0.12 + 0.88 * Math.min(1, 0.45 + t * 1.6);
        const tall = height * 0.27 * (i === damaged ? index * known : Math.min(index, 0.5) * known);
        context.fillStyle = i === damaged ? css.info : css.line;
        context.fillRect(x - 4, base - tall, 8, tall);
        context.fillStyle = i === damaged ? css.info : css.surface;
        context.strokeStyle = i === damaged ? css.info : css.accent;
        context.lineWidth = 2;
        disc(context, x, y, i === damaged ? 5.5 : 3.6);
        context.stroke();
      }
    });
  },
};

/* Shared set-up for the drawings made with plain canvas lines. */
function plane(canvas, still, seconds, paint) {
  const context = canvas.getContext("2d");
  let box;
  return {
    still,
    seconds,
    size(width, height) {
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      box = { width, height, ratio };
    },
    draw(t, colors) {
      const css = Object.fromEntries(
        Object.entries(colors).map(([name, value]) => [name, `rgb(${value.map(Math.round).join(" ")})`]),
      );
      css.line = `rgb(${colors.faint.join(" ")} / 0.45)`;
      css.accentClear = `rgb(${colors.accent.join(" ")} / 0.22)`;
      css.soft = `rgb(${mixColor(colors.faint, colors.tint, 0.35).map(Math.round).join(" ")})`;
      context.setTransform(box.ratio, 0, 0, box.ratio, 0, 0);
      context.clearRect(0, 0, box.width, box.height);
      paint(context, box.width, box.height, t, css);
    },
  };
}

function startFigure(canvas) {
  const make = figures[canvas.dataset.figure];
  if (!make) return;
  canvas.classList.add("is-live");
  const figure = make(canvas);
  let colors;
  let clock = figure.still;
  let running = false;
  let left = 0;
  let previous = 0;

  const paint = () => figure.draw(clock % 1, colors);
  const recolor = () => {
    colors = Object.fromEntries(
      Object.entries({
        accent: "--accent",
        rewind: "--rewind",
        faint: "--ink-faint",
        tint: "--tint",
        surface: "--surface",
        wash: "--accent-wash",
        info: "--info",
      }).map(([name, property]) => [name, readColor(canvas.parentElement, property)]),
    );
  };

  const frame = (now) => {
    const delta = Math.min(now - previous, 50) / 1000 / figure.seconds;
    previous = now;
    clock += delta;
    left -= delta;
    if (left <= 0) {
      clock = figure.still;
      running = false;
    }
    paint();
    if (running) requestAnimationFrame(frame);
  };
  /* One full cycle, ending on the frame it started from. */
  const play = () => {
    if (running) return;
    running = true;
    clock = figure.still;
    left = 1;
    previous = performance.now();
    requestAnimationFrame(frame);
  };

  recolor();
  new ResizeObserver(([entry]) => {
    const { width, height } = entry.contentRect;
    if (!width) return;
    figure.size(width, height);
    paint();
  }).observe(canvas);
  new MutationObserver(() => {
    recolor();
    paint();
  }).observe(root, { attributes: true, attributeFilter: ["data-theme"] });

  if (calm) return;
  canvas.closest(".area").addEventListener("pointerenter", play);
}

const bar = document.querySelector("[data-topics]");
if (bar) startTopics(bar);
document.querySelectorAll("[data-figure]").forEach(startFigure);
