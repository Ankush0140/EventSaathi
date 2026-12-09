import assert from 'node:assert/strict';
import test from 'node:test';
import { draftAfterReply, taskProposalIsStale } from '../src/proposals.js';

test('completed and cancelled proposals clear their controls and a later read cannot restore them', () => {
  const draft = { ready: true, task_id: 3, confirmation_id: 'proposal' };
  const cleared = draftAfterReply(draft, { kind: 'completed', draft: null });
  assert.equal(cleared, null);
  assert.equal(draftAfterReply(draft, { kind: 'cancelled', draft: null }), null);
  assert.equal(draftAfterReply(cleared, { kind: 'result', draft }), null);
  assert.equal(draftAfterReply(draft, { kind: 'result', draft: null }), draft);
});

test('background task snapshots can invalidate stale proposals without replacing unrelated drafts', () => {
  const draft = { task_id: 3, original: { version: 5 } };
  assert.equal(taskProposalIsStale(draft, [{ id: 3, version: 6 }], true), true);
  assert.equal(taskProposalIsStale(draft, [], true), true);
  assert.equal(taskProposalIsStale(draft, [{ id: 3, version: 4 }], true), false);
  assert.equal(taskProposalIsStale({ operation: 'create' }, [], true), false);
  assert.equal(taskProposalIsStale(draft, [{ id: 3, version: 5 }], false), true);
});


test('assistant examples respect writable manager, member and archived contexts', async () => {
  const { assistantGuidance } = await import('../src/assistantGuidance.js');
  for (const language of ['en', 'hi', 'hinglish']) {
    const manager = assistantGuidance(language, true, true);
    const member = assistantGuidance(language, false, true);
    const archived = assistantGuidance(language, true, false);
    assert.notEqual(member.example, manager.example);
    assert.match(member.example, /complete|कम्प्लीट/i);
    assert.doesNotMatch(member.example, /assign|सौंप/i);
    assert.doesNotMatch(archived.example, /assign|सौंप|complete|कम्प्लीट/i);
    assert.deepEqual(archived, assistantGuidance(language, false, false));
  }
});
