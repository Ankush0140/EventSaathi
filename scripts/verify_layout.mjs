import assert from 'node:assert/strict';

const { socket, password, url } = JSON.parse(process.env.EVENTSAATHI_LAYOUT_FIXTURE);
const ws = new WebSocket(socket);
await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
let sequence = 0;
const pending = new Map();
const runtimeErrors = [];
ws.onmessage = event => {
  const { id, result, error, method, params } = JSON.parse(event.data);
  if (method === 'Runtime.exceptionThrown') runtimeErrors.push(params.exceptionDetails.exception?.description || params.exceptionDetails.text);
  const handler = pending.get(id);
  if (!handler) return;
  pending.delete(id);
  if (error) handler.reject(Error(error.message));
  else handler.resolve(result);
};

function command(method, params = {}, sessionId) {
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params, sessionId }));
  });
}

const pause = () => new Promise(resolve => setTimeout(resolve, 100));
const widths = [360, 390, 430, 768, 1024, 1440];
const checked = [];
async function newPage() {
  const { browserContextId } = await command('Target.createBrowserContext');
  const { targetId } = await command('Target.createTarget', { url: 'about:blank', browserContextId });
  const { sessionId } = await command('Target.attachToTarget', { targetId, flatten: true });
  const send = (method, params) => command(method, params, sessionId);
  async function evaluate(fn, ...args) {
    const output = await send('Runtime.evaluate', { expression: '(' + fn.toString() + ')(...' + JSON.stringify(args) + ')',
      returnByValue: true });
    if (output.exceptionDetails) throw Error(output.result.description || output.exceptionDetails.text);
    return output.result.value;
  }
  async function waitFor(description, fn, ...args) {
    for (let attempt = 0; attempt < 85; attempt += 1) {
      if (await evaluate(fn, ...args)) return;
      await pause();
    }
    const body = await evaluate(() => document.body?.innerText);
    throw Error(description + ': ' + body?.slice(0, 500) + ' ' + runtimeErrors.slice(-2).join(' | '));
  }
  async function click(label, selector = 'body') {
    await waitFor('Click ' + label, (label, selector) => {
      const target = [...(document.querySelector(selector)?.querySelectorAll('button') ?? [])]
        .find(button => !button.disabled && button.getClientRects().length &&
          (button.textContent.trim() === label || button.getAttribute('aria-label') === label));
      if (!target) return false;
      target.click();
      return true;
    }, label, selector);
  }
  async function fill(selector, value) {
    await evaluate((selector, value) => {
      const input = document.querySelector(selector);
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), 'value').set.call(input, value);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }, selector, value);
  }
  async function layout(label) {
    for (const width of widths) {
      await send('Emulation.setDeviceMetricsOverride', { width, height: 860, deviceScaleFactor: 1, mobile: width < 500 });
      const metrics = await evaluate(() => ({
        viewport: window.innerWidth, content: document.documentElement.scrollWidth,
        overflow: [...document.querySelectorAll('main *,header *,nav *')].filter(el => {
          const box = el.getBoundingClientRect();
          return box.width > 0 && box.right > document.documentElement.clientWidth + 2;
        }).slice(0, 5).map(el => el.className?.baseVal || el.className),
      }));
      assert.equal(metrics.viewport, width, label + ' viewport');
      assert.ok(metrics.content <= width + 1, label + ' at ' + width + 'px overflows: ' + JSON.stringify(metrics));
      if (label === 'Intelligence results') {
        const fits = await evaluate(() => {
          const list = document.querySelector('.intelligence-results');
          const bubble = list.closest('.bubble');
          return list.getBoundingClientRect().right <= bubble.getBoundingClientRect().right &&
            list.scrollWidth <= list.clientWidth;
        });
        assert.ok(fits, label + ' list fits at ' + width);
      }
      if (label.includes('overview')) {
        const geometry = await evaluate(() => {
          const bounds = selector => document.querySelector(selector).getBoundingClientRect();
          const select = document.querySelector('.event-selector select');
          const locale = bounds('.locale select');
          const mic = bounds('.mic');
          const cta = bounds('.hero-action');
          const arrow = bounds('.hero-action svg');
          const card = bounds('.readiness-card');
          const readinessFits = [...document.querySelectorAll('.readiness-metrics > div')]
            .every(metric => {
              const rect = metric.getBoundingClientRect();
              return rect.left >= card.left && rect.right <= card.right && metric.scrollWidth <= metric.clientWidth;
            });
          const font = getComputedStyle(select);
          const canvas = document.createElement('canvas').getContext('2d');
          canvas.font = font.fontSize + ' ' + font.fontFamily;
          const eventText = canvas.measureText(select.selectedOptions[0].text).width;
          const nav = [...document.querySelectorAll('.sidebar nav button')].map(button => button.getBoundingClientRect());
          return { readinessFits, noOverlap: locale.bottom <= mic.top, arrowAligned: Math.abs(arrow.top + arrow.height / 2 - cta.top - cta.height / 2) <= 2,
            eventTextFits: select.clientWidth >= eventText + 38, touchSize: locale.height >= 44 && mic.height >= 44 && bounds('.send-button').width >= 44,
            nav: nav.every(button => button.top === nav[0].top && button.width >= 44 && button.height >= 44) };
        });
        assert.ok(geometry.noOverlap && geometry.arrowAligned && geometry.touchSize, label + ' controls at ' + width);
        assert.ok(geometry.readinessFits, label + ' readiness metrics at ' + width);
        if (width <= 430) assert.ok(geometry.eventTextFits && geometry.nav, label + ' compact header at ' + width);
      }
    }
    checked.push(label);
  }
  const text = label => waitFor('Text ' + label, needle => document.body?.innerText.includes(needle), label);
  await send('Runtime.enable');
  await send('Page.navigate', { url });
  await waitFor('Sign-in form', () => !!document.querySelector('input[name=username]'));
  return { click, fill, layout, text, evaluate, waitFor, send };
}

async function signIn(page, username) {
  await page.fill('input[name=username]', username);
  await page.fill('input[name=password]', password);
  await page.click('Sign in');
  await page.text('My Events');
}

try {
  const manager = await newPage();
  await manager.layout('Sign-in');
  await manager.click('Join with an enrollment code');
  await manager.layout('Member enrollment');
  await manager.click('Back to sign-in');
  await signIn(manager, 'layout-manager');
  await manager.text('Open event');
  await manager.layout('My Events');
  await manager.click('Create event');
  await manager.layout('Create event form');
  await manager.click('Cancel', '.event-editor');
  await manager.click('Edit', '.event-card');
  await manager.layout('Edit event form');
  await manager.click('Cancel', '.event-editor');
  await manager.click('Open event');
  await manager.text('Manager overview');
  await manager.text('Event tasks');
  await manager.text('Event readiness');
  await manager.layout('Manager overview and voice assistant');
  await manager.click('Go to Voice assistant');
  assert.equal(await manager.evaluate(() => document.activeElement.id), 'voice-assistant');
  await manager.click('Mute assistant');
  await manager.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 860, deviceScaleFactor: 1, mobile: true });
  await manager.evaluate(() => document.querySelector('#transcript').focus());
  await manager.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 430, deviceScaleFactor: 1, mobile: true });
  await manager.waitFor('Send remains reachable when the focused viewport shrinks', () => {
    const send = document.querySelector('.send-button').getBoundingClientRect();
    const viewport = window.visualViewport;
    return send.top >= viewport.offsetTop && send.bottom <= viewport.offsetTop + viewport.height;
  });
  assert.equal(await manager.evaluate(() => {
    const pad = document.querySelector('.voice-pad');
    const original = pad.dataset.phase;
    const colors = new Set(['listening', 'processing', 'speaking'].map(phase => {
      pad.dataset.phase = phase;
      return getComputedStyle(pad).backgroundColor;
    }));
    pad.dataset.phase = original;
    return colors.size;
  }), 3);
  await manager.fill('#transcript', 'Assign Test lighting desk to production by 7 PM tomorrow');
  await manager.click('Send command');
  await manager.waitFor('Structured proposal fields', () => {
    const proposal = document.querySelector('.proposal-panel');
    return proposal?.textContent.includes('Test lighting desk') && proposal.textContent.includes('IST');
  });
  await manager.layout('Voice proposal review');
  await manager.fill('#transcript', 'Pending critical tasks batao');
  await manager.click('Send edited command');
  await manager.waitFor('Critical task result and unchanged proposal', () =>
    document.querySelector('.intelligence-results')?.textContent.includes('Layout fixture task') &&
    document.querySelector('.proposal-panel')?.textContent.includes('Test lighting desk'));
  await manager.layout('Intelligence results');
  await manager.click('Confirm', '.proposal-panel');
  await manager.waitFor('Confirmed proposal clears', () => document.querySelector('.bubble.created') &&
    !document.querySelector('.proposal-panel'));
  for (const section of ['Task board', 'Teams', 'Itinerary', 'Issues', 'Notifications']) {
    await manager.click(section, 'nav');
    await manager.waitFor(section, label => !![...document.querySelectorAll('main h1')].find(el => el.textContent === label), section);
    await manager.layout(section);
  }
  const member = await newPage();
  await signIn(member, 'layout-member');
  await member.click('Open event');
  await member.text('Team member overview');
  await member.text('My upcoming work');
  await member.text('Team readiness');
  await member.layout('Team member overview');
  await member.click('Try an example');
  assert.match(await member.evaluate(() => document.querySelector('#transcript').value), /complete/i);
  await member.click('My Tasks', 'nav');
  await member.layout('My Tasks');
  const complete = 'Complete Layout fixture task';
  await member.click(complete);
  await member.waitFor('Manual confirmation', () => document.querySelector('dialog[open]') !== null);
  assert.equal(await member.evaluate(() => document.querySelector('.voice-pad').dataset.phase), 'idle');
  await member.layout('Manual completion dialog');
  await member.click('Confirm complete', 'dialog');
  await member.text('Task completed.');
  await manager.send('Page.bringToFront');
  await manager.click('Overview', 'nav');
  const title = complete.replace(/^Complete /, '');
  await manager.waitFor('Manager sees member completion from polling', title => [...document.querySelectorAll('.activity-row')]
    .some(row => row.textContent.includes(title) && row.textContent.includes('Completed')), title);
  await manager.waitFor('Manager readiness updates after member completion', () =>
    document.querySelector('.readiness-card .status-pill')?.textContent === 'Ready');
  assert.deepEqual(runtimeErrors, []);
  console.log(JSON.stringify({ browser: (await command('Browser.getVersion')).product, widths, checked, synchronized: true }));
} finally {
  try {
    await Promise.race([command('Browser.close'), new Promise(resolve => {
      setTimeout(resolve, 2000).unref();
    })]);
  } finally {
    ws.close();
  }
}
