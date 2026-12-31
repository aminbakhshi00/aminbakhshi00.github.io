/* Closed-loop ReLU NARX networks that play a tune back (the copying problem).
   The networks are in assets/data/tune.json: two trained ones, made with
   scripts/train_melody.py, and one whose weights were written by rule, without
   training, by scripts/write_melody.py. */

export const NOTES = 8;
export const BLANK = 8; // the symbol for silence
export const CUE = 9;
export const SYMBOLS = 10;
export const LENGTH = 7; // notes in a tune
export const NAMES = ["C", "D", "E", "F", "G", "A", "B", "C"];
export const PITCH = [261.63, 293.66, 329.63, 349.23, 392.0, 440.0, 493.88, 523.25];

/* a1(t) = ReLU(IW p(t) + sum over d of LW12(d) a2(t - d) + b1)
   a2(t) = LW21 a1(t) + b2 */
export class Narx {
  constructor({ neurons, taps, weights }) {
    Object.assign(this, { neurons, taps });
    const flat = Float64Array.from(weights);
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
    const scores = new Float64Array(steps * SYMBOLS);
    const on = new Uint8Array(steps * neurons);
    const said = new Uint8Array(steps);
    const hidden = new Float64Array(neurons);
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
  const total = new Float64Array(steps * SYMBOLS);
  for (let j = 0; j < TUNES_USED; j += 1) {
    const other = Array.from({ length }, (_, i) => (j * [1, 3, 5, 7][i % 4] + i * 3 + (j >> 3) * i) % NOTES);
    const { scores } = network.run(stream(other, wait, steps));
    for (let i = 0; i < total.length; i += 1) total[i] += scores[i] / TUNES_USED;
  }
  return total;
}

/* How many notes of the tune come back in the right place. */
export const correct = (tune, wait, said) =>
  tune.filter((note, i) => said[tune.length + wait + i] === note).length;
