import { dateOnly, daysAgo, humanize, money } from '../format';
import { Chip, DecisionBadge } from './ui';

const statusTone = { ACTIVE: 'approve', COMPLETED: 'plain', REFUNDED: 'reject', PARTIALLY_REFUNDED: 'info', DISPUTED: 'escalate', REVOKED: 'reject', EXPIRED: 'info' };
const S = ({ v }) => <span className={`status status-${statusTone[v] || 'plain'}`}>{humanize(v).toLowerCase()}</span>;

export function Table({ cols, rows, empty = 'Nothing on record.' }) {
  if (!rows.length) return <p className="muted pad">{empty}</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{cols.map((c) => <th key={c.h} className={c.num ? 'num' : ''}>{c.h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={r.id || i}>{cols.map((c) => <td key={c.h} className={c.num ? 'num' : ''}>{c.f(r)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export const TransactionsTable = ({ rows }) => (
  <Table rows={rows} empty="No transactions for this customer." cols={[
    { h: 'ID', f: (r) => <Chip>{r.id}</Chip> },
    { h: 'Item', f: (r) => <>{r.description}<span className="muted small"> · {humanize(r.category)}</span></> },
    { h: 'Amount', num: true, f: (r) => money(r.amount, r.currency) },
    { h: 'Refunded', num: true, f: (r) => money(r.refunded_amount, r.currency) },
    { h: 'Status', f: (r) => <S v={r.status} /> },
    { h: 'Date', f: (r) => <>{dateOnly(r.transaction_date)}<span className="muted small"> · {daysAgo(r.transaction_date)}</span></> },
  ]} />
);

export const ExceptionsTable = ({ rows }) => (
  <Table rows={rows} empty="No exception approvals on record for this customer." cols={[
    { h: 'ID', f: (r) => <Chip>{r.id}</Chip> },
    { h: 'Order', f: (r) => <Chip>{r.transaction_id}</Chip> },
    { h: 'Approver', f: (r) => <Chip>{r.manager_id}</Chip> },
    { h: 'Covers', f: (r) => humanize(r.exception_type) },
    { h: 'Up to', num: true, f: (r) => money(r.approved_amount) },
    { h: 'Status', f: (r) => <S v={r.status} /> },
    { h: 'Expires', f: (r) => (r.expires_at ? <>{dateOnly(r.expires_at)}<span className="muted small"> · {daysAgo(r.expires_at)}</span></> : 'never') },
  ]} />
);

export const ManagersTable = ({ rows }) => (
  <Table rows={rows} cols={[
    { h: 'ID', f: (r) => <Chip>{r.id}</Chip> },
    { h: 'Name', f: (r) => <strong>{r.manager_name}</strong> },
    { h: 'Role', f: (r) => r.role },
    { h: 'Can approve exceptions', f: (r) => (r.can_approve_exceptions ? 'yes' : <span className="bad">no</span>) },
    { h: 'Limit', num: true, f: (r) => money(r.max_approval_amount) },
    { h: 'Status', f: (r) => <S v={r.active ? 'ACTIVE' : 'REVOKED'} /> },
  ]} />
);

export function PoliciesList({ rows }) {
  return (
    <div className="policy-list">
      {rows.map((p) => (
        <div key={p.id} className="policy">
          <div className="inline"><strong>{p.title}</strong><Chip>{p.id}</Chip></div>
          <p>{p.description}</p>
          <div className="chips">
            <span className="tag tag-plain">{humanize(p.rule_type)}</span>
            {Object.entries(p.params || {}).map(([k, v]) => <Chip key={k}>{k}: {Array.isArray(v) ? v.join(', ') : String(v)}</Chip>)}
          </div>
        </div>
      ))}
    </div>
  );
}

export const PriorList = ({ rows }) =>
  rows.length === 0 ? <p className="muted pad">No earlier requests from this customer.</p> : (
    <div className="prior-list">
      {rows.map((r) => (
        <div key={r.id} className="prior">
          <div className="inline"><Chip>{r.id}</Chip><span className="small muted">{dateOnly(r.submitted_at)}</span>{r.last_decision && <DecisionBadge decision={r.last_decision} size="sm" />}</div>
          <p className="small">{r.message}</p>
        </div>
      ))}
    </div>
  );
