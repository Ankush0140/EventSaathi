import { isOverdue } from './sync';
import { priorities } from './Coordination';
import React, { useState } from 'react';
import { Bell, CalendarDays, ChevronRight, Check, CheckCircle2, ClipboardCheck, ClipboardList, Clock3, MapPin, UsersRound } from 'lucide-react';
import { dateLabel, timeLabel, teamColors } from './api';

function color(id) {
  return teamColors[id] || 'purple';
}

function PanelHeading({ icon: Icon, title, description, id, children }) {
  return <div className="panel-heading">
    <span className="icon-box purple"><Icon size={20} /></span>
    <div><h2 id={id}>{title}</h2><p>{description}</p></div>
    {children}
  </div>;
}

export function Hero({ event, name, manager, onView }) {
  return <section className="hero" aria-label="Current event">
    <div className="hero-copy">
      <div className="hero-context"><span>{manager ? 'Manager overview' : 'Team member overview'}</span>
        {event?.status && <span className={'event-status ' + event.status}>{event.status}</span>}</div>
      <h1>{event?.name || name}</h1>
      {event && <div className="hero-meta">
        <span><MapPin size={15} aria-hidden="true" />{event.venue}, {event.city}</span>
        <span><CalendarDays size={15} aria-hidden="true" />{dateLabel(event.date)}{event.end_date !== event.date ? ' – ' + dateLabel(event.end_date) : ''}</span>
      </div>}
    </div>
    <button type="button" className="plain-action hero-action" onClick={onView}>
      {manager ? 'Open task board' : 'Open My Tasks'} <ChevronRight size={16} aria-hidden="true" />
    </button>
  </section>;
}

export function Stats({ tasks, personal }) {
  const completed = tasks.filter(task => task.status === 'completed').length;
  const percent = tasks.length ? Math.round(completed / tasks.length * 100) : 0;
  const stats = [
    [ClipboardList, personal ? 'My tasks' : 'Total tasks', tasks.length, 'purple'],
    [Clock3, personal ? 'Overdue' : 'Open tasks', personal ? tasks.filter(task => isOverdue(task)).length : tasks.length - completed, 'orange'],
    [CheckCircle2, 'Completed', completed, 'green'],
  ];
  return <div className="stats-grid" aria-label={personal ? "My task progress" : "Event progress"}>
    {stats.map(([Icon, label, count, tone]) => <div className="stat panel" key={label}>
      <span className={'icon-box ' + tone}><Icon size={19} /></span>
      <div><span className="stat-label">{label}</span><strong>{count}</strong></div>
    </div>)}
    <div className="stat panel">
      <div className="progress-ring" style={{ '--progress': percent + '%' }} aria-hidden="true"><span /></div>
      <div><span className="stat-label">{personal ? "My progress" : "Event progress"}</span><strong>{percent}%</strong></div>
    </div>
  </div>;
}

export function Tasks({ tasks, teams, preview, title = 'Task board', onView, onAction, manager, personal }) {
  const [filter, setFilter] = useState('all');
  const [teamFilter, setTeamFilter] = useState('');
  const [assignee, setAssignee] = useState('');
  const [priority, setPriority] = useState('');
  const people = new Map(tasks.filter(task => task.assignee_user_id).map(task => [task.assignee_user_id, task.assignee_name]));
  const filtered = (preview && personal ? tasks.filter(task => task.status !== 'completed') : tasks).filter(task => (filter === 'all' || task.status === filter)
    && (!teamFilter || task.team === teamFilter) && (!priority || task.priority === priority)
    && (!assignee || String(task.assignee_user_id ?? 'team') === assignee));
  const id = preview ? 'task-preview-title' : 'board-title';
  return <section className="panel tasks-panel" aria-labelledby={id}>
    <PanelHeading icon={ClipboardCheck} title={title} description="Assignments and deadlines" id={id}>
      {preview && <button onClick={onView} className="plain-action push" type="button">View all</button>}
    </PanelHeading>
    <div className="filters" aria-label="Filter tasks">
      {[['all', 'All'], ['open', 'Pending'], ['in_progress', 'In progress'], ['completed', 'Completed']].map(([value, label]) =>
        <button type="button" key={value} aria-pressed={filter === value}
          className={filter === value ? 'selected' : ''} onClick={() => setFilter(value)}>{label}</button>)}
    </div>
    {!preview && <div className="task-filters">
      <label>Team<select value={teamFilter} onChange={event => setTeamFilter(event.target.value)}><option value="">All teams</option>
        {Object.values(teams).map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label>
      <label>Assignee<select value={assignee} onChange={event => setAssignee(event.target.value)}><option value="">Any assignee</option><option value="team">Entire team</option>
        {[...people].map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      <label>Priority<select value={priority} onChange={event => setPriority(event.target.value)}><option value="">All priorities</option>
        {priorities.map(value => <option value={value} key={value}>{value}</option>)}</select></label>
    </div>}
    <div className="task-list">
      {(preview ? filtered.slice(0, 4) : filtered).map(task => {
        const complete = task.status === 'completed';
        return <article key={task.id} className="task-card">
          <div className="task-top">
            <span className={complete ? 'task-indicator done' : 'task-indicator'}>{complete && <Check size={12} />}</span>
            <h3>{task.title}</h3>
            <span className={'status-pill ' + (complete ? 'green' : task.status === 'in_progress' ? 'blue' : 'orange')}>{complete ? 'Completed' : task.status === 'in_progress' ? 'In progress' : 'Pending'}</span>
          </div>
          <div className="task-meta">
            <span className={'team-pill ' + color(task.team)}>{teams[task.team]?.name || task.team}</span>
            <span title={dateLabel(task.due_at) + ' · ' + timeLabel(task.due_at) + ' IST'}>
              <Clock3 size={14} /> {dateLabel(task.due_at).split(' ').slice(0, 2).join(' ')} · {timeLabel(task.due_at)}
            </span>
            <span className="task-id">#{task.id}</span>
            {task.assignee_name && <span>{task.assignee_name}</span>}
            <span className={'execution-priority ' + task.priority}>{task.priority}</span>
            {isOverdue(task) && <span className="overdue-label">Overdue</span>}
          </div>
          {onAction && (manager || (!complete && task.can_complete)) && <div className="task-actions">
            {manager && <>
              <button type="button" className="plain-action" aria-label={'Edit ' + task.title}
                onClick={() => onAction('edit', task)}>Edit</button>
              <button type="button" className="plain-action" aria-label={'Delete ' + task.title}
                onClick={() => onAction('delete', task)}>Delete</button>
            </>}
            {onAction && (manager || task.can_complete) && task.status === 'open' && <button type="button" className="plain-action"
              aria-label={'Start ' + task.title} onClick={() => onAction('start', task)}>Start</button>}
            {onAction && !complete && (manager || task.can_complete) && <button type="button" className="plain-action"
              aria-label={'Complete ' + task.title} onClick={() => onAction('complete', task)}>Complete</button>}
          </div>}
        </article>;
      })}
      {!filtered.length && <p className="empty">{filter === 'all' ? (personal ? 'No tasks to work on here.' : 'No tasks in this event yet.') : 'No tasks match these filters.'}</p>}
    </div>
  </section>;
}

export function Teams({ teams, tasks, id }) {
  return <section className="panel info-panel" aria-labelledby={id}>
    <PanelHeading icon={UsersRound} title="Team directory" description="Leads and responsibilities" id={id} />
    <div className="team-list">{teams.map(team => {
      const count = tasks.filter(task => task.team === team.id && task.status !== 'completed').length;
      return <div className="team-row" key={team.id}>
        <span className={'team-avatar ' + color(team.id)}>{team.lead.split(' ').map(word => word[0]).join('')}</span>
        <div><h3>{team.name}</h3><p>{team.lead} · {team.role}</p></div>
        <span className="team-count push">{count} open</span>
      </div>;
    })}</div>
  </section>;
}

export function Itinerary({ event, items, teams, id }) {
  return <section className="panel info-panel" aria-labelledby={id}>
    <PanelHeading icon={CalendarDays} title="Event itinerary" description={event ? dateLabel(event.date) + (event.end_date && event.end_date !== event.date ? ' – ' + dateLabel(event.end_date) : '') + ' · IST' : 'Run of show'} id={id} />
    {!items.length && <p>No itinerary activities yet.</p>}
    <ol className="itinerary">{items.map(item => {
      const startsAt = item.starts_at || event.date + 'T' + item.time + ':00+05:30';
      return <li key={item.id ?? item.time}>
        <time dateTime={startsAt}>{timeLabel(startsAt)}</time><span className="timeline-dot" />
        <div><h3>{item.title}</h3><p>{[teams[item.team]?.name, item.location].filter(Boolean).join(' · ')}</p>
          {startsAt && event?.date !== event?.end_date && <p>{dateLabel(startsAt)}</p>}
          {item.ends_at && <p>Ends {timeLabel(item.ends_at)} IST</p>}
          {item.notes && <p>{item.notes}</p>}</div>
      </li>;
    })}</ol>
  </section>;
}

export function Activity({ items, teams }) {
  return <section className="panel info-panel" aria-labelledby="activity-heading">
    <PanelHeading icon={Bell} title="Recent activity" description="Latest updates from the task board" id="activity-heading" />
    {!items.length && <p className="empty">Task and issue updates will appear here.</p>}
    <div className="activity-list">{items.map(item => {
      const completed = item.action === 'completed';
      const Icon = completed ? CheckCircle2 : ClipboardList;
      return <div className="activity-row" key={item.id}>
        <span className={'icon-box ' + (completed ? 'green' : 'purple')}><Icon size={16} /></span>
        <div><h3>{item.title}</h3><p>{({ created: 'Created', completed: 'Completed', assigned: 'Assigned', reassigned: 'Reassigned', edited: 'Edited', in_progress: 'In progress', pending: 'Reopened', deadline_changed: 'Deadline changed', priority_changed: 'Priority changed', deleted: 'Deleted', issue_reported: 'Issue reported', issue_resolved: 'Issue resolved' }[item.action] || item.action)} · {teams[item.team]?.name}{item.actor && ' · ' + item.actor}</p></div>
        <time className="push">{timeLabel(item.occurred_at)}</time>
      </div>;
    })}</div>
  </section>;
}
