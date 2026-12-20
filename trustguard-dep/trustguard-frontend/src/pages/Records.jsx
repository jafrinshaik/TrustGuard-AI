import { useMemo, useState } from 'react';
import { api } from '../api';
import { useAsync } from '../hooks';
import { ExceptionsTable, ManagersTable, PoliciesList, TransactionsTable } from '../components/DataTables';
import { ErrorState, PageHead, Panel, Skeleton } from '../components/ui';
import { humanize } from '../format';

export default function Records() {
  const cases = useAsync((s) => api.cases({}, s), []);
  const customers = useMemo(() => {
    const m = new Map();
    (cases.data?.items || []).forEach((c) => !m.has(c.customer_id) && m.set(c.customer_id, { id: c.customer_id, name: c.customer_name, caseId: c.case_id }));
    return [...m.values()].sort((a, b) => a.id.localeCompare(b.id));
  }, [cases.data]);
  const [pick, setPick] = useState('');
  const current = customers.find((c) => c.id === pick) || customers[0];
  const detail = useAsync((s) => (current ? api.caseDetail(current.caseId, s) : Promise.resolve(null)), [current?.caseId]);

  return (
    <div className="page">
      <PageHead title="Records" lead="The trusted data the agents verify against. Only the admin endpoint can add to it, and the customer's text can never change it." />
      {cases.error && <ErrorState error={cases.error} onRetry={cases.reload} />}
      {cases.loading && <Skeleton lines={5} height={36} />}
      {detail.data && (
        <>
          <Panel title="Company-wide">
            <h4>Refund policies</h4>
            <PoliciesList rows={detail.data.policies} />
            <h4>Who is allowed to approve exceptions</h4>
            <ManagersTable rows={detail.data.manager_authorizations} />
          </Panel>
          <Panel title="Customer records" aside={
            <select className="input" value={current?.id || ''} onChange={(e) => setPick(e.target.value)} aria-label="Customer">
              {customers.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.id})</option>)}
            </select>
          }>
            <div className="who">
              <div className="avatar">{detail.data.customer.name.split(' ').map((p) => p[0]).slice(0, 2).join('')}</div>
              <div><strong>{detail.data.customer.name}</strong><p className="small muted">{detail.data.customer.email}</p></div>
              <span className="tag tag-plain">{humanize(detail.data.customer.tier)}</span>
            </div>
            <h4>Transactions</h4>
            <TransactionsTable rows={detail.data.transactions} />
            <h4>Exception approvals</h4>
            <ExceptionsTable rows={detail.data.exception_approvals} />
          </Panel>
        </>
      )}
    </div>
  );
}
