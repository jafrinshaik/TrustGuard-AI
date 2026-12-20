import { useState } from 'react';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { COMPONENT_LABELS, DECISIONS, dateTime, humanize, money } from '../format';
import { DecisionBadge, EvidenceChips, ModeTag, Panel, RiskGauge, Severity, Tabs, Chip } from './ui';

const VERDICT_TONE = { VERIFIED: 'approve', CONTRADICTED: 'reject', UNVERIFIED: 'info' };

const item = (i) => ({ initial: { opacity: 0, y: 10 }, animate: { opacity: 1, y: 0 }, transition: { delay: i * 0.05, duration: 0.35 } });

function Detail({ value }) {
  if (value == null || value === '') return <span className="muted">none</span>;
  if (typeof value === 'object') return <code className="mono small">{JSON.stringify(value)}</code>;
  return <>{String(value)}</>;
}

function Timeline({ events }) {
  const max = Math.max(1, ...events.map((e) => e.duration_ms));
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <motion.li key={e.step} {...item(i)}>
          <div className="tl-top">
            <span className="tl-step">{e.step}</span>
            <strong>{COMPONENT_LABELS[e.component] || humanize(e.component)}</strong>
            <span className={`status status-${e.status.toLowerCase()}`}>{e.status.toLowerCase()}</span>
            {e.execution_mode && <ModeTag mode={e.execution_mode} />}
            <span className="mono small muted tl-ms">{e.duration_ms} ms</span>
          </div>
          <div className="tl-bar"><motion.i initial={{ width: 0 }} animate={{ width: `${Math.max(3, (e.duration_ms / max) * 100)}%` }} transition={{ delay: 0.2 + i * 0.06, duration: 0.7 }} /></div>
          <p className="small muted">{e.detail}</p>
        </motion.li>
      ))}
    </ol>
  );
}

export default function AnalysisView({ a, showCaseLink = false }) {
  const [tab, setTab] = useState('why');
  const ex = a.extracted_claims || {};
  const fallback = a.analysis_mode !== 'AI_ASSISTED';
  const maxPts = Math.max(10, ...a.risk_factors.map((r) => Math.abs(r.points)));

  const tabs = [
    { id: 'why', label: 'Why this decision', count: a.decision_reasons.length },
    { id: 'claims', label: 'Claims and evidence', count: a.claim_verification.length },
    { id: 'signals', label: 'Signals and risk', count: a.deception_signals.length + a.risk_factors.length },
    { id: 'agents', label: 'Agents and timeline', count: a.timeline.length },
  ];

  return (
    <div className="analysis">
      <div className="verdict" style={{ '--c': DECISIONS[a.decision]?.color }}>
        <div className="verdict-main">
          <motion.div initial={{ scale: 0.7, opacity: 0, rotate: -4 }} animate={{ scale: 1, opacity: 1, rotate: 0 }} transition={{ type: 'spring', stiffness: 260, damping: 16 }}>
            <DecisionBadge decision={a.decision} size="lg" />
          </motion.div>
          <p className="muted">{DECISIONS[a.decision]?.hint}</p>
          {a.simulated && <span className="tag tag-mid">Simulated, nothing saved</span>}
          {a.human_review_required && (
            <div className="callout callout-warn">
              <strong>Human review required</strong>
              <ul>{a.human_review_reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
            </div>
          )}
        </div>
        <RiskGauge score={a.risk_score} level={a.risk_level} />
        <dl className="meta">
          <div><dt>Analysis</dt><dd><ModeTag mode={a.analysis_mode} analysis /></dd></div>
          <div><dt>Case</dt><dd className="mono">{showCaseLink ? <Link to={`/cases/${a.case_id}`}>{a.case_id}</Link> : a.case_id}</dd></div>
          <div><dt>Audit ID</dt><dd className="mono">{a.audit_id}</dd></div>
          <div><dt>At</dt><dd>{dateTime(a.timestamp)}</dd></div>
        </dl>
      </div>

      <div className={`callout ${fallback ? 'callout-fallback' : ''}`}>
        <strong>{fallback ? 'Honest labelling' : 'Analysis note'}</strong>
        <p>{a.notice}</p>
      </div>

      <Panel title="Customer-safe response">
        <p className="explain">{a.customer_message || 'We need a little more information to verify your request. Please confirm the purchase details.'}</p>
        <p className="small muted">This message is suitable for the customer and does not disclose internal transaction records or evidence IDs.</p>
      </Panel>

      <Panel title="Reviewer explanation">
        <p className="explain">{a.explanation}</p>
        <p className="small muted">{a.disclaimer}</p>
      </Panel>

      <Tabs id={`an-${a.audit_id}`} items={tabs} value={tab} onChange={setTab} />

      {/* keyed motion, no nested AnimatePresence: a nested one can stall the page-level exit transition */}
      <motion.div key={tab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="tab-body">
          {tab === 'why' && (
            <>
              <Panel title="Decision reasons">
                {a.decision_reasons.length === 0 && <p className="muted">No reasons recorded.</p>}
                {a.decision_reasons.map((r, i) => (
                  <motion.div key={i} className="row" {...item(i)}>
                    <div><strong>{humanize(r.code)}</strong><p>{r.description}</p></div>
                    <EvidenceChips ids={r.evidence_ids} />
                  </motion.div>
                ))}
              </Panel>
              {a.missing_information.length > 0 && (
                <Panel title="What to ask the customer">
                  {a.missing_information.map((m, i) => (
                    <motion.div key={i} className="row" {...item(i)}>
                      <div><strong>{humanize(m.code)}</strong><p className="muted">{m.description}</p><blockquote>{m.ask_customer}</blockquote></div>
                    </motion.div>
                  ))}
                </Panel>
              )}
              {a.contradictions.length > 0 && (
                <Panel title="Contradictions found">
                  {a.contradictions.map((c, i) => (
                    <motion.div key={i} className="row" {...item(i)}>
                      <div>
                        <span className={`tag ${c.source === 'CLAIM_VS_RECORDS' ? 'tag-bad' : 'tag-mid'}`}>{c.source === 'CLAIM_VS_RECORDS' ? 'Claim vs records' : 'Trusted records disagree'}</span>
                        <p>{c.description}</p>
                      </div>
                      <EvidenceChips ids={c.evidence_ids} />
                    </motion.div>
                  ))}
                </Panel>
              )}
            </>
          )}

          {tab === 'claims' && (
            <>
              <Panel title="Each claim checked against trusted records">
                {a.claim_verification.map((c, i) => (
                  <motion.div key={c.claim_id} className="claim" style={{ '--c': `var(--${VERDICT_TONE[c.verdict]})` }} {...item(i)}>
                    <div className="claim-head">
                      <Chip>{c.claim_id}</Chip>
                      <span className="tag tag-plain">{humanize(c.claim_type)}</span>
                      <span className="verdict-chip">{c.verdict.toLowerCase()}</span>
                    </div>
                    <p className="quote small">{c.statement}</p>
                    <p>{c.detail}</p>
                    <div className="claim-foot">
                      {c.reason_codes.map((r) => <Chip key={r} tone="warn">{r}</Chip>)}
                      <EvidenceChips ids={c.evidence_ids} />
                      {c.llm_cross_check && <span className={`tag ${c.llm_cross_check === 'AGREE' ? 'tag-ai' : 'tag-bad'}`}>AI cross-check: {c.llm_cross_check.toLowerCase()}</span>}
                    </div>
                    {c.llm_rationale && <p className="small muted">{c.llm_rationale}</p>}
                  </motion.div>
                ))}
              </Panel>
              <Panel title="What the request asks for">
                <dl className="kv">
                  <div><dt>Action</dt><dd>{humanize(ex.requested_action?.action)}</dd></div>
                  <div><dt>Requested amount</dt><dd>{money(ex.requested_action?.requested_amount)}</dd></div>
                  <div><dt>Full refund</dt><dd>{ex.requested_action?.full_refund ? 'yes' : 'no'}</dd></div>
                  <div><dt>Transaction cited</dt><dd className="mono">{ex.requested_action?.transaction_ref || '—'}</dd></div>
                  {(ex.amounts || []).map((m, i) => <div key={i}><dt>Amount ({m.role.toLowerCase()})</dt><dd>{money(m.value)}</dd></div>)}
                  {(ex.dates || []).map((d, i) => <div key={i}><dt>Date mentioned</dt><dd>{d.text} <span className="muted small">→ {d.resolved_date} ±{d.tolerance_days}d</span></dd></div>)}
                </dl>
                <h4>Records consulted</h4>
                <EvidenceChips ids={a.evidence_ids} />
              </Panel>
            </>
          )}

          {tab === 'signals' && (
            <>
              <Panel title="Deception signals">
                {a.deception_signals.length === 0 && <p className="muted">No signals raised.</p>}
                {a.deception_signals.map((s, i) => (
                  <motion.div key={i} className="row" {...item(i)}>
                    <div>
                      <div className="inline"><strong>{humanize(s.code)}</strong><Severity level={s.severity} />
                        <span className={`tag ${s.source === 'GEMINI' ? 'tag-ai' : 'tag-plain'}`}>{s.source === 'GEMINI' ? 'AI' : 'Rule'}</span>
                        {s.advisory && <span className="tag tag-mid">Advisory only, never changes the decision</span>}
                      </div>
                      <p>{s.description}</p>
                    </div>
                    <EvidenceChips ids={s.evidence_ids} />
                  </motion.div>
                ))}
                <p className="small muted">{a.disclaimer}</p>
              </Panel>
              <Panel title="How the risk score adds up" aside={<span className="mono muted">{a.risk_score} / 100</span>}>
                {a.risk_factors.length === 0 && <p className="muted">No risk factors.</p>}
                {a.risk_factors.map((r, i) => (
                  <motion.div key={i} className="factor" {...item(i)}>
                    <div className="factor-top"><strong>{humanize(r.code)}</strong><span className={`mono ${r.points < 0 ? 'good' : 'bad'}`}>{r.points > 0 ? '+' : ''}{r.points}</span></div>
                    <div className="factor-bar"><motion.i className={r.points < 0 ? 'neg' : 'pos'} initial={{ width: 0 }} animate={{ width: `${(Math.abs(r.points) / maxPts) * 100}%` }} transition={{ delay: 0.15 + i * 0.07, duration: 0.7 }} /></div>
                    <p className="small muted">{r.description}</p>
                  </motion.div>
                ))}
              </Panel>
            </>
          )}

          {tab === 'agents' && (
            <>
              <Panel title="What each agent did">
                {a.agent_findings.map((f, i) => (
                  <motion.details key={f.agent} className="agent" {...item(i)}>
                    <summary>
                      <strong>{humanize(f.agent.replace(/([a-z])([A-Z])/g, '$1_$2'))}</strong>
                      <ModeTag mode={f.execution_mode} />
                      {f.model && <Chip>{f.model}</Chip>}
                    </summary>
                    <p>{f.summary}</p>
                    {f.fallback_reason && <p className="small muted">Fallback reason: {f.fallback_reason}</p>}
                    <dl className="kv">
                      {Object.entries(f.details || {}).map(([k, v]) => <div key={k}><dt>{humanize(k)}</dt><dd><Detail value={v} /></dd></div>)}
                    </dl>
                  </motion.details>
                ))}
              </Panel>
              <Panel title="Run timeline"><Timeline events={a.timeline} /></Panel>
            </>
          )}
      </motion.div>
    </div>
  );
}
