import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, CreditCard, X } from 'lucide-react';
import { getPayment, getPayments, getRefunds } from './services/adminApi';

const money = value => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const label = value => String(value || '').replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase());
const dateTime = value => value ? new Date(value).toLocaleString('en-IN') : 'Not recorded';

function useDialogFocus(open, onClose) {
  const dialogRef = useRef(null);
  const triggerRef = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    if (!open) return undefined;
    triggerRef.current = document.activeElement;
    const dialog = dialogRef.current;
    const focusable = () => [...(dialog?.querySelectorAll('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])') || [])]
      .filter(item => !item.disabled);
    focusable()[0]?.focus();
    const onKeyDown = event => {
      if (event.key === 'Escape') { event.preventDefault(); closeRef.current(); return; }
      if (event.key !== 'Tab') return;
      const items = focusable();
      if (!items.length) return;
      const index = items.indexOf(document.activeElement);
      if (event.shiftKey && index <= 0) { event.preventDefault(); items[items.length - 1].focus(); }
      else if (!event.shiftKey && index === items.length - 1) { event.preventDefault(); items[0].focus(); }
    };
    dialog?.addEventListener('keydown', onKeyDown);
    return () => {
      dialog?.removeEventListener('keydown', onKeyDown);
      triggerRef.current?.focus?.();
    };
  }, [open]);

  return dialogRef;
}

function PaymentDetailDialog({ paymentId, close }) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const dialogRef = useDialogFocus(Boolean(paymentId), close);

  const load = useCallback(() => {
    if (!paymentId) return;
    setLoading(true);
    setError(null);
    getPayment(paymentId).then(setDetail).catch(setError).finally(() => setLoading(false));
  }, [paymentId]);

  useEffect(() => { setDetail(null); load(); }, [load]);
  if (!paymentId) return null;

  return <div className="dialog-layer" role="presentation" onClick={close}>
    <section id={`payment-detail-${paymentId}`} ref={dialogRef} className="command-dialog payment-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="payment-detail-title" onClick={event => event.stopPropagation()}>
      <button type="button" className="icon-button dialog-close" aria-label="Close payment details" onClick={close}><X size={18} /></button>
      <span className="admin-overline">Payment detail</span>
      <h2 id="payment-detail-title">{loading ? 'Loading payment…' : detail?.order?.order_number || 'Payment record'}</h2>
      {error ? <div className="inline-error" role="alert"><span>{error.message || 'Payment details could not be loaded.'}</span><button type="button" onClick={load}>Try again</button></div> : loading ? <p role="status">Loading payment details…</p> : <>
        <dl className="detail-list">
          <div><dt>Customer</dt><dd>{detail.order?.full_name || 'Not recorded'}{detail.order?.email ? ` · ${detail.order.email}` : ''}</dd></div>
          <div><dt>Amount</dt><dd>{money(detail.amount)} {detail.currency}</dd></div>
          <div><dt>Payment state</dt><dd><span className="status-pill">{label(detail.status)}</span></dd></div>
          <div><dt>Order state</dt><dd>{label(detail.order?.status)}</dd></div>
          <div><dt>Gateway</dt><dd>{detail.gateway || 'Not recorded'}</dd></div>
          <div><dt>Payment method</dt><dd>{detail.payment_method || 'Not provided'}</dd></div>
          <div><dt>Gateway order</dt><dd>{detail.gateway_order_id || 'Not recorded'}</dd></div>
          <div><dt>Gateway payment</dt><dd>{detail.gateway_payment_id || 'Not captured'}</dd></div>
          <div><dt>Created</dt><dd>{dateTime(detail.created_at)}</dd></div>
        </dl>
        <h3>Refund history</h3>
        {detail.refunds?.length ? <div className="history-list">{detail.refunds.map(refund => <div className="history-row" key={refund.id}><strong>{money(refund.amount)} {refund.currency}</strong><span>{label(refund.status)} · {label(refund.reason)}</span><small>{dateTime(refund.created_at)}</small></div>)}</div> : <p className="panel-empty-state">No refunds recorded for this payment.</p>}
      </>}
    </section>
  </div>;
}

export default function PaymentsPage({ initialSelectedId = null }) {
  console.log('PaymentsPage rendering');
  const [data, setData] = useState(null);
  const [refunds, setRefunds] = useState(null);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [paymentMethod, setPaymentMethod] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);
  const [expandedId, setExpandedId] = useState(null);
  const [selectedId, setSelectedId] = useState(initialSelectedId);

  const load = useCallback(() => {
    setError(null);
    const params = new URLSearchParams({ page: String(page), page_size: '25' });
    if (search.trim()) params.set('search', search.trim());
    if (status) params.set('status', status);
    if (paymentMethod) params.set('payment_method', paymentMethod);
    if (dateFrom) params.set('date_from', dateFrom);
    if (dateTo) params.set('date_to', dateTo);
    const query = `?${params.toString()}`;
    const refundParams = new URLSearchParams({ page_size: '25' });
    if (search.trim()) refundParams.set('search', search.trim());
    if (dateFrom) refundParams.set('date_from', dateFrom);
    if (dateTo) refundParams.set('date_to', dateTo);
    Promise.all([getPayments(query), getRefunds(`?${refundParams.toString()}`)])
      .then(([payments, refundList]) => { setData(payments); setRefunds(refundList); })
      .catch(setError);
  }, [page, search, status, paymentMethod, dateFrom, dateTo]);

  useEffect(load, [load]);

  const clearFilters = () => { setSearch(''); setStatus(''); setPaymentMethod(''); setDateFrom(''); setDateTo(''); setPage(1); };
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Financial records</span><h1>Payments</h1><p className="page-description">Read-only payment records. Select a record to inspect gateway details and its refund history.</p></div><span className="read-only">Read only</span></div>
    <div className="admin-panel product-toolbar">
      <label>Search payments<input value={search} placeholder="Order, customer or gateway ID" onChange={event => { setSearch(event.target.value); setPage(1); }} /></label>
      <label>Payment status<select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}><option value="">All statuses</option>{['created', 'authorized', 'captured', 'failed', 'refunded'].map(item => <option key={item} value={item}>{label(item)}</option>)}</select></label>
      <label>Payment method<input value={paymentMethod} maxLength="40" placeholder="UPI, card…" onChange={event => { setPaymentMethod(event.target.value); setPage(1); }} /></label>
      <label>From<input type="date" value={dateFrom} max={dateTo || undefined} onChange={event => { setDateFrom(event.target.value); setPage(1); }} /></label>
      <label>To<input type="date" value={dateTo} min={dateFrom || undefined} onChange={event => { setDateTo(event.target.value); setPage(1); }} /></label>
      <button type="button" className="secondary-button" onClick={clearFilters}>Clear</button>
    </div>
    {error ? <div className="inline-error" role="alert"><span>{error.message || 'Payments could not be loaded.'}</span><button type="button" onClick={load}>Try again</button></div> : !data ? <div className="admin-loading" role="status">Loading payments…</div> : <>
      <div className="admin-panel table-panel"><div className="table-scroll"><table className="workspace-table"><thead><tr><th>Order</th><th>Customer</th><th>Amount</th><th>Payment state</th><th>Order state</th><th>Gateway</th><th>Created</th></tr></thead><tbody>{(data.results || []).map(item => <React.Fragment key={item.id}><tr><td><button type="button" className="table-expander" aria-expanded={expandedId === item.id} onClick={() => { setExpandedId(expandedId === item.id ? null : item.id); setSelectedId(item.id); }}>{expandedId === item.id ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<strong>{item.order?.order_number || '—'}</strong></button>{item.order?.is_demo_order && <small className="demo-label">Demo</small>}</td><td>{item.order?.full_name || '—'}<small className="table-subtext">{item.order?.email || ''}</small></td><td>{money(item.amount)} {item.currency}</td><td><span className="status-pill">{label(item.status)}</span></td><td><span className="status-pill">{label(item.order?.status)}</span><small className="table-subtext">Payment: {label(item.order?.payment_status)}</small></td><td>{item.gateway}<small className="table-subtext">{item.gateway_payment_id || item.gateway_order_id}</small></td><td>{dateTime(item.created_at)}</td></tr></React.Fragment>)}</tbody></table></div>{!data.results?.length && <div className="table-empty"><CreditCard size={24} /><h2>No payment records found</h2><p>Adjust the search or filters.</p></div>}<div className="pagination-controls"><span>{data.count || 0} payments</span><button type="button" className="secondary-button" disabled={!data.previous} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button type="button" className="secondary-button" disabled={!data.next} onClick={() => setPage(page + 1)}>Next</button></div></div>
      <div className="admin-panel form-panel"><h2>Refund information</h2><p className="form-help">Refunds are displayed from the authoritative refund ledger.</p>{refunds?.results?.length ? refunds.results.map(item => <div className="history-row" key={item.id}><strong>{item.order?.order_number || '—'} · {money(item.amount)}</strong><span>{label(item.status)} · {label(item.reason)}</span><small>{dateTime(item.created_at)}</small></div>) : <p className="panel-empty-state">No refund records found.</p>}</div>
    </>}
    <PaymentDetailDialog paymentId={selectedId} close={() => { setSelectedId(null); setExpandedId(null); }} />
  </section>;
}
