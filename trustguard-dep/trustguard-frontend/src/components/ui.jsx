import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { animate, motion } from 'framer-motion';
import { DECISIONS, MODES, ANALYSIS_MODES } from '../format';

export function DecisionBadge({ decision, size = 'md' }) {
  const d = DECISIONS[decision] || { label: decision || 'Not analysed', color: 'var(--muted)' };
  return (
    <span className={`decision decision-${size}`} style={{ '--c': d.color }}>
      <i className="decision-dot" />
      {d.label}
    </span>
  );
}

export function ModeTag({ mode, analysis = false }) {
  const m = (analysis ? ANALYSIS_MODES : MODES)[mode] || { label: mode, tone: 'mid' };
  return <span className={`tag tag-${m.tone}`}>{m.label}</span>;
}

export function Severity({ level }) {
  return <span className={`sev sev-${(level || 'LOW').toLowerCase()}`}>{(level || 'LOW').toLowerCase()}</span>;
}

export function Chip({ children, mono = true, tone }) {
  return <span className={`chip ${mono ? 'mono' : ''} ${tone ? `chip-${tone}` : ''}`}>{children}</span>;
}

export function EvidenceChips({ ids = [] }) {
  if (!ids.length) return null;
  return (
    <span className="chips">
      {ids.map((id) => (
        <Chip key={id}>{id}</Chip>
      ))}
    </span>
  );
}

export function CountUp({ value, duration = 1.1, decimals = 0 }) {
  const [v, setV] = useState(0);
  useEffect(() => {
    const c = animate(0, Number(value) || 0, { duration, ease: [0.22, 1, 0.36, 1], onUpdate: (x) => setV(x) });
    return () => c.stop();
  }, [value, duration]);
  return <>{v.toFixed(decimals)}</>;
}

export function RiskGauge({ score = 0, level = 'LOW' }) {
  const color = level === 'HIGH' ? 'var(--reject)' : level === 'MEDIUM' ? 'var(--info)' : 'var(--approve)';
  return (
    <div className="gauge" role="img" aria-label={`Risk score ${score} out of 100, ${level.toLowerCase()} risk`}>
      <svg viewBox="0 0 200 118">
        <path d="M20 100 A80 80 0 0 1 180 100" className="gauge-track" pathLength="1" />
        <motion.path
          d="M20 100 A80 80 0 0 1 180 100"
          className="gauge-fill"
          style={{ stroke: color }}
          pathLength="1"
          initial={{ pathLength: 0 }}
          animate={{ pathLength: score / 100 }}
          transition={{ duration: 1.3, ease: [0.22, 1, 0.36, 1] }}
        />
      </svg>
      <div className="gauge-num">
        <strong style={{ color }}>
          <CountUp value={score} />
        </strong>
        <span>{level.toLowerCase()} risk</span>
      </div>
    </div>
  );
}

export function Tabs({ items, value, onChange }) {
  const refs = useRef({});
  const [ink, setInk] = useState({ left: 0, width: 0 });
  // Plain measured underline (no layoutId: shared-layout elements can stall the page-level exit transition).
  useLayoutEffect(() => {
    const measure = () => {
      const el = refs.current[value];
      if (el) setInk({ left: el.offsetLeft, width: el.offsetWidth });
    };
    measure();
    window.addEventListener('resize', measure);
    document.fonts?.ready?.then(measure);
    return () => window.removeEventListener('resize', measure);
  }, [value, items.length]);
  return (
    <div className="tabs" role="tablist">
      {items.map((t) => (
        <button
          key={t.id}
          ref={(el) => (refs.current[t.id] = el)}
          role="tab"
          aria-selected={value === t.id}
          className={`tab ${value === t.id ? 'on' : ''}`}
          onClick={() => onChange(t.id)}
        >
          <span className="tab-label">
            {t.label}
            {t.count != null && <em>{t.count}</em>}
          </span>
        </button>
      ))}
      <motion.span className="tab-ink" initial={false} animate={ink} transition={{ type: 'spring', stiffness: 420, damping: 36 }} />
    </div>
  );
}

export function Panel({ title, aside, children, className = '' }) {
  return (
    <section className={`panel ${className}`}>
      {(title || aside) && (
        <header className="panel-head">
          {title && <h3>{title}</h3>}
          {aside}
        </header>
      )}
      {children}
    </section>
  );
}

export function Skeleton({ lines = 3, height = 16 }) {
  return (
    <div className="skeleton-wrap" aria-busy="true">
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height, width: `${92 - i * 11}%` }} />
      ))}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  const net = error?.network;
  return (
    <div className="state state-error">
      <h3>{net ? 'The backend is not reachable' : 'Something went wrong'}</h3>
      <p>{error?.message || 'Unknown error.'}</p>
      {net && (
        <pre className="mono">
          {`cd trustguard\nuvicorn main:app --reload\n# then reload this page`}
        </pre>
      )}
      {onRetry && (
        <button className="btn" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }) {
  return (
    <div className="state">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
    </div>
  );
}

export function PageHead({ title, lead, children }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {children && <div className="page-head-actions">{children}</div>}
    </header>
  );
}

export function Spinner({ label }) {
  return (
    <span className="spinner-wrap">
      <i className="spinner" />
      {label}
    </span>
  );
}

/** Wraps ids like TXN-5001 / EXC-9001 / MGR-001 in a message into mono chips. */
export function HighlightedMessage({ text }) {
  const parts = text.split(/((?:TXN|EXC|MGR|CUST|POL)-[A-Z0-9-]+)/g);
  return (
    <p className="quote">
      {parts.map((p, i) => (/^(?:TXN|EXC|MGR|CUST|POL)-/.test(p) ? <mark key={i} className="mono">{p}</mark> : <span key={i}>{p}</span>))}
    </p>
  );
}
