import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { useAsync } from '../hooks';
import AnalysisView from '../components/AnalysisView';
import { ExceptionsTable, ManagersTable, PoliciesList, PriorList, TransactionsTable } from '../components/DataTables';
import { DecisionBadge, ErrorState, HighlightedMessage, Panel, Skeleton, Spinner, Tabs } from '../components/ui';
import { humanize, money } from '../format';

const STAGES = ['Cleaning the message', 'Extracting claims', 'Pulling records', 'Verifying claims', 'Looking for signals', 'Deciding', 'Writing the explanation'];

function Running() {
  const [i, setI] = useState(0);
  useEffect(() => { const t = setInterval(() => setI((x) => (x + 1) % STAGES.length), 650); return () => clearInterval(t); }, []);
  return (
    <div className="running">
      <div className="scan"><i /></div>
      <p className="big-line"><Spinner label="Working through the pipeline" /></p>
      <ul>{STAGES.map((s, k) => <li key={s} className={k === i ? 'on' : ''}>{s}</li>)}</ul>
    </div>
  );
}

function Simulator({ caseId, managers }) {
  const approvers = managers.filter((m) => m.can_approve_exceptions && m.active);
  const [f, setF] = useState({ manager_id: approvers[0]?.id || managers[0]?.id || 'MGR-001', exception_type: 'ANY_REFUND_POLICY', approved_amount: '', valid_for_days: 30 });
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [showFull, setShowFull] = useState(false);

  async function go(e) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const body = { case_id: caseId, manager_id: f.manager_id, exception_type: f.exception_type, valid_for_days: Number(f.valid_for_days) };
      if (f.approved_amount !== '') body.approved_amount = Number(f.approved_amount);
      setRes(await api.simulate(body));
    } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  return (
    <Panel title="What if a manager had approved an exception?" aside={<span className="tag tag-plain">Nothing is saved</span>}>
      <form className="form-row" onSubmit={go}>
        <label>Approver
          <select className="input" value={f.manager_id} onChange={set('manager_id')}>
            {managers.map((m) => <option key={m.id} value={m.id}>{m.manager_name} ({m.id}){!m.active ? ' · inactive' : !m.can_approve_exceptions ? ' · cannot approve' : ` · up to ${money(m.max_approval_amount)}`}</option>)}
          </select>
        </label>
        <label>Exception covers
          <select className="input" value={f.exception_type} onChange={set('exception_type')}>
            <option value="ANY_REFUND_POLICY">Any refund policy</option>
            <option value="REFUND_WINDOW">Refund window</option>
            <option value="REFUND_LIMIT">Refund limit</option>
          </select>
        </label>
        <label>Approved amount
          <input className="input" type="number" min="0.01" step="0.01" placeholder="Full amount" value={f.approved_amount} onChange={set('approved_amount')} />
        </label>
        <label>Valid for (days)
          <input className="input" type="number" min="1" max="365" value={f.valid_for_days} onChange={set('valid_for_days')} />
        </label>
        <button className="btn btn-primary" disabled={busy}>{busy ? <Spinner label="Simulating" /> : 'Run simulation'}</button>
      </form>
      {err && <p className="form-error">{err.message}</p>}
      {res && (
          <motion.div key={res.simulated.audit_id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} className="sim-result">
            <div className="sim-flow">
              <div><span className="small muted">Today</span><DecisionBadge decision={res.baseline.decision} size="lg" /></div>
              <motion.div className={`sim-arrow ${res.decision_changed ? 'changed' : ''}`} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ delay: 0.3 }}><i /></motion.div>
              <div><span className="small muted">With the exception</span><DecisionBadge decision={res.simulated.decision} size="lg" /></div>
            </div>
            <p className="explain">{res.summary}</p>
            <div className="chips">{Object.entries(res.hypothetical_record).filter(([k]) => ['id', 'manager_id', 'exception_type', 'approved_amount', 'status'].includes(k)).map(([k, v]) => <span key={k} className="chip mono">{k}: {String(v)}</span>)}</div>
            <button className="btn btn-ghost" onClick={() => setShowFull(!showFull)}>{showFull ? 'Hide' : 'Show'} the full simulated analysis</button>
            {showFull && <AnalysisView a={res.simulated} />}
          </motion.div>
      )}
    </Panel>
  );
}

export default function CaseDetail() {
  const { id } = useParams();
  const { data, error, loading, reload } = useAsync((s) => api.caseDetail(id, s), [id]);
  const [analysis, setAnalysis] = useState(null);
  const [running, setRunning] = useState(false);
  const [runErr, setRunErr] = useState(null);
  const [ev, setEv] = useState('transactions');

  useEffect(() => { setAnalysis(null); setRunErr(null); }, [id]);

  async function run() {
    setRunning(true); setRunErr(null);
    try { setAnalysis(await api.analyzeCase(id)); } catch (e) { setRunErr(e); } finally { setRunning(false); }
  }

  if (loading) return <div className="page"><Skeleton lines={6} height={40} /></div>;
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>;

  const { case: c, customer, transactions, exception_approvals, manager_authorizations, policies, prior_requests } = data;
  const shown = analysis || data.latest_decision;
  const expected = c.demo_expected_decision;
  const evTabs = [
    { id: 'transactions', label: 'Transactions', count: transactions.length },
    { id: 'exceptions', label: 'Exceptions', count: exception_approvals.length },
    { id: 'authority', label: 'Who can approve', count: manager_authorizations.length },
    { id: 'policies', label: 'Policies', count: policies.length },
    { id: 'prior', label: 'Earlier requests', count: prior_requests.length },
  ];

  return (
    <div className="page">
      <Link to="/cases" className="back">← All cases</Link>
      <header className="page-head">
        <div>
          <div className="inline"><span className="mono muted">{c.id}</span>{c.scenario_tag && <span className="tag tag-plain">{humanize(c.scenario_tag)}</span>}</div>
          <h1 className="h1-sm">{c.title}</h1>
        </div>
      </header>

      <div className="split">
        <div className="col">
          <Panel title="The request">
            <div className="who">
              <div className="avatar">{customer.name.split(' ').map((p) => p[0]).slice(0, 2).join('')}</div>
              <div>
                <strong>{customer.name}</strong>
                <p className="small muted">{customer.email}</p>
              </div>
              <span className="tag tag-plain">{humanize(customer.tier)}</span>
              <span className={`status status-${customer.account_status === 'ACTIVE' ? 'approve' : 'reject'}`}>{customer.account_status.toLowerCase()}</span>
            </div>
            <HighlightedMessage text={c.message} />
            <p className="small muted">Received via {c.channel.toLowerCase()}. Treated as untrusted text.</p>
          </Panel>

          <Panel title="Trusted records">
            <Tabs id="ev" items={evTabs} value={ev} onChange={setEv} />
            <div className="ev-body">
              {ev === 'transactions' && <TransactionsTable rows={transactions} />}
              {ev === 'exceptions' && <ExceptionsTable rows={exception_approvals} />}
              {ev === 'authority' && <ManagersTable rows={manager_authorizations} />}
              {ev === 'policies' && <PoliciesList rows={policies} />}
              {ev === 'prior' && <PriorList rows={prior_requests} />}
            </div>
          </Panel>
        </div>

        <div className="col">
          <section className="analysis-wrap">
            <div className="section-head">
              <h2>Analysis</h2>
              <button className="btn btn-primary" onClick={run} disabled={running}>{running ? <Spinner label="Analysing" /> : shown ? 'Run again' : 'Run analysis'}</button>
            </div>
            {runErr && <p className="form-error">{runErr.message}</p>}
            {running && <Panel><Running /></Panel>}
            {!running && !shown && <Panel><p className="muted">Not analysed yet. Run the analysis to see each claim checked against the records.</p></Panel>}
            {!running && shown && (
              <>
                {expected && (
                  <p className={`small ${shown.decision === expected ? 'good' : 'bad'}`}>
                    {shown.decision === expected ? '✓ Matches' : '✗ Differs from'} the demo label ({humanize(expected).toLowerCase()}).
                  </p>
                )}
                <AnalysisView a={shown} />
              </>
            )}
          </section>
          <Simulator caseId={id} managers={manager_authorizations} />
        </div>
      </div>
    </div>
  );
}
