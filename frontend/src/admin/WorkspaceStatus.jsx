import React from 'react';

const DEFINITIONS = {
  marketing: {
    eyebrow: 'Merchandising scope',
    title: 'Marketing',
    description: 'Review the supported merchandising signals already connected to the storefront.',
    supported: ['Featured, new and bestseller product flags', 'Product tags and compare-at pricing', 'UTM campaign capture in storefront page views'],
    deferred: ['Coupons and promotion rules are not modeled', 'Configurable banners, audiences and campaign performance are not available'],
  },
  settings: {
    eyebrow: 'Configuration boundary',
    title: 'Settings',
    description: 'Runtime and payment configuration remains deployment-managed; no unsafe editable settings are presented here.',
    supported: ['Owner account identity and session controls are managed by the existing owner API', 'Admin theme preference is stored locally in this browser'],
    deferred: ['No persisted store-settings model exists yet', 'Secrets, database credentials and Razorpay configuration are never exposed'],
  },
};

export function WorkspaceStatus({ kind }) {
  const copy = DEFINITIONS[kind] || DEFINITIONS.settings;
  return <section className="workspace-page">
    <div className="page-heading"><div><span className="admin-overline">{copy.eyebrow}</span><h1>{copy.title}</h1><p className="page-description">{copy.description}</p></div><span className="read-only">Read only</span></div>
    <div className="workspace-status-grid">
      <section className="admin-panel form-panel" aria-labelledby={`${kind}-supported`}><h2 id={`${kind}-supported`}>Supported today</h2><ul className="workspace-status-list">{copy.supported.map(item => <li key={item}>{item}</li>)}</ul></section>
      <section className="admin-panel form-panel" aria-labelledby={`${kind}-deferred`}><h2 id={`${kind}-deferred`}>Not available in this contract</h2><ul className="workspace-status-list">{copy.deferred.map(item => <li key={item}>{item}</li>)}</ul></section>
    </div>
    <p className="status-note" role="note">No controls are shown for behavior that has no authoritative backend implementation.</p>
  </section>;
}
