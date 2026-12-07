import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Mic, SendHorizontal, Sparkles, Square, Volume2, VolumeX, X } from 'lucide-react';
import { example } from './api';
import { languages, useSpeech } from './speech';

const voiceCopy = {
  en: {
    greeting: 'Ask for pending tasks, event progress or today’s schedule, or tell me what to assign.',
    repeat: 'I didn’t hear anything. Please repeat your command.',
    phase: { idle: 'Tap to speak', starting: 'Starting microphone…', listening: 'Listening…', stopping: 'Processing speech…', speaking: 'Speaking…', processing: 'Processing command…' },
  },
  hi: {
    greeting: 'बाकी काम, इवेंट की प्रगति या आज का कार्यक्रम पूछिए। आप कोई काम सौंप भी सकते हैं।',
    repeat: 'कुछ सुनाई नहीं दिया। कृपया अपना निर्देश फिर से बोलें।',
    phase: { idle: 'बोलने के लिए दबाएँ', starting: 'माइक चालू हो रहा है…', listening: 'सुन रहा हूँ…', stopping: 'आवाज़ समझ रहा हूँ…', speaking: 'जवाब दे रहा हूँ…', processing: 'निर्देश समझ रहा हूँ…' },
  },
  hinglish: {
    greeting: 'Pending tasks, event progress ya aaj ka schedule poochhiye, ya batayein kaunsa task assign karna hai.',
    repeat: 'Kuch sunai nahi diya. Please apni command phir se boliye.',
    phase: { idle: 'Tap to speak', starting: 'Mic start ho raha hai…', listening: 'Listening…', stopping: 'Speech process ho rahi hai…', speaking: 'Speaking…', processing: 'Command process ho rahi hai…' },
  },
};

const speechChoices = {
  hinglish: { mode: 'hinglish', locale: languages.hinglish.recognition, label: 'Hinglish' },
  hi: { mode: 'hi', locale: languages.hi.recognition, label: 'Hindi' },
  en: { mode: 'en', locale: languages.en.recognition, label: 'English (India)' },
  'en-US': { mode: 'en', locale: 'en-US', label: 'English (US)' },
  'en-GB': { mode: 'en', locale: 'en-GB', label: 'English (UK)' },
};

function VoiceDiagnostics({ locale, phase, capture, delivery }) {
  const entries = {
    'Selected locale': locale,
    'Instance locale': capture.instanceLocale,
    'Last started locale': capture.activeLocale,
    'Recognition phase': phase,
    'Raw browser transcript': capture.raw,
    'Last finished transcript': capture.final,
    'Recognition error': capture.error,
    'Browser error detail': capture.browserMessage,
    'Submission source': delivery.source,
    'Submitted text': delivery.submitted,
    'Backend status': delivery.backend,
    'Backend received': delivery.received,
    'Backend language mode': delivery.language,
    'Detected intent': delivery.intent,
  };
  return <details open className="notice block">
    <summary>Voice diagnostics</summary>
    <dl>{Object.entries(entries).map(([key, value]) => <div key={key} className="break-words">
      <dt className="font-semibold">{key}</dt><dd className="whitespace-pre-wrap">{value || '—'}</dd>
    </div>)}</dl>
  </details>;
}

export function Assistant({ onUpdate, taskAction, request: eventApi, onSwitch, voiceNotice, workspaceId }) {
  const [speechChoice, setSpeechChoice] = useState(voiceNotice?.speechChoice || 'hinglish');
  const { mode: language, locale } = speechChoices[speechChoice];
  const debugVoice = new URLSearchParams(window.location.search).get('voiceDebug') === '1';
  const [capture, setCapture] = useState({});
  const [delivery, setDelivery] = useState({});
  const [muted, setMuted] = useState(Boolean(voiceNotice?.muted));
  const [transcript, setTranscript] = useState('');
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState(null);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(null);
  const session = useRef(null);
  if (session.current === null) session.current = crypto.randomUUID();
  const locked = useRef(false);
  const mounted = useRef(false);
  const sender = useRef(null);
  const thread = useRef(null);
  const field = useRef(null);
  const panel = useRef(null);
  const handledAction = useRef(null);
  const copy = voiceCopy[language];

  const voice = useSpeech({
    language, locale,
    onDiagnostic: debugVoice ? details => setCapture(previous => ({ ...previous, ...details })) : undefined,
    onPartial: setTranscript,
    onFinal: text => submit(text, { fromVoice: true }),
    onEmpty: () => {
      setStatus(copy.repeat);
      setMessages(previous => [...previous, { role: 'assistant', message: copy.repeat }]);
      if (!muted) voice.speak(copy.repeat);
    },
    onError: setStatus,
  });
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      sender.current?.abort();
    };
  }, []);
  useEffect(() => {
    if (!voiceNotice) return;
    setMessages(previous => [...previous, { ...voiceNotice, role: 'assistant' }]);
    setDraft(null);
    if (!voiceNotice.muted) voice.speak(voiceNotice.spoken || voiceNotice.message);
  }, [voiceNotice]);
  const recording = ['starting', 'listening', 'stopping'].includes(voice.phase);
  const speaking = voice.phase === 'speaking';
  const inputDisabled = recording || speaking || busy || Boolean(retry);

  useEffect(() => {
    if (!taskAction || handledAction.current === taskAction || inputDisabled || locked.current) return;
    handledAction.current = taskAction;
    panel.current?.scrollIntoView({ block: 'nearest' });
    void submit(taskAction.text, { replace: true });
  }, [taskAction, inputDisabled]);

  useEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight;
  }, [messages, busy]);

  async function submit(value, { fromVoice = false, replace = false, resend = null } = {}) {
    const text = value.trim();
    if (!text || locked.current || (retry && !resend)) return;
    locked.current = true;
    const request = resend || {
      session_id: session.current, workspace_id: workspaceId, request_id: crypto.randomUUID(), language, text, replace, diagnostics: debugVoice,
      confirmation_id: draft?.confirmation_id,
    };
    voice.silence();
    if (debugVoice) setDelivery({ source: fromVoice ? 'Voice' : 'Text', submitted: text, backend: 'Sending' });
    setBusy(true);
    setStatus('');
    if (!resend) setMessages(previous => [...previous, { role: 'user', message: text }]);
    const controller = new AbortController();
    sender.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    let answer;
    try {
      answer = await eventApi('conversation', 'POST', request, controller.signal);
    } catch (error) {
      if (!mounted.current || error.status === 401) return;
      if (debugVoice) setDelivery(previous => ({ ...previous, backend: 'Request failed' }));
      if (error.status && error.status < 500) {
        setRetry(null);
        setDraft(null);
        setStatus(error.message);
      } else {
        setRetry({ request, fromVoice });
        setStatus('Could not verify the server response. Retry this message before sending another command.');
      }
      return;
    } finally {
      window.clearTimeout(timeout);
      sender.current = null;
      if (!answer?.switch_event_id || !onSwitch) {
        locked.current = false;
        if (mounted.current) setBusy(false);
      }
    }
    if (!mounted.current) return;

    if (debugVoice) setDelivery(previous => ({
      ...previous, backend: 'Response received', received: answer.diagnostics?.received_text,
      language: answer.diagnostics?.language, intent: answer.intent,
    }));
    setRetry(null);
    if (answer.switch_event_id && onSwitch) {
      try {
        await onSwitch(answer.switch_event_id, { ...answer, speechChoice, muted });
        return;
      } catch (error) {
        if (mounted.current) setStatus(error.message);
        return;
      } finally {
        locked.current = false;
        if (mounted.current) setBusy(false);
      }
    }
    if (!answer.keep_draft) setDraft(answer.draft);
    setMessages(previous => [...previous, { role: 'assistant', message: answer.message, spoken: answer.spoken, kind: answer.kind }]);
    if (['created', 'completed', 'edited', 'deleted', 'started', 'issue_reported'].includes(answer.kind)) onUpdate(answer.dashboard);
    const needsReply = ['confirm', 'clarify', 'unknown'].includes(answer.kind);
    const continueVoice = fromVoice && needsReply ? voice.start : undefined;
    if (muted) continueVoice?.();
    else voice.speak(answer.spoken || answer.message, continueVoice);
  }

  function changeSpeechChoice(choice) {
    if (choice === speechChoice || locked.current || retry) return;
    voice.reset();
    session.current = crypto.randomUUID();
    setDraft(null);
    setTranscript('');
    setStatus('');
    setMessages([]);
    setCapture({});
    setDelivery({});
    setSpeechChoice(choice);
  }

  const phaseLabel = copy.phase[busy ? 'processing' : voice.phase];
  const history = [{ role: 'assistant', message: copy.greeting }, ...messages];
  const lastReply = [...history].reverse().find(item => item.role === 'assistant');

  return <section ref={panel} className="assistant panel" aria-labelledby="assistant-title">
    <div className="panel-heading">
      <span className="icon-box purple"><Sparkles size={20} /></span>
      <div><h2 id="assistant-title">Voice assistant</h2><p>Assign and complete tasks by voice</p></div>
      <button type="button" className="icon-button push" onClick={() => {
        if (!muted) voice.silence();
        setMuted(!muted);
      }} aria-label={muted ? 'Unmute assistant' : 'Mute assistant'} aria-pressed={muted}
        title={muted ? 'Unmute assistant' : 'Mute assistant'}>{muted ? <VolumeX size={18} /> : <Volume2 size={18} />}</button>
    </div>
    <div className={'voice-pad' + (recording ? ' recording' : '')}>
      <label className="locale">
        <span className="sr-only">Speech language</span>
        <select value={speechChoice} disabled={busy || Boolean(retry)} onChange={event => changeSpeechChoice(event.target.value)}>
          {Object.entries(speechChoices).map(([id, entry]) => <option value={id} key={id}>{entry.label}</option>)}
        </select>
        <ChevronDown size={15} />
      </label>
      <button type="button" className="mic" aria-label={recording ? 'Stop recording' : 'Start recording'}
        disabled={busy || speaking || Boolean(retry) || voice.phase === 'starting' || voice.phase === 'stopping'}
        onClick={() => {
          if (recording) voice.stop();
          else {
            setStatus('');
            voice.start();
          }
        }}>
        {recording ? <Square size={24} fill="currentColor" /> : <Mic size={31} />}
      </button>
      <strong aria-live="polite">{phaseLabel}</strong>
      <span>{recording ? 'Speak naturally, then pause.' : 'Hindi, English & Hinglish'}</span>
    </div>
    {(!voice.supported || status) && <div className="notice" role="status">
      {status || 'Speech recognition is unavailable in this browser. Type a command below.'}
      {retry && <button type="button" className="plain-action" disabled={busy}
        onClick={() => submit(retry.request.text, { resend: retry.request, fromVoice: retry.fromVoice })}>Retry</button>}
    </div>}
    {debugVoice && <VoiceDiagnostics locale={locale} phase={voice.phase} capture={capture} delivery={delivery} />}
    <div className="conversation-title">
      <h3>Conversation</h3>
      <button className="icon-button" type="button" aria-label="Read the last reply aloud" title="Read the last reply aloud"
        onClick={() => voice.speak(lastReply.spoken || lastReply.message)} disabled={recording || speaking || busy}><Volume2 size={15} /></button>
    </div>
    <div ref={thread} className="thread" role="log" aria-label="Assistant conversation">
      {history.map((item, index) => <div key={index} className={'message-row ' + item.role}>
        {item.role === 'assistant' && <span className="message-icon"><Sparkles size={14} /></span>}
        <div className={'bubble ' + (item.kind || '')}>{item.message.split('\n').map((line, row) => <div key={row}>{line}</div>)}</div>
      </div>)}
      {busy && <div className="bubble">Checking your instruction…</div>}
    </div>
    {draft && <div className="confirm-actions">
      <button type="button" onClick={() => submit('cancel')} disabled={inputDisabled}><X size={15} /> Cancel</button>
      {draft.ready && <button type="button" className="confirm-button" onClick={() => submit('yes')} disabled={inputDisabled}><Check size={16} /> Confirm</button>}
    </div>}
    <form className="transcript" onSubmit={event => {
      event.preventDefault();
      submit(transcript, { replace: Boolean(draft?.ready) });
    }}>
      <div className="transcript-label"><label htmlFor="transcript">Transcript</label>
        <button className="plain-action" type="button" disabled={inputDisabled} onClick={() => {
          setTranscript(example);
          field.current?.focus();
        }}>Try an example</button></div>
      <div className="type-box">
        <textarea ref={field} rows="2" maxLength="500" id="transcript" value={transcript}
          aria-describedby="transcript-help" placeholder="Type a command or edit what you said…"
          onChange={event => setTranscript(event.target.value)} disabled={inputDisabled} />
        <button type="submit" className="send-button" disabled={inputDisabled || !transcript.trim()}
          aria-label={draft?.ready ? 'Send edited command' : 'Send command'}><SendHorizontal size={19} /></button>
      </div>
      <p id="transcript-help" className="transcript-help">{draft?.ready
        ? 'To correct the draft, edit the full command and send it again.'
        : 'Try “Mark sound check as complete” to update a task.'}</p>
    </form>
  </section>;
}
