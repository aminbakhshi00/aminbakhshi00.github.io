/* One fiber in a small square of matrix, repeated without end, and pulled.

   The square is a grid of cells with a shear stiffness each. The displacement w
   along the fiber balances the stress in every cell. A cell that carries more than
   it can bear loses part of its stiffness and strength, and the stress moves on
   to its neighbours, until a crack has run around the fiber. This is a simplified simulation,
   not the method or the networks of the paper. */

export const GRID = 34;
const FIBRE = 8; // stiffness, matrix = 1
const SOFTER = 0.55; // stiffness left after each stage of damage
const WEAKER = 0.78; // strength left after each stage
const STAGES = 7;

/* A generator that stops after every solution, so that it can run in slices. */
export function* breakCell(random) {
  const size = GRID * GRID;
  const kind = new Uint8Array(size); // 1 inside the fiber
  const strength = new Float64Array(size);
  const stiffness = new Float64Array(size);
  const radius = GRID * (0.35 + 0.04 * random());
  const centre = [GRID * (0.4 + 0.2 * random()), GRID * (0.42 + 0.16 * random())];
  const away = (a, b) => {
    const d = Math.abs(a - b);
    return Math.min(d, GRID - d);
  };
  for (let i = 0; i < size; i += 1) {
    const [x, y] = [(i % GRID) + 0.5, Math.floor(i / GRID) + 0.5];
    kind[i] = Math.hypot(away(x, centre[0]), away(y, centre[1])) < radius ? 1 : 0;
    strength[i] = kind[i] ? Infinity : 0.78 + 0.44 * random();
    stiffness[i] = kind[i] ? FIBRE : 1;
  }
  const east = (i) => (i % GRID === GRID - 1 ? i + 1 - GRID : i + 1);
  const south = (i) => (i + GRID) % size;
  const E = Int32Array.from({ length: size }, (_, i) => east(i));
  const S = Int32Array.from({ length: size }, (_, i) => south(i));
  const gE = new Float64Array(size);
  const gS = new Float64Array(size);
  const joint = (a, b) => (2 * a * b) / (a + b);
  const w = new Float64Array(size);
  const [r, p, q] = [0, 1, 2].map(() => new Float64Array(size));

  /* Balance the stresses for a unit pull (conjugate gradients). */
  const solve = () => {
    for (let i = 0; i < size; i += 1) {
      gE[i] = joint(stiffness[i], stiffness[E[i]]);
      gS[i] = joint(stiffness[i], stiffness[S[i]]);
    }
    const apply = (out, v) => {
      out.fill(0);
      for (let i = 0; i < size; i += 1) {
        const a = gE[i] * (v[i] - v[E[i]]);
        const b = gS[i] * (v[i] - v[S[i]]);
        out[i] += a + b;
        out[E[i]] -= a;
        out[S[i]] -= b;
      }
    };
    apply(q, w);
    let rr = 0;
    for (let i = 0; i < size; i += 1) r[i] = -q[i];
    for (let i = 0; i < size; i += 1) {
      r[i] += gE[i];
      r[E[i]] -= gE[i];
    }
    for (let i = 0; i < size; i += 1) {
      p[i] = r[i];
      rr += r[i] * r[i];
    }
    for (let n = 0; n < 260 && rr > 1e-7; n += 1) {
      apply(q, p);
      let pq = 0;
      for (let i = 0; i < size; i += 1) pq += p[i] * q[i];
      const step = rr / pq;
      let next = 0;
      for (let i = 0; i < size; i += 1) {
        w[i] += step * p[i];
        r[i] -= step * q[i];
        next += r[i] * r[i];
      }
      for (let i = 0; i < size; i += 1) p[i] = r[i] + (next / rr) * p[i];
      rr = next;
    }
    /* Stress in each cell and the mean over the square. */
    const stress = new Float64Array(size);
    let mean = 0;
    const flux = (i) => gE[i] * (w[E[i]] - w[i] + 1);
    for (let i = 0; i < size; i += 1) {
      const west = i % GRID === 0 ? i + GRID - 1 : i - 1;
      const north = (i - GRID + size) % size;
      const sx = (flux(i) + flux(west)) / 2;
      const sy = (gS[i] * (w[S[i]] - w[i]) + gS[north] * (w[i] - w[north])) / 2;
      stress[i] = Math.hypot(sx, sy);
      mean += sx;
    }
    return { stress, mean: mean / size };
  };

  const stage = new Uint8Array(size);
  const events = []; // [pull, cell], in order
  const history = []; // [pull, stiffness of the square from there on]
  let pull = 0;
  let { stress, mean } = solve();
  const whole = mean;
  history.push([0, mean]);
  for (let n = 0; n < 260 && mean > 0.06 * whole; n += 1) {
    // The next cells to give are those closest to what they can bear.
    const order = [];
    for (let i = 0; i < size; i += 1) {
      if (!kind[i] && stage[i] < STAGES) order.push([strength[i] / stress[i], i]);
    }
    order.sort((a, b) => a[0] - b[0]);
    if (!order.length) break;
    pull = Math.max(pull, order[0][0]);
    for (const [needs, i] of order.slice(0, 9)) {
      if (needs > pull * 1.02) break;
      stage[i] += 1;
      stiffness[i] *= SOFTER;
      strength[i] *= WEAKER;
      events.push([pull, i]);
    }
    ({ stress, mean } = solve());
    history.push([pull, mean]);
    yield;
  }
  const last = pull * 1.04;
  /* The square at a given pull: damage in every cell, from 0 to 1. */
  const at = (now) => {
    let left = whole;
    for (const [from, value] of history) if (from <= now) left = value;
    const damage = new Float64Array(size).fill(1);
    for (const [from, i] of events) if (from <= now) damage[i] *= SOFTER;
    return { left: left / whole, stress: left * now, damage: damage.map((value) => 1 - value) };
  };
  return { kind, last, at, events: events.length };
}
