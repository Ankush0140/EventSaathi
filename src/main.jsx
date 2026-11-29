import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  AudioLines, CalendarDays, ChevronRight, CircleHelp, ClipboardList, LayoutDashboard, UsersRound, X,
} from 'lucide-react';
import { api, example } from './api';
import { Assistant } from './Assistant';
import { Activity, Hero, Itinerary, Stats, Tasks, Teams } from './Dashboard';
import './style.css';

const navigation = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'tasks', label: 'Task board', icon: ClipboardList },
  { id: 'teams', label: 'Teams', icon: UsersRound },
  { id: 'itinerary', label: 'Itinerary', icon: CalendarDays },
];

function Sidebar({ section, navigate }) {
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
        {navigation.map(({ id, label, icon: Icon }) =>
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

function getSection() {
  const section = window.location.hash.slice(1);
  return navigation.some(item => item.id === section) ? section : 'overview';
}

function App() {
  const [section, setSection] = useState(getSection);
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [help, setHelp] = useState(false);
  const [taskAction, setTaskAction] = useState(null);
  const dashboardVersion = useRef(0);

  function updateDashboard(snapshot) {
    dashboardVersion.current += 1;
    setData(snapshot);
    setLoadError(false);
  }

  async function refresh() {
    const version = ++dashboardVersion.current;
    try {
      const snapshot = await api('dashboard', { signal: AbortSignal.timeout(12000) });
      if (version === dashboardVersion.current) updateDashboard(snapshot);
    } catch {
      if (version === dashboardVersion.current) setLoadError(true);
    }
  }

  useEffect(() => {
    void refresh();
    const sync = () => setSection(getSection());
    window.addEventListener('hashchange', sync);
    window.addEventListener('popstate', sync);
    return () => {
      window.removeEventListener('hashchange', sync);
      window.removeEventListener('popstate', sync);
    };
  }, []);

  function navigate(id) {
    setSection(id);
    if (window.location.hash !== '#' + id) window.history.pushState(null, '', '#' + id);
    window.scrollTo({ top: 0 });
  }

  function requestTaskAction(operation, taskId) {
    setTaskAction({ text: operation + ' task #' + taskId });
    if (section !== 'overview') navigate('overview');
  }

  const tasks = data?.tasks || [];
  const teams = data?.teams || [];
  const teamMap = Object.fromEntries(teams.map(team => [team.id, team]));
  const itinerary = { event: data?.event, items: data?.itinerary || [], teams: teamMap };
  const page = navigation.find(item => item.id === section);

  return <div className="app-shell">
    <Sidebar section={section} navigate={navigate} />
    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumb"><span>Workspace</span><ChevronRight size={15} /><strong>{page.label}</strong></div>
        <div className="top-actions">
          <span className={'local-label' + (loadError ? ' offline' : '')}><i /> {loadError ? 'Unavailable' : data ? 'Workspace ready' : 'Connecting'}</span>
          <button type="button" className="icon-button" onClick={() => setHelp(!help)}
            aria-label="Show command help" aria-expanded={help}><CircleHelp size={21} /></button>
        </div>
      </header>
      <main className="content">
        {help && <section className="panel help-panel" aria-label="Command help">
          <div><h2>Voice commands</h2><p>{example}</p>
            <p>“Show today’s pending tasks” or “Aaj ka schedule batao”.</p><p>“Mark sound check on main stage as completed.”</p><p>Reply “yes” or “haan” to confirm, or “cancel” to discard.</p></div>
          <button className="icon-button" type="button" onClick={() => setHelp(false)} aria-label="Close command help"><X size={19} /></button>
        </section>}
        {loadError && <div className="notice load-notice" role="alert">Could not load the dashboard.
          <button type="button" className="plain-action" onClick={refresh}>Retry</button></div>}
        {section !== 'overview' && <div className="page-title"><h1>{page.label}</h1>
          {data && <p>{data.event.name}</p>}</div>}
        <div hidden={section !== 'overview'}>
          <Hero event={data?.event} />
          <Stats tasks={tasks} />
          <div className="workspace-grid">
            <Assistant taskAction={taskAction} onUpdate={snapshot => snapshot ? updateDashboard(snapshot) : refresh()} />
            <Tasks tasks={tasks} teams={teamMap} onAction={requestTaskAction} preview onView={() => navigate('tasks')} />
          </div>
          <div className="overview-secondary">
            <Teams teams={teams} tasks={tasks} id="overview-teams" />
            <Itinerary {...itinerary} id="overview-itinerary" />
          </div>
          <Activity items={data?.activity || []} teams={teamMap} />
        </div>
        {section === 'tasks' && <Tasks tasks={tasks} teams={teamMap} onAction={requestTaskAction} />}
        {section === 'teams' && <Teams teams={teams} tasks={tasks} id="teams-heading" />}
        {section === 'itinerary' && <Itinerary {...itinerary} id="itinerary-heading" />}
        <footer className="content-footer">Wispr × Scaler · India Runs on Voice</footer>
      </main>
    </div>
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
