/* The opening: one thick line runs through three doors. It loops in the first,
   goes out and comes back in the second, and breaks in the third. On a wide
   screen, scrolling opens the first door until it fills the window. */
import { NIGHT, ORANGE, SUN, TAU, calm, clamp, fit, gsap, mix, ramp, ScrollTrigger, whileNear } from "./kit.js";

const WHITE = "#ffffff";
const FIBRE = "#d5d7de";

export function startOpening(opening) {
  const stage = opening.querySelector("[data-opening-stage]");
  const hello = opening.querySelector("[data-hello]");
  const doors = opening.querySelector("[data-doors]");
  const cover = opening.querySelector("[data-cover]");
  const panels = [...doors.querySelectorAll("[data-door]")];
  const labels = Object.fromEntries(
    [...cover.querySelectorAll("[data-loop-label]")].map((label) => [label.dataset.loopLabel, label]),
  );
  const wide = matchMedia("(min-width: 60.01rem)");
  const state = { open: 0 };
  let clock = calm ? 3.1 : 0;

  const gutter = () => parseFloat(getComputedStyle(cover).paddingRight);
  const thickness = (width) => clamp(width * 0.05, 16, 34);

  /* A line that sits down on a circle and goes once around it. */
  const drawLoop = (context, box, weight, small = false) => {
    const opened = small ? 1 : wide.matches ? state.open : 0;
    const y = box.y + box.height * mix(0.86, small ? 0.8 : 0.84, opened);
    const radius = Math.min(
      mix(box.width * 0.3, box.width * (small ? 0.24 : 0.15), opened),
      mix((y - box.y - (box.words ?? 0) - weight * 1.4) / 2, box.height * (small ? 0.37 : 0.31), opened),
      box.height * mix(0.3, 0.4, opened),
    );
    const x = box.x + box.width * mix(0.6, small ? 0.5 : 0.79, opened);
    const centre = y - radius;
    context.strokeStyle = WHITE;
    context.lineWidth = weight;
    context.beginPath();
    context.moveTo(box.x - weight, y);
    context.lineTo(box.x + box.width + weight, y);
    context.moveTo(x + radius, centre);
    context.arc(x, centre, radius, 0, TAU);
    context.stroke();

    // Beads: the signal comes in, goes round, and leaves.
    const before = x - box.x;
    const around = TAU * radius;
    const total = before + around + (box.x + box.width - x);
    const gap = weight * 2.1;
    const beads = Math.ceil(total / gap);
    const shift = (clock * 74) % gap;
    for (let i = 0; i < beads; i += 1) {
      const s = i * gap + shift;
      if (s > total) continue;
      const turn = Math.floor((clock * 74) / gap);
      const size = 0.5 + 0.5 * Math.sin((i - turn) * 0.9) * Math.cos((i - turn) * 0.23);
      let px;
      let py;
      if (s < before) [px, py] = [box.x + s, y];
      else if (s < before + around) {
        const angle = Math.PI / 2 - (s - before) / radius;
        [px, py] = [x + radius * Math.cos(angle), centre + radius * Math.sin(angle)];
      } else [px, py] = [x + s - before - around, y];
      context.fillStyle = s >= before && s < before + around ? "#ff5a1f" : "#2a2bff";
      context.beginPath();
      context.arc(px, py, weight * (0.12 + 0.26 * size), 0, TAU);
      context.fill();
    }

    if (opened > 0.7) {
      const show = ramp(opened, 0.8, 1);
      const put = (label, cx, cy, anchor) => {
        label.style.transform = `translate(${cx}px, ${cy}px) translate(${anchor}, -50%)`;
        label.style.opacity = show;
      };
      const under = y + weight * 1.1 + 18;
      if (small) put(labels.signal, 0, under, "0%");
      else put(labels.signal, (box.x + x - radius) / 2 + weight, under, "-50%");
      put(labels.loop, x, centre, "-50%");
      put(labels.answer, box.width - (small ? 0 : gutter()), under, "-100%");
    }
  };

  /* Out and back: the wave grows, stops, and undoes itself. */
  const drawWave = (context, box, weight) => {
    const period = 7;
    const t = (clock % period) / period;
    const time = t < 0.5 ? ramp(t, 0.02, 0.46) : 1 - ramp(t, 0.52, 0.96);
    const back = t > 0.49;
    const y = box.y + box.height * 0.86;
    const top = Math.min(box.height * 0.42, box.width * 0.7);
    context.lineWidth = weight;
    context.strokeStyle = NIGHT;
    context.beginPath();
    const at = (part) => {
      const envelope = Math.sin(Math.PI * part) ** 2;
      const height = envelope * time * (0.5 - 0.5 * Math.cos(part * TAU * 2.5 - time * 7));
      return [box.x + part * box.width, y - top * height];
    };
    context.moveTo(box.x - weight, y);
    for (let i = 0; i <= 90; i += 1) context.lineTo(...at(i / 90));
    context.lineTo(box.x + box.width + weight, y);
    context.stroke();
    for (let i = 0; i < 9; i += 1) {
      const part = ((i + time * 3) / 9) % 1;
      const [px, py] = at(part);
      context.fillStyle = back ? WHITE : ORANGE;
      context.beginPath();
      context.arc(px, py, weight * 0.26, 0, TAU);
      context.fill();
    }
  };

  /* The line opens into plies, and they break one after another. */
  const drawPlies = (context, box, weight) => {
    const period = 6.5;
    const t = (clock % period) / period;
    const load = ramp(t, 0.12, 0.7);
    const leave = ramp(t, 0.9, 1);
    const plies = 6;
    const thin = weight * 0.62;
    const y = box.y + box.height * 0.86;
    const room = (y - box.y - box.words - thin * 1.6) / (plies - 0.5); // below the words
    const space = Math.min(box.height * 0.088, thin * 2.1, room);
    context.lineWidth = thin;
    const bolt = [];
    for (let i = 0; i < plies; i += 1) {
      const level = y - i * space;
      const broken = ramp(load, i / plies, (i + 0.7) / plies) * (1 - leave);
      const jag = box.x + box.width * (0.62 + (i % 2 ? 0.045 : -0.03) + i * 0.012);
      const gap = broken * thin * 1.15;
      context.strokeStyle = FIBRE;
      context.globalAlpha = i % 2 ? 0.72 : 1;
      context.beginPath();
      context.moveTo(box.x - thin, y);
      context.bezierCurveTo(
        box.x + box.width * 0.1, y, box.x + box.width * 0.08, level, box.x + box.width * 0.22, level,
      );
      context.lineTo(jag - gap, level + broken * 3);
      context.moveTo(jag + gap, level - broken * 3);
      context.lineTo(box.x + box.width + thin, level);
      context.stroke();
      if (broken > 0.05) bolt.push([jag, level, broken]);
    }
    context.globalAlpha = 1;
    if (!bolt.length) return;
    context.strokeStyle = SUN;
    context.lineWidth = thin * 0.55;
    context.lineJoin = "miter";
    context.beginPath();
    context.moveTo(bolt[0][0] - thin * 0.4, y + space * 0.62);
    for (const [px, py] of bolt) context.lineTo(px, py);
    const [lx, ly, grown] = bolt[bolt.length - 1];
    context.lineTo(lx + thin * 0.3, ly - space * 0.6 * grown);
    context.stroke();
    context.lineJoin = "round";
  };

  const draw = ({ width, height, context }) => {
    if (!width) return;
    context.clearRect(0, 0, width, height);
    context.lineJoin = "round";
    const boxes = panels.map((panel) => ({
      x: panel.offsetLeft,
      y: panel.offsetTop,
      width: panel.offsetWidth,
      height: panel.offsetHeight,
      words: panel.firstElementChild.offsetHeight,
    }));
    const weight = thickness(boxes[0].width);
    [drawLoop, drawWave, drawPlies].forEach((figure, index) => {
      const box = boxes[index];
      if (box.width < 2) return;
      context.save();
      context.beginPath();
      context.rect(box.x, box.y, box.width, box.height);
      context.clip();
      figure(context, box, weight);
      context.restore();
    });
  };

  /* Without the scroll sequence the first cover has a loop of its own. */
  const loop = cover.querySelector("[data-loop]");
  const drawCover = ({ width, height, context }) => {
    if (!width) return;
    context.clearRect(0, 0, width, height);
    drawLoop(context, { x: 0, y: 0, width, height }, clamp(width * 0.05, 15, 30), true);
  };

  loop.classList.add("is-drawn");
  const box = fit(doors.querySelector("[data-doors-line]"), draw);
  const coverBox = fit(loop.querySelector("[data-loop-line]"), drawCover);
  if (calm) return { state };

  whileNear(doors, (seconds) => {
    clock += seconds;
    draw(box);
  });
  whileNear(loop, (seconds) => {
    if (wide.matches) return;
    clock += seconds;
    drawCover(coverBox);
  });

  /* The name settles into its two widths on arrival. */
  const lines = hello.querySelectorAll(".lockup-line");
  gsap.from(lines[0], { fontStretch: "110%", duration: 1.1, ease: "expo.out", clearProps: "fontStretch" });
  gsap.from(lines[1], { fontStretch: "75%", duration: 1.1, ease: "expo.out", clearProps: "fontStretch" });
  gsap.from(doors, { yPercent: 30, duration: 0.9, ease: "expo.out", clearProps: "transform" });

  const media = gsap.matchMedia();
  media.add("(min-width: 60.01rem)", () => {
    const rest = () => {
      const free = stage.offsetHeight - hello.offsetHeight;
      doors.style.setProperty("--rest", `${Math.max(free, stage.offsetHeight * 0.36)}px`);
    };
    rest();
    ScrollTrigger.addEventListener("refreshInit", rest);
    const names = doors.querySelectorAll(".door-text");
    const timeline = gsap
      .timeline({
        defaults: { ease: "none" },
        scrollTrigger: {
          trigger: opening,
          start: "top top",
          end: "bottom bottom",
          scrub: 0.5,
          onUpdate: ({ progress }) => doors.classList.toggle("is-opening", progress > 0.004),
        },
      })
      .to(names, { opacity: 0, duration: 0.14 }, 0.03)
      .to(hello, { yPercent: -40, opacity: 0, duration: 0.34, ease: "power1.in" }, 0.03)
      .to(state, { open: 1, duration: 0.6, ease: "power2.inOut" }, 0.06)
      .to(doors, { "--open": 1, duration: 0.6, ease: "power2.inOut" }, 0.06)
      .fromTo(cover, { opacity: 0 }, { opacity: 1, duration: 0.12 }, 0.6)
      .from(cover.querySelectorAll(".lockup-line"), { xPercent: -14, opacity: 0, duration: 0.2, stagger: 0.05, ease: "power2.out" }, 0.6)
      .to({}, { duration: 0.12 }, 0.88);

    /* The first door leads to its own cover, which is at the end of the scroll. */
    const enter = (event) => {
      event?.preventDefault();
      window.scrollTo({ top: timeline.scrollTrigger.end - 2, behavior: event ? "smooth" : "instant" });
      if (event) history.replaceState(null, "", "#narx");
    };
    panels[0].addEventListener("click", enter);
    if (location.hash === "#narx") requestAnimationFrame(() => enter());
    return () => {
      panels[0].removeEventListener("click", enter);
      ScrollTrigger.removeEventListener("refreshInit", rest);
      doors.classList.remove("is-opening");
      doors.removeAttribute("style");
      state.open = 0;
      for (const label of Object.values(labels)) label.removeAttribute("style");
    };
  });
  return { state };
}
