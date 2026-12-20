import { useEffect, useRef } from 'react';
import { usePrefersReducedMotion } from '../hooks';

const PALETTE = ['139,156,255', '79,209,255', '255,122,198'];

/** Drifting evidence graph: nodes wander, link when close, and send verification pulses along links. */
export default function Background() {
  const ref = useRef(null);
  const reduced = usePrefersReducedMotion();

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext('2d');
    let w = 0, h = 0, raf = 0, nodes = [], pulses = [];
    const mouse = { x: -9999, y: -9999 };
    const LINK = 150;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      canvas.style.width = w + 'px';
      canvas.style.height = h + 'px';
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const count = Math.max(26, Math.min(86, Math.round((w * h) / 20000)));
      nodes = Array.from({ length: count }, () => ({
        x: Math.random() * w,
        y: Math.random() * h,
        vx: (Math.random() - 0.5) * 0.32,
        vy: (Math.random() - 0.5) * 0.32,
        r: 1 + Math.random() * 1.8,
        c: PALETTE[Math.floor(Math.random() * PALETTE.length)],
      }));
    };

    const frame = (animateIt) => {
      ctx.clearRect(0, 0, w, h);
      for (const n of nodes) {
        if (animateIt) {
          const dx = n.x - mouse.x, dy = n.y - mouse.y, d2 = dx * dx + dy * dy;
          if (d2 < 130 * 130 && d2 > 1) {
            const d = Math.sqrt(d2), f = (130 - d) / 130;
            n.vx += (dx / d) * f * 0.05;
            n.vy += (dy / d) * f * 0.05;
          }
          n.vx *= 0.995; n.vy *= 0.995;
          n.x += n.vx; n.y += n.vy;
          if (n.x < -20) n.x = w + 20; else if (n.x > w + 20) n.x = -20;
          if (n.y < -20) n.y = h + 20; else if (n.y > h + 20) n.y = -20;
        }
      }
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const a = nodes[i], b = nodes[j];
          const d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d < LINK) {
            ctx.strokeStyle = `rgba(${a.c},${(1 - d / LINK) * 0.22})`;
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          }
        }
        const m = Math.hypot(nodes[i].x - mouse.x, nodes[i].y - mouse.y);
        if (m < 170) {
          ctx.strokeStyle = `rgba(255,255,255,${(1 - m / 170) * 0.28})`;
          ctx.beginPath(); ctx.moveTo(nodes[i].x, nodes[i].y); ctx.lineTo(mouse.x, mouse.y); ctx.stroke();
        }
      }
      for (const n of nodes) {
        ctx.fillStyle = `rgba(${n.c},0.75)`;
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2); ctx.fill();
      }
      if (animateIt) {
        if (pulses.length < 6 && Math.random() < 0.03) {
          const a = nodes[Math.floor(Math.random() * nodes.length)];
          const near = nodes.filter((b) => b !== a && Math.hypot(a.x - b.x, a.y - b.y) < LINK);
          if (near.length) pulses.push({ a, b: near[Math.floor(Math.random() * near.length)], t: 0 });
        }
        pulses = pulses.filter((p) => (p.t += 0.014) < 1);
      }
      for (const p of pulses) {
        const x = p.a.x + (p.b.x - p.a.x) * p.t, y = p.a.y + (p.b.y - p.a.y) * p.t;
        const g = ctx.createRadialGradient(x, y, 0, x, y, 12);
        g.addColorStop(0, 'rgba(255,255,255,0.95)');
        g.addColorStop(0.3, `rgba(${p.a.c},0.5)`);
        g.addColorStop(1, `rgba(${p.a.c},0)`);
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(x, y, 12, 0, Math.PI * 2); ctx.fill();
      }
    };

    const loop = () => { frame(true); raf = requestAnimationFrame(loop); };
    const onMove = (e) => { mouse.x = e.clientX; mouse.y = e.clientY; };
    const onLeave = () => { mouse.x = mouse.y = -9999; };

    resize();
    if (reduced) frame(false); else loop();
    window.addEventListener('resize', resize);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerleave', onLeave);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerleave', onLeave);
    };
  }, [reduced]);

  return (
    <div className="bg" aria-hidden="true">
      <div className="aurora"><i /><i /><i /><i /></div>
      <canvas ref={ref} />
      <div className="bg-vignette" />
    </div>
  );
}
