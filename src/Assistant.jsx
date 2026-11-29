import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Mic, SendHorizontal, Sparkles, Square, Volume2, VolumeX, X } from 'lucide-react';
import { api, example } from './api';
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

export function Assistant({ onUpdate, taskAction }) {
  const [language, setLanguage] = useState('hinglish');
  const [muted, setMuted] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState(null);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(null);
  const [session] = useState(() => crypto.randomUUID());
  const locked = useRef(false);
  const thread = useRef(null);
  const field = useRef(null);
  const panel = useRef(null);
  const handledAction = useRef(null);
  const copy = voiceCopy[language];

  const voice = useSpeech({
    language,
    onPartial: setTranscript,
    onFinal: text => submit(text, { fromVoice: true }),
    onEmpty: () => {
      setStatus(copy.repeat);
      setMessages(previous => [...previous, { role: 'assistant', message: copy.repeat }]);
      if (!muted) voice.speak(copy.repeat);
    },
    onError: setStatus,
  });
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
      session_id: session, request_id: crypto.randomUUID(), language, text, replace,
      confirmation_id: draft?.confirmation_id,
    };
    voice.silence();
    setBusy(true);
    setStatus('');
    if (!resend) setMessages(previous => [...previous, { role: 'user', message: text }]);
    let answer;
    try {
      answer = await api('conversation', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
        signal: AbortSignal.timeout(12000),
      });
    } catch {
      setRetry({ request, fromVoice });
      setStatus('Could not verify the server response. Retry this message before sending another command.');
      return;
    } finally {
      locked.current = false;
      setBusy(false);
    }

    setRetry(null);
    setDraft(answer.draft);
    setMessages(previous => [...previous, { role: 'assistant', message: answer.message, spoken: answer.spoken, kind: answer.kind }]);
    if (['created', 'completed', 'edited', 'deleted'].includes(answer.kind)) onUpdate(answer.dashboard);
    const needsReply = ['confirm', 'clarify', 'unknown'].includes(answer.kind);
    const continueVoice = fromVoice && needsReply ? voice.start : undefined;
    if (muted) continueVoice?.();
    else voice.speak(answer.spoken || answer.message, continueVoice);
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
        <select value={language} disabled={inputDisabled} onChange={event => {
          voice.silence();
          setLanguage(event.target.value);
        }}>
          {Object.entries(languages).map(([id, entry]) => <option value={id} key={id}>{entry.label}</option>)}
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
