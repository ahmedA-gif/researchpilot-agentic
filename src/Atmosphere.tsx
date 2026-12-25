import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

export function Atmosphere() {
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  useEffect(() => {
    const host = ref.current!;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0;
    function move(e: PointerEvent) {
      if (motion.matches || e.pointerType !== "mouse" || frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        host.style.setProperty(
          "--dx",
          (e.clientX / window.innerWidth - 0.5) * 36 + "px",
        );
        host.style.setProperty(
          "--dy",
          (e.clientY / window.innerHeight - 0.5) * 24 + "px",
        );
      });
    }
    function scroll() {
      const length = document.documentElement.scrollHeight - window.innerHeight;
      host.style.setProperty(
        "--progress",
        String(length > 0 ? Math.min(1, window.scrollY / length) : 0),
      );
    }
    scroll();
    const observer = new ResizeObserver(scroll);
    observer.observe(document.body);
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("scroll", scroll, { passive: true });
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("scroll", scroll);
    };
  }, []);
  const offset =
    Array.from(pathname).reduce((a, b) => a + b.charCodeAt(0), 0) % 90;
  return (
    <div ref={ref} className="atlas-light" aria-hidden="true">
      <div className="atlas-progress" />
      <svg viewBox="0 0 1440 430" key={pathname} preserveAspectRatio="none">
        {Array.from({ length: 32 }, (_, i) => (
          <path
            key={i}
            pathLength="1"
            d={`M-80 ${130 + i * 6} C320 ${-100 + offset + i * 11}, 450 ${510 - offset - i * 9}, 860 ${200 + i} S 1120 ${-120 + offset + i * 10},1520 ${80 + i * 6}`}
            style={{ animationDelay: i * 14 + "ms" }}
          />
        ))}
      </svg>
    </div>
  );
}
