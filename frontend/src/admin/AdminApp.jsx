import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity, AlertTriangle, ArrowRight, ArrowUpRight, BarChart3, Bell,
  Boxes, Check, CheckCircle2, ChevronDown, ChevronRight, CircleUserRound,
  CreditCard, FolderTree, Image, LayoutDashboard, LayoutGrid, LogOut,
  Megaphone, Menu, Moon, Package, PanelLeftClose, PanelLeftOpen,
  PlusCircle, Search, Settings, ShoppingBag, ShoppingCart, Sparkles,
  Sun, Tag, Users, X,
} from 'lucide-react';
import {
  adjustProductInventory, createCategory, createProduct, createProductVariant, deleteProductImage, getCategories, getDashboard, getInventory, getInventoryHistory, getOrders, getOrder, getCustomers, getCustomer, transitionOrder,
  getProduct, getProductForEdit, getProducts, getMediaProducts, reorderProductImages, setProductImagePrimary, setProductVariantActive,
  getSession, getNotifications, markNotificationRead, markAllNotificationsRead, globalSearch, isAuthError, login, logout, updateCategory, updateProduct, updateProductImage, updateProductVariant, uploadProductImage,
} from './services/adminApi';
import { CustomerListPage, CustomerDetailPage } from './CustomerPages';
import AnalyticsPage from './AnalyticsPage';
import PaymentsPage from './PaymentsPage';
import { WorkspaceStatus } from './WorkspaceStatus';
import SettingsPage from './SettingsPage';
import MarketingPage from './MarketingPage';
import './admin.css';
import './admin-enhancements.css';

const nav = [
  ['Dashboard', '/', LayoutDashboard, true],
  ['Orders', '/orders', ShoppingCart, true],
  ['Products', '/products', Package, true],
  ['Inventory', '/inventory', Boxes, true],
  ['Categories', '/categories', LayoutGrid, true],
  ['Customers', '/customers', Users, true],
  ['Payments', '/payments', CreditCard, true],
  ['Analytics', '/analytics', BarChart3, true],
  ['Marketing', '/marketing', Megaphone, true],
  ['Media Library', '/media', Image, true],
  ['Settings', '/settings', Settings, true],
];

function routePath() {
  return window.location.pathname.replace(/^\/admin-app/, '') || '/';
}

function navigate(path) {
  const event = new CustomEvent('admin-before-route', { cancelable: true, detail: { path } });
  if (!window.dispatchEvent(event)) return false;
  window.history.pushState({}, '', `/admin-app${path}`);
  window.dispatchEvent(new PopStateEvent('popstate'));
  return true;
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

function Header({ session, theme, setTheme, onMenu, onLogout, onSearch, notifications, onNotification }) {
  const displayName = session?.user?.display_name || session?.user?.username || 'Owner';
  const initial = displayName.trim().charAt(0).toUpperCase() || 'L';

  return (
    <header className="admin-header">
      <div className="header-left">
        <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={onMenu}>
          <Menu size={21} />
        </button>

        <button
          type="button"
          className="search-input-pill"
          onClick={onSearch}
        >
          <Search size={16} className="search-icon" aria-hidden="true" />
          <span className="search-placeholder">Global admin search (Ctrl+K) — Search the store</span>
          <kbd className="search-kbd" aria-hidden="true">Ctrl K</kbd>
        </button>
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
        <button className="icon-button notification-btn" aria-label={`Notifications${notifications?.unread_count ? `, ${notifications.unread_count} unread` : ''}`} title="Notifications" onClick={onNotification}>
          <Bell size={18} />
          {notifications?.unread_count > 0 && <span className="notification-count">{notifications.unread_count}</span>}
        </button>

        {/* Owner Profile Chip */}
        <div className="owner-profile-chip">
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
  const [results, setResults] = useState([]);
  const [active, setActive] = useState(0);
  const [error, setError] = useState('');
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    setQuery(''); setResults([]); setActive(0); setError('');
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
            onChange={(e) => { const value = e.target.value; setQuery(value); setActive(0); if (value.trim().length < 2) { setResults([]); setError(''); return; } globalSearch(value).then(data => setResults(data.results || data || [])).catch(requestError => setError(requestError.message)); }}
            onKeyDown={(e) => { if (e.key === 'ArrowDown') { e.preventDefault(); setActive(index => Math.min(index + 1, results.length - 1)); } else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(index => Math.max(index - 1, 0)); } else if (e.key === 'Enter' && results[active]?.link) { e.preventDefault(); navigate(results[active].link); close(); } else if (e.key === 'Escape') close(); }}
            placeholder="Type a product, order number, or page..."
          />
          <kbd>ESC</kbd>
        </div>

        {error && <p className="form-error" role="alert">{error}</p>}
        {results.length > 0 && <div className="search-results" role="listbox" aria-label="Search results">{results.map((result, index) => <button type="button" className={`search-result ${index === active ? 'active' : ''}`} key={`${result.type}-${result.id || result.link}`} onMouseEnter={() => setActive(index)} onClick={() => { if (result.link) navigate(result.link); close(); }}><strong>{result.label || result.title || result.name || result.order_number}</strong><small>{result.sku || result.email || result.subtitle || result.type}</small></button>)}</div>}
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
          Search results are limited to records the owner account can access.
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
  const maxOrders = Math.max(...salesSeries.map((item) => Number(item.order_count || 0)), 0);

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
            <span className="kpi-trend">{hasSalesData ? (salesSeries.length ? 'API period total' : 'No series returned') : 'Not connected'}</span>

          </div>
        </article>

        {/* Card 2: Orders */}
        <article className="kpi-card">
          <div className="kpi-top">
            <div className="kpi-icon-wrap">
              <ShoppingCart size={18} />
            </div>
            <span className="kpi-label">Paid orders</span>
          </div>
          <strong className="kpi-value">
            {hasOrderData ? sales.paid_order_count : 'Unavailable'}
          </strong>
          <div className="kpi-bottom">
            <span className="kpi-trend">{hasOrderData ? 'Paid orders · selected period' : 'Not connected'}</span>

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
            <span className="kpi-trend">{hasCustomerData ? 'Registered profiles · all time' : 'Not connected'}</span>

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
            <div className="chart-bars-wrap" role="img" aria-label={`Paid revenue and paid orders by date; maximum daily paid orders ${maxOrders}`}>
              {salesSeries.map((item) => {
                const revenueHeight = (Number(item.revenue || 0) / chartMax) * 100;
                const orderHeight = maxOrders ? (Number(item.order_count || 0) / maxOrders) * 100 : 0;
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
                <span>active variants low stock · {inventory.out_of_stock_count ?? 0} out of stock</span>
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
                <span>Database readiness</span>
                <span className={`health-status-text health-${storeHealth.database || 'unknown'}`}>{storeHealth.database || 'Unknown'}</span>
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
    <div className="page-heading"><div><span className="admin-overline">Catalog / Product</span><h1>{product.name}</h1><p className="page-description">{product.sku} · {product.category_name}</p></div><div className="form-actions"><button type="button" className="secondary-button" onClick={onBack}>Back to products</button><button type="button" className="primary-button" onClick={() => navigate(`/products/${product.slug}/edit`)}>Edit product</button></div></div>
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

function EditProductPage({ slug }) {
  const [product, setProduct] = useState(null);
  const [categories, setCategories] = useState(null);
  const [error, setError] = useState(null);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(null);
  const [variants, setVariants] = useState([]);
  const [images, setImages] = useState([]);
  const [initialSnapshot, setInitialSnapshot] = useState('');
  const [newImages, setNewImages] = useState([]);
  const [imageError, setImageError] = useState(null);
  const [inventory, setInventory] = useState({ variantId: '', quantity: '', reason: 'restock', note: '' });
  const [inventoryBusy, setInventoryBusy] = useState(false);
  const [inventoryMessage, setInventoryMessage] = useState(null);
  const [operationLedger, setOperationLedger] = useState({});
  const operationLedgerRef = useRef({});
  const initialVariantsRef = useRef([]);
  const pendingImageOrderRef = useRef(null);
  const previewUrls = useRef([]);

  const snapshot = (state = form) => JSON.stringify({ form: state, variants, images: images.map(({ id, alt_text, sort_order, is_primary }) => ({ id, alt_text, sort_order, is_primary })) });
  const dirty = Boolean(form && snapshot() !== initialSnapshot);
  const update = (key, value) => setForm(current => ({ ...current, [key]: value }));

  const load = async () => {
    setError(null);
    try {
      const [data, categoryData] = await Promise.all([getProductForEdit(slug), getCategories('?page_size=100')]);
      const nextForm = {
        name: data.name || '', description: data.description || '', category: String(data.category || ''),
        price: data.price ?? '', compare_at_price: data.compare_at_price ?? '', fabric: data.fabric || '', color: data.color || '',
        care: data.care || '', dimensions: data.dimensions || '', highlights: data.highlights || [], tag: data.tag || '',
        is_featured: Boolean(data.is_featured), is_new: Boolean(data.is_new), is_bestseller: Boolean(data.is_bestseller), is_active: Boolean(data.is_active),
      };
      const nextImages = (data.images || []).map(image => ({ ...image, original_alt_text: image.alt_text || '', original_sort_order: image.sort_order }));
      setProduct(data); setForm(nextForm); setVariants(data.variants || []); initialVariantsRef.current = data.variants || []; setImages(nextImages); setCategories(categoryData);
      setInitialSnapshot(JSON.stringify({ form: nextForm, variants: data.variants || [], images: nextImages.map(({ id, alt_text, sort_order, is_primary }) => ({ id, alt_text, sort_order, is_primary })) }));
    } catch (requestError) { setError(requestError); }
  };
  useEffect(() => { load(); return () => previewUrls.current.forEach(url => URL.revokeObjectURL(url)); }, [slug]);
  useEffect(() => {
    const beforeUnload = event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('beforeunload', beforeUnload); return () => window.removeEventListener('beforeunload', beforeUnload);
  }, [dirty]);

  const leave = () => { if (!dirty || window.confirm('Discard unsaved product changes?')) navigate(`/products/${slug}`); };
  const runOperation = async (key, operation) => {
    operationLedgerRef.current = { ...operationLedgerRef.current, [key]: { status: 'pending' } };
    setOperationLedger(operationLedgerRef.current);
    try {
      const result = await operation();
      operationLedgerRef.current = { ...operationLedgerRef.current, [key]: { status: 'succeeded' } };
      setOperationLedger(operationLedgerRef.current);
      return result;
    } catch (requestError) {
      operationLedgerRef.current = { ...operationLedgerRef.current, [key]: { status: 'failed', error: requestError.payload?.detail || requestError.message } };
      setOperationLedger(operationLedgerRef.current);
      throw requestError;
    }
  };
  const save = async event => {
    event.preventDefault(); if (saving) return;
    setErrors({}); setSaving(true);
    const failures = [];
    const execute = async (key, operation) => { try { return await runOperation(key, operation); } catch (requestError) { failures.push({ key, error: requestError }); return null; } };
    if (operationLedgerRef.current['product-metadata']?.status !== 'succeeded') await execute('product-metadata', () => updateProduct(slug, { ...form, updated_at: product.updated_at }));
    for (const variant of variants) {
      const key = variant.clientKey ? `variant-new-${variant.clientKey}` : `variant-${variant.id}`;
      const original = initialVariantsRef.current.find(item => item.id === variant.id);
      const changed = !original || original.name !== variant.name || Number(original.low_stock_threshold) !== Number(variant.low_stock_threshold) || Boolean(original.is_active) !== Boolean(variant.is_active);
      if (!changed || operationLedgerRef.current[key]?.status === 'succeeded') continue;
      const result = await execute(key, () => variant.id
        ? updateProductVariant(slug, variant.id, { name: variant.name, low_stock_threshold: Number(variant.low_stock_threshold), is_active: variant.is_active })
        : createProductVariant(slug, { name: variant.name, sku: variant.sku, stock_quantity: Number(variant.stock_quantity), low_stock_threshold: Number(variant.low_stock_threshold), is_active: variant.is_active }, variant.clientKey));
      // Promote a successfully-created client row to a server row immediately. If a
      // later operation fails, retrying the save must not create this variant again.
      if (result && !variant.id && result.id) {
        setVariants(items => items.map(item => item.clientKey === variant.clientKey ? { ...item, ...result } : item));
        variant.id = result.id;
      }
    }
    for (const image of images) if (image.id && (image.alt_text !== image.original_alt_text || image.sort_order !== image.original_sort_order)) {
      await execute(`image-${image.id}`, () => updateProductImage(slug, image.id, { alt_text: image.alt_text, sort_order: image.sort_order }));
    }
    for (const file of newImages) {
      const key = `upload-${file.name}-${file.lastModified}-${file.size}`;
      if (operationLedgerRef.current[key]?.status === 'succeeded') continue;
      await execute(key, () => { const body = new FormData(); body.append('image', file); return uploadProductImage(slug, body); });
    }
    setSaving(false);
    if (failures.length) {
      try {
        const authoritative = await getProductForEdit(slug);
        setProduct(current => ({ ...current, updated_at: authoritative.updated_at }));
      } catch (refreshError) {
        setErrors({ form: `${failures.length} operation${failures.length === 1 ? '' : 's'} failed, and the latest version could not be loaded. ${refreshError.message}` });
        return;
      }
      setErrors({ form: `${failures.length} operation${failures.length === 1 ? '' : 's'} failed. Successful operations are preserved; retry to run only failed operations.` });
      return;
    }
    await load();
    setNewImages([]);
    setOperationLedger({});
    navigate(`/products/${slug}`);
  };
  const chooseImages = event => { previewUrls.current.forEach(url => URL.revokeObjectURL(url)); const files = [...event.target.files]; previewUrls.current = files.map(file => URL.createObjectURL(file)); setNewImages(files); setImageError(null); };
  const deleteImage = async image => {
    setImageError(null);
    try { await runOperation(`image-delete-${image.id}`, () => deleteProductImage(slug, image.id, 'product_editor')); setImages(items => items.filter(item => item.id !== image.id)); }
    catch (requestError) { setImageError(requestError.payload?.detail || requestError.message); }
  };
  const reorderImages = async (imageIds, nextImages) => {
    setImageError(null); setImages(nextImages); pendingImageOrderRef.current = { imageIds, nextImages };
    try { const ordered = await runOperation(`image-order-${imageIds.join('-')}`, () => reorderProductImages(slug, imageIds)); setImages(ordered); pendingImageOrderRef.current = null; }
    catch (requestError) { setImageError(requestError.payload?.detail || requestError.message); }
  };
  const adjustStock = async event => {
    event.preventDefault();
    if (inventoryBusy || !inventory.variantId || !inventory.quantity || !inventory.reason) return;
    setInventoryBusy(true); setInventoryMessage(null);
    try {
      const result = await adjustProductInventory(slug, { variant_id: Number(inventory.variantId), quantity_change: Number(inventory.quantity), reason: inventory.reason, note: inventory.note });
      setVariants(items => items.map(item => item.id === result.variant.id ? { ...item, stock_quantity: result.variant.stock_quantity } : item));
      setInventory({ ...inventory, quantity: '', note: '' });
      setInventoryMessage(`Recorded ${result.adjustment.quantity_change > 0 ? 'increase' : 'decrease'}: ${result.adjustment.quantity_before} → ${result.adjustment.quantity_after}.`);
    } catch (requestError) { setInventoryMessage(requestError.payload?.detail || requestError.message); }
    finally { setInventoryBusy(false); }
  };
  if (error) return <section className="workspace-page"><ErrorState onRetry={load} /></section>;
  if (!form || !product) return <section className="workspace-page"><Loading /></section>;
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Catalog / Edit product</span><h1>Edit Product</h1><p className="page-description">Update merchandising details without changing product identity or audited stock.</p></div><div className="form-actions"><button type="button" className="secondary-button" onClick={leave}>Cancel</button><button type="submit" form="product-edit-form" className="primary-button" disabled={saving}>{saving ? 'Saving changes…' : 'Save changes'}</button></div></div>
    {errors.form && <div className="form-error" role="alert">{errorText(errors.form)}</div>}
    {errors.code === 'stale_product' && <div className="form-error" role="alert">Another update was saved first. Your local edits are preserved. <button type="button" className="secondary-button" onClick={load}>Reload latest</button></div>}
    {imageError && <div className="form-error" role="alert">{imageError}</div>}
    {Object.keys(operationLedger).length > 0 && <div className="form-help" role="status">{Object.entries(operationLedger).filter(([, operation]) => operation.status === 'failed').map(([key, operation]) => <span key={key} className="field-error">{key}: {operation.error}</span>)}{pendingImageOrderRef.current && <button type="button" className="secondary-button" onClick={() => reorderImages(pendingImageOrderRef.current.imageIds, pendingImageOrderRef.current.nextImages)}>Retry image order</button>}</div>}
    <form id="product-edit-form" className="product-create-form" onSubmit={save} noValidate>
      <div className="product-create-grid">
        <div className="admin-panel form-panel"><h2>General information</h2><label>Product name<input value={form.name} onChange={e => update('name', e.target.value)} />{errors.name && <small className="field-error">{errorText(errors.name)}</small>}</label><label>SKU<input value={product.sku} readOnly /></label><label>Slug<input value={product.slug} readOnly /></label><label>Category<select value={form.category} onChange={e => update('category', e.target.value)}>{(categories?.results || []).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select>{errors.category && <small className="field-error">{errorText(errors.category)}</small>}</label><label>Description<textarea rows="6" value={form.description} onChange={e => update('description', e.target.value)} />{errors.description && <small className="field-error">{errorText(errors.description)}</small>}</label></div>
        <div className="admin-panel form-panel"><h2>Pricing</h2><label>Selling price<input type="number" min="0" step="0.01" value={form.price} onChange={e => update('price', e.target.value)} />{errors.price && <small className="field-error">{errorText(errors.price)}</small>}</label><label>Compare-at price<input type="number" min="0" step="0.01" value={form.compare_at_price} onChange={e => update('compare_at_price', e.target.value)} />{errors.compare_at_price && <small className="field-error">{errorText(errors.compare_at_price)}</small>}</label><p className="form-help">Compare-at price must be greater than or equal to selling price.</p><label className="checkbox-field"><input type="checkbox" checked={form.is_active} onChange={e => update('is_active', e.target.checked)} /> Published in storefront</label></div>
      </div>
      <div className="admin-panel form-panel"><h2>Merchandising</h2><div className="product-create-grid"><label>Fabric<input value={form.fabric} onChange={e => update('fabric', e.target.value)} /></label><label>Color<input value={form.color} onChange={e => update('color', e.target.value)} /></label><label>Dimensions<input value={form.dimensions} onChange={e => update('dimensions', e.target.value)} /></label><label>Tag<input value={form.tag} onChange={e => update('tag', e.target.value)} /></label></div><label>Care<textarea rows="3" value={form.care} onChange={e => update('care', e.target.value)} /></label><label>Highlights<textarea rows="3" value={form.highlights.join('\n')} onChange={e => update('highlights', e.target.value.split('\n').filter(Boolean))} /></label><div className="checkbox-field"><label><input type="checkbox" checked={form.is_featured} onChange={e => update('is_featured', e.target.checked)} /> Featured</label><label><input type="checkbox" checked={form.is_new} onChange={e => update('is_new', e.target.checked)} /> New</label><label><input type="checkbox" checked={form.is_bestseller} onChange={e => update('is_bestseller', e.target.checked)} /> Bestseller</label></div></div>
      <div className="admin-panel form-panel"><div className="form-panel-heading"><div><h2>Variants</h2><p className="form-help">Stock is read-only here. Use Inventory to record stock changes.</p></div><button type="button" className="secondary-button" onClick={() => setVariants(items => [...items, { clientKey: crypto.randomUUID(), name: '', sku: '', stock_quantity: 0, low_stock_threshold: 5, is_active: true }])}>Add variant</button></div>{variants.map((variant, index) => <div className="variant-row" key={variant.id || variant.clientKey || index}><label>Name<input value={variant.name} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, name: e.target.value } : item))} /></label><label>Variant SKU<input value={variant.sku} readOnly={Boolean(variant.id)} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, sku: e.target.value } : item))} /></label><label>Stock<input type="number" min="0" step="1" value={variant.stock_quantity} readOnly={Boolean(variant.id)} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, stock_quantity: e.target.value } : item))} /></label><label>Low-stock threshold<input type="number" min="0" value={variant.low_stock_threshold} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, low_stock_threshold: e.target.value } : item))} /></label><label className="checkbox-field"><input type="checkbox" checked={variant.is_active} onChange={e => setVariants(items => items.map((item, i) => i === index ? { ...item, is_active: e.target.checked } : item))} /> Active</label></div>)}</div>
      <div className="admin-panel form-panel"><h2>Product images</h2><label>Upload additional images<input type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={chooseImages} /></label><div className="image-preview-grid">{images.map((image, index) => <div key={image.id} className="image-preview-item"><img src={image.src} alt={image.alt_text || product.name} /><label>Alt text<input value={image.alt_text || ''} onChange={e => setImages(items => items.map(item => item.id === image.id ? { ...item, alt_text: e.target.value } : item))} /></label><span>{image.is_primary ? 'Primary image' : `Image ${index + 1}`}</span><button type="button" className="secondary-button" onClick={async () => { if (!window.confirm('Delete this image?')) return; await deleteImage(image); }}>Delete</button><button type="button" className="secondary-button" disabled={image.is_primary} onClick={async () => { try { const next = await setProductImagePrimary(slug, image.id); setImages(next); } catch (requestError) { setImageError(requestError.payload?.detail || requestError.message); } }}>Make primary</button><button type="button" className="secondary-button" disabled={index === 0} onClick={async () => { const next = [...images]; [next[index - 1], next[index]] = [next[index], next[index - 1]]; await reorderImages(next.map(item => item.id), next); }}>Move up</button><button type="button" className="secondary-button" disabled={index === images.length - 1} onClick={async () => { const next = [...images]; [next[index], next[index + 1]] = [next[index + 1], next[index]]; await reorderImages(next.map(item => item.id), next); }}>Move down</button></div>)}{newImages.map((file, index) => <img key={`${file.name}-${file.lastModified}`} src={previewUrls.current[index]} alt={file.name} />)}</div><p className="form-help">JPEG, PNG or WebP, maximum 5 MB per file. Existing images are preserved until explicitly deleted.</p></div>
      <div className="admin-panel form-panel"><h2>Inventory adjustment</h2><p className="form-help">Stock changes are audited separately from product metadata.</p><div onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); adjustStock(event); } }}><label>Variant<select value={inventory.variantId} onChange={e => setInventory(state => ({ ...state, variantId: e.target.value }))}><option value="">Select variant</option>{variants.map(item => <option key={item.id || item.clientKey} value={item.id}>{item.name} · {item.stock_quantity} units</option>)}</select></label><label>Quantity change<input type="number" step="1" value={inventory.quantity} onChange={e => setInventory(state => ({ ...state, quantity: e.target.value }))} /></label><label>Reason<select value={inventory.reason} onChange={e => setInventory(state => ({ ...state, reason: e.target.value }))}><option value="restock">Restock</option><option value="correction">Manual correction</option><option value="damaged">Damaged</option><option value="returned">Returned</option><option value="other">Other</option></select></label><label>Note<input value={inventory.note} onChange={e => setInventory(state => ({ ...state, note: e.target.value }))} /></label><button type="button" className="primary-button" disabled={inventoryBusy} onClick={adjustStock}>{inventoryBusy ? 'Recording…' : 'Record adjustment'}</button>{inventoryMessage && <p role="status" className="form-help">{inventoryMessage}</p>}</div></div>
      <div className="form-actions"><button type="button" className="secondary-button" onClick={leave}>Cancel</button><button type="submit" className="primary-button" disabled={saving}>{saving ? 'Saving changes…' : 'Save changes'}</button></div>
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

function MediaPreviewDialog({ image, onClose, onDelete, deleting }) {
  const dialogRef = useDialogFocus(Boolean(image), onClose);
  if (!image) return null;
  return <div className="dialog-layer" role="presentation" onClick={onClose}>
    <section ref={dialogRef} className="command-dialog media-dialog" role="dialog" aria-modal="true" aria-labelledby="media-preview-title" onClick={event => event.stopPropagation()}>
      <button className="icon-button dialog-close" aria-label="Close media preview" onClick={onClose}><X size={18} /></button>
      <span className="admin-overline">Media preview</span>
      <h2 id="media-preview-title">{image.productName}</h2>
      <div className="media-dialog-image"><img src={image.src} alt={image.alt_text || image.productName} /></div>
      <dl className="detail-list media-metadata"><div><dt>Product</dt><dd>{image.productName}</dd></div><div><dt>Alt text</dt><dd>{image.alt_text || 'Not provided'}</dd></div><div><dt>Position</dt><dd>{image.is_primary ? 'Primary image' : `Image ${image.sort_order + 1}`}</dd></div><div><dt>File URL</dt><dd className="media-url">{image.src}</dd></div></dl>
      <div className="form-actions"><button type="button" className="secondary-button" onClick={onClose}>Close</button><button type="button" className="danger-button" disabled={deleting} onClick={() => onDelete(image)}>{deleting ? 'Deleting…' : 'Delete image'}</button></div>
    </section>
  </div>;
}

function MediaLibraryPage() {
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');
  const [preview, setPreview] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [message, setMessage] = useState('');

  const load = useCallback(async (value = '') => {
    setError(null); setMessage('');
    try {
      const params = new URLSearchParams({ page_size: '100' });
      if (value.trim()) params.set('search', value.trim());
      const productsPayload = await getMediaProducts(`?${params}`);
      const products = productsPayload.results || [];
      const details = await Promise.all(products.map(product => getProductForEdit(product.slug)));
      const media = details.flatMap(product => (product.images || []).map(image => ({ ...image, productName: product.name, productSlug: product.slug, productSku: product.sku })));
      setPayload({ media, productCount: products.length });
    } catch (requestError) { setError(requestError); }
  }, []);

  useEffect(() => { load(''); }, [load]);

  const deleteImage = async image => {
    if (deleting || !window.confirm(`Delete this image from ${image.productName}? This cannot be undone.`)) return;
    setDeleting(true); setMessage('');
    try {
      await deleteProductImage(image.productSlug, image.id);
      setPayload(current => ({ ...current, media: current.media.filter(item => !(item.id === image.id && item.productSlug === image.productSlug)) }));
      setPreview(null); setMessage('Image deleted.');
    } catch (requestError) { setMessage(requestError.payload?.detail || requestError.message); }
    finally { setDeleting(false); }
  };

  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Catalog / Assets</span><h1>Media Library</h1><p className="page-description">Browse product imagery, inspect metadata, and remove assets that are no longer needed.</p></div></div>
    <div className="admin-panel product-toolbar media-toolbar"><label>Search product media<input value={search} placeholder="Product name, SKU or category" onChange={event => setSearch(event.target.value)} onKeyDown={event => event.key === 'Enter' && load(search)} /></label><button type="button" className="secondary-button" onClick={() => { setSearch(''); load(''); }}>Clear</button><button type="button" className="primary-button" onClick={() => load(search)}>Search media</button></div>
    {message && <p className={message.includes('deleted') ? 'success-note' : 'form-error'} role="status">{message}</p>}
    {error ? <ErrorState onRetry={() => load()} /> : !payload ? <Loading /> : !payload.media.length ? <div className="admin-panel table-empty"><Image size={24} /><h2>No media found</h2><p>Products with images will appear here. Try another product search.</p></div> : <div className="media-library-grid">{payload.media.map(image => <article className="admin-panel media-card" key={`${image.productSlug}-${image.id}`}><button type="button" className="media-card-preview" onClick={() => setPreview(image)}><img src={image.src} alt={image.alt_text || `${image.productName} product image`} /><span>Preview</span></button><div className="media-card-meta"><strong>{image.productName}</strong><small>{image.productSku || 'No SKU'} · {image.is_primary ? 'Primary' : `Image ${image.sort_order + 1}`}</small><small>{image.alt_text || 'No alt text'}</small></div><button type="button" className="secondary-button media-delete" onClick={() => deleteImage(image)}>Delete</button></article>)}</div>}
    {preview && <MediaPreviewDialog image={preview} onClose={() => setPreview(null)} onDelete={deleteImage} deleting={deleting} />}
  </section>;
}

function CategoriesPage({ categoryId = null }) {
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');
  const [active, setActive] = useState('');
  const [editing, setEditing] = useState(null);
  const [editorOpen, setEditorOpen] = useState(Boolean(categoryId));
  const [form, setForm] = useState({ name: '', slug: '', description: '', image_url: '', is_active: true, sort_order: 0, image: null });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [dirty, setDirty] = useState(false);

  const load = () => {
    setError(null);
    const params = new URLSearchParams({ page_size: '100' });
    if (search.trim()) params.set('search', search.trim());
    if (active) params.set('active', active);
    getCategories(`?${params}`).then(setPayload).catch(setError);
  };
  useEffect(load, [active]);
  const [routeNotFound, setRouteNotFound] = useState(false);
  useEffect(() => {
    if (!categoryId || !payload?.results || routeNotFound) return;
    const category = payload.results.find(item => String(item.id) === String(categoryId));
    if (category) { setRouteNotFound(false); openForm(category); }
    else getCategories(`?page_size=100`).then(next => {
      setPayload(next);
      const found = next.results?.find(item => String(item.id) === String(categoryId));
      if (found) { setRouteNotFound(false); openForm(found); }
      else { setRouteNotFound(true); setEditorOpen(false); }
    }).catch(setError);
  }, [categoryId, payload?.results]);
  useEffect(() => {
    const beforeUnload = (event) => { if (dirty) { event.preventDefault(); event.returnValue = ''; } };
    const beforePopState = (event) => {
      if (dirty && !window.confirm('Discard unsaved category changes?')) {
        event.stopImmediatePropagation();
        window.history.forward();
      } else if (dirty) {
        setDirty(false);
      }
    };
    const beforeRoute = (event) => {
      if (dirty && !window.confirm('Discard unsaved category changes?')) event.preventDefault();
    };
    window.addEventListener('beforeunload', beforeUnload);
    window.addEventListener('popstate', beforePopState, true);
    window.addEventListener('admin-before-route', beforeRoute);
    return () => {
      window.removeEventListener('beforeunload', beforeUnload);
      window.removeEventListener('popstate', beforePopState, true);
      window.removeEventListener('admin-before-route', beforeRoute);
    };
  }, [dirty]);
  const openForm = (category = null) => {
    setEditing(category);
    setEditorOpen(true);
    setForm(category ? { name: category.name, slug: category.slug, description: category.description || '', image_url: category.image_url || '', is_active: category.is_active, sort_order: category.sort_order || 0, image: null } : { name: '', slug: '', description: '', image_url: '', is_active: true, sort_order: 0, image: null });
    setFormError('');
  };
  const updateForm = (key, value) => { setForm(current => ({ ...current, [key]: value })); setDirty(true); };
  const save = async (event) => {
    event.preventDefault();
    setSaving(true); setFormError('');
    const body = new FormData();
    Object.entries(form).forEach(([key, value]) => { if (key !== 'image' && value !== null) body.append(key, value); });
    if (form.image) body.append('image', form.image);
    try { if (editing) await updateCategory(editing.id, body); else await createCategory(body); setEditing(null); setEditorOpen(false); setDirty(false); load(); }
    catch (requestError) { setFormError(requestError.payload ? Object.values(requestError.payload).flat().join(' ') : requestError.message); }
    finally { setSaving(false); }
  };
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Catalog structure</span><h1>Categories</h1><p className="page-description">Maintain the storefront taxonomy without changing product ownership or IDs.</p></div><button type="button" className="primary-button" onClick={() => openForm()}>Add category</button></div>
    <div className="admin-panel product-toolbar"><label>Search categories<input value={search} placeholder="Name, slug or description" onChange={e => setSearch(e.target.value)} onKeyDown={e => e.key === 'Enter' && load()} /></label><label>Status<select value={active} onChange={e => setActive(e.target.value)}><option value="">All statuses</option><option value="true">Active</option><option value="false">Inactive</option></select></label><button type="button" className="secondary-button" onClick={() => { setSearch(''); setActive(''); setTimeout(load, 0); }}>Clear</button></div>
    {routeNotFound ? <div className="admin-panel table-empty" role="alert"><FolderTree size={24} /><h2>Category not found</h2><p>This category may have been removed or you may not have permission to view it.</p><button type="button" className="secondary-button" onClick={() => navigate('/categories')}>Back to categories</button></div> : error ? <ErrorState onRetry={load} /> : !payload ? <Loading /> : (<div className="admin-panel table-panel"><div className="table-scroll"><table className="workspace-table"><thead><tr><th>Category</th><th>Slug</th><th>Products</th><th>Status</th><th>Action</th></tr></thead><tbody>{(payload.results || []).map(row => <tr key={row.id}><td><div className="product-cell">{row.image_src ? <img src={row.image_src} alt="" /> : <span className="table-image-placeholder"><FolderTree size={16} /></span>}<span><strong>{row.name}</strong><small>{row.description || 'No description'}</small></span></div></td><td>{row.slug}</td><td>{row.product_count ?? 0}</td><td>{row.is_active ? 'Active' : 'Inactive'}</td><td><button type="button" className="secondary-button" onClick={() => { navigate(`/categories/${row.id}`); openForm(row); }}>Edit</button></td></tr>)}</tbody></table></div>{!payload.results?.length && <div className="table-empty"><FolderTree size={24} /><h2>No categories found</h2><p>Create a category or adjust the search and status filter.</p></div>}</div>)}
    {editorOpen ? <div className="admin-panel form-panel" aria-label="Category editor"><div className="form-panel-heading"><div><h2>{editing ? 'Edit category' : 'New category'}</h2><p className="form-help">Product relationships remain intact when a category is renamed.</p></div><button type="button" className="secondary-button" onClick={() => { if (!dirty || window.confirm('Discard unsaved category changes?')) { setEditing(null); setEditorOpen(false); setDirty(false); } }}>Cancel</button></div><form onSubmit={save}><div className="product-create-grid"><label>Name<input required value={form.name} onChange={e => updateForm('name', e.target.value)} /></label><label>Slug<input required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" value={form.slug} onChange={e => updateForm('slug', e.target.value)} /></label><label>Sort order<input type="number" min="0" step="1" value={form.sort_order} onChange={e => updateForm('sort_order', e.target.value)} /></label><label>Image URL<input type="url" value={form.image_url} onChange={e => updateForm('image_url', e.target.value)} /></label></div><label>Description<textarea rows="4" value={form.description} onChange={e => updateForm('description', e.target.value)} /></label><label>Replace image<input type="file" accept="image/jpeg,image/png,image/webp" onChange={e => updateForm('image', e.target.files?.[0] || null)} /></label><label className="checkbox-field"><input type="checkbox" checked={form.is_active} onChange={e => updateForm('is_active', e.target.checked)} /> Active in storefront</label>{formError && <p className="form-error" role="alert">{formError}</p>}<button type="submit" className="primary-button" disabled={saving}>{saving ? 'Saving…' : 'Save category'}</button></form></div> : null}
  </section>;
}

function statusLabel(value) { return String(value || '').replaceAll('_', ' ').replace(/\b\w/g, char => char.toUpperCase()); }

function useDialogFocus(open, onClose) {
  const dialogRef = useRef(null);
  const triggerRef = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!open) return undefined;
    triggerRef.current = document.activeElement;
    const dialog = dialogRef.current;
    const focusable = () => [...(dialog?.querySelectorAll('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])') || [])].filter(item => !item.disabled);
    focusable()[0]?.focus();
    const onKeyDown = event => {
      if (event.key === 'Escape') { event.preventDefault(); closeRef.current(); return; }
      if (event.key !== 'Tab') return;
      const items = focusable(); if (!items.length) return;
      const index = items.indexOf(document.activeElement);
      if (event.shiftKey && index <= 0) { event.preventDefault(); items[items.length - 1].focus(); }
      else if (!event.shiftKey && index === items.length - 1) { event.preventDefault(); items[0].focus(); }
    };
    dialog?.addEventListener('keydown', onKeyDown);
    return () => { dialog?.removeEventListener('keydown', onKeyDown); triggerRef.current?.focus?.(); };
  }, [open]);
  return dialogRef;
}

function Pager({ payload, page, setPage }) {
  return <div className="pagination-controls"><span>{payload.count || 0} records</span><button className="secondary-button" disabled={!payload.previous} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button className="secondary-button" disabled={!payload.next} onClick={() => setPage(page + 1)}>Next</button></div>;
}

function OrderDetailDialog({ selected, detailLoading, transition, setTransition, message, busy, changeStatus, close }) {
  const dialogRef = useDialogFocus(Boolean(selected), close);
  return <div className="dialog-layer" role="presentation" onClick={close}><section ref={dialogRef} className="command-dialog order-detail-dialog" role="dialog" aria-modal="true" aria-label="Order detail" onClick={e => e.stopPropagation()}><button className="icon-button dialog-close" aria-label="Close order details" onClick={close}><X size={18} /></button><span className="admin-overline">Order detail</span><h2>{selected.order_number}</h2><dl className="detail-list"><div><dt>Customer</dt><dd>{selected.full_name} · {selected.email}</dd></div><div><dt>Total</dt><dd>{formatMoney(selected.total)}</dd></div><div><dt>Payment</dt><dd>{statusLabel(selected.payment_status)}</dd></div><div><dt>Status</dt><dd>{statusLabel(selected.status)}</dd></div><div><dt>Delivery Address</dt><dd>{selected.address_line1 ? <>{selected.full_name}<br />{selected.address_line1}{selected.address_line2 ? `, ${selected.address_line2}` : ''}<br />{selected.city}, {selected.state} {selected.pincode}<br />Phone: {selected.phone}</> : 'No address provided.'}</dd></div><div><dt>Items</dt><dd>{detailLoading ? 'Loading order detail…' : selected.items?.length ? <ul className="detail-items">{selected.items.map(item => <li key={item.id}>{item.product_name} · {item.variant_name} × {item.quantity}</li>)}</ul> : 'No line items.'}</dd></div></dl><label>Move to<select value={transition} onChange={e => setTransition(e.target.value)}><option value="">Select status</option>{['processing','shipped','delivered','cancelled'].map(value => <option key={value} value={value}>{statusLabel(value)}</option>)}</select></label>{message && <p className={message.includes('success') ? 'success-note' : 'form-error'} role="status">{message}</p>}<button className="primary-button" disabled={!transition || busy} onClick={changeStatus}>{busy ? 'Saving…' : 'Confirm status change'}</button></section></div>;
}

function OrdersPage() {
  const [payload, setPayload] = useState(null); const [error, setError] = useState(null); const [search, setSearch] = useState(''); const [status, setStatus] = useState(''); const [demo, setDemo] = useState(''); const [page, setPage] = useState(1); const [selected, setSelected] = useState(null); const [detailLoading, setDetailLoading] = useState(false); const [transition, setTransition] = useState(''); const [busy, setBusy] = useState(false); const [message, setMessage] = useState('');
  const openOrder = async (row) => { setSelected(row); setTransition(''); setMessage(''); setDetailLoading(true); try { setSelected(await getOrder(row.order_number)); } catch (requestError) { setMessage(requestError.message); } finally { setDetailLoading(false); } };
  const load = (overrides = {}) => { setError(null); const params = new URLSearchParams({ page: String(overrides.page ?? page), page_size: '25' }); const values = { search: overrides.search ?? search, status: overrides.status ?? status, demo: overrides.demo ?? demo }; Object.entries(values).forEach(([key, value]) => value && params.set(key, value)); getOrders(`?${params}`).then(setPayload).catch(setError); };
  useEffect(load, [page, status, demo]);
  const changeStatus = async () => { if (!selected || !transition || !window.confirm(`Change ${selected.order_number} to ${statusLabel(transition)}?`)) return; setBusy(true); setMessage(''); try { const updated = await transitionOrder(selected.order_number, transition, '', selected.status); setSelected(updated); setMessage('Status changed successfully.'); load(); } catch (requestError) { if (requestError.status === 409) { setMessage('Order state has changed. Loading current status…'); try { setSelected(await getOrder(selected.order_number)); } catch (e) { setMessage(e.message); } } else { setMessage(requestError.message); } } finally { setBusy(false); } };
  return <section className="workspace-page"><div className="page-heading"><div><span className="admin-overline">Commerce operations</span><h1>Orders</h1><p className="page-description">Search orders, inspect payment state, and record operational status changes.</p></div></div><div className="admin-panel product-toolbar"><label>Search orders<input value={search} placeholder="Order number, customer or email" onChange={e => setSearch(e.target.value)} onKeyDown={e => e.key === 'Enter' && (setPage(1), load({ page: 1 }))} /></label><label>Status<select value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}><option value="">All statuses</option>{['pending_payment','placed','processing','shipped','delivered','cancelled','expired'].map(value => <option key={value} value={value}>{statusLabel(value)}</option>)}</select></label><label>Demo data<select value={demo} onChange={e => { setDemo(e.target.value); setPage(1); }}><option value="">All orders</option><option value="false">Genuine only</option><option value="true">Demo only</option></select></label><button className="secondary-button" onClick={() => { setSearch(''); setStatus(''); setDemo(''); setPage(1); load({ search: '', status: '', demo: '', page: 1 }); }}>Clear</button></div>{error ? <ErrorState onRetry={load} /> : !payload ? <Loading /> : <div className="admin-panel table-panel"><div className="table-scroll"><table className="workspace-table"><thead><tr><th>Order</th><th>Customer</th><th>Total</th><th>Payment</th><th>Status</th><th>Created</th></tr></thead><tbody>{(payload.results || []).map(row => <tr key={row.id} tabIndex="0" onClick={() => openOrder(row)} onKeyDown={e => e.key === 'Enter' && openOrder(row)}><td><strong>{row.order_number}</strong>{row.is_demo_order && <small className="demo-label">Demo</small>}</td><td>{row.full_name}<small className="table-subtext">{row.email}</small></td><td>{formatMoney(row.total)}</td><td><span className={`status-pill payment-${row.payment_status}`}>{statusLabel(row.payment_status)}</span></td><td><span className={`status-pill status-${row.status}`}>{statusLabel(row.status)}</span></td><td>{new Date(row.created_at).toLocaleString('en-IN')}</td></tr>)}</tbody></table></div>{!payload.results?.length && <div className="table-empty"><ShoppingCart size={24} /><h2>No orders found</h2><p>Adjust the search or filters.</p></div>}<Pager payload={payload} page={page} setPage={setPage} /></div>}{selected && <OrderDetailDialog selected={selected} detailLoading={detailLoading} transition={transition} setTransition={setTransition} message={message} busy={busy} changeStatus={changeStatus} close={() => setSelected(null)} />}</section>;
}

function InventoryPage() {
  const [payload, setPayload] = useState(null); const [history, setHistory] = useState(null); const [error, setError] = useState(null); const [search, setSearch] = useState(''); const [status, setStatus] = useState(''); const [page, setPage] = useState(1); const [adjusting, setAdjusting] = useState(null); const [form, setForm] = useState({ quantity_change: '', reason: 'restock', note: '' }); const [saving, setSaving] = useState(false); const [message, setMessage] = useState('');
  const load = (overrides = {}) => { setError(null); const params = new URLSearchParams({ page: String(overrides.page ?? page), page_size: '25' }); const q = overrides.search ?? search; const s = overrides.status ?? status; if (q.trim()) params.set('search', q.trim()); if (s) params.set('status', s); getInventory(`?${params}`).then(setPayload).catch(setError); getInventoryHistory('?page_size=10').then(setHistory).catch(historyError => setMessage(historyError.message)); };
  useEffect(load, [page, status]);
  const submit = async e => { e.preventDefault(); const quantity = Number(form.quantity_change); if (!Number.isInteger(quantity) || quantity === 0) { setMessage('Enter a non-zero whole number.'); return; } setSaving(true); setMessage(''); try { await adjustProductInventory(adjusting.product_slug || adjusting.slug, { variant_id: adjusting.id, ...form, quantity_change: quantity }); setMessage('Inventory adjustment recorded successfully.'); setAdjusting(null); setForm({ quantity_change: '', reason: 'restock', note: '' }); load(); } catch (requestError) { setMessage(requestError.message); } finally { setSaving(false); } };
  return <section className="workspace-page"><div className="page-heading"><div><span className="admin-overline">Stock control</span><h1>Inventory</h1><p className="page-description">Review variant availability and record audited stock adjustments.</p></div></div><div className="admin-panel product-toolbar"><label>Search inventory<input value={search} placeholder="Product, variant or SKU" onChange={e => setSearch(e.target.value)} onKeyDown={e => e.key === 'Enter' && (setPage(1), load({ page: 1 }))} /></label><label>Status<select value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}><option value="">All statuses</option><option value="out_of_stock">Out of stock</option><option value="low_stock">Low stock</option><option value="in_stock">In stock</option></select></label><button className="secondary-button" onClick={() => { setSearch(''); setStatus(''); setPage(1); load({ search: '', status: '', page: 1 }); }}>Clear</button></div>{error ? <ErrorState onRetry={load} /> : !payload ? <Loading /> : <><div className="admin-panel table-panel"><div className="table-scroll"><table className="workspace-table"><thead><tr><th>Product</th><th>Variant</th><th>SKU</th><th>Units</th><th>Status</th><th>Action</th></tr></thead><tbody>{(payload.results || []).map(row => <tr key={row.id}><td><button className="table-link" onClick={() => navigate(`/products/${row.product_slug || row.product_sku}`)}>{row.product_name}</button><small className="table-subtext">{row.product_sku}</small></td><td>{row.name}</td><td>{row.sku}</td><td>{row.stock_quantity}</td><td><span className="status-pill">{statusLabel(row.stock_status)}</span></td><td><button className="secondary-button" onClick={() => { setAdjusting(row); setMessage(''); }}>Adjust</button></td></tr>)}</tbody></table></div>{!payload.results?.length && <div className="table-empty"><Boxes size={24} /><h2>No inventory records found</h2><p>Adjust the search or stock status filter.</p></div>}<Pager payload={payload} page={page} setPage={setPage} /></div><div className="admin-panel inventory-history"><div className="panel-header"><div><h2 className="panel-title">Recent adjustment history</h2><p className="panel-subtitle">Audited inventory events from the owner API.</p></div></div>{history?.results?.length ? history.results.map(item => <div className="history-row" key={item.id}><strong>{item.product} · {item.variant_name}</strong><span>{item.quantity_change > 0 ? '+' : ''}{item.quantity_change} · {item.reason}</span><small>{new Date(item.created_at).toLocaleString('en-IN')}</small></div>) : <p className="panel-empty-state">No inventory adjustments found.</p>}</div></>}{adjusting && <div className="dialog-layer" role="presentation" onClick={() => setAdjusting(null)}><section className="command-dialog" role="dialog" aria-modal="true" aria-labelledby="adjust-title" onClick={e => e.stopPropagation()}><button className="icon-button dialog-close" aria-label="Close adjustment dialog" onClick={() => setAdjusting(null)}><X size={18} /></button><span className="admin-overline">Inventory adjustment</span><h2 id="adjust-title">{adjusting.product_name} · {adjusting.name}</h2><form onSubmit={submit}><label>Quantity change<input type="number" step="1" value={form.quantity_change} onChange={e => setForm({ ...form, quantity_change: e.target.value })} required /></label><label>Reason<select value={form.reason} onChange={e => setForm({ ...form, reason: e.target.value })}><option value="restock">Restock</option><option value="correction">Correction</option><option value="damaged">Damaged</option><option value="returned">Returned</option><option value="other">Other</option></select></label><label>Note<input value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} /></label>{message && <p className="form-error" role="alert">{message}</p>}<button className="primary-button" disabled={saving}>{saving ? 'Recording…' : 'Record adjustment'}</button></form></section></div>}</section>;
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

function NotificationPanel({ data, loading, error, onClose, onRead, onReadAll, onRetry }) {
  const close = useCallback(onClose, [onClose]);
  const dialogRef = useDialogFocus(true, close);
  return <div className="notification-popover" ref={dialogRef} role="dialog" aria-modal="true" aria-label="Notifications"><div className="panel-header"><h2 className="panel-title">Notifications</h2><button className="panel-link" onClick={onReadAll}>Mark all read</button></div>{loading ? <Loading /> : error ? <ErrorState onRetry={onRetry} /> : !data?.notifications?.length ? <p className="panel-empty-state">No notifications right now.</p> : data.notifications.map(item => <button className={`notification-row ${item.is_read ? '' : 'unread'}`} key={item.id} onClick={() => onRead(item)}><strong>{item.title}</strong><span>{item.message}</span><small>{new Date(item.created_at).toLocaleString('en-IN')}</small></button>)}<button className="secondary-button" onClick={onClose}>Close</button></div>;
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
  const [notifications, setNotifications] = useState(null); const [notificationOpen, setNotificationOpen] = useState(false); const [notificationLoading, setNotificationLoading] = useState(false); const [notificationError, setNotificationError] = useState(null);
  const loadNotifications = () => { setNotificationLoading(true); setNotificationError(null); getNotifications().then(setNotifications).catch(setNotificationError).finally(() => setNotificationLoading(false)); };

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

  useEffect(() => { if (session) loadNotifications(); }, [session]);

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
  } else if (path.startsWith('/products/') && path.endsWith('/edit')) {
    content = <EditProductPage slug={path.slice('/products/'.length, -'/edit'.length)} />;
  } else if (path.startsWith('/products/')) {
    content = <ProductDetail slug={path.slice('/products/'.length)} onBack={() => navigate('/products')} />;
  } else if (path === '/categories') {
    content = <CategoriesPage />;
  } else if (/^\/categories\/\d+$/.test(path)) {
    content = <CategoriesPage categoryId={path.split('/')[2]} />;
  } else if (path === '/orders') {
    content = <OrdersPage />;
  } else if (path === '/inventory') {
    content = <InventoryPage />;
  } else if (path === '/media') {
    content = <MediaLibraryPage />;
  } else if (path === '/payments') {
    content = <PaymentsPage />;
  } else if (/^\/admin\/payments\/payment\/\d+\/change\b/.test(path) || /^\/payments\/\d+$/.test(path)) {
    const id = path.match(/\d+/)?.[0];
    content = <PaymentsPage initialSelectedId={id ? Number(id) : null} />;
  } else if (path === '/analytics') {
    content = <AnalyticsPage />;
  } else if (path === '/marketing') {
    content = <MarketingPage />;
  } else if (path === '/settings') {
    content = <SettingsPage />;
  } else if (path === '/customers') {
    content = <CustomerListPage getCustomers={getCustomers} onOpen={(id) => navigate(`/customers/${id}`)} />;
  } else if (/^\/customers\/[^/]+$/.test(path)) {
    content = <CustomerDetailPage id={path.split('/')[2]} getCustomer={getCustomer} onBack={() => navigate('/customers')} />;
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
          notifications={notifications}
          onNotification={() => { setNotificationOpen(value => !value); if (!notifications) loadNotifications(); }}
        />
        <main className="admin-content">{content}</main>
      </div>
      <SearchDialog open={search} close={() => setSearch(false)} />
      {notificationOpen && <NotificationPanel data={notifications} loading={notificationLoading} error={notificationError} onClose={() => setNotificationOpen(false)} onRead={async item => { try { if (!item.is_read) await markNotificationRead(item.id); setNotificationOpen(false); if (item.link) navigate(item.link); loadNotifications(); } catch (requestError) { setNotificationError(requestError); } }} onReadAll={async () => { try { await markAllNotificationsRead(); loadNotifications(); } catch (requestError) { setNotificationError(requestError); } }} onRetry={loadNotifications} />}
    </div>
  );
}

export default AdminApp;
