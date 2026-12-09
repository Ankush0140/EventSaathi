import React, { useEffect, useState } from 'react';
import { AudioLines, CalendarDays, MapPin, Search } from 'lucide-react';
import { dateLabel } from './api';
import { categories, progressPercent, statuses, visibleEvents } from './events';

const empty = { name: '', category: 'other', venue: '', city: '', start_date: '', end_date: '', description: '', status: 'upcoming' };

function EventForm({ event, save, close, pending }) {
  const values = event || empty;
  const form = React.useRef(null);
  useEffect(() => { form.current?.scrollIntoView({ block: 'start' }); }, []);
  return <section ref={form} className="panel info-panel management-panel event-editor">
    <h2>{event ? 'Edit event' : 'Create event'}</h2>
    <form className="management-form" onSubmit={submit => {
      submit.preventDefault();
      void save(Object.fromEntries(new FormData(submit.currentTarget)));
    }}>
      <label>Event name<input autoFocus name="name" required maxLength={80} defaultValue={values.name} /></label>
      <label>Category<select name="category" defaultValue={values.category}>{categories.map(value =>
        <option key={value} value={value}>{value[0].toUpperCase() + value.slice(1)}</option>)}</select></label>
      <label>Venue<input name="venue" required maxLength={80} defaultValue={values.venue} /></label>
      <label>City<input name="city" required maxLength={80} defaultValue={values.city} /></label>
      <label>Start date<input type="date" name="start_date" required defaultValue={values.start_date} /></label>
      <label>End date<input type="date" name="end_date" required defaultValue={values.end_date} /></label>
      <label>Status<select name="status" defaultValue={values.status}>{statuses.map(value =>
        <option key={value} value={value}>{value[0].toUpperCase() + value.slice(1)}</option>)}</select></label>
      <label className="field-wide">Description<textarea name="description" rows={3} maxLength={1500} defaultValue={values.description} /></label>
      <div className="management-actions"><button className="identity-primary" disabled={pending}>Save event</button>
        <button type="button" className="plain-action" onClick={close}>Cancel</button></div>
    </form>
  </section>;
}

export function MyEvents({ session, accountRequest, changeEvent, logout, error }) {
  const [events, setEvents] = useState(null);
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('');
  const [form, setForm] = useState(null);
  const [archive, setArchive] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [loadError, setLoadError] = useState('');
  const canCreate = session.events.some(event => event.role === 'manager');

  async function load(signal) {
    setLoadError('');
    try {
      const result = await accountRequest('events', 'GET', undefined, signal);
      if (!signal?.aborted) setEvents(result);
    } catch (error) {
      if (!signal?.aborted) setLoadError(error.message);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, []);

  async function act(action) {
    setBusy(true);
    setFeedback('');
    try {
      await action();
    } catch (error) {
      setFeedback(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function save(values) {
    const editing = form !== 'create';
    await act(async () => {
      await accountRequest(editing ? 'events/' + form.id + '/details' : 'events', editing ? 'PUT' : 'POST', values);
      setForm(null);
      await load();
    });
  }

  const visible = visibleEvents(events || [], search, filter);
  return <main className="event-home">
    <header className="event-home-header">
      <div className="identity-brand"><span className="brand-icon"><AudioLines size={22} /></span><strong>EventSaathi</strong></div>
      <div className="management-actions"><span>{session.user.display_name}</span>
        <button className="plain-action" onClick={logout}>Sign out</button></div>
    </header>
    <div className="event-home-title"><div><h1>My Events</h1><p>Open an event or manage upcoming work.</p></div>
      {canCreate && <button className="identity-primary" onClick={() => setForm('create')}>Create event</button>}</div>
    {error && <p className="notice" role="alert">{error}</p>}
    {feedback && <p className="notice" role="status">{feedback}</p>}
    {form && <EventForm key={form.id || 'create'} event={form === 'create' ? null : form} save={save} close={() => setForm(null)} pending={busy} />}
    {archive && <section className="panel info-panel management-panel" aria-label="Confirm archive">
      <h2>Archive {archive.name}?</h2><p>The event, tasks, team membership and schedule will remain available for viewing.</p>
      <div className="management-actions"><button className="identity-primary" disabled={busy} onClick={() => act(async () => {
        await accountRequest('events/' + archive.id + '/archive', 'POST');
        setArchive(null);
        await load();
      })}>Confirm archive</button><button className="plain-action" onClick={() => setArchive(null)}>Cancel</button></div>
    </section>}
    <div className="event-filters">
      <label><Search size={16} aria-hidden="true" />Search events<input type="search" value={search} onChange={event => setSearch(event.target.value)} /></label>
      <label>Status<select value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="">All statuses</option>{statuses.map(status => <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}
      </select></label>
    </div>
    {loadError ? <p className="notice" role="alert">{loadError} <button className="plain-action" onClick={() => load()}>Retry</button></p>
      : !events ? <p role="status">Loading events…</p>
        : !events.length ? <p>No events yet. Ask a manager for an invitation.</p>
          : !visible.length ? <p>No events match those filters.</p>
            : <div className="event-grid">{visible.map(event => {
              const progress = progressPercent(event);
              return <article className="panel event-card" key={event.id}>
                <div className="event-card-heading"><span className="event-category">{event.category}</span><span className={'event-status ' + event.status}>{event.status}</span></div>
                <h2>{event.name}</h2>
                <p><MapPin size={16} />{event.venue}, {event.city}</p>
                <p><CalendarDays size={16} />{dateLabel(event.start_date)}{event.end_date !== event.start_date ? ' – ' + dateLabel(event.end_date) : ''}</p>
                {event.description && <p className="event-description">{event.description}</p>}
                <label className="event-progress">Task progress <strong>{progress}%</strong>
                  <progress value={progress} max={100} /></label>
                <dl className="event-counts">
                  <div><dt>Pending tasks</dt><dd>{event.pending_count}</dd></div>
                  <div><dt>Assigned teams</dt><dd>{event.assigned_team_count}</dd></div>
                </dl>
                <div className="management-actions">
                  <button className="identity-primary" disabled={busy} onClick={() => act(() => changeEvent(event.id))}>Open event</button>
                  {event.role === 'manager' && <button className="plain-action" onClick={() => setForm(event)}>Edit</button>}
                  {event.role === 'manager' && event.status !== 'archived' && <button className="plain-action" onClick={() => setArchive(event)}>Archive</button>}
                </div>
              </article>;
            })}</div>}
    <section className="panel info-panel management-panel">
      <h2>Join another event</h2>
      <form className="management-form" onSubmit={event => {
        event.preventDefault();
        const form = event.currentTarget;
        const code = new FormData(form).get('code').trim();
        void act(async () => {
          await accountRequest('auth/redeem-invitation', 'POST', { code });
          form.reset();
          await load();
          setFeedback('Invitation accepted.');
        });
      }}>
        <label>Invitation code<input name="code" required minLength={43} maxLength={43} autoComplete="off" spellCheck="false" /></label>
        <div className="management-actions"><button className="identity-primary" disabled={busy}>Join event</button></div>
      </form>
    </section>
  </main>;
}
