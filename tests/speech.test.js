import assert from 'node:assert/strict';
import test from 'node:test';
import { dateLabel, timeLabel } from '../src/api.js';
import { bindReadback, bindRecognition, createRecognitionController, languages } from '../src/speech.js';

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


function lifecycle() {
  const instances = [];
  const pending = new Map();
  const submitted = [];
  const alternatives = [];
  const errors = [];
  const diagnostics = {};
  let phase = 'idle';
  const Native = class {
    constructor() { this.maxAlternatives = 1; instances.push(this); }
    start() { this.localeAtStart = this.lang; }
    abort() { this.aborted = true; }
    stop() { this.stopped = true; }
  };
  const controller = createRecognitionController(Native, {
    onPhase: value => { phase = value; },
    onPartial() {},
    onError: message => errors.push(message),
    onDiagnostic: value => Object.assign(diagnostics, value),
    onEnd: (value, options) => { submitted.push(value); alternatives.push(options || []); },
  }, {
    setTimeout(callback) { const id = Symbol(); pending.set(id, callback); return id; },
    clearTimeout(id) { pending.delete(id); },
  });
  return {
    controller, instances, submitted, diagnostics, alternatives, errors,
    currentPhase: () => phase,
    expire() { const callback = [...pending.values()][0]; assert.ok(callback); callback(); },
  };
}

test('locale changes drain the old instance and ignore its late transcript callbacks', () => {
  const { controller, instances, submitted, diagnostics } = lifecycle();
  for (const locale of ['hi-IN', 'en-IN', 'en-US', 'en-GB', 'hi-IN']) {
    assert.equal(controller.start(locale), true);
    const instance = instances.at(-1);
    assert.equal(instance.localeAtStart, locale);
    instance.onstart();
    assert.equal(diagnostics.activeLocale, locale);
    const delayedResult = instance.onresult;
    const delayedEnd = instance.onend;
    controller.abort();
    assert.equal(instance.aborted, true);
    assert.equal(controller.start('en-IN'), false);
    instance.onend();
    delayedResult({ results: [Object.assign([{ transcript: 'yes' }], { isFinal: true })] });
    delayedEnd();
    assert.equal(instance.onresult, null);
  }
  assert.deepEqual(submitted, []);
});

test('an unsupported en-IN error keeps the microphone reserved until native end', () => {
  const { controller, instances, submitted, diagnostics, currentPhase } = lifecycle();
  controller.start('en-IN');
  const rejected = instances[0];
  rejected.onerror({ error: 'language-not-supported', message: 'Locale error from browser' });
  assert.equal(currentPhase(), 'stopping');
  assert.equal(controller.start('en-US'), false);
  assert.equal(diagnostics.instanceLocale, 'en-IN');
  assert.equal(diagnostics.activeLocale, '');
  assert.equal(diagnostics.error, 'language-not-supported');
  assert.equal(diagnostics.browserMessage, 'Locale error from browser');
  rejected.onend();

  controller.start('en-US');
  const fallback = instances[1];
  fallback.onstart();
  emitText(fallback, '  Assign flower arrangement  ', true);
  assert.equal(diagnostics.raw, '  Assign flower arrangement  ');
  assert.deepEqual(submitted, [null]);
  fallback.onend();
  assert.equal(diagnostics.final, 'Assign flower arrangement');
  assert.deepEqual(submitted, [null, 'Assign flower arrangement']);
});

test('a missing native start or stop event releases the microphone without submitting stale audio', () => {
  const { controller, instances, submitted, diagnostics, expire } = lifecycle();
  controller.start('en-IN');
  expire();
  assert.equal(diagnostics.error, 'start-timeout');
  assert.equal(instances[0].aborted, true);
  expire();
  assert.equal(controller.busy, false);

  controller.start('en-GB');
  const latest = instances[1];
  latest.onstart();
  emitText(latest, 'yes', true);
  controller.stop();
  assert.equal(latest.stopped, true);
  expire();
  assert.equal(diagnostics.error, 'end-timeout');
  expire();
  assert.equal(controller.busy, false);
  assert.deepEqual(submitted, []);
});


test('a started microphone has a listening limit and accepts a fresh later capture', () => {
  const { controller, instances, submitted, diagnostics, expire } = lifecycle();
  controller.start('hi-IN');
  instances[0].onstart();
  expire();
  assert.equal(diagnostics.error, 'listening-timeout');
  assert.equal(instances[0].stopped, true);
  instances[0].onend();
  assert.deepEqual(submitted, ['']);
  assert.equal(controller.start('en-IN'), true);
  instances[1].onstart();
  emitText(instances[1], 'Haan kar do', true);
  instances[1].onend();
  assert.deepEqual(submitted, ['', 'Haan kar do']);
});

test('no-speech without a native end recovers as empty exactly once', () => {
  const { controller, instances, submitted, expire } = lifecycle();
  controller.start('hi-IN');
  const stalled = instances[0];
  stalled.onstart();
  stalled.onerror({ error: 'no-speech' });
  expire();
  assert.equal(stalled.aborted, true);
  expire();
  assert.equal(controller.busy, false);
  assert.deepEqual(submitted, ['']);
});


test('browser alternatives remain review options and only the top final transcript is delivered', () => {
  const { controller, instances, submitted, alternatives } = lifecycle();
  assert.equal(controller.start('en-IN'), true);
  const recognizer = instances[0];
  assert.equal(recognizer.maxAlternatives, 3);
  recognizer.onstart();
  const result = Object.assign([
    { transcript: "I'll find flowers" }, { transcript: 'Assign flowers' }, { transcript: 'Assign flower setup' },
  ], { isFinal: true });
  recognizer.onresult({ results: [result] });
  recognizer.onend();
  assert.deepEqual(submitted, ["I'll find flowers"]);
  assert.deepEqual(alternatives, [['Assign flowers', 'Assign flower setup']]);
});

test('denied permission releases the microphone and blocks old transcripts when reopening', () => {
  const { controller, instances, submitted, alternatives, errors } = lifecycle();
  assert.equal(controller.start('hi-IN'), true);
  const previous = instances[0];
  previous.onstart();
  emitText(previous, 'हाँ', true);
  const delayedEnd = previous.onend;
  previous.onerror({ error: 'not-allowed' });
  assert.match(errors[0], /access was denied/);
  assert.equal(controller.start('en-IN'), false);
  previous.onend();
  assert.equal(controller.start('en-IN'), true);
  delayedEnd();
  const current = instances[1];
  current.onstart();
  emitText(current, 'Assign flowers', true);
  current.onend();
  assert.deepEqual(submitted, [null, 'Assign flowers']);
  assert.deepEqual(alternatives, [[], []]);
});
