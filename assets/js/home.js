/* The home page: three works, one after another. Each part is an addition; the
   page reads as plain text without any of this. */
import { ScrollTrigger, calm, gsap } from "./kit.js";
import { startOpening } from "./opening.js";
import { startMagnet } from "./magnet.js";
import { startBoxes } from "./box.js";
import { startUndo } from "./undo.js";
import { startCell, startZoom } from "./layers.js";

const page = (name) => document.querySelector(`[data-${name}]`);

/* Load a part shortly before it is needed. If it fails, its text stays. */
const near = (element, start) =>
  new Promise((resolve) => {
    new IntersectionObserver(
      ([entry], observer) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        resolve(
          start().catch((error) => {
            console.warn(error.message);
            return null;
          }),
        );
      },
      { rootMargin: "150% 0px" },
    ).observe(element);
  });

/* Orange arrives as a wave that floods the window. */
function flood(cover) {
  gsap.fromTo(
    page("flood-disc"),
    { scale: 0 },
    {
      scale: 1,
      ease: "power1.in",
      scrollTrigger: { trigger: cover, start: "top 72%", end: "top -4%", scrub: 0.4 },
    },
  );
  gsap.from(cover.querySelector(".cover-inner"), {
    opacity: 0,
    y: 60,
    scrollTrigger: { trigger: cover, start: "top 24%", toggleActions: "play none none reverse" },
    duration: 0.5,
    ease: "power2.out",
  });
}

/* Carbon arrives ply by ply, from alternate sides. */
function stackPlies(cover) {
  gsap.fromTo(
    cover.querySelectorAll(".plies i"),
    { xPercent: (i) => (i % 2 ? 101 : -101) },
    {
      xPercent: 0,
      ease: "power2.out",
      stagger: { each: 0.12, from: "end" },
      scrollTrigger: { trigger: cover, start: "top 78%", end: "top top", scrub: 0.4 },
    },
  );
  gsap.from(cover.querySelector(".cover-inner"), {
    opacity: 0,
    y: 60,
    scrollTrigger: { trigger: cover, start: "top 22%", toggleActions: "play none none reverse" },
    duration: 0.5,
    ease: "power2.out",
  });
}

/* Headings open to their full width as they arrive. */
function stretch(headings) {
  for (const heading of headings) {
    gsap.from(heading, {
      fontStretch: "75%",
      opacity: 0,
      duration: 0.8,
      ease: "expo.out",
      clearProps: "all",
      scrollTrigger: { trigger: heading, start: "top 86%", once: true },
    });
  }
}

if (gsap && ScrollTrigger) {
  gsap.registerPlugin(ScrollTrigger);
  ScrollTrigger.config({ ignoreMobileResize: true });
  // Drawings use the site font, so wait for it, but not for long.
  const font = document.fonts.load('800 40px "Mona Sans"');
  await Promise.race([font, new Promise((resolve) => setTimeout(resolve, 2500))]).catch(() => {});
  try {
    const works = { opening: startOpening(page("opening")) };
    window.works = works;
    if (!calm) {
      flood(page("flood"));
      stackPlies(page("plies"));
      stretch(document.querySelectorAll(".chapter h3, .cell > h3"));
    }
    works.undo = startUndo(page("undo"));
    works.zoom = startZoom(page("zoom"));
    works.cell = startCell(page("cell"));
    const magnet = page("magnet");
    works.magnet = near(magnet, () => startMagnet(magnet)).then((part) => {
      ScrollTrigger.refresh();
      return part;
    });
    works.boxes = near(magnet, () => startBoxes(magnet.parentElement)).then((part) => {
      ScrollTrigger.refresh();
      return part;
    });
    works.lines = works.boxes.then((part) => part?.lines).then((lines) => {
      ScrollTrigger.refresh();
      return lines;
    });
    ScrollTrigger.refresh();
  } catch (error) {
    window.giveUp(); // back to the plain page
    throw error;
  }
}
