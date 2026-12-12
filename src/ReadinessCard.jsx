import React from 'react';

const statuses = {
  not_assessed: ['Not assessed', 'purple', 'Set a task to Urgent priority to assess readiness.'],
  in_progress: ['In progress', 'blue', 'Some critical tasks are still pending.'],
  ready: ['Ready', 'green', 'All critical tasks are complete and no urgent issues are open.'],
  needs_attention: ['Needs attention', 'orange'],
};

export function ReadinessCard({ readiness }) {
  if (!readiness) return null;

  const [label, tone, defaultReason] = statuses[readiness.status];
  const blockedBy = [
    readiness.critical_overdue > 0 && 'overdue critical tasks',
    readiness.urgent_open_issues > 0 && 'open urgent issues',
  ].filter(Boolean);
  const reason = defaultReason ?? ('Review ' + blockedBy.join(' and ') + '.');
  const percent = readiness.critical_progress_percent;
  const metrics = [
    ['Critical completion', percent === null ? 'Unavailable' : percent + '%'],
    ['Completed', readiness.critical_completed],
    ['Pending', readiness.critical_pending],
    ['Overdue', readiness.critical_overdue],
    ['Open urgent issues', readiness.urgent_open_issues],
  ];

  return <section className="panel info-panel readiness-card" aria-labelledby="readiness-title">
    <header className="readiness-heading">
      <h2 id="readiness-title">{readiness.scope === 'event' ? 'Event readiness' : 'Team readiness'}</h2>
      <span className={'status-pill ' + tone}>{label}</span>
    </header>
    <p>{reason}</p>
    <h3>Critical tasks · Urgent priority</h3>
    <dl className="readiness-metrics">
      {metrics.map(([name, value]) => <div key={name}>
        <dt>{name}</dt><dd>{value}</dd>
      </div>)}
    </dl>
    <p className="readiness-note">
      Readiness reflects designated critical tasks and urgent issues. It is not a guarantee of overall event success.
    </p>
  </section>;
}
