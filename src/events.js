export const categories = ['wedding', 'corporate', 'conference', 'exhibition', 'social', 'other'];
export const statuses = ['upcoming', 'active', 'completed', 'archived'];

export function visibleEvents(events, search, status) {
  const tokens = search.normalize('NFKC').toLowerCase().trim().split(/\s+/).filter(Boolean);
  return events.filter(event => {
    const details = [event.name, event.venue, event.city, event.category].join(' ').normalize('NFKC').toLowerCase();
    return (!status || event.status === status) && tokens.every(token => details.includes(token));
  });
}

export function progressPercent(event) {
  return event.task_count ? Math.round((event.completed_count / event.task_count) * 100) : 0;
}
