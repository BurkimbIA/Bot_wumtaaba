'use strict';
const form = document.querySelector('#synthesis');
const field = document.querySelector('#text');
const statusText = document.querySelector('#status');
const audio = document.querySelector('#audio');
let audioUrl;
form.addEventListener('submit', async event => {
  event.preventDefault();
  const button = form.querySelector('button');
  if (button.disabled) return;
  button.disabled = true;
  const start = performance.now();
  audio.pause();
  audio.hidden = true;
  statusText.textContent = 'Synthèse en cours sur le Mac…';
  try {
    const response = await fetch('/admin/api/tts', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: field.value})
    });
    if (!response.ok) {
      const failure = await response.json();
      throw Error(failure.detail || 'La synthèse a échoué.');
    }
    const wav = await response.blob();
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = URL.createObjectURL(wav);
    audio.src = audioUrl;
    audio.hidden = false;
    const seconds = ((performance.now() - start) / 1000).toLocaleString('fr-FR', {maximumFractionDigits: 1});
    statusText.textContent = 'Audio prêt en ' + seconds + ' s.';
  } catch (error) {
    statusText.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
