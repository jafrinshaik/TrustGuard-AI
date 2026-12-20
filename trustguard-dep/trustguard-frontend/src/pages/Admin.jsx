import { useState } from 'react';
import { motion } from 'framer-motion';
import { api } from '../api';
import { PageHead, Panel, Spinner, Tabs } from '../components/ui';

const opt = (arr) => arr.map((v) => ({ v, l: v.replaceAll('_', ' ').toLowerCase() }));
const TYPES = {
  customer: { label: 'Customer', fields: [
    { k: 'id', l: 'ID (optional)', ph: 'CUST-2001', opt: true },
    { k: 'name', l: 'Name' }, { k: 'email', l: 'Email', t: 'email' },
    { k: 'tier', l: 'Tier', sel: opt(['STANDARD', 'GOLD', 'PLATINUM']), d: 'STANDARD' },
    { k: 'account_status', l: 'Account status', sel: opt(['ACTIVE', 'SUSPENDED', 'CLOSED']), d: 'ACTIVE' }] },
  transaction: { label: 'Transaction', fields: [
    { k: 'id', l: 'ID (optional)', ph: 'TXN-6001', opt: true }, { k: 'customer_id', l: 'Customer ID', ph: 'CUST-1001' },
    { k: 'amount', l: 'Amount', t: 'number' }, { k: 'currency', l: 'Currency', d: 'USD' }, { k: 'category', l: 'Category', ph: 'ELECTRONICS' },
    { k: 'description', l: 'Description' },
    { k: 'status', l: 'Status', sel: opt(['COMPLETED', 'PARTIALLY_REFUNDED', 'REFUNDED', 'DISPUTED']), d: 'COMPLETED' },
    { k: 'refunded_amount', l: 'Already refunded', t: 'number', d: '0' }, { k: 'transaction_date', l: 'Date', t: 'datetime-local' }] },
  policy: { label: 'Policy', fields: [
    { k: 'id', l: 'ID', ph: 'POL-MY-RULE' }, { k: 'title', l: 'Title' },
    { k: 'rule_type', l: 'Rule type', sel: opt(['REFUND_WINDOW_DAYS', 'REFUND_AUTO_LIMIT', 'NON_REFUNDABLE_CATEGORIES', 'SINGLE_REFUND', 'EXCEPTION_AUTHORITY']), d: 'REFUND_WINDOW_DAYS' },
    { k: 'description', l: 'Description', area: true }, { k: 'params', l: 'Parameters (JSON)', area: true, d: '{"days": 30}', json: true },
    { k: 'active', l: 'Active', bool: true, d: true }] },
  manager_authorization: { label: 'Approver', fields: [
    { k: 'id', l: 'ID (optional)', ph: 'MGR-010', opt: true }, { k: 'manager_name', l: 'Name' }, { k: 'role', l: 'Role' },
    { k: 'can_approve_exceptions', l: 'Can approve exceptions', bool: true, d: false },
    { k: 'max_approval_amount', l: 'Approval limit', t: 'number', d: '0' }, { k: 'active', l: 'Active', bool: true, d: true }] },
  exception_approval: { label: 'Exception approval', fields: [
    { k: 'id', l: 'ID (optional)', ph: 'EXC-9100', opt: true }, { k: 'customer_id', l: 'Customer ID', ph: 'CUST-1005' },
    { k: 'transaction_id', l: 'Transaction ID', ph: 'TXN-5005' }, { k: 'manager_id', l: 'Approver ID', ph: 'MGR-001' },
    { k: 'exception_type', l: 'Covers', sel: opt(['REFUND_WINDOW', 'REFUND_LIMIT', 'ANY_REFUND_POLICY']), d: 'ANY_REFUND_POLICY' },
    { k: 'approved_amount', l: 'Approved amount', t: 'number' }, { k: 'reason', l: 'Reason', opt: true }, { k: 'expires_at', l: 'Expires', t: 'datetime-local' }] },
};

const initial = (type) => Object.fromEntries(TYPES[type].fields.map((f) => [f.k, f.d ?? '']));

function buildPayload(type, v) {
  const data = {};
  for (const f of TYPES[type].fields) {
    const raw = v[f.k];
    if (f.bool) { data[f.k] = !!raw; continue; }
    if (raw === '' || raw == null) { if (f.opt) continue; data[f.k] = raw; continue; }
    if (f.t === 'number') data[f.k] = Number(raw);
    else if (f.t === 'datetime-local') data[f.k] = new Date(raw).toISOString();
    else if (f.json) data[f.k] = JSON.parse(raw);
    else data[f.k] = raw;
  }
  return { record_type: type, data };
}

export default function Admin() {
  const [key, setKey] = useState(() => sessionStorage.getItem('tg_admin_key') || '');
  const [type, setType] = useState('exception_approval');
  const [vals, setVals] = useState(() => initial('exception_approval'));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [ok, setOk] = useState(null);

  const switchType = (t) => { setType(t); setVals(initial(t)); setErr(null); setOk(null); };
  const saveKey = (v) => { setKey(v); v ? sessionStorage.setItem('tg_admin_key', v) : sessionStorage.removeItem('tg_admin_key'); };

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setErr(null); setOk(null);
    try { setOk(await api.addRecord(key, buildPayload(type, vals))); }
    catch (x) { setErr(x instanceof SyntaxError ? { message: 'The parameters field is not valid JSON.' } : x); }
    finally { setBusy(false); }
  }

  return (
    <div className="page">
      <PageHead title="Admin" lead="Add trusted records. Records created here are marked as verified by the server and written to the audit log. This is the only way verification status can be created." />
      <Panel title="Admin key">
        <label>Bearer key from the backend .env (ADMIN_API_KEY)
          <input className="input mono" type="password" autoComplete="off" value={key} onChange={(e) => saveKey(e.target.value)} placeholder="Paste your key" />
        </label>
        <p className="small muted">Kept in this browser tab only, and cleared when the tab closes.</p>
      </Panel>
      <Panel title="New record">
        <Tabs id="adm" items={Object.entries(TYPES).map(([id, t]) => ({ id, label: t.label }))} value={type} onChange={switchType} />
        <form onSubmit={submit} className="admin-form" key={type}>
          {TYPES[type].fields.map((f) =>
            f.bool ? (
              <label key={f.k} className="check"><input type="checkbox" checked={!!vals[f.k]} onChange={(e) => setVals({ ...vals, [f.k]: e.target.checked })} /> {f.l}</label>
            ) : (
              <label key={f.k} className={f.area ? 'wide' : ''}>{f.l}
                {f.sel ? (
                  <select className="input" value={vals[f.k]} onChange={(e) => setVals({ ...vals, [f.k]: e.target.value })}>{f.sel.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}</select>
                ) : f.area ? (
                  <textarea className={`input ${f.json ? 'mono' : ''}`} rows={3} value={vals[f.k]} onChange={(e) => setVals({ ...vals, [f.k]: e.target.value })} required={!f.opt} />
                ) : (
                  <input className="input" type={f.t || 'text'} step={f.t === 'number' ? 'any' : undefined} placeholder={f.ph} value={vals[f.k]} onChange={(e) => setVals({ ...vals, [f.k]: e.target.value })} required={!f.opt} />
                )}
              </label>
            ),
          )}
          <div className="wide between">
            <span />
            <button className="btn btn-primary" disabled={busy || !key}>{busy ? <Spinner label="Saving" /> : 'Add record'}</button>
          </div>
        </form>
        {err && <p className="form-error">{err.message}</p>}
        {ok && (
          <motion.div className="callout callout-ok" initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }}>
            <strong>Added {ok.id}</strong>
            <p className="small mono">Audit {ok.audit_id}</p>
            <pre className="mono small">{JSON.stringify(ok.record, null, 2)}</pre>
          </motion.div>
        )}
      </Panel>
    </div>
  );
}
