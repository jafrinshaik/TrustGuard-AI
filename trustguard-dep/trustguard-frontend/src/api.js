// Thin client for the TrustGuard FastAPI backend.
export const API_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(message, { status = 0, network = false } = {}) {
    super(message);
    this.status = status;
    this.network = network;
  }
}

function detailToText(detail) {
  if (!detail) return '';
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const where = Array.isArray(d.loc) ? d.loc.filter((p) => p !== 'body').join('.') : '';
        return where ? `${where}: ${d.msg}` : d.msg;
      })
      .join('; ');
  }
  return JSON.stringify(detail);
}

async function request(path, { method = 'GET', body, headers = {}, signal } = {}) {
  let res;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      signal,
      headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    throw new ApiError(`Cannot reach the backend at ${API_URL}.`, { network: true });
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty body */
  }
  if (!res.ok) {
    const fallback =
      res.status === 503 ? 'The admin endpoint is disabled: set ADMIN_API_KEY in the backend .env.' : `Request failed (${res.status}).`;
    throw new ApiError(detailToText(data?.detail) || fallback, { status: res.status });
  }
  return data;
}

export const api = {
  health: (signal) => request('/api/health', { signal }),
  cases: (params = {}, signal) => {
    const q = new URLSearchParams({ limit: '200', ...params }).toString();
    return request(`/api/cases?${q}`, { signal });
  },
  caseDetail: (id, signal) => request(`/api/cases/${encodeURIComponent(id)}`, { signal }),
  analyzeCase: (case_id) => request('/api/analyze', { method: 'POST', body: { case_id } }),
  analyzeRaw: (body) => request('/api/analyze', { method: 'POST', body }),
  analyzeMessage: (customer_id, message, transaction_id) => request('/api/analyze', { method: 'POST', body: { customer_id, message, ...(transaction_id ? { transaction_id } : {}) } }),
  customerTransactions: (customer_id, signal) => request(`/api/customers/${encodeURIComponent(customer_id)}/transactions`, { signal }),
  simulate: (body) => request('/api/simulate', { method: 'POST', body }),
  decision: (id, signal) => request(`/api/decisions/${encodeURIComponent(id)}`, { signal }),
  history: (params = {}, signal) => {
    const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v != null));
    return request(`/api/history?${new URLSearchParams(clean).toString()}`, { signal });
  },
  addRecord: (key, payload) =>
    request('/api/admin/records', { method: 'POST', body: payload, headers: { Authorization: `Bearer ${key}` } }),
};
