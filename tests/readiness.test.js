import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { transformWithEsbuild } from 'vite';

const file = new URL('../src/ReadinessCard.jsx', import.meta.url);
const source = (await readFile(file, 'utf8')).replace("'react'", JSON.stringify(import.meta.resolve('react')));
const { code } = await transformWithEsbuild(source, file.pathname, { loader: 'jsx', jsx: 'transform' });
const { ReadinessCard } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));

const baseline = {
  scope: 'event', status: 'not_assessed', critical_total: 0, critical_completed: 0,
  critical_pending: 0, critical_overdue: 0, urgent_open_issues: 0, critical_progress_percent: null,
};
const render = readiness => renderToStaticMarkup(React.createElement(ReadinessCard, { readiness }));

test('older dashboard payloads omit the card', () => {
  assert.equal(render(undefined), '');
});

test('unassessed event displays no percentage and explains critical designation', () => {
  const html = render(baseline);
  assert.match(html, /Event readiness/);
  assert.match(html, /Not assessed/);
  assert.match(html, /Critical tasks · Urgent priority/);
  assert.match(html, /<dt>Critical completion<\/dt><dd>Unavailable<\/dd>/);
  assert.doesNotMatch(html, /\d%/);
});

test('attention without designated tasks shows only the applicable reason', () => {
  const html = render({ ...baseline, scope: 'team', status: 'needs_attention', urgent_open_issues: 2 });
  assert.match(html, /Team readiness/);
  assert.match(html, /Needs attention/);
  assert.match(html, /Review open urgent issues\./);
  assert.match(html, /<dt>Open urgent issues<\/dt><dd>2<\/dd>/);
  assert.doesNotMatch(html, /\d%/);
});

test('in-progress card separates the critical counts and percentage', () => {
  const html = render({ ...baseline, status: 'in_progress', critical_total: 3,
    critical_completed: 1, critical_pending: 2, critical_progress_percent: 33 });
  assert.match(html, /In progress/);
  assert.match(html, /<dt>Critical completion<\/dt><dd>33%<\/dd>/);
  assert.match(html, /<dt>Completed<\/dt><dd>1<\/dd>/);
  assert.match(html, /<dt>Pending<\/dt><dd>2<\/dd>/);
});

test('ready status retains the limited scope explanation', () => {
  const html = render({ ...baseline, status: 'ready', critical_total: 1,
    critical_completed: 1, critical_progress_percent: 100 });
  assert.match(html, /class="status-pill green">Ready</);
  assert.match(html, /100%/);
  assert.match(html, /not a guarantee of overall event success/);
});
