export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || 'Request failed with HTTP ' + status);
    this.status = status;
  }
}

export function jsonOptions(method, payload, csrfToken, signal) {
  const headers = { 'X-CSRF-Token': csrfToken };
  if (payload !== undefined) headers['Content-Type'] = 'application/json';
  return { method, headers, body: payload === undefined ? undefined : JSON.stringify(payload), signal };
}

export async function api(path, options) {
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof body?.detail === 'string' ? body.detail : undefined);
  }
  return response.json();
}

export async function eventRequest(eventId, path, { method = 'GET', body, csrfToken, signal, onExpired } = {}) {
  const options = method === 'GET' ? { signal } : jsonOptions(method, body, csrfToken, signal);
  try {
    return await api('events/' + eventId + '/' + path, options);
  } catch (error) {
    if (error.status === 401) onExpired?.();
    throw error;
  }
}

export const example = 'Stage decoration 5 baje tak complete karna hai, production team ko assign karo.';
export const teamColors = {
  production: 'purple', technical: 'blue', hospitality: 'pink', logistics: 'orange', catering: 'green',
};
const timeZone = 'Asia/Kolkata';

export function dateLabel(value) {
  return new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone })
    .format(new Date(value.length === 10 ? value + 'T00:00:00+05:30' : value));
}

export function timeLabel(value) {
  return new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone })
    .format(new Date(value)).toUpperCase();
}
