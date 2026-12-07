import assert from 'node:assert/strict';
import test from 'node:test';
import { eventRequest, jsonOptions } from '../src/api.js';

test('voice requests retain the exact confirmation token and event-specific path', async (t) => {
  const turn = { text: 'haan', language: 'hinglish', confirmation_id: 'proposal-token' };
  const signal = new AbortController().signal;
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    assert.equal(path, '/api/events/17/conversation');
    assert.equal(options.headers['X-CSRF-Token'], 'browser-csrf');
    assert.equal(options.signal, signal);
    assert.deepEqual(JSON.parse(options.body), turn);
    return new Response(JSON.stringify({ kind: 'created' }), { status: 200 });
  });
  assert.equal((await eventRequest(17, 'conversation', {
    method: 'POST', csrfToken: 'browser-csrf', body: turn, signal,
  })).kind, 'created');
});

test('expired authenticated requests notify the session gate, forbidden actions leave it signed in', async (t) => {
  let status = 401;
  let expired = 0;
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ detail: 'Request denied' }), { status }));
  const options = { onExpired: () => { expired += 1; } };
  await assert.rejects(eventRequest(17, 'dashboard', options), { status: 401 });
  status = 403;
  await assert.rejects(eventRequest(17, 'dashboard', options), { status: 403 });
  assert.equal(expired, 1);
});

test('logout sends a CSRF header without serializing an empty payload', () => {
  const request = jsonOptions('POST', undefined, 'browser-csrf');
  assert.equal(request.method, 'POST');
  assert.equal(request.body, undefined);
  assert.deepEqual(request.headers, { 'X-CSRF-Token': 'browser-csrf' });
});
