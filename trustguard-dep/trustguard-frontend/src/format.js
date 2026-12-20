export const money = (n, cur = 'USD') =>
  typeof n === 'number' ? new Intl.NumberFormat('en-US', { style: 'currency', currency: cur }).format(n) : '—';

export const dateOnly = (iso) =>
  iso ? new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—';

export const dateTime = (iso) =>
  iso ? new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z').toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—';

export const daysAgo = (iso) => {
  if (!iso) return '';
  const t = new Date(iso.endsWith('Z') ? iso : iso + 'Z').getTime();
  const d = Math.round((Date.now() - t) / 86400000);
  if (d === 0) return 'today';
  return d > 0 ? `${d} days ago` : `in ${-d} days`;
};

export const humanize = (code = '') => {
  const s = code.replaceAll('_', ' ').toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
};

export const DECISIONS = {
  APPROVE: { label: 'Approve', color: 'var(--approve)', hint: 'Within policy, or cured by a verified exception.' },
  REJECT: { label: 'Reject', color: 'var(--reject)', hint: 'Breaks policy, or the claim is contradicted by records.' },
  REQUEST_INFORMATION: { label: 'Request information', color: 'var(--info)', hint: 'Evidence is missing. Not a rejection.' },
  ESCALATE: { label: 'Escalate', color: 'var(--escalate)', hint: 'Trusted records conflict, or the pattern needs a human.' },
};

export const MODES = {
  GEMINI: { label: 'AI', tone: 'ai' },
  GEMINI_WITH_RULE_GUARDRAILS: { label: 'AI with rule guardrails', tone: 'ai' },
  RULE_BASED_FALLBACK: { label: 'Rule-based fallback, no AI ran', tone: 'fallback' },
};

export const ANALYSIS_MODES = {
  AI_ASSISTED: { label: 'AI assisted', tone: 'ai' },
  PARTIAL_FALLBACK: { label: 'Partial fallback', tone: 'mid' },
  FULL_RULE_BASED_FALLBACK: { label: 'Rule-based fallback', tone: 'fallback' },
};

export const COMPONENT_LABELS = {
  INTAKE_AND_SANITIZATION: 'Intake and sanitisation',
  CLAIM_EXTRACTION_AGENT: 'Claim extraction agent',
  EVIDENCE_RETRIEVAL: 'Evidence retrieval',
  EVIDENCE_VERIFICATION_AGENT: 'Evidence verification agent',
  DECEPTION_SIGNAL_AGENT: 'Deception signal agent',
  DECISION_ENGINE: 'Decision engine',
  EXPLANATION_AGENT: 'Explanation agent',
};
