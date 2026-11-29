export async function api(path, options) {
  const response = await fetch('/api/' + path, options);
  if (!response.ok) throw new Error('Request failed with HTTP ' + response.status);
  return response.json();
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
