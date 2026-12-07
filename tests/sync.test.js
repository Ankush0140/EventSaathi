import assert from 'node:assert/strict';
import test from 'node:test';
import { dashboardRequest } from '../src/api.js';
import { createDashboardSync, isOverdue, myTasks } from '../src/sync.js';

const deferred = () => Promise.withResolvers();

test('polls coalesce and a post-mutation refresh discards a stale response', async () => {
  const calls = [];
  const snapshots = [];
  const sync = createDashboardSync({
    load: (tag, signal) => {
      const current = deferred();
      calls.push({ tag, signal, ...current });
      return current.promise;
    },
    onSnapshot: result => snapshots.push(result), onState: () => {},
  });
  const result = sync.refresh();
  assert.equal(sync.refresh(), result);
  assert.equal(calls.length, 1);
  assert.equal(sync.refresh(true), result);
  assert.equal(calls[0].signal.aborted, true);
  calls[0].resolve({ tag: 'old', snapshot: 'stale' });
  await Promise.resolve();
  assert.equal(calls.length, 2);
  assert.equal(calls[1].tag, undefined);
  calls[1].resolve({ tag: 'new', snapshot: 'fresh' });
  await result;
  assert.deepEqual(snapshots, ['fresh']);
  const poll = sync.refresh();
  assert.equal(calls[2].tag, 'new');
  calls[2].resolve({ tag: 'new' });
  await poll;
  assert.deepEqual(snapshots, ['fresh']);
});

test('authorization loss clears retained dashboard data and unmount aborts work', async () => {
  const visible = [];
  let request;
  const sync = createDashboardSync({
    load: (_, signal) => {
      request = { ...deferred(), signal };
      return request.promise;
    },
    onSnapshot: snapshot => visible.push(snapshot), onState: () => {},
  });
  const lost = sync.refresh();
  request.reject(Object.assign(new Error('Event denied'), { status: 404 }));
  await lost;
  assert.deepEqual(visible, [null]);
  const pending = sync.refresh();
  sync.stop();
  assert.equal(request.signal.aborted, true);
  request.resolve({ snapshot: 'old event' });
  await pending;
  assert.deepEqual(visible, [null]);
});

test('dashboard conditional fetch handles 304 before parsing JSON', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/events/2/dashboard');
    assert.equal(options.headers['If-None-Match'], '"abc"');
    return new Response(null, { status: 304 });
  });
  assert.deepEqual(await dashboardRequest(2, '"abc"'), { tag: '"abc"' });
});

test('personal task view includes team work and overdue respects the IST offset', () => {
  assert.deepEqual(myTasks([{ assignee_user_id: 1 }, { assignee_user_id: 2 }, { assignee_user_id: null }], 1)
    .map(task => task.assignee_user_id), [1, null]);
  const due = { status: 'in_progress', due_at: '2026-12-07T00:30:00+05:30' };
  assert.equal(isOverdue(due, Date.parse('2026-12-06T19:00:00Z')), false);
  assert.equal(isOverdue(due, Date.parse('2026-12-06T19:01:00Z')), true);
  assert.equal(isOverdue({ ...due, status: 'completed' }), false);
});
