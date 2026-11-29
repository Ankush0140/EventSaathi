import { useCallback, useEffect, useRef, useState } from 'react';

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

export function bindRecognition(recognizer, { onStart, onPartial, onEnd, onError }) {
  const finals = new Map();
  let displayed = '';
  let ended = false;

  function finish(text) {
    if (ended) return;
    ended = true;
    onEnd(text);
  }

  recognizer.onstart = () => { if (!ended) onStart(); };
  recognizer.onresult = (event) => {
    if (ended) return;
    const interim = new Map();
    Array.from(event.results).forEach((result, index) => {
      const text = result[0]?.transcript?.trim();
      if (!text) return;
      if (result.isFinal) finals.set(index, text);
      else if (!finals.has(index)) interim.set(index, text);
    });
    const text = joinSegments(new Map([...finals, ...interim]));
    if (text !== displayed) {
      displayed = text;
      onPartial(text);
    }
  };
  recognizer.onerror = ({ error }) => {
    if (ended) return;
    if (error === 'no-speech') {
      finish('');
      return;
    }
    if (error !== 'aborted') onError(errors[error] || 'Speech recognition stopped. Try again or type below.');
    finish(null);
  };
  recognizer.onend = () => finish(joinSegments(finals));
}

function joinSegments(segments) {
  return [...segments].sort(([left], [right]) => left - right).map(([, text]) => text).join(' ');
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

export function useSpeech({ language, onPartial, onFinal, onEmpty, onError }) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const supported = Boolean(Recognition && window.isSecureContext);
  const [phase, setPhase] = useState('idle');
  const input = useRef(null);
  const speaking = useRef(false);
  const generation = useRef(0);
  const speechTimer = useRef(null);
  const callbacks = useRef(null);
  callbacks.current = { onPartial, onFinal, onEmpty, onError };

  const abortInput = useCallback(() => {
    const recognizer = input.current;
    input.current = null;
    recognizer?.abort();
  }, []);

  const silence = useCallback(() => {
    generation.current += 1;
    window.clearTimeout(speechTimer.current);
    speaking.current = false;
    window.speechSynthesis?.cancel();
    setPhase(previous => previous === 'speaking' ? 'idle' : previous);
  }, []);

  const start = useCallback(() => {
    if (speaking.current || input.current) return;
    if (!supported) {
      callbacks.current.onError('Speech recognition is unavailable here. Try Chrome on localhost or type below.');
      return;
    }
    callbacks.current.onPartial('');
    callbacks.current.onError('');
    const recognizer = new Recognition();
    input.current = recognizer;
    recognizer.lang = languages[language].recognition;
    recognizer.interimResults = true;
    recognizer.continuous = false;
    bindRecognition(recognizer, {
      onStart: () => { if (input.current === recognizer) setPhase('listening'); },
      onPartial: text => { if (input.current === recognizer) callbacks.current.onPartial(text); },
      onError: message => { if (input.current === recognizer) callbacks.current.onError(message); },
      onEnd: text => {
        if (input.current !== recognizer) return;
        input.current = null;
        setPhase('idle');
        if (text) callbacks.current.onFinal(text);
        else {
          callbacks.current.onPartial('');
          if (text === '') callbacks.current.onEmpty();
        }
      },
    });

    try {
      setPhase('starting');
      recognizer.start();
    } catch {
      input.current = null;
      setPhase('idle');
      callbacks.current.onError('Could not start the microphone. Try again or type below.');
    }
  }, [Recognition, language, supported]);

  function stop() {
    if (input.current) {
      setPhase('stopping');
      input.current.stop();
    }
  }

  function speak(message, onEnd) {
    const engine = window.speechSynthesis;
    const unavailable = () => callbacks.current.onError('Spoken readback is unavailable. The assistant reply is written below.');
    if (input.current) {
      abortInput();
      setPhase('idle');
    }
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
    abortInput();
    silence();
  }, [abortInput, silence]);

  return { supported, phase, start, stop, speak, silence };
}