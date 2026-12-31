/* The floating magnet: a real simulation and a small ReLU NARX network that has
   learned it (scripts/train_magnet.py). Everything drawn is computed here.

     the magnet    y'' = -9.8 + 5 i^2 / (load y) - 1.4 y'
     the network   a1 = ReLU(IW [i(t), i(t-1)] + LW12 [y(t), y(t-1), y(t-2)] + b1)
                   y(t+1) = LW21 a1 + b2, where the y are its own last answers */
import { SUN, TAU, calm, clamp, fit, ramp, whileNear } from "./kit.js";

export const STEP = 0.1; // seconds
const LOW = 1.2; // current
const HIGH = 2.6;
const TOP = 3.9; // tallest height drawn

/* One step of the real thing. */
export function move([y, v], current, load = 1) {
  const h = STEP / 10;
  const push = (at, speed) => -9.8 + (5 * current * current) / (load * at) - 1.4 * speed;
  for (let n = 0; n < 10; n += 1) {
    const [y2, v2] = [y + (h / 2) * v, v + (h / 2) * push(y, v)];
    [y, v] = [y + h * v2, v + h * push(y2, v2)];
  }
  return [y, v];
}

export class MagnetNet {
  constructor({ neurons, taps, current, height, weights }) {
    Object.assign(this, { neurons, taps, current, height });
    let at = 0;
    const take = (size) => weights.slice(at, (at += size));
    this.input = take(neurons * 2);
    this.feedback = take(neurons * taps);
    this.hiddenBias = take(neurons);
    this.output = take(neurons);
    [this.outputBias] = take(1);
    this.size = at;
  }

  /* `past` holds the last answers, newest first. */
  next(past, now, before) {
    const [mid, span] = this.current;
    const [centre, scale] = this.height;
    const drive = [(now - mid) / span, (before - mid) / span];
    let sum = this.outputBias;
    for (let n = 0; n < this.neurons; n += 1) {
      let net = this.hiddenBias[n] + this.input[n * 2] * drive[0] + this.input[n * 2 + 1] * drive[1];
      for (let d = 0; d < this.taps; d += 1) {
        net += (this.feedback[n * this.taps + d] * (past[d] - centre)) / scale;
      }
      if (net > 0) sum += this.output[n] * net;
    }
    return sum * scale + centre;
  }

  /* Run ahead on its own answers. */
  ahead(past, currents, before) {
    let line = past.slice(0, this.taps);
    const said = [];
    for (const current of currents) {
      const y = this.next(line, current, before);
      said.push(y);
      line = [y, ...line.slice(0, -1)];
      before = current;
    }
    return said;
  }
}

const LEVELS = Array.from({ length: 13 }, (_, i) => LOW + ((HIGH - LOW) * i) / 12);
const HORIZON = 14;

/* Try every pair of a first push and a level to hold; keep the best plan. */
export function plan(net, past, before, target) {
  let best = { cost: Infinity };
  for (const first of LEVELS) {
    for (const second of LEVELS) {
      const currents = Array.from({ length: HORIZON }, (_, i) => (i < 2 ? first : second));
      const said = net.ahead(past, currents, before);
      let cost = 0.02 * (first - before) ** 2 + 0.02 * (second - first) ** 2;
      for (const y of said) cost += (y - target) ** 2;
      if (cost < best.cost) best = { cost, currents, said };
    }
  }
  return best;
}

const rest = (current) => (5 * current * current) / 9.8;
const hold = (height) => clamp(Math.sqrt((height * 9.8) / 5), LOW, HIGH);

export async function startMagnet(section) {
  const find = (name) => section.querySelector(`[data-magnet-${name}]`);
  const response = await fetch(section.dataset.source);
  if (!response.ok) throw new Error("The magnet network could not be loaded");
  const net = new MagnetNet(await response.json());
  const canvas = find("canvas");
  const slider = find("slider");
  const action = find("action");
  const status = find("status");
  const items = [...section.querySelectorAll("[data-mode-item]")];
  const KEPT = 46; // steps of the past on screen

  let mode = "forecast";
  let current = 1.9;
  let target = 2.2;
  let cut = false; // the feedback loop
  let load = 1;
  let touched = false;
  let age = 0; // steps since the mode began
  let carry = 0;
  let quiet = 0;
  let real;
  let line;
  let past;
  let future;
  let gap;

  const reset = () => {
    const y = rest(current);
    real = [y, 0];
    line = [y, y, y];
    past = Array.from({ length: KEPT }, () => ({ y, said: y, current }));
    age = 0;
    gap = 0;
    quiet = 0;
  };

  /* Without a visitor the demonstration drives itself. */
  const guide = () => {
    if (touched || calm) return;
    if (mode === "forecast") {
      current = 1.9 + 0.62 * Math.sign(Math.sin(age * 0.085 + 0.4)) * (0.55 + 0.45 * Math.cos(age * 0.031));
      slider.value = ((current - LOW) / (HIGH - LOW)) * 100;
    } else if (mode === "control") {
      target = [2.9, 1.2, 2.1, 0.9, 3.1][Math.floor(age / 32) % 5];
      slider.value = ((target - 0.8) / 2.5) * 100;
    } else if (age % 90 === 45) load = 1.5;
    else if (age % 90 === 0) load = 1;
    if (mode === "faults") label();
  };

  const step = () => {
    guide();
    const before = past[past.length - 1].current;
    if (mode === "control") {
      // The plan starts from where the magnet really is.
      const seen = [real[0], past[past.length - 1].y, past[past.length - 2].y];
      const best = plan(net, age ? seen : line, before, target);
      [current] = best.currents;
      future = best.said;
      line = seen;
    }
    const said = net.next(cut ? [1.8, 1.8, 1.8] : line, current, before);
    past.push({ y: real[0], said: line[0], current });
    past.shift();
    real = move(real, current, load);
    line = [said, line[0], line[1]];
    if (mode !== "control") {
      future = net.ahead(cut ? [1.8, 1.8, 1.8] : line, Array(HORIZON).fill(current), current);
      if (cut) future = future.map(() => future[0]);
    }
    age += 1;
    gap = 0.75 * gap + 0.25 * Math.abs(said - real[0]);
    report();
  };

  const say = (text) => {
    if (status.textContent !== text) status.textContent = text;
  };
  const report = () => {
    if (mode === "control") say(`Planning: ${LEVELS.length ** 2} futures compared at every step.`);
    else if (cut) say("Without its own last answers, it is lost.");
    else if (mode === "faults") {
      quiet = gap > 0.22 ? 12 : quiet - 1;
      say(quiet > 0 ? "Something is wrong with the magnet." : "All as expected.");
    } else say("The network keeps up without ever seeing the magnet.");
  };

  const label = () => {
    find("label").textContent = mode === "control" ? "Target" : "Current";
    action.hidden = mode === "control";
    action.textContent =
      mode === "faults"
        ? load > 1 ? "Take the weight off" : "Add a weight"
        : cut ? "Close the loop" : "Cut the loop";
  };

  const choose = (name) => {
    mode = name;
    touched = false;
    cut = false;
    load = 1;
    current = 1.9;
    slider.value = 50;
    for (const item of items) {
      const on = item.dataset.modeItem === name;
      item.classList.toggle("is-on", on);
      item.querySelector("[data-mode]").setAttribute("aria-pressed", String(on));
    }
    reset();
    label();
    for (let n = 0; n < 3; n += 1) step();
    if (calm) settle();
    draw(box);
  };

  /* With reduced motion nothing runs by itself: jump to the result. */
  const settle = () => {
    for (let n = 0; n < 30; n += 1) step();
    draw(box);
  };

  /* Drawing: the magnet is the pen. Its past runs left, the forecast right. */
  const draw = ({ width, height, context }) => {
    if (!width || !past) return;
    const part = calm ? 1 : clamp(carry / STEP, 0, 1);
    const nowX = width * 0.64;
    const wide = nowX / (KEPT - 6);
    const radius = clamp(width * 0.05, 18, 36);
    const floor = height - radius * 1.9;
    const up = (y) => floor - radius - (y / TOP) * (floor - radius * 2.4);
    context.clearRect(0, 0, width, height);
    context.lineCap = "round";
    context.lineJoin = "round";

    if (mode === "control") {
      context.strokeStyle = "rgb(255 255 255 / 0.55)";
      context.lineWidth = 4;
      context.setLineDash([2, 12]);
      context.beginPath();
      context.moveTo(0, up(target));
      context.lineTo(width, up(target));
      context.stroke();
      context.setLineDash([]);
    }

    const last = past[past.length - 1];
    const realNow = last.y + (real[0] - last.y) * part;
    const saidNow = last.said + (line[0] - last.said) * part;
    const x = (i) => nowX - (past.length - 1 - i + part) * wide;

    context.strokeStyle = "#ffffff";
    context.lineWidth = radius * 0.42;
    context.beginPath();
    past.forEach(({ y }, i) => context.lineTo(x(i), up(y)));
    context.lineTo(nowX, up(realNow));
    context.stroke();

    context.fillStyle = SUN;
    if (mode !== "control") {
      past.forEach(({ said }, i) => {
        context.beginPath();
        context.arc(x(i), up(clamp(said, -0.4, TOP)), radius * 0.13, 0, TAU);
        context.fill();
      });
    }
    future?.forEach((y, i) => {
      const px = nowX + (i + 1 - part) * wide * 1.25;
      if (px > width - 6 || (i === 0 && part > 0.6)) return;
      context.globalAlpha = 1 - (0.75 * i) / HORIZON;
      context.beginPath();
      context.arc(px, up(clamp(y, -0.4, TOP)), radius * 0.2, 0, TAU);
      context.fill();
    });
    context.globalAlpha = 1;

    // The coil, brighter with more current.
    const strength = (current - LOW) / (HIGH - LOW);
    context.lineWidth = radius * 0.3;
    for (let i = 0; i < 3; i += 1) {
      context.strokeStyle = `rgb(255 90 31 / ${0.35 + 0.65 * ramp(strength, i / 3 - 0.2, i / 3 + 0.35)})`;
      context.beginPath();
      context.ellipse(nowX, floor + radius * (1.35 - i * 0.42), radius * 1.35, radius * 0.36, 0, 0, TAU);
      context.stroke();
    }

    const y = up(realNow);
    context.fillStyle = "#ffffff";
    context.beginPath();
    context.arc(nowX, y, radius, 0, TAU);
    context.fill();
    if (load > 1) {
      context.fillStyle = "#0e0f13";
      context.beginPath();
      context.roundRect(nowX - radius * 0.62, y - radius * 1.62, radius * 1.24, radius * 0.86, 5);
      context.fill();
    }
    context.strokeStyle = SUN;
    context.lineWidth = radius * 0.24;
    context.beginPath();
    context.arc(nowX, up(clamp(mode === "control" ? realNow : saidNow, -0.4, TOP)), radius * 1.24, 0, TAU);
    context.stroke();
  };

  section.querySelector("[data-magnet-stage]").hidden = false;
  section.classList.add("is-live");
  const box = fit(canvas, draw);

  const steer = (part) => {
    touched = true;
    part = clamp(part, 0, 1);
    if (mode === "control") target = 0.8 + 2.5 * part;
    else current = LOW + (HIGH - LOW) * part;
    slider.value = part * 100;
    if (calm) settle();
  };
  slider.addEventListener("input", () => steer(slider.value / 100));
  const drag = (event) => {
    if (event.type === "pointermove" && !event.buttons) return;
    const { height, width } = box;
    const radius = clamp(width * 0.05, 18, 36);
    const floor = height - radius * 1.9;
    const y = ((floor - radius - event.offsetY) / (floor - radius * 2.4)) * TOP;
    steer(mode === "control" ? (y - 0.8) / 2.5 : (hold(Math.max(y, 0.1)) - LOW) / (HIGH - LOW));
  };
  canvas.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse") canvas.setPointerCapture(event.pointerId);
    drag(event);
  });
  canvas.addEventListener("pointermove", drag);
  action.addEventListener("click", () => {
    touched = true;
    if (mode === "faults") load = load > 1 ? 1 : 1.5;
    else cut = !cut;
    label();
    if (calm) settle();
  });
  for (const item of items) {
    item.querySelector("[data-mode]").addEventListener("click", () => choose(item.dataset.modeItem));
  }

  choose("forecast");
  if (!calm) {
    whileNear(canvas, (seconds) => {
      carry += seconds;
      while (carry >= STEP) {
        carry -= STEP;
        step();
      }
      draw(box);
    });
  }
  return { net, get state() { return { mode, current, target, cut, load, gap, height: real[0], said: line[0] }; }, step };
}
