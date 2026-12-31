/* The black boxes. Each holds one network that must play a tune back after a
   silence. Open it and you see how the network keeps the tune: the trained one
   sends it round its delay line, the written one stores it as a number. What is
   drawn inside is read from the network's own scores at every step. */
import {
  BLANK, CUE, LENGTH, NAMES, NOTES, Narx, PITCH, SYMBOLS, correct, stream, usualScores,
} from "./narx.js";
import { NIGHT, SUN, TAU, calm, clamp, fit, pause, ramp, sequence, ScrollTrigger, whileNear } from "./kit.js";

const TUNES = [
  [0, 0, 4, 4, 5, 5, 4], // Twinkle, Twinkle
  [2, 2, 3, 4, 4, 3, 2], // Ode to Joy
  [0, 1, 2, 0, 0, 1, 2], // Frère Jacques
];
const WHITE = "#ffffff";

/* One voice for the page, silent until a visitor turns it on. */
let audio = null;
const soundButtons = new Set();
const sing = (note, level = 0.16) => {
  if (!audio) return;
  const now = audio.currentTime;
  const voice = audio.createOscillator();
  const gain = audio.createGain();
  voice.type = "triangle";
  voice.frequency.value = PITCH[note];
  gain.gain.setValueAtTime(0, now);
  gain.gain.linearRampToValueAtTime(level, now + 0.012);
  gain.gain.exponentialRampToValueAtTime(0.001, now + 0.42);
  voice.connect(gain).connect(audio.destination);
  voice.start(now);
  voice.stop(now + 0.45);
};
const toggleSound = () => {
  if (audio) {
    audio.close();
    audio = null;
  } else audio = new AudioContext();
  for (const button of soundButtons) {
    button.textContent = audio ? "Sound on" : "Sound off";
    button.setAttribute("aria-pressed", String(Boolean(audio)));
  }
};

const write = (context, text, x, y, size, { weight = 760, width = "normal", align = "center" } = {}) => {
  context.font = `${weight} ${width} ${size}px "Mona Sans", sans-serif`;
  context.textAlign = align;
  context.textBaseline = "alphabetic";
  context.fillText(text, x, y);
};

/* The trained network: what each delayed output holds of the tune. */
function insideLoop(network) {
  return {
    prepare(result, tune, wait, steps) {
      const usual = usualScores(network, wait, steps, LENGTH);
      let most = 0;
      const answer = result.said.findIndex((symbol) => symbol < NOTES);
      result.held = Array.from({ length: steps }, (_, t) => {
        if (result.said[t] < NOTES) return { note: result.said[t], strength: 1, said: true };
        let note = 0;
        let extra = 0;
        for (let k = 0; k < NOTES; k += 1) {
          const lift = result.scores[t * SYMBOLS + k] - usual[t * SYMBOLS + k];
          if (lift > extra) [note, extra] = [k, lift];
        }
        if (t < answer) most = Math.max(most, extra);
        return { note, strength: extra, said: false };
      });
      for (const held of result.held) if (!held.said) held.strength = Math.min(1, held.strength / most);
    },
    draw({ width: size, context }, result, at) {
      const t = Math.floor(at);
      const part = at - t;
      const [cx, cy, radius] = [size / 2, size * 0.51, size * 0.315];
      const bead = size * 0.062;
      context.strokeStyle = "#2a2c34";
      context.lineWidth = bead * 2.5;
      context.beginPath();
      context.arc(cx, cy, radius, 0, TAU);
      context.stroke();
      // The way out, at the top.
      const playing = result.held[t]?.said;
      context.fillStyle = playing ? SUN : "#2a2c34";
      context.beginPath();
      context.moveTo(cx - bead * 0.95, cy - radius - bead * 1.5);
      context.lineTo(cx + bead * 0.95, cy - radius - bead * 1.5);
      context.lineTo(cx, cy - radius - bead * 2.75);
      context.fill();
      for (let d = network.taps - 1; d >= 0; d -= 1) {
        const held = result.held[t - d];
        if (!held || held.strength < 0.12) continue;
        const angle = -Math.PI / 2 + ((d + ramp(part, 0.35, 1)) * TAU) / network.taps;
        const r = bead * (held.said ? 1.12 : 0.45 + 0.6 * held.strength);
        const [x, y] = [cx + radius * Math.cos(angle), cy + radius * Math.sin(angle)];
        context.fillStyle = held.said ? SUN : WHITE;
        context.globalAlpha = held.said ? 1 : 0.3 + 0.7 * held.strength;
        context.beginPath();
        context.arc(x, y, r, 0, TAU);
        context.fill();
        context.globalAlpha = 1;
        context.fillStyle = NIGHT;
        write(context, NAMES[held.note], x, y + r * 0.42, r * 1.2, { weight: 800 });
      }
      context.fillStyle = WHITE;
      write(context, String(t + 1), cx, cy + size * 0.045, size * 0.19, { weight: 820 });
      context.fillStyle = "#b9bcc6";
      write(context, "step", cx, cy + size * 0.105, size * 0.042, { weight: 600 });
    },
  };
}

/* The written network: one number, kept in the score of the cue symbol. */
function insideNumber() {
  return {
    prepare(result, tune, wait, steps) {
      result.number = Array.from({ length: steps }, (_, t) => -result.scores[t * SYMBOLS + CUE]);
    },
    draw({ width: size, context }, result, at, { tune, wait }) {
      const t = Math.floor(at);
      const answer = t - LENGTH - wait;
      const reading = answer >= 0 && answer < LENGTH;
      const writing = t < LENGTH;
      const digits = String(result.number[t] ?? "");
      const scale = size * 0.262;
      const each = size * 0.121;
      const left = (size - each * LENGTH) / 2;
      const y = size * 0.6;
      const kept = reading ? LENGTH - 1 - answer : digits.length;
      for (let i = 0; i < LENGTH; i += 1) {
        const shown = i < digits.length;
        context.fillStyle = !shown ? "#2a2c34" : i < kept ? WHITE : "#4a4d59";
        write(context, shown ? digits[i] : "0", left + each * (i + 0.5), y, scale, { weight: 820, width: "condensed" });
      }
      context.fillStyle = "#b9bcc6";
      const rule = writing
        ? `× 10 + ${tune[t] + 1}`
        : reading ? "read the first digit, move up" : "keep it";
      write(context, rule, size / 2, size * 0.7, size * 0.046, { weight: 640 });
      if (reading) {
        const note = result.said[t];
        context.fillStyle = SUN;
        write(context, `${note + 1} = ${NAMES[note]}`, size / 2, size * 0.31, size * 0.12, { weight: 820 });
      } else {
        context.fillStyle = "#b9bcc6";
        write(context, "C=1  D=2  E=3  F=4  G=5  A=6  B=7  C=8", size / 2, size * 0.31, size * 0.036, { weight: 600 });
      }
    },
  };
}

function startBox(stage, id, network, longest) {
  const find = (name) => stage.querySelector(`[data-box-${name}]`);
  const box = stage.querySelector(".box");
  const slider = find("slider");
  const playButton = find("play");
  const inside = id === "written" ? insideNumber() : insideLoop(network);
  const TRAINED = 19;

  let tune = TUNES[0];
  let nextTune = 1;
  let wait = TRAINED;
  let steps = 0;
  let result = null;
  let playhead = null; // steps, with a fraction; null shows the whole roll
  let opened = false;
  let toured = false; // the first run, which opens the box by itself
  stage.hidden = false;

  const end = () => {
    const cue = LENGTH + wait;
    const answers = result.said.findIndex((symbol) => symbol < NOTES);
    return Math.min(steps, Math.max(cue + LENGTH, answers + LENGTH));
  };

  const right = () => correct(tune, wait, result.said);

  const verdict = () => {
    const score = right();
    if (id === "written") {
      return `${score} of ${LENGTH} after ${wait} steps of silence. It holds ${result.number[LENGTH - 1]} until the cue, then reads it off.`;
    }
    const onset = result.said.findIndex((symbol) => symbol < NOTES) + 1;
    const away = Math.abs(wait - TRAINED);
    const lapse = `The tune goes round a loop of ${network.taps} steps, and the network plays it at step ${onset}, cue or no cue.`;
    if (wait === TRAINED && score === LENGTH) {
      return opened
        ? `Perfect score, wrong reason. ${lapse} Drag the cue and see.`
        : "7 of 7 on its test. Perfect. Now open the box.";
    }
    if (score === LENGTH) {
      return `Right, but by luck: the tune passes every ${network.taps} steps, and this cue falls in time with it.`;
    }
    if (onset === TRAINED + LENGTH + 1) {
      return `It still plays at step ${onset}, ${away} step${away > 1 ? "s" : ""} too ${wait > TRAINED ? "early" : "late"}. It learned the clock, not the cue.`;
    }
    return `${score} of ${LENGTH} right.`;
  };

  const compute = () => {
    steps = Math.max(LENGTH * 2 + wait, LENGTH * 2 + 40);
    // Leave room for an answer that comes late.
    result = network.run(stream(tune, wait, steps + LENGTH));
    inside.prepare(result, tune, wait, steps + LENGTH);
    find("score").textContent = `${right()} of ${LENGTH}`;
    find("wait").textContent = `${wait} steps`;
    slider.value = wait;
    slider.setAttribute("aria-valuetext", `${wait} steps`);
  };

  const show = () => {
    find("verdict").textContent = verdict();
    drawRoll(roll);
    drawInside(view);
  };

  /* The roll: what you play, the silence, the cue, and the answer. */
  const drawRoll = ({ width, height, context }) => {
    if (!width || !result) return;
    const wide = width / steps;
    const top = 30;
    const tall = (height - top) / NOTES;
    const reach = playhead === null ? steps : Math.floor(playhead) + 1;
    const place = (t, note) => {
      const inset = Math.min(1.5, wide * 0.12);
      context.beginPath();
      context.roundRect(
        t * wide + inset, top + (NOTES - 1 - note) * tall + 1.5,
        Math.max(1.2, wide - 2 * inset), tall - 3, Math.min(5, wide / 3),
      );
    };
    context.clearRect(0, 0, width, height);
    context.fillStyle = "#1a1bd6";
    context.beginPath();
    context.roundRect(0, top - 6, width, height - top + 6, 14);
    context.fill();
    const cue = LENGTH + wait;
    context.strokeStyle = "rgb(255 255 255 / 0.75)";
    context.lineWidth = 1.5;
    tune.forEach((note, i) => {
      if (cue + i < steps) {
        place(cue + i, note);
        context.stroke();
      }
      if (i < reach) {
        place(i, note);
        context.fillStyle = WHITE;
        context.fill();
      }
    });
    for (let t = 0; t < Math.min(reach, end()); t += 1) {
      const note = result.said[t];
      if (note >= NOTES) continue;
      place(t, note);
      context.fillStyle = tune[t - cue] === note ? SUN : NIGHT;
      context.fill();
    }
    const x = cue * wide;
    context.fillStyle = WHITE;
    context.fillRect(x - 2, 8, 4, height - 8);
    const tag = clamp(x, 27, width - 27);
    context.beginPath();
    context.roundRect(tag - 27, 0, 54, 25, 12.5);
    context.fill();
    context.fillStyle = "#2a2bff";
    write(context, "cue", tag, 17, 15, { weight: 760 });
    if (playhead !== null) {
      context.fillStyle = "rgb(255 255 255 / 0.5)";
      context.fillRect(playhead * wide, top - 6, 2, height - top + 6);
    }
  };

  /* Between runs the inside shows the moment the tune is stored. */
  const drawInside = ({ width, height, context }) => {
    if (!width || !result) return;
    context.clearRect(0, 0, width, height);
    const idle = id === "written" ? LENGTH + 1 : LENGTH + network.taps - 1;
    inside.draw({ width, context }, result, playhead ?? idle, { tune, wait });
  };

  const roll = fit(find("roll"), drawRoll);
  const view = fit(find("inside"), drawInside);

  /* Playing ------------------------------------------------------------------ */

  const keys = NAMES.map((name, note) => {
    const key = document.createElement("button");
    key.type = "button";
    key.textContent = name;
    key.setAttribute("aria-label", note === NOTES - 1 ? "High C" : name);
    key.addEventListener("click", () => {
      stop();
      sing(note, 0.2);
      tune = [...tune.slice(1), note];
      compute();
      show();
    });
    find("keys").append(key);
    return key;
  });
  const press = (note) => keys.forEach((key, i) => key.classList.toggle("is-down", i === note));

  const pace = (t) => {
    const cue = LENGTH + wait;
    const busy = t < LENGTH || t >= cue - 1 || result.said[Math.floor(t)] < NOTES;
    return busy ? 4.6 : Math.max(9, wait / 2.4); // steps per second
  };

  function stop() {
    playhead = null;
    playButton.textContent = "Play";
    press(-1);
  }
  const play = () => {
    playhead = 0;
    playButton.textContent = "Stop";
    sound(0);
  };
  const sound = (t) => {
    const note = t < LENGTH ? tune[t] : result.said[t];
    press(note < NOTES ? note : -1);
    if (note < NOTES) sing(note);
    else if (t === LENGTH + wait - 1 && audio) sing(NOTES - 1, 0.03);
  };
  const open = (yes) => {
    opened = yes;
    box.classList.toggle("is-open", yes);
    find("open").setAttribute("aria-expanded", String(yes));
    find("open").textContent = yes ? "Close" : "Open the box";
    find("verdict").textContent = verdict();
  };

  const tick = (seconds) => {
    if (playhead === null) return;
    const before = Math.floor(playhead);
    playhead += seconds * pace(playhead);
    if (Math.floor(playhead) !== before && playhead < end()) sound(Math.floor(playhead));
    if (playhead >= end()) {
      stop();
      if (!toured) {
        toured = true;
        setTimeout(() => open(true), 350);
      }
    }
    drawRoll(roll);
    drawInside(view);
  };

  Object.assign(slider, { min: 4, max: longest, step: 1, value: wait });
  const setWait = (value) => {
    toured = true;
    stop();
    wait = clamp(Math.round(value), 4, longest);
    compute();
    show();
  };
  slider.addEventListener("input", () => setWait(Number(slider.value)));
  const drag = (event) => {
    if (event.type === "pointermove" && !event.buttons) return;
    // The scale changes with long waits, so follow the pointer on a fixed one.
    setWait((event.offsetX / roll.width) * Math.max(steps, LENGTH * 2 + 40) - LENGTH);
  };
  roll.context.canvas.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse") event.target.setPointerCapture(event.pointerId);
    drag(event);
  });
  roll.context.canvas.addEventListener("pointermove", drag);
  playButton.addEventListener("click", () => {
    toured = true;
    if (playhead === null) play();
    else stop();
    show();
  });
  find("tune").addEventListener("click", () => {
    toured = true;
    stop();
    tune = TUNES[nextTune];
    nextTune = (nextTune + 1) % TUNES.length;
    compute();
    show();
    if (!calm) play();
  });
  find("sound").addEventListener("click", toggleSound);
  soundButtons.add(find("sound"));
  find("open").addEventListener("click", () => {
    toured = true;
    open(!opened);
  });

  compute();
  show();
  if (!calm) {
    whileNear(stage, tick, "0px");
    // Play once when the stage arrives, then open the box.
    ScrollTrigger.create({
      trigger: stage,
      start: "top 45%",
      once: true,
      onEnter: () => {
        if (!toured && playhead === null) play();
      },
    });
  }
  return {
    setWait,
    get state() {
      return { tune, wait, opened, playhead, right: right(), said: [...result.said], number: result.number?.[LENGTH - 1] };
    },
  };
}

/* The weights as a texture: white is positive, black is negative. ------------ */

function drawWeights({ width, height, context }, network, exact) {
  const { neurons, taps } = network;
  const columns = [];
  const take = (matrix, wide) => {
    for (let c = 0; c < wide; c += 1) columns.push((row) => matrix[row * wide + c]);
  };
  take(network.input, SYMBOLS);
  take(network.feedback, SYMBOLS * taps);
  columns.push((row) => network.hiddenBias[row]);
  for (let k = 0; k < SYMBOLS; k += 1) columns.push((row) => network.output[k * neurons + row]);
  // Wrap the columns into bands so that the cells come out nearly square.
  const across = Math.max(1, Math.round(Math.sqrt((columns.length * neurons * width) / height)));
  const bands = Math.max(1, Math.round(columns.length / across));
  const wide = Math.ceil(columns.length / bands);
  const cell = [width / wide, height / (bands * neurons)];
  const most = exact ? 8.2 : 1.6;
  context.fillStyle = "#1a1bd6";
  context.fillRect(0, 0, width, height);
  const gap = Math.min(...cell) > 6 ? 1 : 0;
  columns.forEach((value, index) => {
    const band = Math.floor(index / wide);
    for (let row = 0; row < neurons; row += 1) {
      const weight = value(row);
      const size = exact ? Math.log10(Math.abs(weight) + 1) : Math.sqrt(Math.abs(weight));
      if (!weight) continue;
      context.globalAlpha = clamp(size / most, exact ? 0.35 : 0, 1);
      context.fillStyle = weight > 0 ? WHITE : NIGHT;
      context.fillRect(
        (index % wide) * cell[0] + gap / 2, (band * neurons + row) * cell[1] + gap / 2,
        cell[0] - gap + (gap ? 0 : 0.4), cell[1] - gap + (gap ? 0 : 0.4),
      );
    }
  });
  context.globalAlpha = 1;
}

/* Notes right at every length of silence, measured here on the networks. ------ */

async function measureWaits(figure, networks) {
  const FROM = 4;
  const TO = 60;
  const random = sequence(11);
  const tunes = Array.from({ length: 12 }, () =>
    Array.from({ length: LENGTH }, () => Math.floor(random() * NOTES)),
  );
  const lines = {};
  for (const [id, network] of Object.entries(networks)) {
    lines[id] = [];
    for (let wait = FROM; wait <= TO; wait += 1) {
      let total = 0;
      for (const tune of tunes) {
        const { said } = network.run(stream(tune, wait, LENGTH * 2 + wait));
        total += correct(tune, wait, said);
      }
      lines[id].push(total / tunes.length);
      await pause();
    }
  }
  const styles = [
    ["fixed", "rgb(255 255 255 / 0.62)", 3, "Trained at one silence"],
    ["many", WHITE, 5, "Trained at many"],
    ["written", SUN, 9, "Written"],
  ];
  figure.hidden = false;
  fit(figure.querySelector("canvas"), ({ width, height, context }) => {
    context.clearRect(0, 0, width, height);
    context.fillStyle = "#1a1bd6";
    context.fillRect(0, 0, width, height);
    const [left, right, top, bottom] = [18, width - 18, 46, height - 40];
    const x = (wait) => left + ((wait - FROM) / (TO - FROM)) * (right - left);
    const y = (notes) => bottom - (notes / LENGTH) * (bottom - top);
    context.lineJoin = "round";
    context.lineCap = "round";
    for (const [id, color, weight] of styles) {
      context.strokeStyle = color;
      context.lineWidth = weight;
      context.beginPath();
      lines[id].forEach((notes, i) => context.lineTo(x(FROM + i), y(notes)));
      context.stroke();
    }
    const size = clamp(width / 38, 13, 17);
    context.fillStyle = SUN;
    write(context, "Written", right, top - 14, size, { align: "right" });
    context.fillStyle = WHITE;
    const many = lines.many.findIndex((notes, i) => i > 24 && notes < 5);
    write(context, "Trained at many", x(FROM + many) + 12, y(5), size, { align: "left" });
    write(context, "Trained at one", x(8.5), y(1.5), size, { align: "left" });
    context.fillStyle = "#e3e3ff";
    write(context, `${FROM} steps`, left, height - 13, size, { weight: 600, align: "left" });
    write(context, `${TO} steps`, right, height - 13, size, { weight: 600, align: "right" });
  });
  const share = (id) => `${Math.round((100 * lines[id].reduce((a, b) => a + b, 0)) / lines[id].length / LENGTH)}%`;
  figure.querySelector("[data-waits-text]").textContent =
    `Average from ${FROM} to ${TO} steps: written ${share("written")}, trained at many ${share("many")}, trained at one ${share("fixed")}.`;
  return lines;
}

export async function startBoxes(world) {
  const response = await fetch("assets/data/tune.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("The networks could not be loaded");
  const data = await response.json();
  const networks = Object.fromEntries(Object.entries(data).map(([id, spec]) => [id, new Narx(spec)]));
  const boxes = {};
  for (const stage of world.querySelectorAll("[data-box]")) {
    const id = stage.dataset.box;
    boxes[id] = startBox(stage, id, networks[id], id === "written" ? 200 : 40);
  }
  for (const canvas of world.querySelectorAll("[data-weights]")) {
    const id = canvas.dataset.weights;
    fit(canvas, (box) => drawWeights(box, networks[id], id === "written"));
  }
  const figure = world.querySelector("[data-waits]");
  const lines = new Promise((resolve) => {
    new IntersectionObserver(
      ([entry], observer) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        resolve(measureWaits(figure, networks));
      },
      { rootMargin: "120% 0px" },
    ).observe(world.querySelector("[data-compare]"));
  });
  return { networks, ...boxes, lines };
}
