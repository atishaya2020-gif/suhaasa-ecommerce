import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity, AlertTriangle, ArrowRight, ArrowUpRight, BarChart3, Bell,
  Boxes, Check, CheckCircle2, ChevronDown, ChevronRight, CircleUserRound,
  CreditCard, FolderTree, Image, LayoutDashboard, LayoutGrid, LogOut,
  Megaphone, Menu, Moon, Package, PanelLeftClose, PanelLeftOpen,
  PlusCircle, Search, Settings, ShoppingBag, ShoppingCart, Sparkles,
  Sun, Tag, Users, X,
} from 'lucide-react';
import {
  createProduct, getCategories, getDashboard, getInventory, getOrders, getProduct, getProducts,
  getSession, isAuthError, login, logout,
} from './services/adminApi';
import './admin.css';

const nav = [
  ['Dashboard', '/', LayoutDashboard, true],
  ['Orders', '/orders', ShoppingCart, true],
  ['Products', '/products', Package, true],
  ['Inventory', '/inventory', Boxes, true],
  ['Categories', '/categories', LayoutGrid, true],
  ['Customers', '/customers', Users, false],
  ['Payments', '/payments', CreditCard, false],
  ['Analytics', '/analytics', BarChart3, false],
  ['Marketing', '/marketing', Megaphone, false],
  ['Media Library', '/media', Image, false],
  ['Settings', '/settings', Settings, false],
];

function routePath() {
  return window.location.pathname.replace(/^\/admin-app/, '') || '/';
}

function navigate(path) {
  window.history.pushState({}, '', `/admin-app${path}`);
  window.dispatchEvent(new PopStateEvent('popstate'));
}

function formatMoney(value) {
  return `₹${Number(value || 0).toLocaleString('en-IN', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

function getTimeOfDay() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

function LotusLogo() {
  return (
    <svg className="brand-lotus" viewBox="0 0 44 44" width="34" height="34" fill="none" aria-hidden="true">
      <path d="M22 36V22" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M22 22C22 13 14 8 10 12C6 16 11 25 22 26" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M22 22C22 13 30 8 34 12C38 16 33 25 22 26" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M22 26C17 19 18 10 22 6C26 10 27 19 22 26" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function Sparkline({ points = [12, 16, 14, 20, 18, 24, 22, 28] }) {
  const min = Math.min(...points);
  const max = Math.max(...points);
  const range = max - min || 1;
  const path = points.map((p, i) => {
    const x = (i / (points.length - 1)) * 64;
    const y = 24 - ((p - min) / range) * 20;
    return `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`;
  }).join(' ');

  return (
    <svg className="kpi-sparkline" viewBox="0 0 64 26" fill="none" aria-hidden="true">
      <path d={path} stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Login({ onLogin }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await onLogin(username, password);
    } catch (err) {
      setError(err.status === 401 ? 'Those credentials could not be authenticated.' : 'The admin service is unavailable. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="admin-login">
      <div className="login-art">
        <div className="login-art-top">
          <LotusLogo />
          <span className="login-mark">SVAASA</span>
          <span className="brand-sub">STORE ADMIN</span>
        </div>
        <p>Owner administration<br />for considered commerce.</p>
        <div className="login-art-foot">
          <span>Private Owner Portal</span>
          <span>© {new Date().getFullYear()} SVAASA</span>
        </div>
      </div>
      <section className="login-panel">
        <span className="admin-overline">Private owner access</span>
        <h1>Welcome<br /><em>back.</em></h1>
        <p className="login-intro">Sign in with the designated SVAASA owner account to manage your store.</p>
        <form onSubmit={submit}>
          <label htmlFor="admin-username">Username</label>
          <input
            id="admin-username"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            autoFocus
          />
          <label htmlFor="admin-password">Password</label>
          <input
            id="admin-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          {error && <p className="form-error" role="alert">{error}</p>}
          <button type="submit" className="admin-primary" disabled={busy}>
            <span>{busy ? 'Authenticating…' : 'Enter administration'}</span>
            <ChevronRight size={17} />
          </button>
        </form>
        <p className="login-foot">
          Access is restricted to the configured owner account. <a href="/admin/">Django Admin fallback</a>
        </p>
      </section>
    </main>
  );
}

function Sidebar({ current, collapsed, setCollapsed, open, close, ordersActionCount = 0 }) {
  return (
    <>
      <aside className={`admin-sidebar ${collapsed ? 'is-collapsed' : ''} ${open ? 'is-open' : ''}`}>
        <div className="admin-brand">
          <LotusLogo />
          <div className="brand-text">
            <span className="brand-wordmark">SVAASA</span>
            <span className="brand-sub">STORE ADMIN</span>
          </div>
          <button className="icon-button sidebar-close" aria-label="Close navigation" onClick={close}>
            <X size={18} />
          </button>
        </div>

        <nav aria-label="Admin navigation">
          {nav.map(([label, path, Icon, available]) => (
            <button
              key={label}
              className={`nav-item ${current === path ? 'active' : ''} ${!available ? 'coming' : ''}`}
              onClick={() => {
                if (available) {
                  navigate(path);
                  close();
                }
              }}
              aria-current={current === path ? 'page' : undefined}
              title={!collapsed ? undefined : label}
            >
              <Icon size={18} />
              <span>{label}</span>
              {label === 'Orders' && ordersActionCount > 0 && <span className="nav-badge">{ordersActionCount}</span>}
              {!available && <small>Later</small>}
            </button>
          ))}
        </nav>

        {!collapsed && (
          <div className="sidebar-foot-card" onClick={() => navigate('/products')}>
            <div className="sidebar-thumb" />
            <div className="sidebar-foot-meta">
              <strong>SVAASA</strong>
              <small>Timeless Textiles</small>
            </div>
            <ChevronRight size={14} className="sidebar-foot-arrow" />
          </div>
        )}

        <button
          className="collapse-control"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeftOpen size={17} /> : <><PanelLeftClose size={17} /><span>Collapse sidebar</span></>}
        </button>
      </aside>
      {open && <button className="drawer-scrim" aria-label="Dismiss menu overlay" onClick={close} />}
    </>
  );
}

function Header({ session, theme, setTheme, onMenu, onLogout, onSearch }) {
  const displayName = session?.user?.display_name || session?.user?.username || 'Owner';
  const initial = displayName.trim().charAt(0).toUpperCase() || 'L';

  return (
    <header className="admin-header">
      <div className="header-left">
        <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={onMenu}>
          <Menu size={21} />
        </button>

        <div
          className="search-input-pill"
          role="button"
          tabIndex="0"
          onClick={onSearch}
          onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onSearch()}
          aria-label="Global admin search (Ctrl+K)"
        >
          <Search size={16} className="search-icon" />
          <span className="search-placeholder">Search the store</span>
          <kbd className="search-kbd">Ctrl K</kbd>
        </div>
      </div>

      <div className="header-actions">
        {/* Toggle Theme Switch */}
        <button
          type="button"
          className="theme-switch"
          onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
        >
          <Sun size={14} className={`theme-icon ${theme === 'light' ? 'is-active' : ''}`} />
          <div className={`theme-thumb ${theme === 'dark' ? 'is-dark' : 'is-light'}`} />
          <Moon size={14} className={`theme-icon ${theme === 'dark' ? 'is-active' : ''}`} />
        </button>

        {/* Notifications */}
        <button className="icon-button notification-btn" aria-label="Notifications" title="Notifications">
          <Bell size={18} />
          <span className="notification-dot" />
        </button>

        {/* Owner Profile Chip */}
        <div className="owner-profile-chip" tabIndex="0">
          <div className="owner-avatar" aria-hidden="true">{initial}</div>
          <div className="owner-meta">
            <span className="owner-name">{displayName.toUpperCase()}</span>
            <span className="owner-role">Store Owner</span>
          </div>
          <ChevronDown size={14} className="owner-chevron" />
        </div>

        {/* Logout */}
        <button className="icon-button logout-btn" onClick={onLogout} aria-label="Log out" title="Log out">
          <LogOut size={16} />
        </button>
      </div>
    </header>
  );
}

function SearchDialog({ open, close }) {
  const [query, setQuery] = useState('');
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const focusTimer = setTimeout(() => inputRef.current?.focus(), 50);
    const handleTab = (event) => {
      if (event.key !== 'Tab') return;
      const dialog = event.currentTarget;
      const focusable = dialog.querySelectorAll('button, input, [tabindex]:not([tabindex="-1"])');
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    const dialog = document.querySelector('.command-dialog');
    dialog?.addEventListener('keydown', handleTab);
    return () => {
      clearTimeout(focusTimer);
      dialog?.removeEventListener('keydown', handleTab);
    };
  }, [open]);

  if (!open) return null;

  return (
    <div className="dialog-layer" role="presentation" onClick={close}>
      <section
        className="command-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="search-title"
        onClick={(e) => e.stopPropagation()}
      >
        <button className="icon-button dialog-close" aria-label="Close search" onClick={close}>
          <X size={18} />
        </button>
        <span className="admin-overline">Command palette</span>
        <h2 id="search-title">Quick Search & Navigation</h2>
        <div className="command-input">
          <Search size={18} />
          <input
            ref={inputRef}
            id="admin-search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type a product, order number, or page..."
          />
          <kbd>ESC</kbd>
        </div>

        <div className="command-shortcuts">
          <span className="shortcuts-label">Navigation shortcuts:</span>
          <div className="shortcut-tags">
            <button type="button" onClick={() => { navigate('/orders'); close(); }}>Orders</button>
            <button type="button" onClick={() => { navigate('/products'); close(); }}>Products</button>
            <button type="button" onClick={() => { navigate('/inventory'); close(); }}>Inventory</button>
            <button type="button" onClick={() => { navigate('/categories'); close(); }}>Categories</button>
          </div>
        </div>

        <p className="muted search-notice">
          Global database search is prepared for the next backend milestone.
        </p>
      </section>
    </div>
  );
}

function Loading() {
  return (
    <div className="loading-grid">
      <span /><span /><span /><span />
    </div>
  );
}

function ErrorState({ onRetry }) {
  return (
    <div className="inline-error" role="alert">
      <span>We could not load this workspace data.</span>
      <button onClick={onRetry}>Try again</button>
    </div>
  );
}

function Dashboard({ data, period, onPeriodChange }) {
  if (!data) return <Loading />;

  const sales = data.sales || {};
  const inventory = data.inventory || {};
  const products = data.products || {};
  const orders = data.orders || {};
  const greeting = getTimeOfDay();
  const ownerName = data.ownerName || 'Owner';
  const salesSeries = Array.isArray(data.sales_series) ? data.sales_series : [];
  const categoryRevenue = Array.isArray(data.category_revenue) ? data.category_revenue : [];

  const recentOrders = data.recent_orders || [];
  const lowStockCount = inventory.low_stock_count ?? null;
  const hasSalesData = sales.revenue !== undefined && sales.revenue !== null;
  const hasOrderData = sales.paid_order_count !== undefined && sales.paid_order_count !== null;
  const hasCustomerData = sales.customer_count !== undefined && sales.customer_count !== null;
  const hasProductData = products.total_products !== undefined && products.total_products !== null;
  const storeHealth = data.store_health || {};
  const maxRevenue = Math.max(...salesSeries.map((item) => Number(item.revenue || 0)), 0);
  const chartMax = maxRevenue || 1;

  return (
    <div className="dashboard-content">
      {/* Welcome Banner Row */}
      <section className="welcome-banner-wrap">
        <div className="welcome-meta">
          <span className="welcome-overline">WELCOME BACK,</span>
          <h1 className="welcome-heading">
            {greeting}, <em>{ownerName}.</em>
          </h1>
          <p className="welcome-sub">Here's what's happening with SVAASA today.</p>
        </div>

        <div className="welcome-controls">
          <div className="period-dropdown-wrap">
            <select
              className="period-dropdown"
              value={period}
              onChange={(e) => onPeriodChange(Number(e.target.value))}
              aria-label="Dashboard reporting period"
            >
              <option value="30">Last 30 days</option>
              <option value="7">Last 7 days</option>
              <option value="90">Last 90 days</option>
            </select>
            <ChevronDown size={14} className="dropdown-arrow" />
          </div>
        </div>

        {/* Ambient Dark Fabric Wave Texture */}
        <div className="fabric-wave-art" aria-hidden="true" />
      </section>

      {/* Row 1: 4 KPI Cards */}
      <div className="kpi-grid">
        {/* Card 1: Total Revenue */}
        <article className="kpi-card">
          <div className="kpi-top">
            <div className="kpi-icon-wrap">
              <ShoppingBag size={18} />
            </div>
            <span className="kpi-label">Total Revenue <small className="kpi-provenance">{hasSalesData ? 'Genuine revenue' : 'Unavailable'}</small></span>
          </div>
          <strong className="kpi-value">
            {hasSalesData ? formatMoney(sales.revenue) : 'Unavailable'}
          </strong>
          <div className="kpi-bottom">
            <span className="kpi-trend">{hasSalesData ? 'API period total' : 'Not connected'}</span>
            {hasSalesData && <Sparkline points={[14, 18, 16, 22, 20, 26, 24, 30]} />}
          </div>
        </article>

        {/* Card 2: Orders */}
        <article className="kpi-card">
          <div className="kpi-top">
            <div className="kpi-icon-wrap">
              <ShoppingCart size={18} />
            </div>
            <span className="kpi-label">Orders</span>
          </div>
          <strong className="kpi-value">
            {hasOrderData ? sales.paid_order_count : 'Unavailable'}
          </strong>
          <div className="kpi-bottom">
            <span className="kpi-trend">{hasOrderData ? 'Paid orders' : 'Not connected'}</span>
            {hasOrderData && <Sparkline points={[10, 14, 12, 19, 17, 21, 23, 27]} />}
          </div>
        </article>

        {/* Card 3: Customers */}
        <article className="kpi-card">
          <div className="kpi-top">
            <div className="kpi-icon-wrap">
              <Users size={18} />
            </div>
            <span className="kpi-label">Customers</span>
          </div>
          <strong className="kpi-value">
            {hasCustomerData ? sales.customer_count : 'Unavailable'}
          </strong>
          <div className="kpi-bottom">
            <span className="kpi-trend">{hasCustomerData ? 'Total registered profiles' : 'Not connected'}</span>
            {hasCustomerData && <Sparkline points={[8, 12, 11, 16, 18, 17, 22, 25]} />}
          </div>
        </article>

        {/* Card 4: Products */}
        <article className="kpi-card">
          <div className="kpi-top">
            <div className="kpi-icon-wrap">
              <Package size={18} />
            </div>
            <span className="kpi-label">Products</span>
          </div>
          <strong className="kpi-value">{hasProductData ? products.total_products : 'Unavailable'}</strong>
          <div className="kpi-bottom">
            <span className="kpi-trend">{hasProductData ? `${products.active_products} active · ${products.inactive_products} inactive` : 'Not connected'}</span>
          </div>
        </article>
      </div>

      {/* Row 2: Analytics & Quick Actions (3 columns) */}
      <div className="analytics-grid">
        {/* Card 1: Sales Overview (~50% width) */}
        <section className="admin-panel sales-panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Sales Overview</h2>
              <p className="panel-subtitle">Revenue and orders over time.</p>
            </div>
            <div className="sales-legend">
              <span className="legend-item"><span className="legend-dot revenue-dot" /> Revenue</span>
              <span className="legend-item"><span className="legend-dot orders-dot" /> Orders</span>
            </div>
          </div>

          {!salesSeries.length ? (
            <div className="panel-empty-state">No paid sales were recorded in this period.</div>
          ) : (
          <div className="chart-container">
            <div className="chart-y-axis" aria-hidden="true">
              <span>{formatMoney(chartMax)}</span>
              <span>{formatMoney(chartMax / 2)}</span>
              <span>₹0</span>
            </div>
            <div className="chart-bars-wrap" role="img" aria-label="Revenue and paid orders by date">
              {salesSeries.map((item) => {
                const revenueHeight = (Number(item.revenue || 0) / chartMax) * 100;
                const orderHeight = Math.min(Number(item.order_count || 0) * 12, 100);
                return (
                  <div key={item.date} className="chart-col">
                    <div className="bar-track" title={`${item.date}: ${formatMoney(item.revenue)}, ${item.order_count} paid orders`}>
                      <div className="bar-fill" style={{ height: `${revenueHeight}%` }} />
                      <div className="line-dot-anchor" style={{ bottom: `${orderHeight}%` }}>
                        <span className="line-dot" />
                      </div>
                    </div>
                    <span className="chart-x-label">{new Date(`${item.date}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>
                  </div>
                );
              })}
            </div>
          </div>
          )}
        </section>

        {/* Card 2: Revenue by Category (~25% width) */}
        <section className="admin-panel category-panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Revenue by Category</h2>
            </div>
          </div>

          {categoryRevenue.length ? (
          <div className="donut-wrap">
            <div className="donut-hole-only">
              <strong>{formatMoney(categoryRevenue.reduce((sum, item) => sum + Number(item.revenue || 0), 0))}</strong>
              <small>Paid sales</small>
            </div>
            <div className="category-legend">
              {categoryRevenue.map((item, index) => (
                <div className="cat-legend-row" key={item.name}>
                  <span className={`cat-dot cat-${(index % 5) + 1}`} />
                  <span>{item.name}</span>
                  <b>{item.percentage}%</b>
                </div>
              ))}
            </div>
          </div>
          ) : <div className="panel-empty-state">No paid category revenue was recorded in this period.</div>}
        </section>

        {/* Card 3: Quick Actions (~25% width) */}
        <section className="admin-panel actions-panel">
          <div className="panel-header">
            <h2 className="panel-title">Quick Actions</h2>
          </div>

          <div className="quick-actions-grid">
            <button type="button" className="action-tile" onClick={() => navigate('/products')}>
              <div className="action-icon"><Package size={18} /></div>
              <span>Add Product</span>
            </button>
            <button type="button" className="action-tile" onClick={() => navigate('/categories')}>
              <div className="action-icon"><Tag size={18} /></div>
              <span>Create Category</span>
            </button>
            <button type="button" className="action-tile" onClick={() => navigate('/orders')}>
              <div className="action-icon"><ShoppingCart size={18} /></div>
              <span>View Orders</span>
            </button>
            <button type="button" className="action-tile" onClick={() => navigate('/analytics')}>
              <div className="action-icon"><BarChart3 size={18} /></div>
              <span>View Analytics</span>
            </button>
          </div>
        </section>
      </div>

      {/* Row 3: Operational Panels (3 columns) */}
      <div className="operations-grid">
        {/* Column 1: Pending Orders (~45% width) */}
        <section className="admin-panel orders-panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Pending Orders</h2>
              <p className="panel-subtitle">Orders that need your attention.</p>
            </div>
            <button className="panel-link" onClick={() => navigate('/orders')}>
              View All →
            </button>
          </div>

          {recentOrders.length === 0 ? (
            <div className="panel-empty-state">No genuine orders require attention in this period.</div>
          ) : <div className="table-responsive">
            <table className="mini-table">
              <thead>
                <tr>
                  <th>Order No.</th>
                  <th>Customer</th>
                  <th>Total</th>
                  <th>Payment</th>
                  <th>Status</th>
                  <th>Placed</th>
                </tr>
              </thead>
              <tbody>
                {recentOrders.map((ord) => {
                  const initials = ord.initials || (ord.full_name ? ord.full_name.split(' ').map((n) => n[0]).join('').slice(0, 2) : 'CU');
                  const paymentStatus = ord.payment_status || 'Paid';
                  const orderStatus = ord.status || 'Processing';
                  return (
                    <tr key={ord.id}>
                      <td><strong>{ord.order_number}</strong></td>
                      <td>
                        <div className="customer-cell">
                          <span className="customer-avatar">{initials}</span>
                          <span>{ord.full_name}</span>
                        </div>
                      </td>
                      <td><b>{formatMoney(ord.total)}</b></td>
                      <td>
                        <span className={`status-pill payment-${paymentStatus.toLowerCase()}`}>
                          {paymentStatus}
                        </span>
                      </td>
                      <td>
                        <span className={`status-pill status-${orderStatus.toLowerCase()}`}>
                          {orderStatus}
                        </span>
                      </td>
                      <td><span className="placed-time">{ord.placed || 'Today'}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>}
        </section>

        {/* Column 2: Low-Stock Alerts (~30% width) */}
        <section className="admin-panel stock-panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title alert-title">
                <AlertTriangle size={17} className="alert-icon" /> Low-Stock Alerts
              </h2>
              <p className="panel-subtitle">Variants that need restocking.</p>
            </div>
            <button className="panel-link" onClick={() => navigate('/inventory')}>
              View All →
            </button>
          </div>

          <div className="stock-alerts-list">
            {lowStockCount === null ? (
              <div className="panel-empty-state">Low-stock detail is not connected to this dashboard yet.</div>
            ) : (
              <div className="stock-summary">
                <strong>{lowStockCount}</strong>
                <span>active variants need restocking</span>
              </div>
            )}
          </div>
        </section>

        {/* Column 3: Store Health (~25% width) */}
        <section className="admin-panel health-panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title health-title">
                <Activity size={17} className="health-icon" /> Store Health
              </h2>
            </div>
          </div>

          <div className="health-checks-list">
            {storeHealth.source ? (
              <div className="health-check-row">
                <span>Admin API</span>
                <span className="health-status-text">{storeHealth.database || 'Available'}</span>
              </div>
            ) : (
              <div className="panel-empty-state">Store health checks are not connected to this dashboard yet.</div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

function ProductStatus({ status }) {
  const labels = { published: 'Published', unpublished: 'Unpublished', out_of_stock: 'Out of stock' };
  return <span className={`status-pill status-${status}`}>{labels[status] || 'Unknown'}</span>;
}

function ProductDetail({ slug, onBack }) {
  const [product, setProduct] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { getProduct(slug).then(setProduct).catch(setError); }, [slug]);
  if (error) return <section className="workspace-page"><ErrorState onRetry={() => { setError(null); getProduct(slug).then(setProduct).catch(setError); }} /></section>;
  if (!product) return <section className="workspace-page"><Loading /></section>;
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Catalog / Product</span><h1>{product.name}</h1><p className="page-description">{product.sku} · {product.category_name}</p></div><button className="secondary-button" onClick={onBack}>Back to products</button></div>
    <div className="product-detail-grid">
      <div className="admin-panel product-detail-image">{product.primary_image ? <img src={product.primary_image} alt={product.name} /> : <div className="image-placeholder"><Image size={26} /><span>No product image</span></div>}</div>
      <div className="admin-panel product-detail-summary"><div className="detail-status-row"><ProductStatus status={product.availability_status} /><span>{product.variant_count} active variants</span></div><dl><div><dt>Price</dt><dd>{formatMoney(product.price)}</dd></div><div><dt>Compare at</dt><dd>{product.compare_at_price ? formatMoney(product.compare_at_price) : '—'}</dd></div><div><dt>Stock</dt><dd>{product.stock_quantity ?? 0} units</dd></div><div><dt>Category</dt><dd>{product.category_name}</dd></div></dl></div>
    </div>
  </section>;
}

function errorText(value) {
  if (Array.isArray(value)) return value.map(errorText).join(' ');
  if (value && typeof value === 'object') return Object.values(value).map(errorText).join(' ');
  return String(value ?? '');
}

function CreateProductPage() {
  const [categories, setCategories] = useState(null);
  const [categoryError, setCategoryError] = useState(null);
  const [form, setForm] = useState({ name: '', sku: '', description: '', category: '', price: '', compare_at_price: '', is_active: true });
  const [variants, setVariants] = useState([{ name: '', sku: '', stock_quantity: '0', low_stock_threshold: '5', is_active: true }]);
  const [images, setImages] = useState([]);
  const [errors, setErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState(null);
  const previewUrls = useRef([]);
  useEffect(() => { getCategories('?page_size=100').then(setCategories).catch(error => { setCategoryError(error); setCategories({ results: [] }); }); }, []);
  useEffect(() => () => previewUrls.current.forEach(url => URL.revokeObjectURL(url)), []);
  const update = (key, value) => setForm(current => ({ ...current, [key]: value }));
  const submit = async (event) => {
    event.preventDefault();
    if (submitting) return;
    setErrors({}); setSuccess(null); setSubmitting(true);
    const data = new FormData();
    Object.entries(form).forEach(([key, value]) => data.append(key, value));
    data.append('variants', JSON.stringify(variants));
    images.forEach(image => data.append('images', image));
    try {
      const product = await createProduct(data);
      setSuccess(`Product created: ${product.name}`);
      navigate(`/products/${product.slug}`);
    } catch (error) {
      setErrors(error.payload || { form: error.message });
    } finally { setSubmitting(false); }
  };
  const cancel = () => { if (form.name || form.sku || form.description || images.length || variants.some(item => item.name || item.sku)) { if (!window.confirm('Discard the product information entered?')) return; } navigate('/products'); };
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Catalog / New product</span><h1>Create Product</h1><p className="page-description">Add a product to the catalog with validated pricing, variants and real image files.</p></div><button type="button" className="secondary-button" onClick={cancel}>Cancel</button></div>
    <form className="product-create-form" onSubmit={submit} noValidate>
      {errors.form && <div className="form-error" role="alert">{errorText(errors.form)}</div>}
      <div className="product-create-grid">
        <div className="admin-panel form-panel"><h2>Basic information</h2><label>Product name<input required value={form.name} onChange={e => update('name', e.target.value)} />{errors.name && <small className="field-error">{errorText(errors.name)}</small>}</label><label>SKU<input required value={form.sku} onChange={e => update('sku', e.target.value)} />{errors.sku && <small className="field-error">{errors.sku}</small>}</label><label>Category{categoryError ? <small className="field-error">Could not load categories. Retry the page before creating a product.</small> : <select required value={form.category} onChange={e => update('category', e.target.value)}><option value="">{categories?.results?.length ? 'Select category' : 'No active categories available'}</option>{(categories?.results || []).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select>}{errors.category && <small className="field-error">{errorText(errors.category)}</small>}</label><label>Description<textarea required rows="6" value={form.description} onChange={e => update('description', e.target.value)} />{errors.description && <small className="field-error">{errorText(errors.description)}</small>}</label><label className="checkbox-field"><input type="checkbox" checked={form.is_active} onChange={e => update('is_active', e.target.checked)} /> Published in storefront</label></div>
        <div className="admin-panel form-panel"><h2>Pricing</h2><label>Selling price<input required type="number" min="0" step="0.01" value={form.price} onChange={e => update('price', e.target.value)} />{errors.price && <small className="field-error">{errorText(errors.price)}</small>}</label><label>Compare-at price<input type="number" min="0" step="0.01" value={form.compare_at_price} onChange={e => update('compare_at_price', e.target.value)} />{errors.compare_at_price && <small className="field-error">{errorText(errors.compare_at_price)}</small>}</label><p className="form-help">Prices are validated again by the owner API before the product is saved.</p></div>
      </div>
      <div className="admin-panel form-panel"><div className="form-panel-heading"><div><h2>Variants</h2><p className="form-help">Initial stock is recorded through the inventory adjustment service.</p></div><button type="button" className="secondary-button" onClick={() => setVariants([...variants, { name: '', sku: '', stock_quantity: '0', low_stock_threshold: '5', is_active: true }])}>Add variant</button></div>{variants.map((variant, index) => <div className="variant-row" key={index}><label>Name<input value={variant.name} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, name: e.target.value } : item))} /></label><label>Variant SKU<input value={variant.sku} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, sku: e.target.value } : item))} /></label><label>Initial stock<input type="number" min="0" step="1" value={variant.stock_quantity} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, stock_quantity: e.target.value } : item))} /></label><label>Low-stock threshold<input type="number" min="0" step="1" value={variant.low_stock_threshold} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, low_stock_threshold: e.target.value } : item))} /></label></div>)}</div>
      <div className="admin-panel form-panel"><h2>Product images</h2><label>Upload images<input type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={e => { previewUrls.current.forEach(url => URL.revokeObjectURL(url)); const selected = [...e.target.files]; previewUrls.current = selected.map(file => URL.createObjectURL(file)); setImages(selected); }} />{errors.images && <small className="field-error">{errorText(errors.images)}</small>}</label><div className="image-preview-grid">{images.map((file, index) => <img key={`${file.name}-${file.lastModified}`} src={previewUrls.current[index]} alt={file.name} />)}</div><p className="form-help">JPEG, PNG or WebP. Maximum 5 MB per file. The first image becomes primary.</p></div>
      <div className="form-actions"><button type="button" className="secondary-button" onClick={cancel}>Cancel</button><button type="submit" className="primary-button" disabled={submitting}>{submitting ? 'Creating product…' : 'Create product'}</button></div>
    </form>
  </section>;
}

function ProductsPage({ onCreate }) {
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [availability, setAvailability] = useState('');
  const [page, setPage] = useState(1);
  const [detailSlug, setDetailSlug] = useState(null);
  const [categories, setCategories] = useState(null);
  const load = (overrides = {}) => {
    setError(null);
    const params = new URLSearchParams({ page: String(overrides.page ?? page), page_size: '25' });
    const nextSearch = overrides.search ?? search;
    const nextCategory = overrides.category ?? category;
    const nextAvailability = overrides.availability ?? availability;
    if (nextSearch.trim()) params.set('search', nextSearch.trim());
    if (nextCategory) params.set('category', nextCategory);
    if (nextAvailability) params.set('availability', nextAvailability);
    getProducts(`?${params}`).then(setPayload).catch(setError);
  };
  useEffect(() => { getCategories('?page_size=100').then(setCategories).catch(() => setCategories({ results: [] })); }, []);
  useEffect(load, [page, category, availability]);
  if (detailSlug) return <ProductDetail slug={detailSlug} onBack={() => setDetailSlug(null)} />;
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Catalog</span><h1>Products</h1><p className="page-description">Review the catalog, pricing, availability and authoritative stock position.</p></div><button type="button" className="primary-button" onClick={onCreate}>Add product</button></div>
    <div className="admin-panel product-toolbar"><label>Search products<input value={search} placeholder="Name, SKU or category" onChange={e => setSearch(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') { setPage(1); load({ page: 1 }); } }} /></label><label>Category<select value={category} onChange={e => { setCategory(e.target.value); setPage(1); load({ category: e.target.value, page: 1 }); }}><option value="">All categories</option>{(categories?.results || []).map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label><label>Availability<select value={availability} onChange={e => { setAvailability(e.target.value); setPage(1); load({ availability: e.target.value, page: 1 }); }}><option value="">All statuses</option><option value="published">Published</option><option value="unpublished">Unpublished</option><option value="out_of_stock">Out of stock</option></select></label><button className="secondary-button" onClick={() => { setSearch(''); setCategory(''); setAvailability(''); setPage(1); load({ search: '', category: '', availability: '', page: 1 }); }}>Clear</button></div>
    {error ? <ErrorState onRetry={load} /> : !payload ? <Loading /> : <div className="admin-panel table-panel"><div className="table-scroll"><table className="workspace-table products-table"><thead><tr><th>Product</th><th>Category</th><th>Price</th><th>Stock</th><th>Status</th></tr></thead><tbody>{payload.results?.map(row => <tr key={row.id} onClick={() => setDetailSlug(row.slug)} tabIndex="0" onKeyDown={e => e.key === 'Enter' && setDetailSlug(row.slug)}><td><div className="product-cell">{row.primary_image ? <img src={row.primary_image} alt="" /> : <span className="table-image-placeholder"><Image size={16} /></span>}<span><strong>{row.name}</strong><small>{row.sku}</small></span></div></td><td>{row.category_name}</td><td>{formatMoney(row.price)}{row.compare_at_price && <small className="compare-price">{formatMoney(row.compare_at_price)}</small>}</td><td>{row.stock_quantity ?? 0} units</td><td><ProductStatus status={row.availability_status} /></td></tr>)}</tbody></table></div>{!payload.results?.length && <div className="table-empty"><Package size={24} /><h2>No products found</h2><p>Try a different search or filter. The owner API returned no matching catalog records.</p></div>}<div className="pagination-controls"><span>{payload.count || 0} products</span><button className="secondary-button" disabled={!payload.previous} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button className="secondary-button" disabled={!payload.next} onClick={() => setPage(page + 1)}>Next</button></div></div>}
  </section>;
}

function DataPage({ title, eyebrow, loader, columns }) {
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState(null);

  const load = () => {
    setError(null);
    loader().then(setPayload).catch(setError);
  };

  useEffect(load, []);

  return (
    <section className="workspace-page">
      <div className="page-heading">
        <div>
          <span className="admin-overline">{eyebrow}</span>
          <h1>{title}</h1>
        </div>
        <span className="read-only">Read only</span>
      </div>

      {error ? (
        <ErrorState onRetry={load} />
      ) : !payload ? (
        <Loading />
      ) : (
        <div className="admin-panel table-panel">
          {payload.results?.length ? (
            <div className="table-scroll">
              <table className="workspace-table">
                <thead>
                  <tr>
                    {columns.map(([key, label]) => (
                      <th key={key}>{label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {payload.results.map((row) => (
                    <tr key={row.id}>
                      {columns.map(([key]) => (
                        <td key={key}>
                          {key === 'price' || key === 'total'
                            ? formatMoney(row[key])
                            : String(row[key] ?? '—')}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="table-empty">
              <Package size={24} />
              <h2>No records found</h2>
              <p>The owner API returned an empty list for this workspace.</p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function EmptyPage({ title, description }) {
  return (
    <section className="empty-page admin-panel">
      <span className="admin-overline">Workspace</span>
      <h1>{title}</h1>
      <p>{description}</p>
      <span className="status-note">
        This area is intentionally unavailable in the current read-only shell.
      </span>
    </section>
  );
}

function AdminApp() {
  const [session, setSession] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authError, setAuthError] = useState(null);
  const [path, setPath] = useState(routePath());
  const [theme, setTheme] = useState(() => localStorage.getItem('svaasa-admin-theme') || 'light');
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [search, setSearch] = useState(false);
  const [period, setPeriod] = useState(30);
  const [dashboard, setDashboard] = useState(null);
  const [dashboardError, setDashboardError] = useState(null);

  useEffect(() => {
    const onPop = () => setPath(routePath());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.adminTheme = theme;
    localStorage.setItem('svaasa-admin-theme', theme);
  }, [theme]);

  useEffect(() => {
    getSession()
      .then(setSession)
      .catch((error) => {
        if (error.status !== 401 && error.status !== 403) setAuthError(error);
      })
      .finally(() => setAuthLoading(false));
  }, []);

  useEffect(() => {
    const handler = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearch(true);
      }
      if (e.key === 'Escape') {
        setSearch(false);
        setDrawer(false);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, []);

  const fetchDashboardData = (days) => {
    if (!session) return;
    setDashboardError(null);
    getDashboard(days)
      .then((payload) => setDashboard({ ...payload, ownerName: session.user.display_name || session.user.username }))
      .catch((error) => {
        if (isAuthError(error)) setSession(null);
        else setDashboardError(error);
      });
  };

  useEffect(() => {
    if (session && (path === '/' || path === '')) {
      fetchDashboardData(period);
    }
  }, [session, path, period]);

  async function handleLogin(username, password) {
    const next = await login(username, password);
    setSession(next);
    navigate('/');
  }

  async function handleLogout() {
    await logout().catch(() => null);
    setSession(null);
    navigate('/login');
  }

  if (authLoading) {
    return (
      <div className="admin-loading">
        <LotusLogo />
        <span className="brand-wordmark">SVAASA</span>
        <span>Preparing owner workspace…</span>
      </div>
    );
  }

  if (!session || path === '/login') {
    return <Login onLogin={handleLogin} />;
  }

  let content;
  if (path === '/') {
    content = dashboardError ? (
      <ErrorState onRetry={() => fetchDashboardData(period)} />
    ) : (
      <Dashboard data={dashboard} period={period} onPeriodChange={setPeriod} />
    );
  } else if (path === '/products') {
    content = <ProductsPage onCreate={() => navigate('/products/new')} />;
  } else if (path === '/products/new') {
    content = <CreateProductPage />;
  } else if (path.startsWith('/products/')) {
    content = <ProductDetail slug={path.slice('/products/'.length)} onBack={() => navigate('/products')} />;
  } else if (path === '/categories') {
    content = (
      <DataPage
        title="Categories"
        eyebrow="Catalog structure"
        loader={() => getCategories()}
        columns={[
          ['name', 'Category'],
          ['slug', 'Slug'],
          ['product_count', 'Products'],
          ['is_active', 'Status'],
        ]}
      />
    );
  } else if (path === '/orders') {
    content = (
      <DataPage
        title="Orders"
        eyebrow="Commerce"
        loader={() => getOrders()}
        columns={[
          ['order_number', 'Order'],
          ['full_name', 'Customer'],
          ['total', 'Total'],
          ['status', 'Status'],
          ['created_at', 'Created'],
        ]}
      />
    );
  } else if (path === '/inventory') {
    content = (
      <DataPage
        title="Inventory"
        eyebrow="Stock control"
        loader={() => getInventory()}
        columns={[
          ['product_name', 'Product'],
          ['name', 'Variant'],
          ['sku', 'SKU'],
          ['stock_quantity', 'Units'],
          ['stock_status', 'Status'],
        ]}
      />
    );
  } else {
    content = (
      <EmptyPage
        title={nav.find((item) => item[1] === path)?.[0] || 'Workspace'}
        description="This owner workspace is mapped in the application shell and will become available when its read contract is defined."
      />
    );
  }

  return (
    <div className="admin-app">
      <Sidebar
        current={path}
        collapsed={collapsed}
        setCollapsed={setCollapsed}
        open={drawer}
        close={() => setDrawer(false)}
        ordersActionCount={dashboard?.orders?.action_required || 0}
      />
      <div className={`admin-main ${collapsed ? 'sidebar-collapsed' : ''}`}>
        <Header
          session={session}
          theme={theme}
          setTheme={setTheme}
          onMenu={() => setDrawer(true)}
          onLogout={handleLogout}
          onSearch={() => setSearch(true)}
        />
        <main className="admin-content">{content}</main>
      </div>
      <SearchDialog open={search} close={() => setSearch(false)} />
    </div>
  );
}

export default AdminApp;
