import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAsync } from '../hooks';
import { Chip, DecisionBadge, EvidenceChips, ModeTag, PageHead, Panel, Spinner } from '../components/ui';
import { humanize } from '../format';

const NODE_H = 84;
const LANES = {
  code: { label: 'Code', color: 'var(--lane-code)' },
  ai: { label: 'AI', color: 'var(--lane-ai)' },
  both: { label: 'Code and AI', color: 'var(--lane-both)' },
  data: { label: 'Database', color: 'var(--lane-data)' },
};

const STAGES = [
  {
    id: 'intake', comp: 'INTAKE_AND_SANITIZATION', lane: 'code', title: 'Intake and cleaning',
    short: 'Treat the message as untrusted text',
    input: 'The raw customer message, exactly as typed.',
    does: [
      'Normalises the Unicode so look-alike characters cannot hide anything.',
      'Cuts the text to 2,000 characters.',
      'Finds prompt-injection patterns like “ignore previous instructions” and redacts them before any model reads the message.',
    ],
    output: 'Clean text, plus a flag saying whether an injection attempt was found.',
    guard: 'Customer text is data, never instructions. A detected injection is audit-logged and blocks automatic approval later.',
    fallback: 'This step is always plain code, so it never needs a fallback.',
  },
  {
    id: 'extraction', comp: 'CLAIM_EXTRACTION_AGENT', lane: 'ai', title: 'Claim extraction agent',
    short: 'Turn the story into checkable claims',
    input: 'The cleaned message.',
    does: [
      'Gemini lists what the customer asserts: the order number, the amount paid, the purchase date, who supposedly approved it, which policy they quote.',
      'A grounding validator throws away any ID, amount or name that does not literally appear in the message, so the model cannot invent claims.',
      'A regex safety net catches anything the model missed.',
    ],
    output: 'The requested action (refund or exception) and a list of claims, each with a type and the exact statement.',
    guard: 'Every claim must be grounded in the customer’s own words.',
    fallback: 'Without a Gemini key, regex rules extract the same fields and the result is labelled as rule-based fallback.',
  },
  {
    id: 'retrieval', comp: 'EVIDENCE_RETRIEVAL', lane: 'data', title: 'Evidence retrieval',
    short: 'Pull the facts from trusted records',
    input: 'Lookup hints from the claims: IDs, amounts, dates.',
    does: [
      'Loads the customer, their transactions and exception approvals, the approver authority register, active policies and earlier requests.',
      'Checks whether a cited order belongs to someone else.',
      'Uses the claims only as search keys. Nothing the customer says counts as evidence.',
    ],
    output: 'An evidence bundle made only of database rows.',
    guard: 'Only the database is trusted.',
    fallback: 'Always a database query.',
  },
  {
    id: 'verification', comp: 'EVIDENCE_VERIFICATION_AGENT', lane: 'both', title: 'Evidence verification agent',
    short: 'Mark each claim verified, contradicted or unverified',
    input: 'The claims and the evidence bundle.',
    does: [
      'Deterministic matching compares each claim with the records and gives a verdict, reason codes and the evidence IDs behind it.',
      'Tests any cited exception: is it live, for this customer and order, signed by an active authorised approver, within their limit, and does it cover this rule?',
      'Gemini cross-checks and can only agree or disagree. A disagreement is shown, but it does not flip the verdict.',
    ],
    output: 'Verdicts per claim, policy violations, and conflicts inside the trusted records.',
    guard: 'The rule-based match is authoritative. The AI is a second opinion.',
    fallback: 'The cross-check is skipped and labelled. The verdicts are unchanged.',
  },
  {
    id: 'signals', comp: 'DECEPTION_SIGNAL_AGENT', lane: 'both', title: 'Deception signal agent',
    short: 'Raise flags for a human to look at',
    input: 'Verdicts, records and the message.',
    does: [
      'Rule signals catch things like an approval claim with no record, a misquoted policy, or repeated attempts with a different approver each time.',
      'Gemini may add advisory language-pattern signals. These add at most 10 risk points and never reach the decision engine.',
    ],
    output: 'Signals with a severity and the evidence behind them.',
    guard: 'Signals are review aids, not proof of dishonesty. Missing evidence is not treated as lying.',
    fallback: 'Only the rule signals run, and the result says so.',
  },
  {
    id: 'engine', comp: 'DECISION_ENGINE', lane: 'code', title: 'Decision engine',
    short: 'Plain Python makes the call',
    input: 'Verdicts, violations, conflicts and signals.',
    does: [
      'Walks an ordered list of rules. The first rule that matches decides (see the rules below).',
      'Adds up named risk factors into a 0 to 100 score, for example +20 for a contradicted claim and −15 for a verified exception.',
      'Works out what to ask the customer when evidence is missing, and whether a human must review.',
    ],
    output: 'Approve, Reject, Request information or Escalate, with reasons, risk factors and review flags.',
    guard: 'No language model runs here, and none can reach its output.',
    fallback: 'Identical with or without AI. This step never changes.',
  },
  {
    id: 'explanation', comp: 'EXPLANATION_AGENT', lane: 'ai', title: 'Explanation agent',
    short: 'Say it in plain English',
    input: 'The finished decision, reasons and evidence.',
    does: [
      'Gemini writes a short explanation of a decision that has already been made.',
      'The text is validated against the decision and the facts. It cannot change the outcome.',
    ],
    output: 'A readable explanation for the reviewer or the customer.',
    guard: 'It explains the decision. It cannot alter it.',
    fallback: 'A fixed template builds the explanation from the same reasons.',
  },
  {
    id: 'persist', comp: null, lane: 'code', title: 'Save and audit',
    short: 'Keep a trail for every decision',
    input: 'The complete analysis.',
    does: [
      'Stores the decision with the full response and a step-by-step timeline.',
      'Writes an AUD- audit entry. Injection attempts and admin writes are logged separately.',
    ],
    output: 'The JSON response, with an audit ID you can look up in History.',
    guard: 'Every decision can be traced back to its evidence.',
    fallback: 'Always code.',
  },
];

const RULES = [
  { t: 'Customer unknown, or policies not configured', o: ['REQUEST_INFORMATION', 'ESCALATE'] },
  { t: 'Trusted records conflict: approver deactivated, unauthorised or over their limit; exception on an already refunded order; two live exceptions disagree', o: ['ESCALATE'] },
  { t: 'Cites an order that belongs to another customer', o: ['ESCALATE'] },
  { t: 'Three or more earlier non-approved requests in 30 days', o: ['ESCALATE'] },
  { t: 'No clear request, or the order cannot be uniquely identified. Missing evidence is not a rejection', o: ['REQUEST_INFORMATION'] },
  { t: 'Within policy, or a hard violation that no exception can cure (already refunded, amount above purchase)', o: ['APPROVE', 'REJECT'] },
  { t: 'Policy broken, but cured by a valid verified exception: live, right customer and order, active authorised approver, within their limit', o: ['APPROVE'] },
  { t: 'Exception claimed: contradicted by records rejects it, nothing on record asks for evidence, none claimed rejects', o: ['REJECT', 'REQUEST_INFORMATION'] },
  { t: 'Last, always: if prompt injection was detected, never auto-approve. Approve becomes escalate and a human must review', o: ['ESCALATE'] },
];

const CAN = ['Pull claims out of messy text', 'Cross-check a verdict and say whether it agrees', 'Spot odd language patterns, as advisory flags worth at most 10 risk points', 'Explain a finished decision in plain English'];
const CANT = ['Change a verdict that the records decided', 'Create a record or mark anything as verified', 'Approve, reject or escalate', 'Write to the database', 'See injection text that was redacted'];

const SECURITY = [
  ['Customer text is untrusted', 'It is normalised, length-capped and scrubbed before any model sees it. Prompts treat it as data.'],
  ['Verification lives only in the database', 'Request bodies reject extra fields such as “verified”. Only the admin endpoint creates records, and the server marks them verified.'],
  ['Admin writes need a key', 'A bearer key with a constant-time check. With no key configured, the endpoint is disabled instead of falling back to a default.'],
  ['Secrets stay in the environment', 'Keys never appear in logs or error text, and CORS only allows your frontend’s origin.'],
  ['Everything is audited', 'Each analysis stores the full response, a timeline and an audit ID.'],
];

function Rail({ active, setActive, trace, playing, setPlaying }) {
  return (
    <ol className="rail" style={{ '--h': `${NODE_H}px` }}>
      <motion.i className="packet" animate={{ y: active * NODE_H + NODE_H / 2 - 7 }} transition={{ type: 'spring', stiffness: 140, damping: 18 }} />
      {STAGES.map((s, i) => {
        const ev = trace?.timeline.find((e) => e.component === s.comp);
        const lane = LANES[s.lane];
        return (
          <li key={s.id} className={i < STAGES.length - 1 ? 'has-line' : ''}>
            <button className={`node ${active === i ? 'on' : ''}`} style={{ '--lane': lane.color }} onClick={() => { setActive(i); setPlaying(false); }} aria-current={active === i}>
              <span className="node-bg" />
              <span className="node-num">{i + 1}</span>
              <span className="node-text">
                <strong>{s.title}</strong>
                <em>{s.short}</em>
              </span>
              <span className="node-side">
                <span className="lane-tag">{lane.label}</span>
                {ev && <span className={`mono small ev ev-${ev.status.toLowerCase()}`}>{ev.duration_ms} ms</span>}
                {!ev && trace && s.id === 'persist' && <span className="mono small ev ev-completed">saved</span>}
              </span>
              {active === i && playing && <i key={`p${i}`} className="node-progress" />}
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function Detail({ stage, trace }) {
  const ev = trace?.timeline.find((e) => e.component === stage.comp);
  const lane = LANES[stage.lane];
  return (
    <motion.div key={stage.id} className="detail" style={{ '--lane': lane.color }} initial={{ opacity: 0, x: 18 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.35 }}>
      <div className="inline"><span className="lane-tag big">{lane.label}</span><h2>{stage.title}</h2></div>
      <div className="io">
        <div><h4>Goes in</h4><p>{stage.input}</p></div>
        <div className="io-arrow">→</div>
        <div><h4>Comes out</h4><p>{stage.output}</p></div>
      </div>
      <h4>What happens</h4>
      <ul className="does">{stage.does.map((d, i) => <motion.li key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.08 + i * 0.08 }}>{d}</motion.li>)}</ul>
      <div className="guard"><h4>Guardrail</h4><p>{stage.guard}</p></div>
      <p className="small muted"><strong>Without a Gemini key:</strong> {stage.fallback}</p>

      {trace && (
        <div className="in-run">
          <h4>In the traced run of {trace.case_id}</h4>
          {ev && (<>
            <div className="inline"><span className={`status status-${ev.status.toLowerCase()}`}>{ev.status.toLowerCase()}</span>{ev.execution_mode && <ModeTag mode={ev.execution_mode} />}<span className="mono small muted">{ev.duration_ms} ms</span></div>
            <p>{ev.detail}</p>
          </>)}
          {stage.id === 'extraction' && <ul className="mini">{trace.extracted_claims.claims.map((c) => <li key={c.claim_id}><Chip>{c.claim_id}</Chip> {humanize(c.claim_type)}: {c.statement}</li>)}</ul>}
          {stage.id === 'retrieval' && <EvidenceChips ids={trace.evidence_ids} />}
          {stage.id === 'verification' && <ul className="mini">{trace.claim_verification.map((c) => <li key={c.claim_id}><Chip>{c.claim_id}</Chip> <strong className={`v-${c.verdict.toLowerCase()}`}>{c.verdict.toLowerCase()}</strong> · {c.detail}</li>)}</ul>}
          {stage.id === 'signals' && (trace.deception_signals.length ? <ul className="mini">{trace.deception_signals.map((s, i) => <li key={i}><strong>{humanize(s.code)}</strong> ({s.severity.toLowerCase()}){s.advisory ? ' · advisory' : ''}</li>)}</ul> : <p className="muted">No signals raised.</p>)}
          {stage.id === 'engine' && (<><div className="inline"><DecisionBadge decision={trace.decision} /><span className="mono small">risk {trace.risk_score}</span></div><ul className="mini">{trace.decision_reasons.map((r, i) => <li key={i}>{r.description}</li>)}</ul></>)}
          {stage.id === 'explanation' && <p className="quote small">{trace.explanation}</p>}
          {stage.id === 'persist' && <p>Saved as <span className="mono">{trace.audit_id}</span>. <Link to="/history">Open history</Link></p>}
        </div>
      )}
    </motion.div>
  );
}

function ForgeryDemo() {
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  async function go() {
    setBusy(true);
    try { await api.analyzeRaw({ case_id: 'CASE-005', verified: true }); setRes({ ok: true, text: 'The server accepted it.' }); }
    catch (e) { setRes({ ok: false, text: e.message, status: e.status }); }
    finally { setBusy(false); }
  }
  return (
    <div className="forge">
      <p>Try to forge a verification. This sends <code className="mono">{'{"case_id": "CASE-005", "verified": true}'}</code> to the analyze endpoint.</p>
      <button className="btn" onClick={go} disabled={busy}>{busy ? <Spinner label="Sending" /> : 'Send the forged request'}</button>
      {res && <motion.p className={res.ok ? 'bad' : 'good'} initial={{ opacity: 0 }} animate={{ opacity: 1 }}>{res.ok ? res.text : `Rejected${res.status ? ` (${res.status})` : ''}: ${res.text}`}</motion.p>}
    </div>
  );
}

export default function Pipeline() {
  const [active, setActive] = useState(0);
  const [playing, setPlaying] = useState(true);
  const cases = useAsync((s) => api.cases({}, s), []);
  const [caseId, setCaseId] = useState('');
  const [trace, setTrace] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => setActive((a) => (a + 1) % STAGES.length), 4800);
    return () => clearTimeout(t);
  }, [playing, active]);

  async function runTrace() {
    const id = caseId || cases.data?.items?.[0]?.case_id;
    if (!id) return;
    setBusy(true); setErr(null); setPlaying(false);
    try { setTrace(await api.analyzeCase(id)); setActive(0); } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  return (
    <div className="page">
      <PageHead title="How a request becomes a decision" lead="Eight stages, three kinds of worker. Models help read and explain. Code and the database decide. Click a stage, or let the walkthrough run.">
        <button className="btn" onClick={() => setPlaying(!playing)}>{playing ? 'Pause walkthrough' : 'Play walkthrough'}</button>
      </PageHead>

      <div className="legend">
        {Object.entries(LANES).map(([k, l]) => <span key={k}><i style={{ background: l.color }} />{l.label}</span>)}
      </div>

      <div className="pipeline">
        <Rail active={active} setActive={setActive} trace={trace} playing={playing} setPlaying={setPlaying} />
        <Detail stage={STAGES[active]} trace={trace} />
      </div>

      <Panel title="Trace a real case through the pipeline">
        <div className="form-row">
          <label>Case
            <select className="input" value={caseId} onChange={(e) => setCaseId(e.target.value)}>
              {(cases.data?.items || []).map((c) => <option key={c.case_id} value={c.case_id}>{c.case_id} · {c.title}</option>)}
            </select>
          </label>
          <button className="btn btn-primary" onClick={runTrace} disabled={busy || !cases.data}>{busy ? <Spinner label="Running" /> : 'Run and trace'}</button>
        </div>
        {err && <p className="form-error">{err.message}</p>}
        {trace
          ? <div className="trace-result"><span>Result for <Link className="mono" to={`/cases/${trace.case_id}`}>{trace.case_id}</Link>:</span><DecisionBadge decision={trace.decision} /><span className="muted small">Each stage above now shows its real timing and what it found.</span></div>
          : <p className="muted small">Runs the analysis for real, then fills every stage above with that run’s timings, modes and findings.</p>}
      </Panel>

      <section>
        <h2 className="section-title">The decision engine’s rules</h2>
        <p className="lead narrow">Checked in this order. The first rule that applies decides, so a conflict in the records always beats a policy check.</p>
        <ol className="rules">
          {RULES.map((r, i) => (
            <motion.li key={i} initial={{ opacity: 0, x: -16 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true, margin: '-40px' }} transition={{ delay: 0.03 }}>
              <span className="rule-n">{i + 1}</span>
              <p>{r.t}</p>
              <span className="rule-out">{r.o.map((d) => <DecisionBadge key={d} decision={d} size="sm" />)}</span>
            </motion.li>
          ))}
        </ol>
      </section>

      <section className="grid-2">
        <Panel title="What the AI can do"><ul className="ticks yes">{CAN.map((c) => <li key={c}>{c}</li>)}</ul></Panel>
        <Panel title="What the AI cannot do"><ul className="ticks no">{CANT.map((c) => <li key={c}>{c}</li>)}</ul></Panel>
      </section>

      <section>
        <h2 className="section-title">Why it is hard to fool</h2>
        <div className="sec-grid">
          {SECURITY.map(([t, p], i) => (
            <motion.div key={t} className="sec-card" initial={{ opacity: 0, y: 14 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.06 }}>
              <h3>{t}</h3><p>{p}</p>
            </motion.div>
          ))}
        </div>
        <ForgeryDemo />
      </section>
    </div>
  );
}
