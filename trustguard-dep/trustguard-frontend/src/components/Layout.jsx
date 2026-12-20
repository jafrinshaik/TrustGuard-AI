import { NavLink, Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { api } from '../api';
import { useAsync } from '../hooks';

const LINKS = [
  { to: '/', label: 'Overview', end: true },
  { to: '/cases', label: 'Cases' },
  { to: '/analyze', label: 'Analyze' },
  { to: '/history', label: 'History' },
  { to: '/pipeline', label: 'Pipeline' },
  { to: '/records', label: 'Records' },
  { to: '/admin', label: 'Admin' },
];

function Logo() {
  return (
    <Link to="/" className="logo" aria-label="TrustGuard home">
      <svg viewBox="0 0 32 32" width="28" height="28">
        <motion.path d="M16 3l11 4v8c0 7-5 12-11 14C10 27 5 22 5 15V7z" fill="none" stroke="url(#lg)" strokeWidth="2" strokeLinejoin="round"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.4, ease: 'easeInOut' }} />
        <motion.path d="M11 16l4 4 7-8" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 1, duration: 0.5 }} />
        <defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#8b9cff" /><stop offset="1" stopColor="#ff7ac6" /></linearGradient></defs>
      </svg>
      <span>TrustGuard</span>
    </Link>
  );
}

function HealthPill() {
  const { data, error, loading } = useAsync((s) => api.health(s), []);
  let tone = 'wait', text = 'Connecting…';
  if (!loading && error) { tone = 'down'; text = 'Backend offline'; }
  else if (data) {
    tone = data.gemini.configured ? 'ai' : 'fallback';
    text = data.gemini.configured ? 'AI online' : 'Rule-based mode';
  }
  return (
    <span className={`health health-${tone}`} title={data ? `Gemini: ${data.gemini.mode}` : error?.message}>
      <i />{text}
    </span>
  );
}

export default function Layout({ children }) {
  return (
    <>
      <header className="nav">
        <Logo />
        <nav aria-label="Primary">
          {LINKS.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className="nav-link">
              {({ isActive }) => (
                <>
                  {isActive && <motion.span layoutId="navpill" className="nav-pill" transition={{ type: 'spring', stiffness: 380, damping: 32 }} />}
                  <span className="nav-text">{l.label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>
        <HealthPill />
      </header>
      <main>{children}</main>
      <footer className="foot">
        <span>Signals are review aids, not proof of dishonesty. The decision engine is plain Python, and the AI can never override it.</span>
      </footer>
    </>
  );
}
