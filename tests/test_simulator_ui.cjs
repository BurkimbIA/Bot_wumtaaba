const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../src/bot_wumtaaba/static/simulator.js'), 'utf8');

class Element {
  constructor() { this.children = []; this.value = ''; this.textContent = ''; }
  get childNodes() { return this.children; }
  get firstChild() { return this.children[0]; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute() {}
  removeAttribute() {}
}

async function page(recoveryStatus = 200, catalog = {}) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  get('send').append(new Element());
  get('provider').value = 'mac';
  const calls = [];
  let sessions = 0;
  const response = (data, status = 200) => ({ok: status < 400, status, json: async () => data});
  const document = {getElementById: get, createElement: () => new Element(), querySelectorAll: () => []};
  const fetch = async (url, options) => {
    if (!options) return response(url.endsWith('/models') ? catalog : {});
    const route = url.split('/').pop();
    calls.push({route, body: JSON.parse(options.body)});
    if (route !== 'session') return response({detail: 'Expirée'}, 410);
    sessions++;
    if (sessions === 2 && recoveryStatus !== 200) return response({detail: 'Indisponible'}, recoveryStatus);
    return response({session_id: 'session-' + sessions, replies: [{type: 'text', text: {body: 'Menu'}}]});
  };
  class FileReader {
    readAsDataURL() { this.result = 'data:audio/wav;base64,QQ=='; this.onload(); }
  }
  vm.runInNewContext(source, {document, fetch, window: {addEventListener() {}}, URL, FileReader});
  await new Promise(resolve => setImmediate(resolve));
  return {get, calls};
}

async function expiredSession(recoveryStatus = 200) {
  const {get, calls} = await page(recoveryStatus);
  const oldReply = get('chat').firstChild;
  get('stages').append(new Element());
  get('message').value = 'Mon brouillon';
  get('transcription-model').value = 'antigravity/carbon';
  get('mo-fr-model').value = 'antigravity/carbon';
  const file = Object.assign(new Blob(['A'], {type: 'audio/wav'}), {name: 'vente.wav'});
  get('audio-file').files = [file];
  get('audio-file').onchange();
  return {get, calls, oldReply};
}

for (const trigger of ['turn', 'reset']) {
  test('Expired ' + trigger + ' restores the menu without replaying the message or clearing the composer', async () => {
    const {get, calls, oldReply} = await expiredSession();
    const audioUrl = get('input-audio').src;
    if (trigger === 'turn') await get('composer').onsubmit({preventDefault() {}});
    else await get('reset-session').onclick();
    assert.deepEqual(calls.map(c => c.route), ['session', trigger, 'session']);
    assert.equal(calls[1].body.session_id, 'session-1');
    assert.deepEqual(calls[2].body, {});
    assert.equal(get('chat').children.length, 1);
    assert.notEqual(get('chat').firstChild, oldReply);
    assert.equal(get('stage-count').textContent, '0');
    assert.equal(get('input-audio').src, audioUrl);
    assert.equal(get('audio-preview').hidden, false);
    assert.equal(get('message').value, 'Mon brouillon');
    assert.equal(get('provider').value, 'mac');
    assert.equal(get('transcription-model').value, 'antigravity/carbon');
    assert.equal(get('mo-fr-model').value, 'antigravity/carbon');
    assert.match(get('chat-status').textContent, /Reprenez le parcours/);
    assert.equal(get('send').disabled, false);
    await get('composer').onsubmit({preventDefault() {}});
    assert.equal(calls[3].body.session_id, 'session-2');
    assert.equal(calls[3].body.audio_base64, 'QQ==');
    URL.revokeObjectURL(audioUrl);
  });
}

test('A failed replacement session can be retried without uploading the pending vocal', async () => {
  const {get, calls} = await expiredSession(503);
  await get('reset-session').onclick();
  assert.equal(get('send').disabled, true);
  assert.equal(get('chat').children.length, 0);
  assert.equal(get('reset-session').disabled, false);
  await get('reset-session').onclick();
  assert.deepEqual(calls.map(c => c.route), ['session', 'reset', 'session', 'session']);
  assert.equal(get('send').disabled, false);
  assert.equal(get('audio-preview').hidden, false);
  URL.revokeObjectURL(get('input-audio').src);
});

test('The simulator picks Neon on the Mac when available and preserves a manual Carbon selection', async () => {
  const choices = ['local-native', 'antigravity/carbon', 'antigravity/neon'].map((id, index) => ({
    id, label: id, default: index === 0, available: true,
  }));
  const {get} = await page(200, {transcription: choices, translation: choices});
  assert.equal(get('transcription-model').value, 'antigravity/neon');
  assert.equal(get('mo-fr-model').value, 'antigravity/neon');
  get('transcription-model').value = 'antigravity/carbon';
  get('provider').onchange();
  assert.equal(get('transcription-model').value, 'antigravity/carbon');
  assert.equal(get('mo-fr-model').value, 'antigravity/neon');

  const productionChoices = choices.slice(0, 1);
  const production = await page(200, {transcription: productionChoices, translation: productionChoices});
  assert.equal(production.get('transcription-model').value, 'local-native');
  assert.equal(production.get('mo-fr-model').value, 'local-native');
});
