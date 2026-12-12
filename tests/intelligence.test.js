import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { transformWithEsbuild } from 'vite';
import { assistantGuidance } from '../src/assistantGuidance.js';

const file = new URL('../src/AssistantMessage.jsx', import.meta.url);
const source = (await readFile(file, 'utf8')).replace("'react'", JSON.stringify(import.meta.resolve('react')));
const { code } = await transformWithEsbuild(source, file.pathname, { loader: 'jsx', jsx: 'transform' });
const { AssistantMessage } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const render = item => renderToStaticMarkup(React.createElement(AssistantMessage, { item }));

test('intelligence lists keep every localized row on screen', () => {
  const html = render({ kind: 'result', intent: 'operational_risks', message: 'टीम का दायरा\nOverdue agenda\nUrgent lighting issue' });
  assert.match(html, /<strong>टीम का दायरा<\/strong>/);
  assert.match(html, /<ul[^>]+><li>Overdue agenda<\/li><li>Urgent lighting issue<\/li><\/ul>/);
});

test('readiness, empty lists, and mutation replies render without inappropriate list semantics', () => {
  const readiness = render({ kind: 'result', intent: 'readiness', message: 'Needs attention\n1 pending' });
  assert.match(readiness, /<strong>Needs attention<\/strong><div>1 pending<\/div>/);
  assert.doesNotMatch(readiness, /<ul/);
  assert.doesNotMatch(render({ kind: 'result', intent: 'critical_pending', message: 'No pending critical tasks.' }), /<ul/);
  assert.match(render({ kind: 'confirm', message: 'Review task\nPlease confirm' }), /class="bubble confirm"/);
});

test('readiness examples are localized while the normal role example stays available', () => {
  for (const [language, phrase] of Object.entries({ en: 'Is the event ready?', hi: 'क्या इवेंट तैयार है?', hinglish: 'Event ready hai kya?' })) {
    const guidance = assistantGuidance(language, false, true);
    assert.equal(guidance.intelligenceExamples[0], phrase);
    assert.equal(guidance.intelligenceExamples.length, 3);
    assert.match(guidance.example, /complete|कम्प्लीट/i);
  }
});
