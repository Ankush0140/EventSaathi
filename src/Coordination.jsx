import React, { useEffect, useRef, useState } from 'react';
import { dateLabel, timeLabel } from './api';

export const priorities = ['low', 'normal', 'high', 'urgent'];
export const statuses = [['pending', 'Pending'], ['in_progress', 'In progress'], ['completed', 'Completed']];

function localDeadline(iso) {
  const local = new Date(Date.parse(iso) + 330 * 60_000);
  return local.toISOString().slice(0, 19);
}

export function TaskDialog({ action, teams, assignees, request, refresh, onClose, onSaved }) {
  const { task, operation } = action;
  const dialog = useRef(null);
  const locked = useRef(false);
  const [team, setTeam] = useState(task.team);
  const [member, setMember] = useState(task.assignee_user_id ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [stale, setStale] = useState(false);
  const edit = operation === 'edit';
  const verbs = { edit: 'Edit', start: 'Start', complete: 'Complete', delete: 'Delete' };
  const labels = { edit: 'Task updated.', start: 'Task started.', complete: 'Task completed.', delete: 'Task deleted.' };

  useEffect(() => {
    const field = dialog.current;
    field.showModal();
    return () => { if (field.open) field.close(); };
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (locked.current || stale) return;
    locked.current = true;
    setBusy(true);
    setError('');
    try {
      const path = 'tasks/' + task.id;
      if (operation === 'delete') {
        await request(path + '?version=' + task.version, 'DELETE');
      } else {
        const values = edit ? Object.fromEntries(new FormData(event.currentTarget)) : {};
        const deadline = values.due_at;
        if (edit) {
          values.due_at = (deadline.length === 16 ? deadline + ':00' : deadline) + '+05:30';
          if (values.due_at === localDeadline(task.due_at) + '+05:30') delete values.due_at;
          values.team_id = team;
          values.assignee_user_id = member ? Number(member) : null;
        } else {
          values.status = operation === 'start' ? 'in_progress' : 'completed';
        }
        await request(path, 'PATCH', { ...values, version: task.version });
      }
      onSaved(labels[operation]);
    } catch (error) {
      setError(error.message);
      if ([404, 409].includes(error.status)) {
        setStale(true);
        void refresh();
      }
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  return <dialog ref={dialog} className="panel info-panel task-dialog" aria-labelledby="task-dialog-title"
    onCancel={event => { event.preventDefault(); if (!locked.current) onClose(); }}>
    <h2 id="task-dialog-title">{verbs[operation]} task</h2>
    {!edit && <p>{verbs[operation]} “{task.title}”?</p>}
    {error && <p className="notice" role="alert">{error}</p>}
    <form className="management-form" onSubmit={submit}>
      {edit && <>
        <label className="field-wide">Task name<input name="title" required maxLength={500} defaultValue={task.title} autoFocus /></label>
        <label>Status<select name="status" defaultValue={task.status === 'open' ? 'pending' : task.status}>
          {statuses.map(([id,label]) => <option key={id} value={id}>{label}</option>)}
        </select></label>
        <label>Priority<select name="priority" defaultValue={task.priority}>
          {priorities.map(value => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <label>Deadline (IST)<input name="due_at" type="datetime-local" step="1" required defaultValue={localDeadline(task.due_at)} /></label>
        <label>Team<select value={team} onChange={event => { setTeam(event.target.value); setMember(''); }} required>
          {Object.values(teams).map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
        </select></label>
        <label>Assignee<select value={member} onChange={event => setMember(event.target.value)}>
          <option value="">Entire team</option>
          {member && !assignees.some(option => option.id === Number(member) && option.team_id === team) &&
            <option value={member}>{task.assignee_name || 'Current assignee'}</option>}
          {assignees.filter(user => user.team_id === team).map(user =>
            <option key={user.id} value={user.id}>{user.display_name}</option>)}
        </select></label>
      </>}
      <div className="management-actions">
        <button type="button" className="plain-action" disabled={busy} onClick={onClose} autoFocus={!edit}>
          {stale ? 'Close and review latest task' : 'Cancel'}</button>
        <button className="identity-primary" disabled={busy || stale}>
          {busy ? 'Saving…' : edit ? 'Save changes' : 'Confirm ' + operation}</button>
      </div>
    </form>
  </dialog>;
}

export function Notifications({ items, unread, request }) {
  const [error, setError] = useState('');
  async function mark(id) {
    try {
      setError('');
      await request('notifications/' + id + '/read', 'POST');
    } catch (error) {
      setError(error.message);
    }
  }
  return <section className="panel info-panel management-panel">
    <h2>Notifications <span className="event-status" aria-live="polite">{unread} unread</span></h2>
    {error && <p role="alert">{error}</p>}
    {!items.length && <p>No notifications for this event.</p>}
    <ul className="management-list">{items.map(item => <li className={item.read_at ? '' : 'notification-unread'} key={item.id}>
      <div>{!item.read_at && <span className="sr-only">Unread. </span>}<strong>{item.message}</strong><p>{dateLabel(item.created_at)} · {timeLabel(item.created_at)} IST</p></div>
      {!item.read_at && <button className="plain-action" onClick={() => mark(item.id)}>Mark as read</button>}
    </li>)}</ul>
  </section>;
}

export function Issues({ items, teams, request, writable, manager, memberTeam, onReview }) {
  const [error, setError] = useState('');
  const [resolving, setResolving] = useState(null);
  async function resolve(id) {
    setResolving(id);
    setError('');
    try {
      await request('issues/' + id + '/resolve', 'POST');
    } catch (error) {
      setError(error.message);
    } finally {
      setResolving(null);
    }
  }
  return <section className="panel info-panel management-panel">
    <h2>Execution issues</h2>
    {error && <p role="alert">{error}</p>}
    {writable && <form className="management-form" onSubmit={event => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.currentTarget));
      const title = values.title.replaceAll(';', ',').trim();
      const description = values.description.trim();
      if (!title || !description) {
        setError('Enter an issue title and description.');
        return;
      }
      setError('');
      onReview('Report ' + values.priority + ' issue: ' + title + '; ' + description + (values.team ? '; team: ' + values.team : ''));
    }}>
      <label>Issue title<input required name="title" maxLength={70} /></label>
      <label>Priority<select name="priority" defaultValue="normal">{priorities.map(value =>
        <option key={value} value={value}>{value}</option>)}</select></label>
      <label>Responsible team<select name="team"><option value="">Unspecified</option>
        {Object.values(teams).filter(team => manager || team.id === memberTeam).map(team =>
          <option key={team.id} value={team.id}>{team.name}</option>)}
      </select></label>
      <label className="field-wide">Description<textarea required name="description" rows={3} maxLength={300} /></label>
      <div className="management-actions"><button className="identity-primary">Review with assistant</button></div>
    </form>}
    {!items.length && <p>No execution issues to show.</p>}
    <ul className="management-list">{items.map(item => <li key={item.id}>
      <div><strong>{item.title}</strong><p>{item.description}</p>
        <p className="issue-meta"><span className={'event-status ' + (item.status === 'open' ? 'upcoming' : 'completed')}>{item.status}</span>
          <span className={'execution-priority ' + item.priority}>{item.priority}</span> · {item.reporter}{item.team_id ? ' · ' + (teams[item.team_id]?.name || item.team_id) : ''}</p>
        <p>{dateLabel(item.created_at)} · {timeLabel(item.created_at)} IST</p>
        {item.resolver && <p>Resolved by {item.resolver} · {dateLabel(item.resolved_at)} · {timeLabel(item.resolved_at)} IST</p>}</div>
      {manager && writable && item.status === 'open' && <button className="plain-action"
        disabled={resolving !== null} onClick={() => resolve(item.id)}>Resolve</button>}
    </li>)}</ul>
  </section>;
}
