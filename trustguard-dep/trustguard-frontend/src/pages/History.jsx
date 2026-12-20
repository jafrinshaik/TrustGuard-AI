import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAsync } from '../hooks';
import { DecisionBadge, Empty, ErrorState, ModeTag, PageHead, Skeleton, CountUp } from '../components/ui';
import { DECISIONS, dateTime, humanize } from '../format';

const PAGE = 12;

function Distribution() {
  const [counts, setCounts] = useState(null);
  useEffect(() => {
    Promise.all(Object.keys(DECISIONS).map((d) => api.history({ decision: d, limit: 1 }).then((r) => [d, r.total])))
      .then((x) => setCounts(Object.fromEntries(x))).catch(() => setCounts(null));
  }, []);
  if (!counts) return null;
  const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
  return (
    <div className="dist">
      <div className="dist-bar">
        {Object.entries(DECISIONS).map(([k, d]) => (
          <motion.i key={k} style={{ background: d.color }} initial={{ flexGrow: 0 }} animate={{ flexGrow: counts[k] }} transition={{ duration: 0.9 }} title={`${d.label}: ${counts[k]}`} />
        ))}
      </div>
      <div className="dist-legend">
        {Object.entries(DECISIONS).map(([k, d]) => (
          <span key={k}><i style={{ background: d.color }} />{d.label} <strong><CountUp value={counts[k]} /></strong> <em className="muted">{Math.round((counts[k] / total) * 100)}%</em></span>
        ))}
      </div>
    </div>
  );
}

export default function History() {
  const [decision, setDecision] = useState('');
  const [page, setPage] = useState(0);
  const { data, error, loading, reload } = useAsync((s) => api.history({ limit: PAGE, offset: page * PAGE, decision }, s), [page, decision]);
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1;

  return (
    <div className="page">
      <PageHead title="Decision history" lead="Every analysis is stored with an audit ID, so any decision can be traced back." />
      <Distribution />
      <div className="pills">
        {['', ...Object.keys(DECISIONS)].map((d) => (
          <button key={d || 'all'} className={`pill ${decision === d ? 'on' : ''}`} onClick={() => { setDecision(d); setPage(0); }}>{d ? humanize(d) : 'All'}</button>
        ))}
      </div>

      {loading && !data && <Skeleton lines={6} height={44} />}
      {error && <ErrorState error={error} onRetry={reload} />}
      {data && data.items.length === 0 && <Empty title="Nothing here yet">Analyse a case first, then it will show up in this log.</Empty>}
      {data && data.items.length > 0 && (
        <div className="table-wrap">
          <table className="history">
            <thead><tr><th>Decision</th><th>Case</th><th className="num">Risk</th><th>Mode</th><th>Review</th><th>Audit ID</th><th>When</th></tr></thead>
            <tbody>
              {data.items.map((r, i) => (
                <motion.tr key={r.decision_id} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}>
                  <td><DecisionBadge decision={r.decision} size="sm" /></td>
                  <td><Link className="mono" to={`/cases/${r.case_id}`}>{r.case_id}</Link></td>
                  <td className="num"><span className="riskbar"><i style={{ width: `${r.risk_score}%` }} /></span> {r.risk_score}</td>
                  <td><ModeTag mode={r.analysis_mode} analysis /></td>
                  <td>{r.human_review_required ? <span className="tag tag-warn">needed</span> : <span className="muted">—</span>}</td>
                  <td className="mono small">{r.audit_id}</td>
                  <td className="small">{dateTime(r.created_at)}</td>
                </motion.tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.total > PAGE && (
        <div className="pager">
          <button className="btn" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
          <span className="muted">Page {page + 1} of {pages} · {data.total} decisions</span>
          <button className="btn" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      )}
    </div>
  );
}
