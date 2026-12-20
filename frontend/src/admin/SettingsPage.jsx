import React, { useEffect, useState } from 'react';
import { getSettings, updateSettings } from './services/adminApi';

const DEFAULT_SETTINGS = { store_name: '', support_email: '', currency: 'INR', timezone: 'Asia/Kolkata', storefront_enabled: true };

function normalise(payload) {
  const value = payload?.settings || payload?.data || payload || {};
  return { ...DEFAULT_SETTINGS, ...value };
}

export default function SettingsPage() {
  const [values, setValues] = useState(DEFAULT_SETTINGS);
  const [state, setState] = useState('loading');
  const [error, setError] = useState('');
  const [fieldError, setFieldError] = useState('');
  const [saved, setSaved] = useState(false);

  async function load() {
    setState('loading'); setError('');
    try { setValues(normalise(await getSettings())); setState('ready'); }
    catch (err) { setError(err.message || 'Settings could not be loaded.'); setState('error'); }
  }
  useEffect(() => { load(); }, []);

  function change(event) {
    const { name, value, type, checked } = event.target;
    setValues(current => ({ ...current, [name]: type === 'checkbox' ? checked : value }));
    setFieldError(''); setSaved(false);
  }

  async function submit(event) {
    event.preventDefault(); setFieldError(''); setSaved(false);
    if (!values.store_name.trim()) { setFieldError('Store name is required.'); return; }
    if (values.support_email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.support_email)) { setFieldError('Enter a valid support email address.'); return; }
    setState('saving');
    try { setValues(normalise(await updateSettings(values))); setState('ready'); setSaved(true); }
    catch (err) { setFieldError(err.message || 'Settings could not be saved. No changes were applied.'); setState('ready'); }
  }

  if (state === 'loading') return <section className="workspace-page"><div className="page-heading"><div><span className="admin-overline">Configuration</span><h1>Settings</h1></div></div><p className="workspace-loading" role="status">Loading settings…</p></section>;
  if (state === 'error') return <section className="workspace-page"><div className="page-heading"><div><span className="admin-overline">Configuration</span><h1>Settings</h1></div></div><div className="form-error" role="alert">{error}<button className="secondary-button" onClick={load}>Retry</button></div></section>;

  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">Configuration</span><h1>Settings</h1><p className="page-description">Manage public storefront preferences. Payment credentials and deployment secrets are never editable here.</p><p>Runtime and payment configuration remains deployment-managed.</p><p role="note">No controls are shown for secrets or deployment configuration.</p><p>Secrets, database credentials and Razorpay configuration are never exposed.</p></div><span className="read-only">Owner only · Read only</span></div>
    <form className="admin-panel form-panel settings-form" onSubmit={submit} noValidate>
      <div className="form-panel-heading"><div><h2>Storefront preferences</h2><p className="form-help">These values are shared with the customer-facing store.</p></div></div>
      {fieldError && <p className="form-error" role="alert">{fieldError}</p>}
      {saved && <p className="form-success" role="status">Settings saved.</p>}
      <label htmlFor="store-name">Store name<input id="store-name" name="store_name" value={values.store_name} onChange={change} maxLength={120} required /></label>
      <label htmlFor="support-email">Support email<input id="support-email" name="support_email" type="email" value={values.support_email} onChange={change} maxLength={254} /></label>
      <div className="settings-grid"><label htmlFor="currency">Currency<select id="currency" name="currency" value={values.currency} onChange={change}><option value="INR">INR — Indian rupee</option><option value="USD">USD — US dollar</option><option value="EUR">EUR — Euro</option></select></label><label htmlFor="timezone">Timezone<input id="timezone" name="timezone" value={values.timezone} onChange={change} maxLength={64} /></label></div>
      <label className="checkbox-field" htmlFor="storefront-enabled"><input id="storefront-enabled" name="storefront_enabled" type="checkbox" checked={Boolean(values.storefront_enabled)} onChange={change} /> Storefront is open to customers</label>
      <div className="form-actions"><span className="form-help">Changes affect future storefront requests.</span><button className="primary-button" type="submit" disabled={state === 'saving'}>{state === 'saving' ? 'Saving…' : 'Save settings'}</button></div>
    </form>
  </section>;
}
