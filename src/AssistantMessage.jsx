import React from 'react';

const listIntents = new Set(['critical_pending', 'operational_risks']);

export function AssistantMessage({ item }) {
  const [intro, ...lines] = item.message.split('\n');
  const isResult = item.kind === 'result';
  const list = isResult && listIntents.has(item.intent) && lines.length > 0;
  const readiness = isResult && item.intent === 'readiness' && lines.length > 0;
  return <div className={'bubble ' + (item.kind || '')}>
    {list || readiness ? <strong>{intro}</strong> : <div>{intro}</div>}
    {list
      ? <ul className="intelligence-results">{lines.map((line, index) => <li key={index}>{line}</li>)}</ul>
      : lines.map((line, index) => <div key={index}>{line}</div>)}
  </div>;
}
