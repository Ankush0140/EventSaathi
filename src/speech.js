import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

export const languages = {
  hinglish: { label: 'Hinglish', recognition: 'hi-IN', voice: 'en-IN' },
  en: { label: 'English', recognition: 'en-IN', voice: 'en-IN' },
  hi: { label: 'Hindi', recognition: 'hi-IN', voice: 'hi-IN' },
};

const errors = {
  'not-allowed': 'Microphone access was denied. Allow it in browser settings or type below.',
  'service-not-allowed': 'The browser blocked speech recognition. You can still type below.',
  'audio-capture': 'No microphone was found. Connect one or type below.',
  'network': 'The browser speech service is unavailable. You can still type below.',
  'language-not-supported': 'This speech language is unavailable. Choose another language or type below.',
};

export function bindRecognition(recognizer, {
  onStart, onPartial, onEnd, onError, onRaw, onRecognitionError, onRelease,
}) {
  const finals = new Map();
  const alternateSegments = new Map();
  let displayed = '';
  let ended = false;

  function finish(text, alternatives = []) {
    if (ended) return;
    ended = true;
    onEnd(text, alternatives);
  }

  recognizer.onstart = () => { if (!ended) onStart(); };
  recognizer.onresult = (event) => {
    if (ended) return;
    const interim = new Map();
    onRaw?.(Array.from(event.results, result => result[0]?.transcript || '').join(' | '));
    Array.from(event.results).forEach((result, index) => {
      const text = result[0]?.transcript?.trim();
      if (!text) return;
      if (result.isFinal) {
        finals.set(index, text);
        alternateSegments.set(index, Array.from(result).slice(1, 3)
          .map(alternative => alternative?.transcript?.trim()).filter(Boolean));
      } else if (!finals.has(index)) interim.set(index, text);
    });
    const text = joinSegments(new Map([...finals, ...interim]));
    if (text !== displayed) {
      displayed = text;
      onPartial(text);
    }
  };
  recognizer.onerror = ({ error, message }) => {
    if (ended) return;
    onRecognitionError?.(error, message || '');
    if (error === 'no-speech') {
      finish('');
      return;
    }
    if (error !== 'aborted') onError(errors[error] || 'Speech recognition stopped. Try again or type below.');
    finish(null);
  };
  recognizer.onnomatch = () => {
    if (ended) return;
    onRecognitionError?.('no-match', 'The browser found no matching transcript.');
    finish('');
  };
  recognizer.onend = () => {
    if (!ended) {
      const primary = joinSegments(finals);
      const alternatives = new Set();
      for (const [index, candidates] of alternateSegments) {
        for (const text of candidates) {
          const alternate = joinSegments(new Map(finals).set(index, text));
          if (alternate !== primary) alternatives.add(alternate);
        }
      }
      finish(primary, [...alternatives].slice(0, 2));
    }
    onRelease?.();
  };
}

function joinSegments(segments) {
  return [...segments].sort(([left], [right]) => left - right).map(([, text]) => text).join(' ');
}

// Own the native instance until the browser actually releases it.
export function createRecognitionController(Recognition, callbacks, timers = globalThis) {
  let active = null;

  function arm(run, seconds, expired) {
    timers.clearTimeout(run.timer);
    run.timer = timers.setTimeout(() => {
      if (active === run) expired();
    }, seconds * 1000);
  }

  function release(run) {
    if (active !== run) return;
    active = null;
    timers.clearTimeout(run.timer);
    const { recognizer } = run;
    recognizer.onstart = recognizer.onresult = recognizer.onerror = recognizer.onend = recognizer.onnomatch = null;
    callbacks.onPhase('idle');
    if (run.emptyOnRelease) callbacks.onEnd('');
    else if (!run.discard) callbacks.onEnd(run.text, run.alternatives);
  }

  function report(error, message, locale) {
    callbacks.onDiagnostic({ error, browserMessage: message, instanceLocale: locale });
  }

  function abort(run) {
    run.discard = true;
    callbacks.onPhase('stopping');
    arm(run, 2, () => release(run));
    try {
      run.recognizer.abort();
    } catch {
      release(run);
    }
  }

  function start(locale) {
    if (active) return false;
    callbacks.onDiagnostic({
      requestedLocale: locale, instanceLocale: '', activeLocale: '', raw: '', final: '',
      error: '', browserMessage: '',
    });
    callbacks.onPartial('');
    let recognizer;
    try {
      recognizer = new Recognition();
      recognizer.lang = locale;
      recognizer.interimResults = true;
      recognizer.continuous = false;
      try {
        if ('maxAlternatives' in recognizer) recognizer.maxAlternatives = 3;
      } catch {
        // Some engines do not allow changing this optional setting.
      }
      callbacks.onDiagnostic({ instanceLocale: recognizer.lang });
    } catch (error) {
      report(error.name, error.message, '');
      callbacks.onError('Could not configure the microphone. Try again or type below.');
      return false;
    }
    const run = { recognizer, text: null, discard: false };
    active = run;
    bindRecognition(recognizer, {
      onStart: () => {
        if (active !== run || run.discard) return;
        callbacks.onDiagnostic({ activeLocale: recognizer.lang });
        callbacks.onPhase('listening');
        arm(run, 18, () => {
          report('listening-timeout', 'Listening time elapsed.', recognizer.lang);
          stop();
        });
      },
      onPartial: text => { if (active === run && !run.discard) callbacks.onPartial(text); },
      onRaw: raw => { if (active === run && !run.discard) callbacks.onDiagnostic({ raw }); },
      onRecognitionError: (error, message) => {
        if (active !== run || run.discard) return;
        report(error, message, recognizer.lang);
        callbacks.onPhase('stopping');
        arm(run, 2, () => {
          if (error === 'no-speech' || error === 'no-match') run.emptyOnRelease = true;
          else callbacks.onError('The browser did not release the microphone. Please try again.');
          abort(run);
        });
      },
      onError: message => { if (active === run && !run.discard) callbacks.onError(message); },
      onEnd: (text, alternatives) => {
        if (active !== run || run.discard) return;
        run.text = text;
        run.alternatives = alternatives;
        callbacks.onDiagnostic({ final: text || '' });
      },
      onRelease: () => release(run),
    });
    callbacks.onPhase('starting');
    arm(run, 12, () => {
      report('start-timeout', 'No browser start event was received.', recognizer.lang);
      callbacks.onError('The microphone did not start. Try again or type below.');
      abort(run);
    });
    try {
      recognizer.start();
      return true;
    } catch (error) {
      report(error.name, error.message, recognizer.lang);
      callbacks.onError('Could not start the microphone. Try again or type below.');
      release(run);
      return false;
    }
  }

  function stop() {
    if (!active || active.discard) return;
    const run = active;
    callbacks.onPhase('stopping');
    arm(run, 3, () => {
      report('end-timeout', 'No browser end event was received.', run.recognizer.lang);
      callbacks.onError('The microphone did not finish. Try again or type below.');
      abort(run);
    });
    try {
      run.recognizer.stop();
    } catch (error) {
      report(error.name, error.message, run.recognizer.lang);
      callbacks.onError('Could not stop the microphone cleanly. Please try again.');
      abort(run);
    }
  }

  return {
    start, stop,
    abort() { if (active && !active.discard) abort(active); },
    dispose() {
      if (!active) return;
      const run = active;
      abort(run);
      release(run);
    },
    get busy() { return Boolean(active); },
  };
}

export function bindReadback(utterance, onComplete, onError) {
  let finished = false;
  function finish(error) {
    if (finished) return;
    finished = true;
    if (error) onError();
    onComplete();
  }
  utterance.onend = () => finish(false);
  utterance.onerror = () => finish(true);
  return finish;
}

export function useSpeech({ language, locale, onPartial, onFinal, onEmpty, onError, onDiagnostic }) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const supported = Boolean(Recognition && window.isSecureContext);
  const [phase, setPhase] = useState('idle');
  const speaking = useRef(false);
  const generation = useRef(0);
  const speechTimer = useRef(null);
  const callbacks = useRef(null);
  callbacks.current = { onPartial, onFinal, onEmpty, onError, onDiagnostic };

  const controller = useMemo(() => createRecognitionController(Recognition, {
    onPhase: setPhase,
    onPartial: text => callbacks.current.onPartial(text),
    onError: message => callbacks.current.onError(message),
    onDiagnostic: details => callbacks.current.onDiagnostic?.(details),
    onEnd: (text, alternatives) => {
      if (text) callbacks.current.onFinal(text, alternatives);
      else {
        callbacks.current.onPartial('');
        if (text === '') callbacks.current.onEmpty();
      }
    },
  }, window), [Recognition]);

  const silence = useCallback(() => {
    generation.current += 1;
    window.clearTimeout(speechTimer.current);
    speaking.current = false;
    window.speechSynthesis?.cancel();
    setPhase(previous => previous === 'speaking' ? 'idle' : previous);
  }, []);

  const start = useCallback(() => {
    if (speaking.current || controller.busy) return;
    if (!supported) {
      callbacks.current.onDiagnostic?.({ requestedLocale: locale, error: 'recognition-unavailable' });
      callbacks.current.onError('Speech recognition is unavailable here. Try Chrome on localhost or type below.');
      return;
    }
    callbacks.current.onError('');
    controller.start(locale);
  }, [controller, locale, supported]);

  function reset() {
    controller.abort();
    silence();
  }

  function speak(message, onEnd) {
    const engine = window.speechSynthesis;
    const unavailable = () => callbacks.current.onError('Spoken readback is unavailable. The assistant reply is written below.');
    if (controller.busy) return;
    silence();
    if (!engine || !window.SpeechSynthesisUtterance) {
      unavailable();
      onEnd?.();
      return;
    }
    const run = generation.current;
    const utterance = new window.SpeechSynthesisUtterance(message);
    utterance.lang = languages[language].voice;
    utterance.rate = 0.96;
    const voices = engine.getVoices();
    const match = voices.find(voice => voice.lang.toLowerCase() === utterance.lang.toLowerCase())
      || voices.find(voice => voice.lang.split('-')[0] === utterance.lang.split('-')[0]);
    if (match) utterance.voice = match;
    const finish = bindReadback(
      utterance,
      () => {
        if (run !== generation.current) return;
        window.clearTimeout(speechTimer.current);
        speaking.current = false;
        setPhase('idle');
        onEnd?.();
      },
      () => { if (run === generation.current) unavailable(); },
    );
    speaking.current = true;
    setPhase('speaking');
    speechTimer.current = window.setTimeout(() => {
      engine.cancel();
      finish(true);
    }, Math.max(9000, message.length * 115));
    try {
      engine.speak(utterance);
    } catch {
      finish(true);
    }
  }

  useEffect(() => () => {
    controller.dispose();
    silence();
  }, [controller, silence]);

  return { supported, phase, start, stop: controller.stop, speak, silence, reset };
}