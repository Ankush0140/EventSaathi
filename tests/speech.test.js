import assert from 'node:assert/strict';
import test from 'node:test';
import { dateLabel, timeLabel } from '../src/api.js';
import { bindReadback, bindRecognition, languages } from '../src/speech.js';

function recognition(events) {
  const recognizer = {};
  bindRecognition(recognizer, {
    onStart: () => events.push('listening'),
    onPartial: text => events.push(['transcript', text]),
    onError: message => events.push(['error', message]),
    onEnd: text => events.push(['final', text]),
  });
  return recognizer;
}

function emitText(recognizer, transcript, isFinal) {
  recognizer.onresult({ results: [Object.assign([{ transcript }], { isFinal })] });
}

test('submits a finalized utterance only once when recognition ends', () => {
  const events = [];
  const recognizer = recognition(events);
  recognizer.onstart();
  emitText(recognizer, 'shaam ke', false);
  emitText(recognizer, 'shaam ke 5 baje', true);
  recognizer.onend();
  recognizer.onend();
  emitText(recognizer, 'yes', true);

  assert.deepEqual(events, [
    'listening', ['transcript', 'shaam ke'], ['transcript', 'shaam ke 5 baje'],
    ['final', 'shaam ke 5 baje'],
  ]);
});

test('does not deliver a cached confirmation after a recognition error', () => {
  const events = [];
  const recognizer = recognition(events);
  emitText(recognizer, 'yes', true);
  recognizer.onerror({ error: 'network' });
  recognizer.onend();

  assert.equal(events.filter(([kind]) => kind === 'error').length, 1);
  assert.deepEqual(events.at(-1), ['final', null]);
});

test('starts a follow-up once, after the spoken readback ends', () => {
  const utterance = {};
  let resumed = 0;
  bindReadback(utterance, () => { resumed += 1; }, () => assert.fail('unexpected error'));
  assert.equal(resumed, 0);
  utterance.onend();
  utterance.onend();
  assert.equal(resumed, 1);
});

test('reports interrupted speech and allows a voice reply', () => {
  const utterance = {};
  const events = [];
  bindReadback(utterance, () => events.push('listen'), () => events.push('show error'));
  utterance.onerror();
  utterance.onend();
  assert.deepEqual(events, ['show error', 'listen']);
});

test('deadlines and date-only schedule labels display in Kolkata time', () => {
  const date = '2026-06-01T20:00:00Z';
  assert.equal(dateLabel(date), dateLabel('2026-06-02'));
  assert.equal(timeLabel(date), timeLabel('2026-06-02T01:30:00+05:30'));
});


test('interim-only audio asks for a repeat and submits no transcript', () => {
  const events = [];
  const recognizer = recognition(events);
  emitText(recognizer, 'yes', false);
  recognizer.onend();

  assert.deepEqual(events, [['transcript', 'yes'], ['final', '']]);
});

test('a no-speech error discards a stale final and ignores subsequent browser events', () => {
  const events = [];
  const recognizer = recognition(events);
  emitText(recognizer, 'yes', true);
  recognizer.onerror({ error: 'no-speech' });
  recognizer.onend();
  emitText(recognizer, 'yes', true);

  assert.deepEqual(events, [['transcript', 'yes'], ['final', '']]);
});

test('repeated result events preserve final segments and emit the transcript only once', () => {
  const events = [];
  const recognizer = recognition(events);
  const segment = (transcript, isFinal) => Object.assign([{ transcript }], { isFinal });
  const first = segment('show', true);
  const second = segment('pending tasks', true);
  recognizer.onresult({ results: [first, segment('pending', false)] });
  recognizer.onresult({ results: [first, second] });
  recognizer.onresult({ results: [first, second] });
  recognizer.onend();

  assert.deepEqual(events, [
    ['transcript', 'show pending'],
    ['transcript', 'show pending tasks'],
    ['final', 'show pending tasks'],
  ]);
});


test('English uses en-IN and delivers a finalized English command intact', () => {
  assert.equal(languages.en.recognition, 'en-IN');
  assert.equal(languages.hi.recognition, 'hi-IN');
  assert.equal(languages.hinglish.recognition, 'hi-IN');

  const events = [];
  const recognizer = recognition(events);
  const command = 'Assign flower arrangement to the production team by 7 PM today.';
  emitText(recognizer, 'Assign flower arrangement', false);
  emitText(recognizer, command, true);
  recognizer.onend();
  assert.deepEqual(events.at(-1), ['final', command]);
});
