/* A wave field that can be stepped backward exactly.
 *
 * The state is two frames of 32-bit integers. One step of the leapfrog scheme is
 *
 *     next = 2 * now - before + trunc(laplacian(now) / 4)
 *
 * The rounded term depends only on `now`, and `now` is still in memory after the
 * step, so the same expression with the frames swapped gives `before` back bit
 * for bit. No history is stored, except for the inputs a visitor adds.
 *
 * This illustrates reversible time stepping. It is not the REMAT integrator. */

export const UNIT = 2 ** 24;

export class WaveField {
  constructor(cols, rows, { blocked = null, freeEdges = false } = {}) {
    this.cols = cols;
    this.rows = rows;
    this.size = cols * rows;
    this.blocked = blocked;
    // One extra cell stays at zero and stands in for the outside of the domain.
    this.now = new Int32Array(this.size + 1);
    this.before = new Int32Array(this.size + 1);
    this.start = new Int32Array(this.size + 1);
    this.step = 0;
    this.inputs = [];
    this.links = this.#link(freeEdges);
  }

  /* Neighbour indices. A blocked neighbour links a cell to itself, which makes
     the wall of a hole traction free. */
  #link(freeEdges) {
    const { cols, rows, size, blocked } = this;
    const links = new Int32Array(size * 4);
    const outside = size;
    for (let y = 0; y < rows; y += 1) {
      for (let x = 0; x < cols; x += 1) {
        const i = y * cols + x;
        const neighbours = [
          x > 0 ? i - 1 : -1,
          x < cols - 1 ? i + 1 : -1,
          y > 0 ? i - cols : -1,
          y < rows - 1 ? i + cols : -1,
        ];
        for (let k = 0; k < 4; k += 1) {
          let j = neighbours[k];
          if (blocked?.[i]) j = outside;
          else if (j < 0) j = freeEdges ? i : outside;
          else if (blocked?.[j]) j = i;
          links[i * 4 + k] = j;
        }
      }
    }
    return links;
  }

  load(initial) {
    for (let i = 0; i < this.size; i += 1) {
      this.start[i] = this.blocked?.[i] ? 0 : initial[i];
    }
    this.now.set(this.start);
    this.before.set(this.start);
    this.step = 0;
    this.inputs.length = 0;
  }

  /* The one update rule, used in both directions. */
  #kernel(target, source) {
    const { links, size } = this;
    for (let i = 0, k = 0; i < size; i += 1, k += 4) {
      const u = source[i];
      const laplacian =
        source[links[k]] + source[links[k + 1]] + source[links[k + 2]] + source[links[k + 3]] - 4 * u;
      target[i] = 2 * u - target[i] + ((laplacian / 4) | 0);
    }
    const swap = this.now;
    this.now = this.before;
    this.before = swap;
  }

  forward() {
    this.#kernel(this.before, this.now);
    this.step += 1;
  }

  backward() {
    if (this.step === 0) return;
    while (this.inputs.length && this.inputs[this.inputs.length - 1].step === this.step) {
      this.#bump(this.inputs.pop(), -1);
    }
    this.#kernel(this.now, this.before);
    this.step -= 1;
  }

  /* Push the surface. The input is logged so that it can be taken out again.
     The shape is a crest inside a trough with no net volume, and both frames move
     together, so a push sends out rings instead of flooding the field. */
  push(x, y, radius, height) {
    this.forward();
    const input = { step: this.step, x: Math.round(x), y: Math.round(y), radius, height };
    this.inputs.push(input);
    this.#bump(input, 1);
  }

  #bump({ x, y, radius, height }, sign) {
    const { cols, rows, now, before, blocked } = this;
    const reach = Math.ceil(radius * 3);
    for (let dy = -reach; dy <= reach; dy += 1) {
      for (let dx = -reach; dx <= reach; dx += 1) {
        const cx = x + dx;
        const cy = y + dy;
        if (cx < 0 || cy < 0 || cx >= cols || cy >= rows) continue;
        const i = cy * cols + cx;
        if (blocked?.[i]) continue;
        const r = (dx * dx + dy * dy) / (radius * radius);
        const change = sign * Math.round(height * (1 - r) * Math.exp(-r));
        now[i] += change;
        before[i] += change;
      }
    }
  }

  /* Move toward a step, computing at most `budget` steps in this call. */
  seek(target, budget = Infinity) {
    let left = budget;
    while (this.step < target && left > 0) {
      this.forward();
      left -= 1;
    }
    while (this.step > target && left > 0) {
      this.backward();
      left -= 1;
    }
    return this.step === target;
  }

  /* Cells whose integers differ from the starting state, in either frame. */
  mismatches() {
    let count = 0;
    for (let i = 0; i < this.size; i += 1) {
      if (this.now[i] !== this.start[i] || this.before[i] !== this.start[i]) count += 1;
    }
    return count;
  }
}

/* The same steps with the state held in 32-bit floats: run forward, run back,
   and return what is left over after subtracting the starting state. Yields
   between slices so that a page can stay responsive while it runs. */
export function* floatRoundTrip(field, steps, slice = 40) {
  const { size, links, start } = field;
  let now = new Float32Array(size + 1);
  let before = new Float32Array(size + 1);
  const origin = new Float32Array(size + 1);
  for (let i = 0; i < size; i += 1) origin[i] = start[i] / UNIT;
  now.set(origin);
  before.set(origin);

  const kernel = (target, source) => {
    for (let i = 0, k = 0; i < size; i += 1, k += 4) {
      const u = source[i];
      const laplacian =
        source[links[k]] + source[links[k + 1]] + source[links[k + 2]] + source[links[k + 3]] - 4 * u;
      target[i] = 2 * u - target[i] + laplacian / 4;
    }
  };
  for (let n = 0; n < steps; n += 1) {
    kernel(before, now);
    [now, before] = [before, now];
    if (n % slice === 0) yield;
  }
  for (let n = 0; n < steps; n += 1) {
    kernel(now, before);
    [now, before] = [before, now];
    if (n % slice === 0) yield;
  }

  const residual = new Float32Array(size);
  let mismatches = 0;
  let largest = 0;
  for (let i = 0; i < size; i += 1) {
    residual[i] = now[i] - origin[i];
    if (now[i] !== origin[i] || before[i] !== origin[i]) mismatches += 1;
    largest = Math.max(largest, Math.abs(residual[i]));
  }
  return { residual, mismatches, largest };
}

/* Rendering --------------------------------------------------------------- */

const VERTEX = `
attribute vec2 corner;
void main() { gl_Position = vec4(corner, 0.0, 1.0); }`;

const FRAGMENT = `
precision highp float;
uniform sampler2D state;
uniform vec2 grid;
uniform vec2 pixels;
uniform vec3 crest;
uniform vec3 trough;
uniform vec3 lattice;
uniform float latticeAlpha;
uniform vec4 fade;
uniform float quiet;
void main() {
  vec2 at = vec2(gl_FragCoord.x, pixels.y - gl_FragCoord.y) / pixels * grid;
  vec2 cell = floor(at);
  float raw = texture2D(state, (cell + 0.5) / grid).r * 255.0;
  float value = raw < 0.5 ? 0.0 : (raw - 128.0) / 127.0;
  float pitch = pixels.x / grid.x;
  float reach = length(fract(at) - 0.5) * pitch;
  float size = sqrt(abs(value));
  float radius = size * 0.5 * pitch;
  float dot_ = clamp(radius - reach + 0.5, 0.0, 1.0) * smoothstep(0.08, 0.3, size);
  // Below a few pixels per cell the lattice would alias, so it becomes a tone.
  float point = pitch < 3.5 ? 0.14 : clamp(0.09 * pitch - reach + 0.5, 0.0, 1.0);
  float seed = raw < 0.5 ? 0.0 : point * latticeAlpha;
  float down = at.y / grid.y;
  float shade = mix(quiet, 1.0, smoothstep(fade.x, fade.y, down) * (1.0 - smoothstep(fade.z, fade.w, down)));
  vec3 ink = value >= 0.0 ? crest : trough;
  float alpha = max(dot_, seed) * shade;
  gl_FragColor = vec4(mix(lattice, ink, step(seed, dot_)) * alpha, alpha);
}`;

const channels = (color) => color.match(/[\d.]+/g).slice(0, 3).map(Number);

/* Resolve any CSS colour, including custom properties, to 0-255 channels. */
export function readColor(element, property) {
  const probe = document.createElement("span");
  probe.style.color = `var(${property})`;
  probe.style.display = "none";
  element.append(probe);
  const color = channels(getComputedStyle(probe).color);
  probe.remove();
  return color;
}

export const mixColor = (a, b, t) => a.map((value, i) => value + (b[i] - value) * t);

const smoothstep = (low, high, value) => {
  const t = Math.min(1, Math.max(0, (value - low) / (high - low)));
  return t * t * (3 - 2 * t);
};

/* One dot per cell: the radius shows the size of the displacement, the tone its
   sign. `fade` holds four heights (0 top, 1 bottom): the field rises from `quiet`
   to full strength between the first two and sinks back between the last two.
   Drawn with WebGL, or on the CPU where that is unavailable. */
const LEVELS = 32;
const QUIET = 5; // below this level only the resting lattice point is drawn

export class DotRenderer {
  constructor(canvas, cols, rows, { fade = [-2, -1, 2, 3], quiet = 1, latticeAlpha = 0.5 } = {}) {
    this.canvas = canvas;
    this.cols = cols;
    this.rows = rows;
    this.fade = fade;
    this.quiet = quiet;
    this.latticeAlpha = latticeAlpha;
    this.bytes = new Uint8Array(cols * rows);
    this.gl = canvas.getContext("webgl", { alpha: true, antialias: false, premultipliedAlpha: true });
    if (this.gl) {
      this.#prepare();
      canvas.addEventListener("webglcontextlost", (event) => event.preventDefault());
      canvas.addEventListener("webglcontextrestored", () => {
        this.#prepare();
        if (this.last) this.draw(...this.last);
      });
    } else {
      this.context = canvas.getContext("2d");
    }
  }

  #prepare() {
    const { gl } = this;
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    gl.useProgram(program);

    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(program, "corner");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);

    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    for (const [name, value] of [
      [gl.TEXTURE_MIN_FILTER, gl.NEAREST],
      [gl.TEXTURE_MAG_FILTER, gl.NEAREST],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
    ]) gl.texParameteri(gl.TEXTURE_2D, name, value);

    this.uniform = Object.fromEntries(
      ["grid", "pixels", "crest", "trough", "lattice", "latticeAlpha", "fade", "quiet"].map((name) => [
        name,
        gl.getUniformLocation(program, name),
      ]),
    );
  }

  /* Change the number of cells while keeping the canvas and its context. */
  reshape(cols, rows) {
    this.cols = cols;
    this.rows = rows;
    this.bytes = new Uint8Array(cols * rows);
    this.last = null;
  }

  resize(width, height) {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    if (this.gl) {
      this.canvas.width = Math.round(width * ratio);
      this.canvas.height = Math.round(height * ratio);
    } else {
      this.tiny = (width / this.cols) * ratio < 3.5;
      this.pitch = Math.min(8, Math.max(3, Math.ceil((width / this.cols) * ratio)));
      this.canvas.width = this.cols * this.pitch;
      this.canvas.height = this.rows * this.pitch;
      this.#cutMasks();
    }
    // Resizing clears a canvas, so put the last frame back.
    this.sized = true;
    if (this.last) this.draw(...this.last);
  }

  /* `values` are displacements, `unit` the displacement drawn at full size. */
  draw(values, unit, colors, blocked = null) {
    this.last = [values, unit, colors, blocked];
    if (!this.sized) return;
    const { bytes, cols, rows, gl } = this;
    const gain = 127 / unit;
    for (let i = 0; i < bytes.length; i += 1) {
      const value = 128 + values[i] * gain;
      bytes[i] = blocked?.[i] ? 0 : value < 1 ? 1 : value > 255 ? 255 : value + 0.5;
    }
    if (!gl) {
      this.#stamp(colors);
      return;
    }
    const { uniform, canvas } = this;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.LUMINANCE, cols, rows, 0, gl.LUMINANCE, gl.UNSIGNED_BYTE, bytes);
    gl.uniform2f(uniform.grid, cols, rows);
    gl.uniform2f(uniform.pixels, canvas.width, canvas.height);
    for (const name of ["crest", "trough", "lattice"]) {
      gl.uniform3fv(uniform[name], colors[name].map((channel) => channel / 255));
    }
    gl.uniform1f(uniform.latticeAlpha, this.latticeAlpha);
    gl.uniform4fv(uniform.fade, this.fade);
    gl.uniform1f(uniform.quiet, this.quiet);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  /* The same dots without WebGL: stamp a prepared mask for each cell. */
  #stamp({ crest, trough, lattice }) {
    const { bytes, cols, rows, context, pitch, masks, fade, quiet } = this;
    const image = context.createImageData(cols * pitch, rows * pitch);
    const out = new Uint32Array(image.data.buffer);
    const pack = ([r, g, b]) => (Math.round(b) << 16) | (Math.round(g) << 8) | Math.round(r);
    const [high, low, rest] = [crest, trough, lattice].map(pack);
    for (let y = 0; y < rows; y += 1) {
      const depth = (y + 0.5) / rows;
      const open = smoothstep(fade[0], fade[1], depth) * (1 - smoothstep(fade[2], fade[3], depth));
      const shade = quiet + (1 - quiet) * open;
      for (let x = 0; x < cols; x += 1) {
        const byte = bytes[y * cols + x];
        if (byte === 0) continue;
        const value = (byte - 128) / 127;
        const level = Math.round(Math.sqrt(Math.abs(value)) * LEVELS);
        const dots = masks[Math.min(level, LEVELS)];
        const ink = level < QUIET ? rest : value > 0 ? high : low;
        const origin = (y * cols * pitch + x) * pitch;
        for (let k = 0; k < dots.length; k += 1) {
          const alpha = dots[k] * shade;
          if (alpha < 1) continue;
          out[origin + Math.floor(k / pitch) * cols * pitch + (k % pitch)] = (alpha << 24) | ink;
        }
      }
    }
    context.putImageData(image, 0, 0);
  }

  #cutMasks() {
    const { pitch, latticeAlpha, tiny } = this;
    this.masks = Array.from({ length: LEVELS + 1 }, (_, level) => {
      const quiet = level < QUIET;
      const radius = quiet ? Math.max(0.09 * pitch, 0.45) : (level / LEVELS) * 0.5 * pitch;
      return Float32Array.from({ length: pitch * pitch }, (__, k) => {
        if (quiet && tiny) return 255 * 0.14 * latticeAlpha;
        const reach = Math.hypot((k % pitch) + 0.5 - pitch / 2, Math.floor(k / pitch) + 0.5 - pitch / 2);
        return 255 * Math.min(1, Math.max(0, radius - reach + 0.5)) * (quiet ? latticeAlpha : 1);
      });
    });
  }
}
