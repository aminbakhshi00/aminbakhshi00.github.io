/* Home page: the copying problem as a melody.

   Two trained ReLU NARX networks run here in closed loop, from the weights in
   assets/data/tune.json, each time the tune or the wait changes. Nothing on the
   rolls is prerecorded. Without this file the section reads as plain text. */
import { readColor } from "./field.js";

const NOTES = 8;
const BLANK = 8; // the symbol for silence
const CUE = 9;
const SYMBOLS = 10;
const MIN_WAIT = 4;
const MAX_WAIT = 40;

const KEYS = [
  ["C", 261.63],
  ["D", 293.66],
  ["E", 329.63],
  ["F", 349.23],
  ["G", 392.0],
  ["A", 440.0],
  ["B", 493.88],
  ["C", 523.25],
];
const TUNES = [
  [0, 0, 4, 4, 5, 5, 4], // Twinkle, Twinkle
  [2, 2, 3, 4, 4, 3, 2], // Ode to Joy
  [0, 1, 2, 0, 0, 1, 2], // Frère Jacques
];

/* a1(t) = ReLU(IW p(t) + sum over d of LW12(d) a2(t - d) + b1)
   a2(t) = LW21 a1(t) + b2 */
export class Narx {
  constructor({ neurons, taps, weights }) {
    Object.assign(this, { neurons, taps });
    const flat = Float32Array.from(weights);
    let at = 0;
    const take = (size) => flat.subarray(at, (at += size));
    this.input = take(neurons * SYMBOLS);
    this.feedback = take(neurons * SYMBOLS * taps);
    this.output = take(SYMBOLS * neurons);
    this.hiddenBias = take(neurons);
    this.outputBias = take(SYMBOLS);
    if (at !== flat.length) throw new Error("Unexpected number of weights");
    this.size = flat.length;
  }

  run(symbols) {
    const { neurons, taps, input, feedback, output, hiddenBias, outputBias } = this;
    const steps = symbols.length;
    const scores = new Float32Array(steps * SYMBOLS);
    const on = new Uint8Array(steps * neurons);
    const said = new Uint8Array(steps);
    const hidden = new Float32Array(neurons);
    for (let t = 0; t < steps; t += 1) {
      for (let n = 0; n < neurons; n += 1) {
        let net = input[n * SYMBOLS + symbols[t]] + hiddenBias[n];
        const row = n * SYMBOLS * taps;
        for (let d = 1; d <= taps; d += 1) {
          const tap = row + (d - 1) * SYMBOLS;
          // Before the first step the delay line holds silence.
          if (t < d) net += feedback[tap + BLANK];
          else {
            const past = (t - d) * SYMBOLS;
            for (let k = 0; k < SYMBOLS; k += 1) net += feedback[tap + k] * scores[past + k];
          }
        }
        hidden[n] = net > 0 ? net : 0;
        on[t * neurons + n] = net > 0 ? 1 : 0;
      }
      let best = 0;
      for (let k = 0; k < SYMBOLS; k += 1) {
        let score = outputBias[k];
        for (let n = 0; n < neurons; n += 1) score += output[k * neurons + n] * hidden[n];
        scores[t * SYMBOLS + k] = score;
        if (score > scores[t * SYMBOLS + best]) best = k;
      }
      said[t] = best;
    }
    return { scores, on, said };
  }
}

/* The tune, the silence, the cue, and room for the answer. */
export function stream(tune, wait, steps) {
  const symbols = new Uint8Array(steps).fill(BLANK);
  symbols.set(tune);
  symbols[tune.length + wait - 1] = CUE;
  return symbols;
}

/* The average scores over 24 other tunes in which every note takes every place
   equally often. What a tune adds to this average is what is held of it. */
export function usualScores(network, wait, steps, length) {
  const TUNES_USED = 24;
  const total = new Float32Array(steps * SYMBOLS);
  for (let j = 0; j < TUNES_USED; j += 1) {
    const other = Array.from({ length }, (_, i) => (j * [1, 3, 5, 7][i % 4] + i * 3 + (j >> 3) * i) % NOTES);
    const { scores } = network.run(stream(other, wait, steps));
    for (let i = 0; i < total.length; i += 1) total[i] += scores[i] / TUNES_USED;
  }
  return total;
}

function start(section) {
  const find = (name) => section.querySelector(`[data-tune-${name}]`);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const player = find("player");
  const slider = find("slider");
  const playButton = find("play");
  const soundButton = find("sound");
  const rolls = [...section.querySelectorAll("[data-roll]")].map((canvas) => ({
    id: canvas.dataset.roll,
    canvas,
    context: canvas.getContext("2d"),
  }));

  let networks = null;
  let tune = TUNES[0];
  let nextTune = 1;
  let wait = 19;
  let steps = 0;
  let results = {};
  let colors;
  let playhead = null; // steps heard so far while playing; null shows everything
  let touched = false;

  /* Sound is off until the reader turns it on. */
  let audio = null;
  const sing = (note, octave = 1, level = 0.16) => {
    if (!audio) return;
    const now = audio.currentTime;
    const voice = audio.createOscillator();
    const gain = audio.createGain();
    voice.type = "triangle";
    voice.frequency.value = KEYS[note][1] * octave;
    gain.gain.setValueAtTime(0, now);
    gain.gain.linearRampToValueAtTime(level, now + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.42);
    voice.connect(gain).connect(audio.destination);
    voice.start(now);
    voice.stop(now + 0.45);
  };

  /* What the networks do ---------------------------------------------------- */

  const known = new Map();
  const usual = (id) => {
    const name = `${id} ${wait}`;
    if (!known.has(name)) {
      known.set(name, usualScores(networks[id].model, wait, steps, tune.length));
    }
    return known.get(name);
  };

  const right = (id) =>
    tune.filter((note, i) => results[id].said[tune.length + wait + i] === note).length;

  const verdict = () => {
    const total = tune.length;
    const { fixed, many } = networks;
    const [first, second] = [right("fixed"), right("many")];
    const trained = fixed.waits[0];
    if (wait === trained && first === total && second === total) {
      return "Both play it back without a mistake. On this test you could not tell them apart. Now move the cue.";
    }
    const onset = results.fixed.onset;
    const gap = Math.abs(wait - trained);
    const stepsAway = `${gap} step${gap === 1 ? "" : "s"}`;
    let one;
    if (first === total) {
      one =
        wait === trained
          ? "The first network plays it back without a mistake."
          : `The first network looks right again, but only because its tune goes round the delay line every ${fixed.taps} steps, and this cue happens to fall in time with it.`;
    } else if (onset === trained + total + 1 && gap) {
      one =
        `The first network answers at step ${onset}, as it always does, ${stepsAway} ` +
        `${wait > trained ? "before" : "after"} it should. It learned the clock, not the cue.`;
    } else one = `The first network gets ${first} of ${total} notes right.`;
    const [low, high] = many.waits;
    const strange = wait < low || wait > high;
    let two;
    if (second === total) {
      two = strange
        ? "The second waits for the cue, even at a wait it was never trained on."
        : "The second waits for the cue.";
    } else {
      two = strange
        ? `The second ${second > total / 2 ? "starts to slip" : "is lost too"}, with ${second} of ${total} notes right: it was only trained on waits of ${low} to ${high} steps.`
        : `The second gets ${second} of ${total} notes right.`;
    }
    return `${one} ${two}`;
  };

  const compute = () => {
    const symbols = stream(tune, wait, steps);
    results = { input: { said: symbols } };
    for (const id of ["fixed", "many"]) {
      const result = networks[id].model.run(symbols);
      const length = tune.length;
      result.onset = result.said.findIndex((symbol) => symbol < NOTES) + 1;
      // The stream ends with the tune, or when a late network has finished.
      result.end = Math.min(steps, Math.max(wait + length * 2, result.onset - 1 + length));
      // What this tune adds to the usual scores while the answer is silence.
      const mean = usual(id);
      result.held = new Float32Array(result.end * NOTES);
      let most = 0;
      for (let t = 0; t < result.end; t += 1) {
        if (result.said[t] < NOTES) continue;
        for (let k = 0; k < NOTES; k += 1) {
          const extra = result.scores[t * SYMBOLS + k] - mean[t * SYMBOLS + k];
          result.held[t * NOTES + k] = extra;
          most = Math.max(most, extra);
        }
      }
      result.held = result.held.map((extra) => extra / most);
      results[id] = result;
      const score = section.querySelector(`[data-tune-score="${id}"]`);
      score.textContent = `${right(id)} of ${tune.length} right`;
    }
    find("wait").textContent = `${wait} steps`;
    slider.value = wait;
    slider.setAttribute("aria-valuetext", `${wait} steps`);
  };

  /* Drawing ----------------------------------------------------------------- */

  const cell = (context, x, y, width, height) => {
    context.beginPath();
    context.roundRect(x, y, width, height, Math.min(3, width / 3));
  };

  const drawRoll = ({ id, canvas, context, box }) => {
    if (!box || !networks) return;
    const { width, height, ratio } = box;
    const wide = width / steps;
    const isInput = id === "input";
    const bottom = isInput ? height : height - box.strip;
    const top = isInput ? 24 : 4;
    const tall = (bottom - top - 4) / NOTES;
    const place = (t, note) => [
      t * wide + 0.75,
      top + (NOTES - 1 - note) * tall + 0.75,
      Math.max(1.5, wide - 1.5),
      tall - 1.5,
    ];
    const { said, held, on, end = steps } = results[id];
    const reach = Math.min(end, playhead ?? steps);
    const cueStep = tune.length + wait - 1;

    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);

    // Faint staff lines, one per note.
    context.fillStyle = colors.line;
    for (let note = 0; note < NOTES; note += 1) {
      context.fillRect(0, Math.round(top + (note + 0.5) * tall), width, 1);
    }

    if (isInput) {
      context.fillStyle = colors.ink;
      for (let t = 0; t < tune.length && t < reach; t += 1) {
        cell(context, ...place(t, tune[t]));
        context.fill();
      }
    } else {
      // The delay line: everything the network has of its past.
      const { taps, neurons } = networks[id].model;
      if (playhead !== null) {
        const from = Math.max(0, reach - taps);
        context.fillStyle = colors.wash;
        context.fillRect(from * wide, 0, (reach - from) * wide, bottom);
      }
      // What it holds of the tune under the silence.
      context.fillStyle = colors.accent;
      for (let i = 0; i < reach * NOTES; i += 1) {
        if (held[i] < 0.15) continue;
        context.globalAlpha = 0.6 * held[i];
        cell(context, ...place(Math.floor(i / NOTES), i % NOTES));
        context.fill();
      }
      context.globalAlpha = 1;
      // Where the tune belongs, then what the network says.
      context.strokeStyle = colors.soft;
      context.lineWidth = 1.25;
      tune.forEach((note, i) => {
        cell(context, ...place(tune.length + wait + i, note));
        context.stroke();
      });
      for (let t = 0; t < reach; t += 1) {
        if (said[t] >= NOTES) continue;
        const correct = tune[t - tune.length - wait] === said[t];
        context.fillStyle = correct ? colors.accent : colors.ink;
        cell(context, ...place(t, said[t]));
        context.fill();
      }
      // Which neurons are on, one thin row each.
      const row = (box.strip - 8) / neurons;
      context.fillStyle = colors.faint;
      for (let t = 0; t < reach; t += 1) {
        for (let n = 0; n < neurons; n += 1) {
          if (on[t * neurons + n]) context.fillRect(t * wide, bottom + 8 + n * row, wide, row);
        }
      }
    }

    // The cue runs through every roll.
    const x = (cueStep + 1) * wide;
    context.fillStyle = colors.ink;
    context.fillRect(x - 1, isInput ? 20 : 0, 2, height);
    if (isInput) {
      context.font = "600 12px Inter, sans-serif";
      const label = "cue";
      const size = context.measureText(label).width + 16;
      const left = Math.min(width - size, Math.max(0, x - size / 2));
      cell(context, left, 0, size, 20);
      context.fill();
      context.fillStyle = colors.surface;
      context.textBaseline = "middle";
      context.fillText(label, left + 8, 10.5);
    }
    canvas.dataset.ready = "";
  };

  const draw = () => rolls.forEach(drawRoll);

  /* Playing ----------------------------------------------------------------- */

  let moving = false;
  const stop = () => {
    moving = false;
    playhead = null;
    playButton.textContent = "Play";
    player.classList.remove("is-playing");
  };

  const play = () => {
    moving = true;
    playhead = 0;
    playButton.textContent = "Stop";
    player.classList.add("is-playing");
    find("verdict").textContent =
      `The shaded window is all a network has of its past: its own last ${networks.many.taps} outputs.`;
    const token = {};
    play.token = token;
    let previous = performance.now();
    let clock = 0;
    const answer = tune.length + wait;
    const end = Math.max(results.fixed.end, results.many.end);
    // Notes take their time; the silence passes faster.
    const pace = (t) => (t < tune.length || t >= answer - 1 ? 190 : 75);
    const frame = (now) => {
      if (!moving || play.token !== token) return;
      clock += Math.min(now - previous, 100);
      previous = now;
      while (playhead < end && clock >= pace(playhead)) {
        clock -= pace(playhead);
        const t = playhead;
        playhead += 1;
        if (t < tune.length) sing(tune[t]);
        for (const [id, octave, level] of [["many", 1, 0.16], ["fixed", 0.5, 0.13]]) {
          const { said, end: last } = results[id];
          if (t < last && said[t] < NOTES) sing(said[t], octave, level);
        }
      }
      if (playhead >= end) {
        stop();
        find("verdict").textContent = verdict();
        draw();
        return;
      }
      draw();
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  };

  const change = (next) => {
    touched = true;
    stop();
    if (next.tune) tune = next.tune;
    if (next.wait) wait = Math.min(MAX_WAIT, Math.max(MIN_WAIT, next.wait));
    if (!networks) return;
    compute();
    find("verdict").textContent = verdict();
    draw();
  };

  /* Controls ---------------------------------------------------------------- */

  KEYS.forEach(([name], note) => {
    const key = document.createElement("button");
    key.type = "button";
    key.className = "key";
    key.textContent = name;
    key.setAttribute("aria-label", note === NOTES - 1 ? "High C" : name);
    key.addEventListener("click", () => {
      sing(note);
      change({ tune: [...tune.slice(1), note] });
    });
    find("keys").append(key);
  });

  find("next").addEventListener("click", () => {
    const random = Array.from({ length: tune.length }, () => Math.floor(Math.random() * NOTES));
    change({ tune: TUNES[nextTune] ?? random });
    nextTune = (nextTune + 1) % (TUNES.length + 1);
  });

  Object.assign(slider, { min: MIN_WAIT, max: MAX_WAIT, step: 1, value: wait });
  slider.addEventListener("input", () => change({ wait: Number(slider.value) }));

  playButton.addEventListener("click", () => {
    if (!networks) return;
    touched = true;
    if (moving) {
      stop();
      find("verdict").textContent = verdict();
      draw();
    } else play();
  });

  soundButton.addEventListener("click", () => {
    if (audio) {
      audio.close();
      audio = null;
    } else audio = new AudioContext();
    soundButton.textContent = audio ? "Sound on" : "Sound off";
    soundButton.setAttribute("aria-pressed", String(Boolean(audio)));
    if (audio) sing(tune[0]);
  });

  // Drag sideways on the rolls to move the cue.
  for (const { canvas } of rolls) {
    const drag = (event) => {
      const at = Math.round((event.offsetX / canvas.offsetWidth) * steps) - tune.length;
      const next = Math.min(MAX_WAIT, Math.max(MIN_WAIT, at));
      if (next !== wait) change({ wait: next });
    };
    canvas.addEventListener("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      if (event.pointerType === "mouse") drag(event);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (canvas.hasPointerCapture(event.pointerId)) drag(event);
    });
  }

  /* Setting up -------------------------------------------------------------- */

  const recolor = () => {
    const color = (name, alpha = 1) =>
      `rgb(${readColor(player, name).map(Math.round).join(" ")} / ${alpha})`;
    colors = {
      ink: color("--ink"),
      soft: color("--ink-soft"),
      faint: color("--ink-faint", 0.6),
      line: color("--ink-faint", 0.16),
      accent: color("--accent"),
      wash: color("--accent", 0.14),
      surface: color("--surface"),
    };
  };

  const measure = () => {
    for (const roll of rolls) {
      const { offsetWidth: width, offsetHeight: height } = roll.canvas;
      if (!width) continue;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      roll.canvas.width = Math.round(width * ratio);
      roll.canvas.height = Math.round(height * ratio);
      roll.box = { width, height, ratio, strip: 38 };
    }
    draw();
  };

  const load = async () => {
    const response = await fetch(section.dataset.source);
    if (!response.ok) throw new Error(`Networks not found: ${response.status}`);
    const data = await response.json();
    networks = Object.fromEntries(
      ["fixed", "many"].map((id) => [
        id,
        { model: new Narx(data[id]), waits: data[id].waits, taps: data[id].taps },
      ]),
    );
    steps = MAX_WAIT + tune.length * 2;
    recolor();
    compute();
    find("verdict").textContent = verdict();
    measure();
    new ResizeObserver(measure).observe(find("rolls"));
    new MutationObserver(() => {
      recolor();
      draw();
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    if (calm) return;
    // Played once, silently, when it comes into view.
    new IntersectionObserver(
      ([entry], observer) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        if (!touched) play();
      },
      { threshold: 0.7 },
    ).observe(find("rolls"));
  };

  player.hidden = false;
  new IntersectionObserver(
    ([entry], observer) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      load().catch((error) => {
        player.hidden = true; // the text still tells the story
        window.ScrollTrigger?.refresh(); // the sections below have moved up
        console.warn(error);
      });
    },
    { rootMargin: "900px 0px" },
  ).observe(section);
}

const section = document.querySelector("[data-tune]");
if (section) start(section);
