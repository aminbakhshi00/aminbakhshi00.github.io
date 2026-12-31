/* The reversible sequence: a word of dots turns into waves as you scroll, and
   the same steps undone bring it back bit for bit. Beside it, what each way of
   going back has to store. */
import { DotRenderer, UNIT, WaveField, floatRoundTrip } from "./field.js";
import { ScrollTrigger, calm, clamp, count, fit, gsap, pause, whileNear } from "./kit.js";

const STEPS = 560;
const INK = [14, 15, 19];
const WHITE = [255, 255, 255];
const DEEP = [196, 52, 8];

/* Checkpoints needed if no step may be computed more than once again
   (Griewank and Walther's binomial schedule). */
export const checkpoints = (steps) => {
  let kept = 0;
  while (((kept + 3) * (kept + 2)) / 2 < steps) kept += 1;
  return kept;
};

export function startUndo(section) {
  const canvas = section.querySelector("[data-undo-field]");
  const word = section.dataset.word;
  const captions = [...section.querySelectorAll("[data-undo-step]")];
  const stacks = Object.fromEntries(
    [...section.querySelectorAll("[data-stack]")].map((stack) => {
      const entry = { count: stack.querySelector("[data-stack-count]"), stored: 0 };
      entry.box = fit(stack.querySelector("canvas"), () => drawStack(entry));
      return [stack.dataset.stack, entry];
    }),
  );
  const state = { playhead: 0, back: 0 };
  let field;
  let renderer;
  let proof = null;
  let dirty = true;
  let last = { width: 0, height: 0 };
  section.classList.add("is-live");

  /* A pile of sheets, one line for every few states. */
  function drawStack({ box: { width, height, context }, stored }) {
    if (!width) return;
    context.clearRect(0, 0, width, height);
    const flat = width > height * 3;
    const length = flat ? width : height;
    const pitch = flat ? 3 : 4;
    const lines = Math.max(stored ? 1 : 0, Math.round((stored / STEPS) * (length / pitch)));
    context.fillStyle = "#0e0f13";
    for (let i = 0; i < lines; i += 1) {
      if (flat) context.fillRect(i * pitch, 0, pitch - 1, height);
      else context.fillRect(0, height - (i + 1) * pitch, width, pitch - 1.4);
    }
  }

  const store = (step) => {
    const kept = { all: step, some: checkpoints(step), ours: Math.min(step, 2) };
    for (const [id, stored] of Object.entries(kept)) {
      const entry = stacks[id];
      if (entry.stored === stored && entry.count.textContent) continue;
      entry.stored = stored;
      entry.count.textContent = count(stored);
      drawStack(entry);
    }
  };

  /* Draw the word at one pixel per cell; coverage becomes displacement. */
  const wordField = (cols, rows, box) => {
    const sheet = document.createElement("canvas");
    [sheet.width, sheet.height] = [cols, rows];
    const context = sheet.getContext("2d", { willReadFrequently: true });
    const font = (size) => {
      context.font = `900 expanded ${size}px "Mona Sans", sans-serif`;
    };
    font(100);
    const probe = context.measureText(word);
    const wide = probe.actualBoundingBoxLeft + probe.actualBoundingBoxRight;
    const tall = probe.actualBoundingBoxAscent + probe.actualBoundingBoxDescent;
    const scale = Math.min(box.width / wide, box.height / tall);
    font(100 * scale);
    context.fillText(
      word,
      box.x + probe.actualBoundingBoxLeft * scale,
      box.y + (box.height + tall * scale) / 2 - probe.actualBoundingBoxDescent * scale,
    );
    const { data } = context.getImageData(0, 0, cols, rows);
    return Int32Array.from({ length: cols * rows }, (_, i) =>
      Math.round((data[i * 4 + 3] / 255) * UNIT),
    );
  };

  const build = () => {
    const { offsetWidth: width, offsetHeight: height } = canvas;
    if (!width || !height) return;
    last = { width, height };
    const cols = Math.round(clamp(width / 6, 110, 280));
    const cell = width / cols;
    const rows = Math.ceil(height / cell);
    const narrow = width < 960;
    const margin = clamp(width * 0.034, 20, 56) / cell;
    field = new WaveField(cols, rows);
    field.load(
      wordField(cols, rows, {
        x: margin,
        y: rows * (narrow ? 0.24 : 0.13),
        width: narrow ? cols - 2 * margin : cols * 0.6,
        height: rows * (narrow ? 0.3 : 0.42),
      }),
    );
    renderer ??= new DotRenderer(canvas, cols, rows, { quiet: 0.2, latticeAlpha: 0.16 });
    renderer.reshape(cols, rows);
    // Keep the waves faint behind the words below.
    renderer.fade = calm ? [-2, -1, 2, 3] : [-2, -1, narrow ? 0.56 : 0.58, narrow ? 0.72 : 0.8];
    renderer.resize(width, rows * cell);
    proof = null;
    dirty = true;
  };

  /* Both round trips are run here, not quoted. */
  let proving = false;
  const prove = async () => {
    if (proving || proof || !field) return;
    proving = true;
    const twin = new WaveField(field.cols, field.rows);
    twin.load(field.start.subarray(0, field.size));
    while (!twin.seek(STEPS, 30)) await pause();
    while (!twin.seek(0, 30)) await pause();
    const trip = floatRoundTrip(twin, STEPS);
    let slice = trip.next();
    while (!slice.done) {
      await pause();
      slice = trip.next();
    }
    proof = { size: twin.size, fixed: twin.mismatches(), float: slice.value.mismatches };
    section.querySelector("[data-undo-step=exact] p").textContent =
      `${count(STEPS)} steps out and back: ${count(proof.fixed)} of ${count(proof.size)} numbers changed. ` +
      `With ordinary floating-point arithmetic, ${count(proof.float)} did.`;
    proving = false;
  };

  const blend = (a, b, t) => a.map((value, i) => value + (b[i] - value) * t);
  const paint = () => {
    if (!renderer) return;
    const crest = blend(INK, WHITE, state.back);
    renderer.draw(field.now, UNIT, { crest, trough: blend(DEEP, [255, 190, 160], state.back), lattice: INK });
  };

  build();
  let pending;
  new ResizeObserver(() => {
    const { offsetWidth: width, offsetHeight: height } = canvas;
    // A phone's address bar changes the height a little; ignore that.
    if (Math.abs(width - last.width) < 2 && Math.abs(height - last.height) < 90) return;
    clearTimeout(pending);
    pending = setTimeout(() => {
      build();
      if (calm) still();
      else prove();
    }, 160);
  }).observe(canvas);

  const still = () => {
    store(STEPS);
    paint();
    prove();
  };
  if (calm) {
    still();
    return { get field() { return field; }, get proof() { return proof; } };
  }

  /* Scroll position is simulated time. Scrolling up runs it the other way. */
  const timeline = gsap.timeline({
    defaults: { ease: "none" },
    scrollTrigger: { trigger: section, start: "top top", end: "bottom bottom", scrub: 0.5 },
  });
  store(0);
  let reached = 0;
  whileNear(section, () => {
    prove();
    const target = Math.round(state.playhead);
    if (field.step === target && !dirty) return;
    field.seek(target, 50);
    // Going back, everything computed so far would still have to be in storage.
    reached = timeline.progress() > 0.5 ? STEPS : field.step;
    store(reached);
    paint();
    dirty = false;
  }, "20% 0px");

  timeline
    .to(state, { playhead: STEPS, duration: 0.34, ease: "power1.in" }, 0.05)
    .to(state, { back: 1, duration: 0.02, onUpdate: () => { dirty = true; } }, 0.53)
    .to(state, { playhead: 0, duration: 0.32, ease: "power1.out" }, 0.55)
    .to(state, { back: 0, duration: 0.03, onUpdate: () => { dirty = true; } }, 0.88)
    .to({}, { duration: 0.09 }, 0.91);
  const spans = [[0, 0.33], [0.36, 0.52], [0.55, 0.83], [0.87, 1]];
  captions.forEach((caption, i) => {
    const [from, to] = spans[i];
    timeline.fromTo(
      caption,
      { opacity: i ? 0 : 1, y: i ? 40 : 0 },
      { opacity: 1, y: 0, duration: 0.03, ease: "power2.out", immediateRender: true },
      from,
    );
    if (to < 1) timeline.to(caption, { opacity: 0, y: -40, duration: 0.025, ease: "power2.in" }, to);
  });
  ScrollTrigger.create({ trigger: section, start: "top 150%", once: true, onEnter: prove });
  return { get field() { return field; }, get proof() { return proof; }, state };
}
