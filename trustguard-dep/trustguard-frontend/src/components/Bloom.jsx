import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { usePrefersReducedMotion } from '../hooks';

/** Where the next page should bloom from: the last pointer press / focused control. */
export const bloomOrigin = { x: typeof window === 'undefined' ? 600 : window.innerWidth / 2, y: 120 };

export function useBloomOrigin() {
  useEffect(() => {
    const down = (e) => { bloomOrigin.x = e.clientX; bloomOrigin.y = e.clientY; };
    const key = (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const el = document.activeElement;
      if (!el || el === document.body) return;
      const r = el.getBoundingClientRect();
      bloomOrigin.x = r.left + r.width / 2;
      bloomOrigin.y = r.top + r.height / 2;
    };
    window.addEventListener('pointerdown', down, true);
    window.addEventListener('keydown', key, true);
    return () => {
      window.removeEventListener('pointerdown', down, true);
      window.removeEventListener('keydown', key, true);
    };
  }, []);
}

const maxRadius = (x, y) =>
  Math.ceil(Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y))) + 40;

/** A page that blooms open from the click point; the outgoing page softly recedes. */
export function BloomPage({ children }) {
  const reduced = usePrefersReducedMotion();
  const [o] = useState(() => ({ x: Math.round(bloomOrigin.x), y: Math.round(bloomOrigin.y) }));
  const R = maxRadius(o.x, o.y);

  if (reduced) {
    return (
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
        {children}
      </motion.div>
    );
  }
  return (
    <motion.div
      className="bloom-page"
      initial={{ clipPath: `circle(0px at ${o.x}px ${o.y}px)`, opacity: 0.2, scale: 0.985, filter: 'blur(10px)' }}
      animate={{
        clipPath: `circle(${R}px at ${o.x}px ${o.y}px)`,
        opacity: 1,
        scale: 1,
        filter: 'blur(0px)',
        transitionEnd: { clipPath: 'none', filter: 'none' },
      }}
      exit={{ opacity: 0, scale: 1.015, filter: 'blur(8px)', transition: { duration: 0.28, ease: 'easeIn' } }}
      transition={{ duration: 0.95, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}

/** Petal ring that expands from the same origin, layered over the page while it opens. */
export function BloomRing({ routeKey }) {
  const reduced = usePrefersReducedMotion();
  const [o, setO] = useState(null);
  useEffect(() => {
    setO({ x: bloomOrigin.x, y: bloomOrigin.y, k: routeKey });
  }, [routeKey]);
  if (reduced || !o) return null;
  const size = maxRadius(o.x, o.y) * 2;
  return (
    <motion.div
      key={o.k}
      className="bloom-ring"
      style={{ left: o.x - size / 2, top: o.y - size / 2, width: size, height: size }}
      initial={{ scale: 0, opacity: 0.9, rotate: -25 }}
      animate={{ scale: 1, opacity: 0, rotate: 35 }}
      transition={{ duration: 1.15, ease: [0.22, 1, 0.36, 1] }}
    />
  );
}
