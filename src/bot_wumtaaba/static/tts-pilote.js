'use strict';
const endpoint = '/admin/api/tts/pilote';
const labels = {pending: 'À réviser', approved: 'Validé', rejected: 'Écarté'};
let clips = [];

function updateProgress() {
  const approved = clips.filter(clip => clip.review.status === 'approved').length;
  const rejected = clips.filter(clip => clip.review.status === 'rejected').length;
  document.querySelector('#progress').textContent =
    clips.length + ' extraits · ' + approved + ' validés · ' + rejected + ' écartés';
  document.querySelector('#export').hidden = approved === 0;
}

function timestamp(seconds) {
  const time = Math.floor(seconds);
  return Math.floor(time / 60) + ':' + String(time % 60).padStart(2, '0');
}

function render(clip, index) {
  const card = document.querySelector('#clip-template').content.firstElementChild.cloneNode(true);
  const find = selector => card.querySelector(selector);
  const title = 'Extrait ' + (index + 1) + ' · ' + timestamp(clip.start) + '–' + timestamp(clip.end);
  find('h2').textContent = title;
  find('audio').src = endpoint + '/audio/' + encodeURIComponent(clip.id);
  find('audio').setAttribute('aria-label', title);
  find('.carbon').textContent = clip.carbon || 'Passage non identifié.';
  find('.note').textContent = clip.carbon_note || '';
  find('.neon').textContent = clip.neon || 'Transcription indisponible.';
  find('.clip-status').textContent = labels[clip.review.status];
  const field = find('textarea');
  field.value = clip.review.revision ? clip.review.text : (clip.neon || '');
  const buttons = Array.from(card.querySelectorAll('button'));
  field.addEventListener('input', () => { find('.message').textContent = 'Modifications à enregistrer.'; });
  async function save(status) {
    if (status === 'approved' && !field.value.trim()) {
      find('.message').textContent = 'Renseignez les mots entendus pour valider.';
      field.focus();
      return;
    }
    buttons.forEach(button => { button.disabled = true; });
    field.readOnly = true;
    try {
      const response = await fetch(endpoint + '/review/' + encodeURIComponent(clip.id), {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({status, text: field.value, revision: clip.review.revision})
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.detail || 'Enregistrement impossible.');
      clip.review = result;
      field.value = result.text;
      find('.clip-status').textContent = labels[result.status];
      find('.message').textContent = 'Enregistré sur ce Mac.';
      updateProgress();
    } catch (error) {
      find('.message').textContent = error.message;
    } finally {
      field.readOnly = false;
      buttons.forEach(button => { button.disabled = false; });
    }
  }
  for (const button of buttons) button.addEventListener('click', () => save(button.dataset.action));
  return card;
}

async function load() {
  try {
    const response = await fetch(endpoint);
    const data = await response.json();
    if (!response.ok) throw Error(data.detail || 'Chargement impossible.');
    clips = data.clips;
    document.querySelector('#clips').replaceChildren(...clips.map(render));
    updateProgress();
  } catch (error) { document.querySelector('#progress').textContent = error.message; }
}
load();
