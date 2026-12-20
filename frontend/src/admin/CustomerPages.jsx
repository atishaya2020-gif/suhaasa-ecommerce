import React, { useEffect, useState } from 'react';
import { Users, ShoppingCart } from 'lucide-react';

// Kept as a small standalone module so the workspace owns its loading and failure
// states rather than coupling customer data to the dashboard or order table.
export function CustomerListPage({ getCustomers, onOpen }) {
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');
  const load = () => { setError(null); getCustomers(search.trim() ? `?search=${encodeURIComponent(search.trim())}` : '').then(setPayload).catch(setError); };
  useEffect(load, []);
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Customer relationships</span><h1>Customers</h1><p className="page-description">Review registered customer profiles and their order history from the owner API.</p></div><span className="read-only">Read only</span></div>
    <div className="admin-panel product-toolbar"><label>Search customers<input value={search} placeholder="Name, email or phone" onChange={e => setSearch(e.target.value)} onKeyDown={e => e.key === 'Enter' && load()} /></label><button type="button" className="secondary-button" onClick={() => { setSearch(''); setTimeout(load, 0); }}>Clear</button></div>
    {error ? <div className="inline-error" role="alert"><span>We could not load customers. {error.message}</span><button type="button" onClick={load}>Try again</button></div> : !payload ? <div className="loading-grid"><span /><span /><span /></div> : <div className="admin-panel table-panel">{payload.results?.length ? <div className="table-scroll"><table className="workspace-table"><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Orders</th><th>Joined</th></tr></thead><tbody>{payload.results.map(row => <tr key={row.id} tabIndex="0" onClick={() => onOpen(row.id)} onKeyDown={e => e.key === 'Enter' && onOpen(row.id)}><td><button type="button" className="table-link" onClick={e => { e.stopPropagation(); onOpen(row.id); }}>{row.display_name || row.full_name || row.name || 'Unnamed customer'}</button></td><td>{row.email || '—'}</td><td>{row.phone || '—'}</td><td>{row.order_count ?? row.orders_count ?? 0}</td><td>{row.date_joined ? new Date(row.date_joined).toLocaleDateString('en-IN') : '—'}</td></tr>)}</tbody></table></div> : <div className="table-empty"><Users size={24} /><h2>No customers found</h2><p>There are no customer profiles matching this search.</p></div>}</div>}
  </section>;
}

export function CustomerDetailPage({ id, getCustomer, onBack }) {
  const [customer, setCustomer] = useState(null); const [orders, setOrders] = useState(null); const [error, setError] = useState(null); const [ordersError, setOrdersError] = useState(null);
  const load = async () => { setError(null); setOrdersError(null); try { const profile = await getCustomer(id); setCustomer(profile.customer || profile); setOrders(profile.orders || []); } catch (profileError) { setError(profileError); } };
  useEffect(() => { load(); }, [id]);
  if (error) return <section className="workspace-page"><div className="inline-error" role="alert"><span>We could not load this customer. {error.message}</span><button type="button" onClick={load}>Try again</button></div></section>;
  if (!customer) return <section className="workspace-page"><div className="loading-grid"><span /><span /><span /></div></section>;
  const name = customer.full_name || customer.name || customer.user?.display_name || customer.email || 'Customer';
  const orderRows = orders?.results || orders || customer.orders || [];
  return <section className="workspace-page"><div className="page-heading"><div><span className="admin-overline">Customers / Profile</span><h1>{name}</h1><p className="page-description">Customer details and owner-authorized order history.</p></div><button type="button" className="secondary-button" onClick={onBack}>Back to customers</button></div>
    <div className="customer-detail-grid"><div className="admin-panel"><h2 className="panel-title">Profile</h2><dl className="detail-list"><div><dt>Name</dt><dd>{name}</dd></div><div><dt>Email</dt><dd>{customer.email || customer.user?.email || '—'}</dd></div><div><dt>Phone</dt><dd>{customer.phone || '—'}</dd></div><div><dt>Joined</dt><dd>{customer.date_joined ? new Date(customer.date_joined).toLocaleDateString('en-IN') : '—'}</dd></div></dl></div>
    <div className="admin-panel"><div className="panel-header"><div><h2 className="panel-title">Order history</h2><p className="panel-subtitle">Only orders returned for this customer are shown.</p></div></div>{ordersError ? <div className="inline-error" role="alert"><span>Order history is unavailable. {ordersError.message}</span><button type="button" onClick={load}>Retry</button></div> : !orders ? <div className="panel-empty-state">Loading order history…</div> : orderRows.length ? <div className="table-scroll"><table className="workspace-table"><thead><tr><th>Order</th><th>Total</th><th>Payment</th><th>Status</th><th>Created</th></tr></thead><tbody>{orderRows.map(row => <tr key={row.id || row.order_number}><td>{row.order_number || row.id}</td><td>{row.total == null ? '—' : `₹${Number(row.total).toLocaleString('en-IN')}`}</td><td>{row.payment_status || '—'}</td><td>{row.status || '—'}</td><td>{row.created_at ? new Date(row.created_at).toLocaleDateString('en-IN') : '—'}</td></tr>)}</tbody></table></div> : <div className="table-empty"><ShoppingCart size={24} /><h2>No orders yet</h2><p>This customer has no orders returned by the owner API.</p></div>}</div></div>
  </section>;
}
