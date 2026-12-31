/* A light switch: a two-layer NARX network with three ReLU neurons, small enough
   that every weight has a reason. Its weights were written by hand, not trained.

     a1(t) = poslin(IW11(0) p(t) + IW11(1) p(t-1) + LW12(1) a2(t-1) + b1)
     a2(t) = LW21 a1(t) + b2

   p is the button and a2 the light. The delayed input tells a new press from a
   button that is held; the delayed output is the only memory of the light. */
import { ScrollTrigger, calm, clamp, whileNear } from "./kit.js";

export const NEURONS = ["press", "both", "was"];
export const NET = {
  IW11: [[1, 1, 0], [-1, -1, 0]], // delays 0 and 1
  LW12: [[0, 1, 1]], // delay 1
  b1: [0, -1, 0],
  LW21: [1, -2, 1],
  b2: 0,
};

const poslin = (n) => Math.max(0, n);

/* One step. `out` names a part that has been taken out: "delay", "loop" or a neuron. */
export function step({ now, before, last }, out = null) {
  if (out === "delay") before = 0;
  if (out === "loop") last = 0;
  const a1 = NEURONS.map((name, i) =>
    name === out
      ? 0
      : poslin(NET.IW11[0][i] * now + NET.IW11[1][i] * before + NET.LW12[0][i] * last + NET.b1[i]),
  );
  const a2 = NET.LW21.reduce((sum, weight, i) => sum + weight * a1[i], NET.b2);
  return { now, before, last, a1, a2 };
}

const VERDICTS = {
  delay: "Now hold the button. Without the delay, one long press looks like many.",
  loop: "Press again. Without its own last answer, it forgets the light at once.",
  press: "Press again. Without this neuron, it never sees the button.",
  both: "Press twice. Without this neuron, the light cannot go off.",
  was: "Press again. Without this neuron, nothing keeps the light on.",
};
const REST = 0.95; // seconds for a step
const RUSH = 0.42; // and when presses are waiting

export function startSwitch(section) {
  const find = (name) => section.querySelector(`[data-switch-${name}]`);
  const stage = find("stage");
  const button = find("button");
  const status = find("status");
  const nets = [...stage.querySelectorAll("[data-net]")].map((net) => ({
    net,
    lines: [...net.querySelectorAll("[data-line]")].map((line) => ({
      line, from: line.dataset.from, to: line.dataset.to, pulse: line.querySelector(".net-pulse"),
    })),
    parts: [...net.querySelectorAll("[data-part]")],
    values: Object.fromEntries([...net.querySelectorAll("[data-value]")].map((node) => [node.dataset.value, node])),
    loop: net.querySelector("[data-loop-pulse]"),
  }));

  let level = 0; // the button
  let waiting = []; // presses and releases the network has not seen yet
  let held = { now: 0, before: 0, last: 0, a1: [0, 0, 0], a2: 0 };
  let out = null;
  let part = 1; // how far the step has come, from 0 to 1
  let shown = 0; // how much of the step is on screen: cells, neurons, light
  let touched = false;
  let presses = 0;

  const put = (id, value) => {
    for (const { values } of nets) {
      const node = values[id];
      node.querySelector("[data-number]").textContent = value;
      node.classList.toggle("is-on", value > 0);
    }
  };
  const carry = (names, on) => {
    for (const { lines } of nets) {
      for (const { line, from } of lines) if (names.includes(from)) line.classList.toggle("is-on", on(from));
    }
  };

  const say = (text) => {
    if (status.textContent !== text) status.textContent = text;
  };
  const report = () => {
    if (out) say(VERDICTS[out]);
    else if (held.a2 > 0) say("On. Its last answer keeps coming back, so the light stays on.");
    else say(presses ? "Off. It saw a new press while the light was on." : "Off. Press the button.");
  };

  const reveal = (upTo) => {
    if (shown < 1 && upTo >= 1) {
      for (const id of ["now", "before", "last"]) put(id, held[id]);
      carry(["now", "before", "last"], (from) => held[from] > 0);
    }
    if (shown < 2 && upTo >= 2) {
      NEURONS.forEach((name, i) => put(name, held.a1[i]));
      carry(NEURONS, (from) => held.a1[NEURONS.indexOf(from)] > 0);
    }
    if (shown < 3 && upTo >= 3) {
      put("lamp", held.a2);
      section.classList.toggle("is-lit", held.a2 > 0);
      for (const { net } of nets) net.classList.toggle("is-looping", held.a2 > 0 && out !== "loop");
      report();
    }
    shown = upTo;
  };

  const begin = () => {
    const now = waiting.length ? waiting.shift() : level;
    if (now && !held.now) presses += 1;
    held = step({ now, before: held.now, last: held.a2 }, out);
    part = 0;
    shown = 0;
    reveal(1);
  };

  /* Short dashes run along the lines that carry something. */
  const run = (path, from, to) => {
    const at = clamp((part - from) / (to - from), 0, 1);
    path.style.strokeDashoffset = String(16 - 116 * at);
  };
  const pulses = () => {
    for (const { net, lines, loop } of nets) {
      if (!net.clientWidth) continue;
      for (const { to, pulse } of lines) run(pulse, ...(to === "lamp" ? [0.32, 0.6] : [0.02, 0.3]));
      run(loop, 0.6, 1);
    }
  };

  const tick = (seconds) => {
    // A press should not wait for a step in which nothing changes.
    const idle = held.now === held.before && held.a2 === held.last && shown === 3;
    if (waiting.length && idle) part = 1;
    part += seconds / (waiting.length ? RUSH : REST);
    if (part >= 1) {
      reveal(3);
      begin();
    }
    if (part >= 0.6) reveal(3);
    else if (part >= 0.3) reveal(2);
    if (!calm) pulses();
  };

  /* The button ---------------------------------------------------------------- */

  const push = (down) => {
    if (level === Number(down)) return;
    level = Number(down);
    if (waiting.length < 8) waiting.push(level);
    else waiting[waiting.length - 1] = level;
    button.classList.toggle("is-down", down);
  };
  const press = (event) => {
    if (event.button) return;
    touched = true;
    button.setPointerCapture?.(event.pointerId);
    push(true);
  };
  button.addEventListener("pointerdown", press);
  for (const name of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) {
    button.addEventListener(name, () => push(false));
  }
  button.addEventListener("contextmenu", (event) => event.preventDefault());
  const keys = new Set([" ", "Enter"]);
  button.addEventListener("keydown", (event) => {
    if (!keys.has(event.key)) return;
    event.preventDefault();
    touched = true;
    push(true);
  });
  button.addEventListener("keyup", (event) => {
    if (keys.has(event.key)) push(false);
  });
  // Assistive technology sends a click alone, without a pointer or a key.
  button.addEventListener("click", (event) => {
    if (event.detail || level) return;
    touched = true;
    push(true);
    push(false);
  });

  /* Taking a part out ----------------------------------------------------------- */

  const take = (name) => {
    touched = true;
    const back = out === name;
    out = back ? null : name;
    // A light that could not go off may have counted past one.
    if (held.a2 > 1 || held.a2 < 0) held.a2 = clamp(held.a2, 0, 1);
    for (const { net, parts } of nets) {
      net.classList.toggle("has-out", Boolean(out));
      for (const node of parts) {
        const gone = node.dataset.part === out;
        node.classList.toggle("is-out", gone);
        node.setAttribute("aria-pressed", String(gone));
      }
      for (const line of net.querySelectorAll("[data-line]")) {
        const ends = [line.dataset.from, line.dataset.to];
        line.classList.toggle("is-out", ends.includes(out === "delay" ? "before" : out === "loop" ? "last" : out));
      }
      if (out === "loop") net.classList.remove("is-looping");
    }
    find("back").hidden = !out;
    report();
  };
  for (const { parts } of nets) {
    for (const node of parts) {
      node.setAttribute("role", "button");
      node.setAttribute("tabindex", "0");
      node.setAttribute("aria-pressed", "false");
      node.addEventListener("click", () => take(node.dataset.part));
      node.addEventListener("keydown", (event) => {
        if (!keys.has(event.key)) return;
        event.preventDefault();
        if (!event.repeat) take(node.dataset.part);
      });
    }
  }

  find("back").addEventListener("click", () => {
    take(out);
    button.focus({ preventScroll: true }); // the button that was pressed is gone
  });

  const symbols = find("symbols");
  const words = symbols.textContent;
  symbols.addEventListener("click", () => {
    const on = section.classList.toggle("has-symbols");
    symbols.setAttribute("aria-pressed", String(on));
    symbols.textContent = on ? "Show the words" : words;
    ScrollTrigger.refresh();
  });

  /* The light spreads from the lamp over the whole section. */
  const glow = find("glow");
  const place = () => {
    const frame = section.getBoundingClientRect();
    const net = nets.find((entry) => entry.net.clientWidth);
    if (!net || !frame.width) return;
    const lamp = net.values.lamp.querySelector(".net-shape").getBoundingClientRect();
    const x = lamp.left + lamp.width / 2 - frame.left;
    const y = lamp.top + lamp.height / 2 - frame.top;
    const reach = Math.hypot(Math.max(x, frame.width - x), Math.max(y, frame.height - y));
    Object.assign(glow.style, { left: `${x}px`, top: `${y}px`, width: `${2 * reach}px`, height: `${2 * reach}px` });
  };
  new ResizeObserver(place).observe(section);

  button.hidden = false;
  find("foot").hidden = false;
  section.classList.add("is-live");
  place();
  begin();
  reveal(3);
  whileNear(stage, tick);

  /* On arrival the button is pressed once, to show what it does. */
  if (!calm) {
    ScrollTrigger.create({
      trigger: stage,
      start: "top 45%",
      once: true,
      onEnter: () => {
        if (touched) return;
        push(true);
        setTimeout(() => {
          if (!touched) push(false);
        }, 420);
      },
    });
  }
  return { get state() { return { ...held, out, shown, waiting: waiting.length }; }, take };
}
