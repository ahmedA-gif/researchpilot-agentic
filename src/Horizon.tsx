import { useEffect, useRef } from "react";

// A single decorative canvas, painted only while visible. The ridges move
// independently so the paper and its controls stay still during interaction.
export function Horizon({ paused = false }: { paused?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0,
      height = 0,
      frame = 0,
      last = 0,
      visible = false;
    let target = 0,
      offset = 0;
    function draw(time: number) {
      const c = ctx!;
      const w = width,
        h = height;
      if (!w || !h) return;
      const t = motion.matches ? 0 : time * 0.00045;
      offset = motion.matches ? 0 : offset + (target - offset) * 0.09;
      const x = w * 0.76 + offset * 18,
        y = h * 0.52 + Math.sin(t) * 4;
      const sky = c.createRadialGradient(x, y, 0, x, y, w * 0.82);
      sky.addColorStop(0, "#f4a563");
      sky.addColorStop(0.16, "#507977");
      sky.addColorStop(0.48, "#10404a");
      sky.addColorStop(1, "#081d2a");
      c.fillStyle = sky;
      c.fillRect(0, 0, w, h);
      for (let i = 1; i < 135; i++) {
        c.fillStyle =
          "rgba(255,246,210," + (0.37 + 0.26 * Math.sin(i + t * 3)) + ")";
        c.fillRect(
          (((i * 137.572) % 100) / 100) * w,
          (((i * i * 23.79) % 100) / 100) * h * 0.68,
          1.3,
          1.3,
        );
      }
      const radius = Math.min(w, h) * 0.115;
      for (let i = 1; i <= 4; i++) {
        c.beginPath();
        c.arc(x, y, radius * i, 0, Math.PI * 2);
        if (i === 1) {
          c.fillStyle = "#ffedbd";
          c.fill();
        } else {
          c.strokeStyle = "#ffedbd42";
          c.lineWidth = 0.75;
          c.stroke();
          const a = t * 0.19 * i + i * 4;
          c.beginPath();
          c.arc(
            x + radius * i * Math.cos(a),
            y + radius * i * Math.sin(a),
            2,
            0,
            Math.PI * 2,
          );
          c.fill();
        }
      }
      ["#487074", "#215561", "#103d4b", "#092c3b", "#081e2c"].forEach(
        (color, i) => {
          const ridge = new Path2D();
          for (let j = 0; j <= w + 4; j += 4) {
            const u = j / w + offset * 0.014 * i;
            const z =
              0.62 +
              0.072 * i +
              0.096 * Math.sin(6 * u + i * 2.2 + t * 0.4) +
              0.046 * Math.cos(14 * u - i + t * 0.36) +
              0.01 * Math.sin(32 * u + i + t);
            if (j === 0) ridge.moveTo(0, h * z);
            else ridge.lineTo(j, h * z);
          }
          const fill = new Path2D(ridge);
          fill.lineTo(w + 4, h);
          fill.lineTo(0, h);
          fill.closePath();
          c.fillStyle = color;
          c.fill(fill);
          c.save();
          c.lineWidth = 0.7;
          for (let k = 0; k < 21; k++) {
            c.strokeStyle = k === 0 ? "#ffe4aaab" : "#99e5d647";
            c.stroke(ridge);
            c.translate(0, 3 + k * 0.42);
          }
          c.restore();
        },
      );
    }
    function animate(time: number) {
      if (time - last > 33) {
        draw(time);
        last = time;
      }
      frame = requestAnimationFrame(animate);
    }
    function sync() {
      cancelAnimationFrame(frame);
      if (!visible || document.hidden) return;
      const scale = Math.min(2, devicePixelRatio);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = width * scale;
      canvas.height = height * scale;
      ctx!.setTransform(scale, 0, 0, scale, 0, 0);
      draw(performance.now());
      if (!motion.matches && !paused) frame = requestAnimationFrame(animate);
    }
    function move(e: PointerEvent) {
      const bounds = canvas.getBoundingClientRect();
      target = (e.clientX - bounds.left) / bounds.width - 0.5;
    }
    const host = canvas.parentElement!;
    const resize = new ResizeObserver(sync);
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      sync();
    });
    resize.observe(canvas);
    observer.observe(canvas);
    motion.addEventListener("change", sync);
    document.addEventListener("visibilitychange", sync);
    host.addEventListener("pointermove", move);
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      observer.disconnect();
      motion.removeEventListener("change", sync);
      document.removeEventListener("visibilitychange", sync);
      host.removeEventListener("pointermove", move);
    };
  }, [paused]);
  return <canvas className="horizon" ref={ref} aria-hidden="true" />;
}
