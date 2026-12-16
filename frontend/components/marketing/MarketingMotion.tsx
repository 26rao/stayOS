"use client";

import { useEffect, useRef, type ReactNode } from "react";

export function MarketingMotion({ children }: { children: ReactNode }) {
  const section = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const mountedSection = section.current;
    if (!mountedSection) return;

    const preference = window.matchMedia("(prefers-reduced-motion: no-preference)");
    let stopMotion: (() => void) | undefined;
    let generation = 0;

    const syncPreference = () => {
      const current = ++generation;
      stopMotion?.();
      stopMotion = undefined;
      if (!preference.matches) return;

      void import("./marketingMotionRuntime")
        .then(({ startMarketingMotion }) => {
          if (current === generation) stopMotion = startMarketingMotion(mountedSection);
        })
        .catch(() => {
          // Server-rendered content is visible and usable if the optional chunk fails.
        });
    };

    syncPreference();
    preference.addEventListener("change", syncPreference);
    return () => {
      generation++;
      preference.removeEventListener("change", syncPreference);
      stopMotion?.();
    };
  }, []);

  return (
    <div ref={section} className="min-h-screen bg-ivory text-ink">
      {children}
    </div>
  );
}
