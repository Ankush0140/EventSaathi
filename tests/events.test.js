import assert from 'node:assert/strict';
import test from 'node:test';
import { progressPercent, visibleEvents } from '../src/events.js';

const events = [
  { id: 1, name: 'Goa Wedding', venue: 'Grand Hall', city: 'Goa', category: 'wedding', status: 'active' },
  { id: 2, name: 'पुरस्कार', venue: 'Bay Hotel', city: 'Goa', category: 'corporate', status: 'archived' },
];

test('event search matches multiple words and is case insensitive', () => {
  assert.deepEqual(visibleEvents(events, '  GOA   grand ', '').map(event => event.id), [1]);
  assert.deepEqual(visibleEvents(events, 'पुरस्कार', '').map(event => event.id), [2]);
});

test('status filter combines with search without changing the source list', () => {
  assert.deepEqual(visibleEvents(events, 'Goa', 'archived').map(event => event.id), [2]);
  assert.deepEqual(visibleEvents(events, 'Grand', 'archived'), []);
  assert.equal(visibleEvents(events, '', '').length, 2);
});

test('task progress handles empty and partially complete events', () => {
  assert.equal(progressPercent({ task_count: 0, completed_count: 0 }), 0);
  assert.equal(progressPercent({ task_count: 3, completed_count: 2 }), 67);
  assert.equal(progressPercent({ task_count: 2, completed_count: 2 }), 100);
});
