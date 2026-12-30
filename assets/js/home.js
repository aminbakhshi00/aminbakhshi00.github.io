/* Home page: the reversible word and the scroll sequence.
   Progressive enhancement: without this file the page reads as plain text. */
import { DotRenderer, UNIT, WaveField, floatRoundTrip, mixColor, readColor } from "./field.js";

const { gsap, ScrollTrigger } = window;
const root = document.documentElement;
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const count = (value) => value.toLocaleString("en-US");

const themeWatchers = [];
new MutationObserver(() => themeWatchers.forEach((watch) => watch())).observe(root, {
  attributes: true,
  attributeFilter: ["data-theme"],
});

/* Blue while time runs forward, orange while it runs backward, ink at rest. */
const palette = (element) => {
  const [paper, ink, forward, backward, faint] = [
    "--paper",
    "--ink",
    "--accent",
    "--rewind",
    "--ink-faint",
  ].map((name) => readColor(element, name));
  return (tint) => {
    const crest = mixColor(ink, tint >= 0 ? forward : backward, Math.abs(tint));
    return { crest, trough: mixColor(crest, paper, 0.5), lattice: faint };
  };
};

/* The word ---------------------------------------------------------------- */

function startHero(hero) {
  const canvas = hero.querySelector("[data-field]");
  const slot = hero.querySelector("[data-field-slot]");
  const copy = hero.querySelector(".intro-copy");
  const panel = hero.querySelector("[data-field-console]");
  const button = hero.querySelector("[data-field-button]");
  const stepText = hero.querySelector("[data-field-step]");
  const resultText = hero.querySelector("[data-field-result]");
  const { word } = canvas.dataset;

  const RATE = 125; // steps per second
  const LIMIT = 1500; // steps before time turns around by itself
  const IDLE = 1300; // ms without input before time turns around

  const state = { playhead: 0, tint: 0 };
  let field;
  let renderer;
  let colors;
  let cell = 6;
  let mode = "rest";
  let visible = true;
  let dirty = true;
  let shownStep = -1;
  let lastInput = 0;
  let lastPoint = null;
  let last = { width: 0, height: 0 };
  let motion = null;
  let scripted = false; // true while the arrival sequence drives the playhead

  /* Draw the word at one pixel per cell; coverage becomes displacement. */
  const wordField = (cols, rows, box) => {
    const sheet = document.createElement("canvas");
    sheet.width = cols;
    sheet.height = rows;
    const context = sheet.getContext("2d", { willReadFrequently: true });
    const font = (size) => `800 ${size}px Inter, sans-serif`;
    context.font = font(100);
    const probe = context.measureText(word);
    const wide = probe.actualBoundingBoxLeft + probe.actualBoundingBoxRight;
    const tall = probe.actualBoundingBoxAscent + probe.actualBoundingBoxDescent;
    const scale = Math.min(box.width / wide, box.height / tall);
    context.font = font(100 * scale);
    context.fillStyle = "#000";
    context.fillText(
      word,
      box.x + (box.width - wide * scale) / 2 + probe.actualBoundingBoxLeft * scale,
      box.y + (box.height + tall * scale) / 2 - probe.actualBoundingBoxDescent * scale,
    );
    const { data } = context.getImageData(0, 0, cols, rows);
    const initial = new Int32Array(cols * rows);
    for (let i = 0; i < initial.length; i += 1) {
      initial[i] = Math.round((data[i * 4 + 3] / 255) * UNIT);
    }
    return initial;
  };

  const build = () => {
    const bounds = hero.getBoundingClientRect();
    const place = slot.getBoundingClientRect();
    last = bounds;
    const cols = Math.round(clamp(bounds.width / 6, 118, 300));
    cell = bounds.width / cols;
    const rows = Math.ceil(bounds.height / cell);
    canvas.style.height = `${rows * cell}px`;

    motion?.kill();
    field = new WaveField(cols, rows);
    field.load(
      wordField(cols, rows, {
        x: (place.left - bounds.left) / cell,
        y: (place.top - bounds.top) / cell,
        width: place.width / cell,
        height: place.height / cell,
      }),
    );
    if (!renderer) {
      renderer = new DotRenderer(canvas, cols, rows, { quiet: 0.13, latticeAlpha: 0.34 });
    }
    renderer.reshape(cols, rows);
    // Keep the ripples faint behind the text above and below the word.
    const height = (edge) => (edge - bounds.top) / (rows * cell);
    const above = copy.getBoundingClientRect().bottom;
    const below = panel.getBoundingClientRect().top;
    renderer.fade = [height(above - 60), height(place.top + 10), height(place.bottom), height(below)];
    renderer.resize(bounds.width, rows * cell);
    Object.assign(state, { playhead: 0, tint: 0 });
    setMode("rest");
    resultText.textContent = `${count(field.size)} integers`;
    dirty = true;
  };

  const setMode = (next) => {
    mode = next;
    hero.dataset.time = next;
    button.textContent = { rest: "Run it again", forward: "Reverse time", backward: "Run forward" }[next];
  };

  const settle = () => {
    field.seek(0);
    state.playhead = 0;
    setMode("rest");
    gsap.to(state, { tint: 0, duration: 0.5, onUpdate: () => { dirty = true; } });
    resultText.textContent = `${count(field.mismatches())} of ${count(field.size)} integers changed`;
    dirty = true;
  };

  const runForward = () => {
    motion?.kill();
    scripted = false;
    gsap.killTweensOf(state);
    gsap.to(state, { tint: 1, duration: 0.35 });
    lastInput = performance.now();
    state.playhead = field.step;
    resultText.textContent = "Time running forward";
    setMode("forward");
  };

  const runBackward = () => {
    motion?.kill();
    scripted = false;
    gsap.killTweensOf(state);
    state.playhead = field.step;
    setMode("backward");
    resultText.textContent = "Time running backward";
    motion = gsap
      .timeline({ onComplete: settle })
      .to(state, { tint: -1, duration: 0.45 }, 0)
      .to(state, { playhead: 0, duration: clamp(field.step / 170, 1, 5), ease: "power2.inOut" }, 0);
  };

  /* Once on arrival: about five seconds, forward and back. */
  const demonstrate = () => {
    motion?.kill();
    scripted = true;
    setMode("forward");
    resultText.textContent = "Time running forward";
    motion = gsap
      .timeline()
      .to(state, { tint: 1, duration: 0.4 }, 0)
      .to(state, { playhead: 290, duration: 2.3, ease: "sine.inOut", onComplete: runBackward }, 0);
  };

  const disturb = (event) => {
    const bounds = canvas.getBoundingClientRect();
    const x = (event.clientX - bounds.left) / cell;
    const y = (event.clientY - bounds.top) / cell;
    const pressed = event.type === "click";
    // Passing over the word never interrupts a sequence; pressing it does.
    if (!pressed && (scripted || mode === "backward")) return;
    const moved = lastPoint ? Math.hypot(x - lastPoint.x, y - lastPoint.y) : 9;
    if (!pressed && moved < 3) return;
    lastPoint = { x, y };
    if (mode !== "forward" || scripted) runForward();
    lastInput = performance.now();
    if (field.step >= LIMIT) return;
    field.push(x, y, pressed ? 5 : 3, Math.round(UNIT * (pressed ? 2.6 : 1.1)));
    state.playhead = Math.max(state.playhead, field.step);
  };

  const tick = (time, delta) => {
    if (!visible) return;
    if (mode === "forward" && !scripted) {
      state.playhead = Math.min(LIMIT, state.playhead + (Math.min(delta, 50) / 1000) * RATE);
      const idle = performance.now() - lastInput > IDLE;
      if (idle || state.playhead >= LIMIT) runBackward();
    }
    if (mode !== "rest") field.seek(Math.round(state.playhead), 40);
    if (field.step !== shownStep) {
      shownStep = field.step;
      stepText.textContent = count(shownStep);
      dirty = true;
    }
    if (dirty || gsap.isTweening(state)) {
      renderer.draw(field.now, UNIT, colors(state.tint));
      dirty = false;
    }
  };

  const refreshColors = () => {
    colors = palette(hero);
    dirty = true;
  };

  hero.classList.add("is-live");
  refreshColors();
  build();
  themeWatchers.push(refreshColors);
  gsap.ticker.add(tick);

  let pending;
  new ResizeObserver(() => {
    // Ignore small height changes, such as a status line wrapping.
    const { width, height } = hero.getBoundingClientRect();
    if (Math.abs(width - last.width) < 2 && Math.abs(height - last.height) < 40) return;
    clearTimeout(pending);
    pending = setTimeout(build, 160);
  }).observe(hero);

  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(canvas);

  button.addEventListener("click", () => {
    if (mode === "forward") runBackward();
    else if (mode === "backward") runForward();
    else demonstrate();
  });
  // With reduced motion only the button starts anything.
  if (!calm) {
    slot.addEventListener("click", disturb);
    slot.addEventListener("pointermove", (event) => {
      if (event.pointerType === "mouse") disturb(event);
    });
    gsap.delayedCall(1.1, () => {
      if (mode === "rest" && field.step === 0) demonstrate();
    });
  }

  return { get field() { return field; }, get mode() { return mode; } };
}

/* The scroll sequence ------------------------------------------------------ */

function startStory(story) {
  const find = (name) => story.querySelector(`[data-story-${name}]`);
  const track = find("track");
  const plate = find("plate");
  const steps = [...story.querySelectorAll("[data-story-step]")];

  // Fewer, larger cells on a phone; the plate and the pulse keep their shape.
  const scale = window.innerWidth < 700 ? 0.6 : 1;
  const COLS = Math.round(176 * scale);
  const ROWS = Math.round(110 * scale);
  const STEPS = Math.round(640 * scale);
  const FRAME_BYTES = COLS * ROWS * Int32Array.BYTES_PER_ELEMENT;
  const FULL_DOT = 0.5; // displacement drawn as a full dot, on the plate and in the proof
  const hole = { x: 98 * scale, y: 55 * scale, r: 17 * scale };

  const blocked = new Uint8Array(COLS * ROWS);
  const pulse = new Int32Array(COLS * ROWS);
  for (let y = 0; y < ROWS; y += 1) {
    for (let x = 0; x < COLS; x += 1) {
      const i = y * COLS + x;
      if (Math.hypot(x - hole.x, y - hole.y) < hole.r) blocked[i] = 1;
      const s = (x - 26 * scale) / (5 * scale);
      pulse[i] = Math.round(UNIT * 1.65 * s * Math.exp(-s * s));
    }
  }

  const field = new WaveField(COLS, ROWS, { blocked, freeEdges: true });
  field.load(pulse);

  const size = (bytes) =>
    bytes < 1e6 ? `${Math.round(bytes / 1e3)} KB` : `${(bytes / 1e6).toFixed(1)} MB`;

  const renderers = [plate, find("float"), find("fixed")].map(
    (canvas) => new DotRenderer(canvas, COLS, ROWS, { latticeAlpha: 0.55 }),
  );
  let colors;
  let proof = null;
  let dirty = true;
  let shownStep = -1;
  let heading = 1;
  let timeline = null;
  let reached = 0;
  const state = { playhead: 0, tint: 1 };
  const fullBar = FRAME_BYTES * STEPS;

  const drawProof = () => {
    if (!proof) return;
    const ink = colors(0);
    renderers[1].draw(proof.float.residual, FULL_DOT / proof.zoom, ink, blocked);
    renderers[2].draw(proof.fixed, FULL_DOT / proof.zoom, ink, blocked);
  };

  /* Both round trips are run here, not quoted, in slices of a few milliseconds. */
  const pause = () => new Promise((resolve) => (window.requestIdleCallback ?? setTimeout)(resolve));
  let proving = false;
  const prove = async () => {
    if (proving) return;
    proving = true;
    const twin = new WaveField(COLS, ROWS, { blocked, freeEdges: true });
    twin.load(pulse);
    while (!twin.seek(STEPS, 40)) await pause();
    while (!twin.seek(0, 40)) await pause();
    const trip = floatRoundTrip(twin, STEPS);
    let slice = trip.next();
    while (!slice.done) {
      await pause();
      slice = trip.next();
    }
    const float = slice.value;
    const fixed = Float32Array.from({ length: twin.size }, (_, i) => (twin.now[i] - twin.start[i]) / UNIT);
    const ideal = 0.8 / float.largest;
    const place = 10 ** Math.floor(Math.log10(ideal));
    proof = { float, fixed, zoom: Math.floor(ideal / place) * place };
    const cells = twin.size - blocked.reduce((sum, value) => sum + value, 0);
    find("float-count").textContent = count(float.mismatches);
    find("float-label").textContent = `of ${count(cells)} cells differ in 32-bit floating point`;
    find("fixed-count").textContent = count(twin.mismatches());
    find("fixed-label").textContent = `of ${count(cells)} cells differ in fixed precision`;
    find("summary").textContent =
      `Computed in this browser: after ${count(STEPS)} steps forward and back, ` +
      `${count(float.mismatches)} of ${count(cells)} cells differ in 32-bit floating point and ` +
      `${count(twin.mismatches())} in fixed precision. Storing every step takes ${size(fullBar)}; ` +
      `recomputing the past takes ${size(FRAME_BYTES * 2)}.`;
    find("proof").dataset.zoom = `Difference from the start, ×${count(proof.zoom)}`;
    drawProof();
  };

  const render = () => {
    renderers[0].draw(field.now, UNIT * FULL_DOT, colors(state.tint), blocked);
  };

  const returning = () => timeline?.time() > 0.44;

  const readout = () => {
    find("clock").textContent = String(field.step).padStart(3, "0");
    // Going back, everything computed so far would still have to be in storage.
    reached = returning() ? Math.max(reached, field.step) : field.step;
    const all = FRAME_BYTES * Math.max(2, reached);
    find("all").textContent = size(all);
    find("all-bar").style.transform = `scaleX(${all / fullBar})`;
  };
  const layout = () => {
    for (const renderer of renderers) {
      const box = renderer.canvas.getBoundingClientRect();
      if (box.width) renderer.resize(renderer.canvas.offsetWidth, renderer.canvas.offsetHeight);
    }
    dirty = true;
  };

  const refreshColors = () => {
    colors = palette(story);
    dirty = true;
    drawProof();
    if (calm) render();
  };

  find("two").textContent = size(FRAME_BYTES * 2);
  find("two-bar").style.transform = `scaleX(${(FRAME_BYTES * 2) / fullBar})`;
  story.classList.add("is-live");
  refreshColors();
  new ResizeObserver(layout).observe(find("stage"));
  layout();
  themeWatchers.push(refreshColors);

  // The masthead goes dark while the dark section is behind it.
  ScrollTrigger.create({
    trigger: story,
    start: "top 36px",
    end: "bottom 36px",
    toggleClass: { targets: "[data-header]", className: "is-over-dark" },
  });

  if (calm) {
    story.classList.add("is-still");
    field.seek(330);
    readout();
    prove();
    render();
    return { field };
  }

  const directionText = find("direction");
  const tick = () => {
    // After a fast scroll, still run to the last step before turning back.
    const target = returning() && reached < STEPS ? STEPS : Math.round(state.playhead);
    if (field.step === target && !dirty && !gsap.isTweening(state)) return;
    const from = field.step;
    field.seek(target, 60);
    const turned = Math.sign(field.step - from);
    if (turned && turned !== heading) {
      heading = turned;
      gsap.to(state, { tint: heading, duration: 0.3, overwrite: "auto" });
      directionText.textContent = heading > 0 ? "forward" : "backward";
      story.dataset.time = heading > 0 ? "forward" : "backward";
    }
    if (field.step !== shownStep) {
      shownStep = field.step;
      readout();
    }
    render();
    dirty = false;
  };
  directionText.textContent = "forward";
  story.dataset.time = "forward";

  let ticking = false;
  const near = new IntersectionObserver(
    ([entry]) => {
      if (entry.isIntersecting === ticking) return;
      ticking = entry.isIntersecting;
      if (ticking) {
        gsap.ticker.add(tick);
        prove();
      } else gsap.ticker.remove(tick);
    },
    { rootMargin: "30% 0px" },
  );
  near.observe(track);

  /* Scroll position is simulated time. Scrolling up really does step back. */
  timeline = gsap
    .timeline({
      defaults: { ease: "none" },
      scrollTrigger: {
        trigger: track,
        start: "top top",
        end: "bottom bottom",
        scrub: 0.6,
      },
    })
    .to(state, { playhead: STEPS, duration: 0.42 }, 0.01)
    .to(state, { playhead: 0, duration: 0.33 }, 0.46)
    .fromTo(plate, { autoAlpha: 1 }, { autoAlpha: 0, duration: 0.05 }, 0.81)
    .fromTo(find("proof"), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.05 }, 0.83)
    .to({}, { duration: 0.12 }, 0.88);

  for (const step of steps) {
    ScrollTrigger.create({
      trigger: step,
      start: "top 60%",
      end: "bottom 40%",
      toggleClass: "is-active",
    });
  }
  return { field };
}

/* Start -------------------------------------------------------------------- */

if (gsap && ScrollTrigger) {
  gsap.registerPlugin(ScrollTrigger);
  const hero = document.querySelector("[data-hero]");
  const story = document.querySelector("[data-story]");
  // The word is drawn with the site font, so wait for it, but not for long.
  const font = document.fonts.load("800 40px Inter", hero.querySelector("[data-field]").dataset.word);
  await Promise.race([font, new Promise((resolve) => setTimeout(resolve, 2500))]).catch(() => {});
  try {
    root.classList.add("sim");
    window.reversible = { hero: startHero(hero), story: startStory(story) };
    ScrollTrigger.refresh();
  } catch (error) {
    root.classList.remove("sim"); // back to the plain page
    throw error;
  }
}
