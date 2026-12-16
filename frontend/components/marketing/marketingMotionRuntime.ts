import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

export function startMarketingMotion(root: HTMLElement) {
  gsap.registerPlugin(ScrollTrigger);

  const reveals = gsap.context(() => {
    if (window.scrollY === 0 && !root.contains(document.activeElement)) {
      gsap.from("[data-hero-reveal]", {
        y: 14,
        opacity: 0.85,
        duration: 0.55,
        stagger: 0.09,
        ease: "power2.out",
        clearProps: "transform,opacity",
      });
      gsap.from("[data-hero-image]", {
        scale: 1.045,
        duration: 0.9,
        ease: "power2.out",
        clearProps: "transform",
      });
    }

    for (const group of root.querySelectorAll("[data-scroll-reveal]")) {
      gsap.from(Array.from(group.children), {
        y: 12,
        duration: 0.45,
        stagger: 0.07,
        ease: "power2.out",
        immediateRender: false,
        clearProps: "transform",
        scrollTrigger: { trigger: group, start: "top 92%", once: true },
      });
    }
  }, root);

  const desktop = gsap.matchMedia();
  desktop.add("(min-width: 1024px) and (hover: hover) and (pointer: fine)", () => {
    let stopScroll: (() => void) | undefined;
    let cancelled = false;

    void import("lenis")
      .then(({ default: Lenis }) => {
        if (cancelled) return;
        const lenis = new Lenis({
          autoRaf: false,
          syncTouch: false,
          prevent: (node) => Boolean(node.closest("dialog, [role='dialog'], textarea, select")),
        });
        const frame = (seconds: number) => lenis.raf(seconds * 1000);
        lenis.on("scroll", ScrollTrigger.update);
        gsap.ticker.add(frame);
        stopScroll = () => {
          gsap.ticker.remove(frame);
          lenis.destroy();
        };
      })
      .catch(() => {
        // Native scrolling is available when the optional enhancement fails to load.
      });

    return () => {
      cancelled = true;
      stopScroll?.();
    };
  });

  return () => {
    desktop.revert();
    reveals.revert();
  };
}
