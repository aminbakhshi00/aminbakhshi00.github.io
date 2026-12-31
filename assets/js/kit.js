/* Small tools shared by the scripts on the home page. */

export const { gsap, ScrollTrigger } = window;
export const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
export const mix = (a, b, t) => a + (b - a) * t;
export const count = (value) => Math.round(value).toLocaleString("en-US");
export const TAU = Math.PI * 2;

export const NIGHT = "#0e0f13";
export const SUN = "#ffd23f";
export const ORANGE = "#ff5a1f";

/* 0 before `from`, 1 after `to`, smooth in between. */
export const ramp = (value, from, to) => {
  const t = clamp((value - from) / (to - from), 0, 1);
  return t * t * (3 - 2 * t);
};

/* A repeatable random sequence, so a picture can be drawn again. */
export const sequence = (seed) => () => {
  seed = (seed * 16807) % 2147483647;
  return seed / 2147483647;
};

/* Keep a canvas as sharp as its box and tell `draw` how large that is. */
export function fit(canvas, draw) {
  const context = canvas.getContext("2d");
  const box = { width: 0, height: 0, context };
  new ResizeObserver(() => {
    const { offsetWidth: width, offsetHeight: height } = canvas;
    if (!width || !height || (width === box.width && height === box.height)) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    Object.assign(box, { width, height });
    draw(box);
  }).observe(canvas);
  return box;
}

/* Call `tick(seconds)` on every frame, but only while the element is near. */
export function whileNear(element, tick, margin = "10% 0px") {
  const run = (time, delta) => tick(Math.min(delta, 50) / 1000);
  let running = false;
  new IntersectionObserver(
    ([entry]) => {
      if (entry.isIntersecting === running) return;
      running = entry.isIntersecting;
      if (running) gsap.ticker.add(run);
      else gsap.ticker.remove(run);
    },
    { rootMargin: margin },
  ).observe(element);
}

/* Run a heavy job when the page is idle, in small slices. */
export const pause = () =>
  new Promise((resolve) => {
    if (window.requestIdleCallback) requestIdleCallback(resolve, { timeout: 80 });
    else setTimeout(resolve);
  });
