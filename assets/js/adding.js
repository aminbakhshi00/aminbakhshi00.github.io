/* Research page: the adding problem, trained by the reader's own browser.

   The network is a closed-loop ReLU NARX network with two neurons and one
   delayed output. Its eleven weights are, for each neuron, those on the value,
   the mark, the last output, the bias and the way out, plus one output bias.
   Training is Levenberg-Marquardt on the output at the last step only. */
import { readColor } from "./field.js";

const NEURONS = 2;
const [VALUE, MARK, LAST, BIAS, OUT] = [0, 1, 2, 3, 4];
const PER_NEURON = 5;
const WEIGHTS = NEURONS * PER_NEURON + 1;

const ONE_LENGTH = 40;
const MANY_LENGTHS = Array.from({ length: 9 }, (_, i) => 20 + i * 5); // 20 to 60
const HORIZON = 200; // steps shown

/* The task ----------------------------------------------------------------- */

/* One mark falls in the first ten steps, the other before the middle. */
function drawSequence(length, random = Math.random) {
  const values = Float64Array.from({ length }, random);
  const marks = new Uint8Array(length);
  const first = Math.floor(random() * 10);
  let second = first;
  while (second === first) second = Math.floor(random() * (length / 2 - 1));
  marks[first] = 1;
  marks[second] = 1;
  return { length, values, marks, sum: values[first] + values[second] };
}

const drawSet = (size, lengths, random = Math.random) =>
  Array.from({ length: size }, () =>
    drawSequence(lengths[Math.floor(random() * lengths.length)], random),
  );

/* The network -------------------------------------------------------------- */

/* The start: neuron one repeats the last output, everything else is near zero. */
export function startWeights(random = Math.random) {
  const weights = new Float64Array(WEIGHTS);
  for (let n = 0; n < NEURONS; n += 1) {
    for (const input of [VALUE, MARK]) {
      weights[n * PER_NEURON + input] = (random() < 0.5 ? -1 : 1) * (0.005 + 0.01 * random());
    }
  }
  weights[LAST] = 1;
  weights[OUT] = 1;
  return weights;
}

/* The output at every step, or only the last one if no `trace` is given. */
export function run(weights, { length, values, marks }, trace) {
  let output = 0;
  for (let t = 0; t < length; t += 1) {
    let next = weights[WEIGHTS - 1];
    for (let o = 0; o < WEIGHTS - 1; o += PER_NEURON) {
      const net =
        weights[o + VALUE] * values[t] +
        weights[o + MARK] * marks[t] +
        weights[o + LAST] * output +
        weights[o + BIAS];
      if (net > 0) next += weights[o + OUT] * net;
    }
    output = next;
    if (trace) trace[t] = output;
  }
  return output;
}

/* The last output and its derivative with respect to every weight, carried
   forward through the loop. */
function runWithSlope(weights, { length, values, marks }, slope, scratch) {
  let output = 0;
  slope.fill(0);
  for (let t = 0; t < length; t += 1) {
    let next = weights[WEIGHTS - 1];
    let loop = 0;
    scratch.fill(0);
    scratch[WEIGHTS - 1] = 1;
    for (let o = 0; o < WEIGHTS - 1; o += PER_NEURON) {
      const net =
        weights[o + VALUE] * values[t] +
        weights[o + MARK] * marks[t] +
        weights[o + LAST] * output +
        weights[o + BIAS];
      if (net <= 0) continue;
      const out = weights[o + OUT];
      next += out * net;
      scratch[o + VALUE] = out * values[t];
      scratch[o + MARK] = out * marks[t];
      scratch[o + LAST] = out * output;
      scratch[o + BIAS] = out;
      scratch[o + OUT] = net;
      loop += out * weights[o + LAST];
    }
    for (let k = 0; k < WEIGHTS; k += 1) slope[k] = scratch[k] + loop * slope[k];
    output = next;
  }
  return output;
}

export const meanSquare = (weights, set) =>
  set.reduce((total, item) => total + (run(weights, item) - item.sum) ** 2, 0) / set.length;

/* Training ----------------------------------------------------------------- */

/* Solve A x = b for a symmetric positive definite A, or return null. */
function solve(A, b) {
  const n = b.length;
  for (let i = 0; i < n; i += 1) {
    for (let j = 0; j <= i; j += 1) {
      let rest = A[i * n + j];
      for (let k = 0; k < j; k += 1) rest -= A[i * n + k] * A[j * n + k];
      if (i !== j) A[i * n + j] = rest / A[j * n + j];
      else if (rest > 0) A[i * n + i] = Math.sqrt(rest);
      else return null;
    }
  }
  const x = b.slice();
  for (let i = 0; i < n; i += 1) {
    for (let k = 0; k < i; k += 1) x[i] -= A[i * n + k] * x[k];
    x[i] /= A[i * n + i];
  }
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let k = i + 1; k < n; k += 1) x[i] -= A[k * n + i] * x[k];
    x[i] /= A[i * n + i];
  }
  return x;
}

/* One accepted update per turn. A start that stalls is dropped for a new one,
   and the attempt number says so. */
export function* train(lengths, random = Math.random) {
  const set = drawSet(lengths.length > 1 ? 600 : 400, lengths, random);
  const slope = new Float64Array(WEIGHTS);
  const scratch = new Float64Array(WEIGHTS);
  for (let attempt = 1; ; attempt += 1) {
    let weights = startWeights(random);
    let error = meanSquare(weights, set);
    let damping = 1e-3;
    let checkpoint = error;
    for (let update = 1; update <= 400; update += 1) {
      const square = new Float64Array(WEIGHTS * WEIGHTS);
      const pull = new Float64Array(WEIGHTS);
      for (const item of set) {
        const miss = runWithSlope(weights, item, slope, scratch) - item.sum;
        for (let i = 0; i < WEIGHTS; i += 1) {
          pull[i] += slope[i] * miss;
          for (let j = 0; j <= i; j += 1) square[i * WEIGHTS + j] += slope[i] * slope[j];
        }
      }
      let improved = false;
      while (!improved && damping < 1e10) {
        const damped = square.slice();
        for (let i = 0; i < WEIGHTS; i += 1) damped[i * WEIGHTS + i] += damping;
        const change = solve(damped, pull);
        const trial = change && weights.map((weight, i) => weight - change[i]);
        const result = trial ? meanSquare(trial, set) : Infinity;
        if (result < error) {
          weights = trial;
          error = result;
          damping = Math.max(damping / 10, 1e-12);
          improved = true;
        } else damping *= 10;
      }
      const done = error < 1e-8;
      yield { attempt, update, weights, error, done };
      if (done) return;
      if (!improved) break;
      if (update % 30 === 0) {
        if (error > 0.01 && error > checkpoint * 0.97) break; // stuck
        checkpoint = error;
      }
    }
    if (error < 1e-4) {
      yield { attempt, update: 400, weights, error, done: true };
      return;
    }
  }
}

/* The page ----------------------------------------------------------------- */

function start(section) {
  const find = (name) => section.querySelector(`[data-adding-${name}]`);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const canvas = find("plot");
  const context = canvas.getContext("2d");
  const slider = find("slider");
  const buttons = [...section.querySelectorAll("[data-adding-train]")];
  const trace = new Float64Array(HORIZON);
  const LOW = -0.35;
  const HIGH = 3.2;
  const STRIP = 46; // px under the plot for the numbers in the stream

  let weights = startWeights();
  let lengths = null; // null until something has been trained
  let training = null;
  let example;
  let colors;
  let box;
  let trained = false;

  /* Both marks come early, inside the shortest trained length. */
  const drawExample = () => {
    const values = Float64Array.from({ length: HORIZON }, Math.random);
    const marks = new Uint8Array(HORIZON);
    const first = 2 + Math.floor(Math.random() * 6);
    const second = 12 + Math.floor(Math.random() * 6);
    // Sums that are easy to see on the plot.
    values[first] = 0.35 + 0.6 * Math.random();
    values[second] = 0.35 + 0.6 * Math.random();
    marks[first] = 1;
    marks[second] = 1;
    example = { length: HORIZON, values, marks, first, second, sum: values[first] + values[second] };
  };

  /* The whole network written out; the numbers are replaced as it learns. */
  const equation = find("equation");
  const numbers = [];
  const write = (parent, text) => parent.append(document.createTextNode(text));
  const number = (parent, index) => {
    const slot = document.createElement("b");
    numbers.push([slot, index]);
    parent.append(slot);
  };
  const names = [
    [LAST, "last output"],
    [MARK, "mark"],
    [VALUE, "value"],
  ];
  for (let n = 0; n < NEURONS; n += 1) {
    const row = document.createElement("span");
    row.className = "equation-row";
    write(row, n ? "" : "output = ");
    number(row, n * PER_NEURON + OUT);
    write(row, " × ReLU( ");
    for (const [input, name] of names) {
      number(row, n * PER_NEURON + input);
      write(row, ` · ${name} `);
    }
    number(row, n * PER_NEURON + BIAS);
    write(row, " )");
    if (n === NEURONS - 1) {
      write(row, " ");
      number(row, WEIGHTS - 1);
    }
    equation.append(row);
  }
  const signed = (value) => `${value <= -0.0005 ? "−" : "+"}${Math.abs(value).toFixed(3)}`;

  /* Dividing what goes into a ReLU and multiplying what comes out by the same
     positive number changes nothing, so each neuron's largest input weight is
     written as 1. */
  const tidy = () => {
    const shown = weights.slice();
    for (let o = 0; o < WEIGHTS - 1; o += PER_NEURON) {
      const scale = Math.max(...[VALUE, MARK, LAST].map((k) => Math.abs(weights[o + k])));
      for (const k of [VALUE, MARK, LAST, BIAS]) shown[o + k] /= scale;
      shown[o + OUT] *= scale;
    }
    return shown;
  };

  const showNumbers = () => {
    const shown = tidy();
    for (const [slot, index] of numbers) slot.textContent = signed(shown[index]);
    run(weights, example, trace);
  };

  const showAnswer = () => {
    const step = Number(slider.value);
    find("step").textContent = step;
    find("answer").textContent =
      `The network says ${trace[step - 1].toFixed(2).replace("-", "−")}. The sum is ${example.sum.toFixed(2)}.`;
  };

  const paint = () => {
    if (!box) return;
    const { width, height, ratio } = box;
    const [left, right, top, bottom] = [2, width - 2, 8, height - STRIP];
    const x = (step) => left + ((step - 0.5) / HORIZON) * (right - left);
    const y = (value) => bottom - ((value - LOW) / (HIGH - LOW)) * (bottom - top);
    const { ink, soft, faint, line, accent, wash, surface } = colors;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    context.font = `620 ${width < 600 ? 13 : 16}px "Mona Sans", sans-serif`;
    context.textBaseline = "alphabetic";

    // The lengths it was trained on.
    if (lengths) {
      const [from, to] = [lengths[0], lengths[lengths.length - 1]];
      context.fillStyle = wash;
      const start_ = x(from) - 1;
      context.fillRect(start_, top, Math.max(2, x(to) - x(from) + 2), bottom - top);
      context.fillStyle = soft;
      const label = from === to ? `trained here, at step ${from}` : `trained here, steps ${from} to ${to}`;
      context.fillText(label, x(to) + 8, bottom - 8);
      if (from === to) {
        context.fillStyle = accent;
        context.fillRect(start_, top, 2, bottom - top);
      }
    }

    // Zero, and the stream of numbers below it with its two marks.
    context.strokeStyle = line;
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(left, y(0));
    context.lineTo(right, y(0));
    context.stroke();
    const tall = STRIP - 20;
    for (let t = 0; t < HORIZON; t += 1) {
      const size = 2 + example.values[t] * (tall - 2);
      const wide = Math.max(1, ((right - left) / HORIZON) * 0.5);
      context.fillStyle = example.marks[t] ? ink : line;
      const thick = example.marks[t] ? Math.max(3, wide) : wide;
      context.fillRect(x(t + 1) - thick / 2, height - 1 - size, thick, size);
    }
    context.fillStyle = soft;
    context.fillText("the stream, two numbers marked", x(example.second + 1) + 10, height - tall - 9);

    // The right answer.
    const { first, second, values, sum } = example;
    context.strokeStyle = ink;
    context.lineWidth = 3;
    context.setLineDash([5, 5]);
    context.beginPath();
    context.moveTo(x(1), y(0));
    context.lineTo(x(first + 1), y(0));
    context.lineTo(x(first + 1), y(values[first]));
    context.lineTo(x(second + 1), y(values[first]));
    context.lineTo(x(second + 1), y(sum));
    context.lineTo(right, y(sum));
    context.stroke();
    context.setLineDash([]);

    // The network's output, which is also its only memory.
    context.save();
    context.beginPath();
    context.rect(left, 0, right - left, bottom);
    context.clip();
    context.strokeStyle = accent;
    context.lineWidth = 6;
    context.lineJoin = "round";
    context.beginPath();
    for (let t = 0; t < HORIZON; t += 1) {
      const height_ = y(Math.max(-9, Math.min(9, trace[t])));
      if (t) context.lineTo(x(t + 1), height_);
      else context.moveTo(x(1), height_);
    }
    context.stroke();
    context.restore();

    // Names on the lines, near the last step at which the output is in view.
    let shown = HORIZON - 1;
    while (shown > 0 && !(trace[shown] > LOW + 0.3 && trace[shown] < HIGH - 0.25)) shown -= 1;
    const above = trace[shown] > sum;
    context.textAlign = "right";
    context.fillStyle = ink;
    context.fillText(`the sum, ${sum.toFixed(2)}`, right, y(sum) + (above ? 24 : -14));
    if (!training && shown > HORIZON / 3) {
      const rising = trace[shown] > trace[shown - 1] + 1e-3;
      context.fillText("the network", x(shown + 1) - (rising ? 8 : 0), y(trace[shown]) + (above ? -16 : 28));
    }
    context.textAlign = "left";

    // Where the reader is asking.
    const step = Number(slider.value);
    const answer = y(Math.max(LOW, Math.min(HIGH, trace[step - 1])));
    context.strokeStyle = faint;
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(x(step), top);
    context.lineTo(x(step), bottom);
    context.stroke();
    context.fillStyle = accent;
    context.strokeStyle = surface;
    context.lineWidth = 2;
    context.beginPath();
    context.arc(x(step), answer, 10, 0, Math.PI * 2);
    context.fill();
    context.stroke();
  };

  const recolor = () => {
    const color = (name, alpha = 1) =>
      `rgb(${readColor(section, name).map(Math.round).join(" ")} / ${alpha})`;
    colors = {
      ink: color("--ink"),
      soft: color("--ink-soft"),
      faint: color("--ink-faint"),
      line: color("--ink-faint", 0.45),
      accent: color("--accent"),
      wash: color("--accent", 0.13),
      surface: color("--surface"),
    };
  };

  const show = () => {
    showNumbers();
    showAnswer();
    paint();
  };

  /* What this network learned, measured on the network itself. */
  const verdict = () => {
    const typical = (length) => Math.sqrt(meanSquare(weights, drawSet(500, [length])));
    const home = lengths[lengths.length - 1];
    const [near, far] = [typical(home), typical(HORIZON)];
    const still = { length: HORIZON, values: example.values, marks: example.marks };
    run(weights, still, trace);
    const drift = (trace[HORIZON - 1] - trace[example.second]) / (HORIZON - 1 - example.second);
    const short = (example.sum - trace[example.second] + drift * (example.second + 1)) / 2;
    const digits = (value) => value.toFixed(value < 0.01 ? 4 : 2);
    const scores =
      `On 500 new streams it is typically off by ${digits(near)} at step ${home} ` +
      `and by ${digits(far)} at step ${HORIZON}.`;
    if (far < 0.05) {
      return lengths.length > 1
        ? `It holds the sum. Each mark adds its value and nothing moves in between, so the answer stays right long after the last length it was trained on. ${scores}`
        : `This start came out with a drift too slow to matter here. Train again: most drift visibly. ${scores}`;
    }
    if (lengths.length === 1 && Math.abs(drift) > 1e-4) {
      return (
        `Right at step ${home}, and only there. Each mark adds about ${Math.abs(short).toFixed(2)} too ` +
        `${short > 0 ? "little" : "much"}, and every step then ${drift > 0 ? "adds" : "takes away"} ` +
        `${Math.abs(drift).toFixed(4)}. The two cancel at the one length it was trained on. ${scores}`
      );
    }
    return `It learned the lengths it was trained on but does not hold the sum beyond them. ${scores}`;
  };

  const progress = find("progress");
  const finish = (state) => {
    training = null;
    trained = true;
    section.classList.remove("is-training");
    const tries = state.attempt - 1;
    progress.textContent =
      `Trained in ${state.update} updates` +
      (tries ? `, after ${tries} ${tries > 1 ? "starts" : "start"} that got stuck.` : ".");
    find("verdict").textContent = verdict();
    show();
  };

  /* The curve moves because the network really is changing: each frame shows
     the weights after the updates made since the last one. */
  const frame = () => {
    if (!training) return;
    const began = performance.now();
    let state;
    let turns = 0;
    do {
      state = training.next().value;
      turns += 1;
    } while (!state.done && performance.now() - began < 14 && (calm || turns < 2));
    weights = state.weights;
    if (state.done) {
      finish(state);
      return;
    }
    if (!calm) {
      progress.textContent = `Training: start ${state.attempt}, update ${state.update}`;
      show();
    }
    requestAnimationFrame(frame);
  };

  const begin = (kind) => {
    lengths = kind === "one" ? [ONE_LENGTH] : MANY_LENGTHS;
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.addingTrain === kind));
    }
    section.classList.add("is-training");
    find("verdict").textContent = "";
    const idle = !training;
    training = train(lengths);
    if (idle) requestAnimationFrame(frame);
  };

  for (const button of buttons) {
    button.addEventListener("click", () => begin(button.dataset.addingTrain));
  }
  find("new").addEventListener("click", () => {
    drawExample();
    show();
    if (trained && !training) find("verdict").textContent = verdict();
  });
  Object.assign(slider, { min: 1, max: HORIZON, step: 1, value: ONE_LENGTH });
  slider.addEventListener("input", () => {
    showAnswer();
    paint();
  });
  // Pointing at the plot asks at that step.
  canvas.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return;
    const at = (event.offsetX / canvas.offsetWidth) * HORIZON;
    slider.value = Math.round(at);
    showAnswer();
    paint();
  });

  recolor();
  drawExample();
  find("live").hidden = false;
  progress.textContent = "Not trained yet.";
  find("verdict").textContent =
    "With its starting weights the network hardly reacts to the numbers. Choose how to train it.";
  show();

  new ResizeObserver(([entry]) => {
    const { width, height } = entry.contentRect;
    if (!width) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    box = { width, height, ratio };
    paint();
  }).observe(canvas);
  new MutationObserver(() => {
    recolor();
    paint();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
}

const section = document.querySelector("[data-adding]");
if (section) start(section);
