import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  AudioLines, Bell, Flag, CalendarDays, ChevronRight, CircleHelp, ClipboardList, LayoutDashboard, UsersRound, X,
} from 'lucide-react';
import { dashboardRequest, eventRequest, example, timeLabel } from './api';
import { AccountGate, EnrollmentCode } from './Auth';
import { MyEvents } from './MyEvents';
import { ItineraryManagement, TeamManagement } from './Management';
import { createDashboardSync, myTasks } from './sync';
import { Issues, Notifications, TaskDialog } from './Coordination';
import { Assistant } from './Assistant';
import { Activity, Hero, Itinerary, Stats, Tasks, Teams } from './Dashboard';
import './style.css';

const navigation = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'tasks', label: 'Task board', icon: ClipboardList },
  { id: 'teams', label: 'Teams', icon: UsersRound },
  { id: 'itinerary', label: 'Itinerary', icon: CalendarDays },
  { id: 'issues', label: 'Issues', icon: Flag },
  { id: 'notifications', label: 'Notifications', icon: Bell },
];

function Sidebar({ section, navigate, sections }) {
  return <aside className="sidebar">
    <a className="brand-link" href="#overview" onClick={event => {
      event.preventDefault();
      navigate('overview');
    }} aria-label="EventSaathi overview">
      <span className="brand-icon"><AudioLines size={23} /></span>
      <span><strong>EventSaathi</strong><small>Speak. Assign. Execute.</small></span>
    </a>
    <div className="sidebar-content">
      <p className="sidebar-label">Workspace</p>
      <nav aria-label="Workspace">
        {sections.map(({ id, label, icon: Icon }) =>
          <button key={id} type="button" onClick={() => navigate(id)}
            className={section === id ? 'nav-item active' : 'nav-item'}
            aria-current={section === id ? 'page' : undefined}>
            <Icon size={19} /><span>{label}</span>
          </button>
        )}
      </nav>
    </div>
    <div className="sidebar-footer">
      <span className="avatar purple">ES</span><div><strong>Event workspace</strong><small>Wispr × Scaler demo</small></div>
    </div>
  </aside>;
}

function getSection(sections) {
  const section = window.location.hash.slice(1);
  return sections.some(item => item.id === section) ? section : 'overview';
}

function Workspace({ session, event, changeEvent, expire, logout, error, voiceNotice, workspaceId }) {
  const manager = event.role === 'manager';
  const sections = manager ? navigation : navigation.filter(item => item.id !== 'teams').map(item =>
    item.id === 'tasks' ? { ...item, label: 'My Tasks' } : item);
  const [section, setSection] = useState(() => getSection(sections));
  const [data, setData] = useState(null);
  const [switchError, setSwitchError] = useState('');
  const [switching, setSwitching] = useState(false);
  const [syncStatus, setSyncStatus] = useState(navigator.onLine ? 'connecting' : 'offline');
  const [lastSync, setLastSync] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [manualAction, setManualAction] = useState(null);
  const [taskNotice, setTaskNotice] = useState('');
  const [help, setHelp] = useState(false);
  const [taskAction, setTaskAction] = useState(null);
  const poll = useRef(null);

  async function request(path, method = 'GET', body, signal) {
    const answer = await eventRequest(event.id, path, { method, body, signal, csrfToken: session.csrf_token, onExpired: expire });
    if (method !== 'GET' && path !== 'conversation') void poll.current?.refresh(true);
    return answer;
  }

  const refresh = () => poll.current?.refresh();

  useEffect(() => {
    const dashboard = createDashboardSync({
      load: async (tag, signal) => {
        try {
          return await dashboardRequest(event.id, tag, AbortSignal.any([signal, AbortSignal.timeout(12000)]));
        } catch (error) {
          if (error.status === 401) expire();
          throw error;
        }
      },
      onSnapshot: setData,
      onState: (state, time, problem) => {
        if (time) setLastSync(time);
        setLoadError(problem || '');
        setSyncStatus(navigator.onLine ? state : 'offline');
      },
    });
    poll.current = dashboard;
    const visible = () => {
      if (!document.hidden && navigator.onLine) void dashboard.refresh();
    };
    const offline = () => setSyncStatus('offline');
    const sync = () => setSection(getSection(sections));
    const timer = window.setInterval(visible, 5000);
    visible();
    document.addEventListener('visibilitychange', visible);
    window.addEventListener('focus', visible);
    window.addEventListener('online', visible);
    window.addEventListener('offline', offline);
    window.addEventListener('hashchange', sync);
    window.addEventListener('popstate', sync);
    return () => {
      dashboard.stop();
      poll.current = null;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', visible);
      window.removeEventListener('focus', visible);
      window.removeEventListener('online', visible);
      window.removeEventListener('offline', offline);
      window.removeEventListener('hashchange', sync);
      window.removeEventListener('popstate', sync);
    };
  }, []);

  function navigate(id) {
    setSection(id);
    if (window.location.hash !== '#' + id) window.history.pushState(null, '', '#' + id);
    window.scrollTo({ top: 0 });
  }

  function requestTaskAction(operation, task) {
    setTaskNotice('');
    setManualAction({ operation, task });
  }

  function instruct(text) {
    setTaskAction({ text });
    if (section !== 'overview') navigate('overview');
  }

  const writable = Boolean(data && data.event.status !== 'archived');
  async function selectEvent(id) {
    setSwitching(true);
    setSwitchError('');
    try {
      await changeEvent(id);
    } catch (error) {
      setSwitchError(error.message);
    } finally {
      setSwitching(false);
    }
  }

  const tasks = data?.tasks || [];
  const taskView = manager ? tasks : myTasks(tasks, session.user.id);
  const teams = data?.teams || [];
  const teamMap = Object.fromEntries(teams.map(team => [team.id, team]));
  const itinerary = { event: data?.event, items: data?.itinerary || [], teams: teamMap };
  const page = sections.find(item => item.id === section) || sections[0];

  return <div className="app-shell">
    <Sidebar section={section} navigate={navigate} sections={sections} />
    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumb"><span>Workspace</span><ChevronRight size={15} /><strong>{page.label}</strong></div>
        <div className="top-actions">
          <span className={'local-label' + (['offline', 'unavailable'].includes(syncStatus) ? ' offline' : '')}
            title={lastSync ? lastSync.toISOString() : undefined}><i /> {syncStatus === 'synced' ? 'Synced' : syncStatus === 'offline' ? 'Offline' : syncStatus === 'unavailable' ? 'Sync unavailable' : 'Connecting'}
            {lastSync && ' · ' + timeLabel(lastSync) + ' IST'}</span>
          <button type="button" className="icon-button" aria-label="Notifications" onClick={() => navigate('notifications')}>
            <Bell size={18} />{data?.unread_count > 0 && <span className="unread-badge">{data.unread_count}</span>}
          </button>
          <button type="button" className="icon-button" onClick={() => setHelp(!help)}
            aria-label="Show command help" aria-expanded={help}><CircleHelp size={21} /></button>
        </div>
      </header>
      <div className="account-strip">
        <button type="button" className="plain-action" onClick={() => changeEvent(null)}>My Events</button>
        <label>Event <select disabled={switching} value={event.id} onChange={item => selectEvent(Number(item.target.value))}>
          {session.events.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select></label>
        <span><strong>{session.user.display_name}</strong> · {manager ? 'Manager' : 'Team member'}</span>
        <button type="button" className="plain-action" onClick={logout}>Sign out</button>
        {(error || switchError) && <span role="alert">{error || switchError}</span>}
      </div>
      <main className="content">
        {taskNotice && <p className="notice" role="status">{taskNotice}</p>}
        {manualAction && <TaskDialog action={manualAction} teams={teamMap} assignees={data?.available_assignees || []}
          request={request} refresh={refresh} onClose={() => setManualAction(null)}
          onSaved={message => { setTaskNotice(message); setManualAction(null); }} />}
        {data?.event.status === 'archived' && <p className="notice" role="status">This event is archived. Tasks and itinerary are available for viewing.</p>}
        {help && <section className="panel help-panel" aria-label="Command help">
          <div><h2>Voice commands</h2>{manager && writable && <p>{example}</p>}
            <p>“Show today’s pending tasks” or “Aaj ka schedule batao”.</p><p>“Switch to [event name]” or “[event name] ke pending tasks batao”.</p><p>“Show my pending tasks”, “Mark stage setup as in progress” or “Show today’s briefing”.</p><p>Reply “yes” or “haan” to confirm, or “cancel” to discard.</p></div>
          <button className="icon-button" type="button" onClick={() => setHelp(false)} aria-label="Close command help"><X size={19} /></button>
        </section>}
        {loadError && <div className="notice load-notice" role="alert">{loadError}
          <button type="button" className="plain-action" onClick={refresh}>Retry</button></div>}
        {section !== 'overview' && <div className="page-title"><h1>{page.label}</h1>
          {data && <p>{data.event.name}</p>}</div>}
        <div hidden={section !== 'overview'}>
          <Hero event={data?.event} />
          <Stats tasks={tasks} />
          <div className="workspace-grid">
            <Assistant taskAction={taskAction} request={request} onSwitch={changeEvent} voiceNotice={voiceNotice}
              workspaceId={workspaceId} taskSnapshot={data && tasks} writable={writable} onUpdate={() => poll.current?.refresh(true)} />
            <Tasks tasks={taskView} teams={teamMap} manager={manager && writable} onAction={writable ? requestTaskAction : undefined} preview onView={() => navigate('tasks')} />
          </div>
          <div className="overview-secondary">
            {manager && <Teams teams={teams} tasks={tasks} id="overview-teams" />}
            <Itinerary {...itinerary} id="overview-itinerary" />
          </div>
          <Activity items={data?.activity || []} teams={teamMap} />
        </div>
        {section === 'tasks' && <>
          <Tasks tasks={taskView} title={manager ? 'Task board' : 'My Tasks'} teams={teamMap} manager={manager && writable}
            onAction={writable ? requestTaskAction : undefined} />
        </>}
        {section === 'notifications' && <Notifications items={data?.notifications || []} unread={data?.unread_count || 0} request={request} />}
        {section === 'issues' && <Issues items={data?.issues || []} teams={teamMap} request={request} writable={writable}
          manager={manager} memberTeam={event.team_id} onReview={instruct} />}
        {manager && section === 'teams' && <>
          <Teams teams={teams} tasks={tasks} id="teams-heading" />
          {writable && <><TeamManagement request={request} refresh={refresh} /><EnrollmentCode teams={teams} request={request} /></>}
        </>}
        {section === 'itinerary' && <>
          <Itinerary {...itinerary} id="itinerary-heading" />
          {manager && writable && <ItineraryManagement request={request} refresh={refresh} {...itinerary} />}
        </>}
        <footer className="content-footer">Wispr × Scaler · India Runs on Voice</footer>
      </main>
    </div>
  </div>;
}

createRoot(document.getElementById('root')).render(<AccountGate>
  {props => props.event ? <Workspace key={props.session.user.id + ':' + props.event.id} {...props} /> : <MyEvents {...props} />}
</AccountGate>);
