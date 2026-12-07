import React, { useEffect, useState } from 'react';
import { dateLabel, timeLabel } from './api';

function useMutation(refresh) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  async function run(action, success) {
    setBusy(true);
    setMessage('');
    try {
      await action();
      await refresh();
      setMessage(success);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }
  return { busy, message, run };
}

export function TeamManagement({ request, refresh }) {
  const [teams, setTeams] = useState([]);
  const [loadError, setLoadError] = useState('');
  const [team, setTeam] = useState(null);

  async function load(signal) {
    setLoadError('');
    try {
      const result = await request('teams', 'GET', undefined, signal);
      if (!signal?.aborted) setTeams(result);
    } catch (error) {
      if (!signal?.aborted) setLoadError(error.message);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, []);
  const { busy, message, run } = useMutation(async () => { await Promise.all([load(), refresh()]); });

  return <section className="panel info-panel management-panel">
    <h2>Manage teams</h2>
    <div className="management-actions">
      <button className="identity-primary" onClick={() => setTeam({})} disabled={busy}>New team</button>
      <button className="plain-action" disabled={busy} onClick={() => run(
        () => request('team-templates', 'POST'), 'Starter teams checked. Existing teams were kept.',
      )}>Add starter templates</button>
    </div>
    {message && <p role="status">{message}</p>}
    {loadError && <p role="alert">{loadError} <button className="plain-action" onClick={() => load()}>Retry</button></p>}
    <ul className="management-list">{teams.map(item => <li key={item.id}>
      <div><strong>{item.name}</strong>{item.aliases.length > 0 && <p>{item.aliases.join(' · ')}</p>}</div>
      <button className="plain-action" disabled={busy} onClick={() => setTeam(item)}>Edit</button>
    </li>)}</ul>
    {team && <form className="management-form" key={team.id || 'new'} onSubmit={event => {
      event.preventDefault();
      const { id, aliases, ...values } = Object.fromEntries(new FormData(event.currentTarget));
      void run(async () => {
        await request('teams/' + (team.id || id), 'PUT', {
          ...values, aliases: aliases.split(/[,\n]+/).map(alias => alias.trim()).filter(Boolean),
        });
        setTeam(null);
      }, 'Team saved.');
    }}>
      {!team.id && <label>Team key<input name="id" required maxLength={40} pattern="[a-z0-9][a-z0-9\-]{0,39}" placeholder="stage-crew" /></label>}
      <label>Name<input name="name" required maxLength={80} defaultValue={team.name} /></label>
      <label>Hindi name<input name="hindi_name" maxLength={80} defaultValue={team.hindi_name} /></label>
      <label>Lead<input name="lead" maxLength={80} defaultValue={team.lead} /></label>
      <label>Responsibility<input name="role" maxLength={80} defaultValue={team.role} /></label>
      <label className="field-wide">Voice aliases (comma or line separated)<textarea name="aliases" rows={3}
        defaultValue={team.aliases?.filter(alias => ![team.id, team.name, team.hindi_name].includes(alias)).join(', ')} /></label>
      <div className="management-actions"><button className="identity-primary" disabled={busy}>Save team</button>
        <button type="button" className="plain-action" onClick={() => setTeam(null)}>Cancel</button></div>
    </form>}
  </section>;
}

export function ItineraryManagement({ request, refresh, event, items, teams }) {
  const [item, setItem] = useState(null);
  const [remove, setRemove] = useState(null);
  const { busy, message, run } = useMutation(refresh);
  const teamList = Object.values(teams);
  return <section className="panel info-panel management-panel">
    <h2>Manage itinerary</h2>
    {message && <p role="status">{message}</p>}
    {!teamList.length && <p>Add a team before scheduling activities.</p>}
    <button className="identity-primary" disabled={busy || !teamList.length} onClick={() => setItem({})}>Add activity</button>
    <ul className="management-list">{items.map(row => <li key={row.id}>
      <div><strong>{row.title}</strong><p>{dateLabel(row.starts_at)} · {timeLabel(row.starts_at)}</p></div>
      <div className="management-actions"><button className="plain-action" disabled={busy} onClick={() => setItem(row)}>Edit</button>
        <button className="plain-action" disabled={busy} onClick={() => setRemove(row)}>Remove</button></div>
    </li>)}</ul>
    {remove && <div className="management-actions" aria-label="Confirm itinerary removal">
      <p>Remove {remove.title} from the schedule?</p>
      <button className="identity-primary" disabled={busy} onClick={() => run(async () => {
        await request('itinerary/' + remove.id, 'DELETE');
        if (item?.id === remove.id) setItem(null);
        setRemove(null);
      }, 'Activity removed.')}>Confirm removal</button>
      <button className="plain-action" onClick={() => setRemove(null)}>Cancel</button>
    </div>}
    {item && <form className="management-form" key={item.id || 'new'} onSubmit={submit => {
      submit.preventDefault();
      const values = Object.fromEntries(new FormData(submit.currentTarget));
      void run(async () => {
        await request(item.id ? 'itinerary/' + item.id : 'itinerary', item.id ? 'PUT' : 'POST', values);
        setItem(null);
      }, 'Activity saved.');
    }}>
      <label>Activity name<input name="title" maxLength={80} required defaultValue={item.title} /></label>
      <label>Date (IST)<input type="date" name="date" min={event.date} max={event.end_date} required
        defaultValue={item.starts_at?.slice(0, 10) || event.date} /></label>
      <label>Start time<input type="time" name="starts" required defaultValue={item.starts_at?.slice(11, 16)} /></label>
      <label>End time<input type="time" name="ends" required defaultValue={item.ends_at?.slice(11, 16)} /></label>
      <label>Location<input name="location" maxLength={80} required defaultValue={item.location} /></label>
      <label>Responsible team<select name="team_id" defaultValue={item.team || ''} required>
        <option value="">Select a team</option>{teamList.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
      </select></label>
      <label className="field-wide">Notes<textarea name="notes" rows={3} maxLength={1500} defaultValue={item.notes} /></label>
      <div className="management-actions"><button className="identity-primary" disabled={busy}>Save activity</button>
        <button className="plain-action" type="button" onClick={() => setItem(null)}>Cancel</button></div>
    </form>}
  </section>;
}
