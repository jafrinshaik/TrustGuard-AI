import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAsync } from '../hooks';
import { DecisionBadge, Empty, ErrorState, PageHead, Skeleton, Spinner } from '../components/ui';
import { humanize } from '../format';

const FILTERS = ['ALL', 'APPROVE', 'REJECT', 'REQUEST_INFORMATION', 'ESCALATE'];

export default function Cases() {
  const { data, error, loading, reload } = useAsync((s) => api.cases({}, s), []);
  const [filter, setFilter] = useState('ALL');
  const [q, setQ] = useState('');
  const [run, setRun] = useState(null); // {done,total}

  const items = useMemo(() => {
    const list = data?.items || [];
    return list.filter((c) => {
      const d = c.latest_decision || c.demo_expected_decision;
      if (filter !== 'ALL' && d !== filter) return false;
      const hay = `${c.case_id} ${c.title} ${c.customer_name} ${c.scenario_tag || ''} ${c.message_preview}`.toLowerCase();
      return hay.includes(q.toLowerCase());
    });
  }, [data, filter, q]);

  async function runAll() {
    const ids = (data?.items || []).map((c) => c.case_id);
    setRun({ done: 0, total: ids.length });
    for (let i = 0; i < ids.length; i++) {
      try { await api.analyzeCase(ids[i]); } catch { /* keep going; failures show on the case page */ }
      setRun({ done: i + 1, total: ids.length });
    }
    setRun(null);
    reload();
  }

  return (
    <div className="page">
      <PageHead title="Cases" lead="Demo scenarios stored in the backend. Open one to see the customer's records, run the analysis, and test what-if exceptions.">
        <button className="btn" onClick={runAll} disabled={!!run || !data}>
          {run ? <Spinner label={`Analysing ${run.done}/${run.total}`} /> : 'Analyse all cases'}
        </button>
      </PageHead>

      <div className="toolbar">
        <div className="pills">
          {FILTERS.map((f) => (
            <button key={f} className={`pill ${filter === f ? 'on' : ''}`} onClick={() => setFilter(f)}>
              {f === 'ALL' ? 'All' : humanize(f)}
            </button>
          ))}
        </div>
        <input className="input search" placeholder="Search by title, customer or scenario" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search cases" />
      </div>
      <p className="small muted">Filters use the latest decision, or the demo label when a case has not been analysed yet.</p>

      {loading && <Skeleton lines={5} height={64} />}
      {error && <ErrorState error={error} onRetry={reload} />}
      {data && items.length === 0 && <Empty title="No cases match">Clear the filter or search to see all {data.total} cases.</Empty>}

      <div className="case-grid">
        {items.map((c, i) => {
          const shown = c.latest_decision || c.demo_expected_decision;
          return (
            <motion.div key={c.case_id} layout initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 12) * 0.04 }}>
              <Link to={`/cases/${c.case_id}`} className="case-card">
                <div className="case-top">
                  <span className="mono muted">{c.case_id}</span>
                  {c.scenario_tag && <span className="tag tag-plain">{humanize(c.scenario_tag)}</span>}
                </div>
                <h3>{c.title}</h3>
                <p className="muted">{c.customer_name} · <span className="mono">{c.customer_id}</span></p>
                <p className="preview">{c.message_preview}</p>
                <div className="case-foot">
                  <DecisionBadge decision={shown} />
                  <span className="small muted">{c.latest_decision ? 'analysed' : 'demo label'}</span>
                </div>
              </Link>
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}
