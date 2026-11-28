'use strict';
const endpoint = '/admin/api/tts/ecoute';
const statusBox = document.getElementById('status');
const finish = document.getElementById('close');
let campaign;
async function api(path, body) {
  const opts = body === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
  const res = await fetch(endpoint + path, opts);
  if (!res.ok) {
    const data = await res.json().catch(()=>({}));
    throw Error(data.detail || 'Requête indisponible.');
  }
  return res.json();
}
function element(tag,text,parent) {
  const node = document.createElement(tag);
  if (text) node.textContent=text;
  if (parent) parent.append(node);
  return node;
}
function button(text,parent,action) {
  const b=element('button',text,parent); b.type='button'; b.onclick=action; return b;
}
function track(parent,label,token,title) {
  const box=element('section','',parent);box.className='track';element('h3',label,box);
  const a=element('audio','',box);a.controls=true;a.preload='metadata';a.setAttribute('aria-label',title+' — '+label);
  a.src=endpoint+'/audio/'+encodeURIComponent(token);
  const err=element('small','',box);err.setAttribute('role','status');
  const retry=button('Réessayer',box,()=>a.load());retry.hidden=true;
  a.onerror=()=>{err.textContent='Lecture indisponible. Comparaison incomplète.';retry.hidden=false;};
  a.onloadedmetadata=()=>{err.textContent='';retry.hidden=true;};
  const d=element('details','',box);element('summary','Boucler sur un passage',d);
  const controls=element('div','',d);controls.className='bounds';
  function bound(name) {const l=element('label',name,controls),i=element('input','',l);i.type='number';i.min='0';i.step='0.01';return i;}
  const from=bound('Début (s)'),to=bound('Fin (s)');from.value='0';
  const message=element('small','',d);message.id='err-'+token;message.setAttribute('role','status');
  for(const i of [from,to])i.setAttribute('aria-describedby',message.id);
  let loop=null;
  const actions=element('div','',d);actions.className='actions';
  button('Réécouter le passage',actions,async()=>{
    const start=from.valueAsNumber,end=to.valueAsNumber;
    if (!(start>=0 && end>start && end<=a.duration)){message.textContent='Choisis une fin après le début, dans la durée de cette piste.';return;}
    loop={start,end};a.currentTime=start;
    try{await a.play();message.textContent='Boucle active.';}catch{loop=null;message.textContent='Lecture indisponible. Réessayer.';}
  });
  button('Arrêter la boucle',actions,()=>{loop=null;a.pause();message.textContent='';});
  a.ontimeupdate=()=>{if(loop && !a.paused && a.currentTime>=loop.end)a.currentTime=loop.start;};
  a.onended=()=>{if(loop){a.currentTime=loop.start;a.play().catch(()=>{loop=null;});}};
}
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>{if(a!==e.target)a.pause();}),true);
function voting(p,parent) {
  const form=element('form','',parent), fs=element('fieldset','',form);
  element('legend','Quelle lecture préfères-tu ?',fs);
  for(const [value,label] of Object.entries({A:'A',B:'B',C:'C',equivalents:'Équivalentes',incertain:'Incertain'})){
    const l=element('label','',fs),r=element('input','',l);r.type='radio';r.name='vote';r.value=value;r.required=true;
    r.checked=p.vote===value;l.append(document.createTextNode(label));
  }
  const l=element('label','Mot ou passage qui a motivé ton choix',form),note=element('textarea','',l);
  note.maxLength=2000;note.value=p.note;
  const save=element('button','Enregistrer mon vote',form);save.className='primary';
  const msg=element('p',p.vote?'Vote enregistré.':'',form);msg.setAttribute('role','status');
  fs.disabled=note.disabled=save.disabled=campaign.closed;
  form.onsubmit=async e=>{
    e.preventDefault();save.disabled=true;
    const vote=new FormData(form).get('vote');
    try{
      const reply=await api('/votes/'+encodeURIComponent(p.id),{campaign:campaign.campaign,vote,note:note.value,revision:p.revision});
      p.vote=vote;p.revision=reply.revision;msg.textContent='Vote enregistré.';finish.disabled=!campaign.phrases.every(x=>x.vote);
    }catch(err){msg.textContent='Vote non enregistré. '+err.message;}finally{save.disabled=false;}
  };
}
async function reveal() {
  const {ecoutes}=await api('/resultats');const details=document.getElementById('details');details.replaceChildren();
  const names={baseline:'V4 seul',rules:'Sélection par règles',neon:'Pilotage par Neon'};
  for(const row of ecoutes){
    element('h3',row.extrait,details);element('p','Préférence enregistrée : '+(names[row.preference]||row.vote),details);
    if(row.texte_attendu)element('p','Texte attendu : '+row.texte_attendu,details);
    if(row.original_asr?.transcript)element('p','Neon sur l’original : '+row.original_asr.transcript,details);
    for(const [letter,item] of Object.entries(row.lectures)){
      const d=element('details','',details);element('summary',letter+' · '+names[item.condition],d);
      const {asr,acoustics}=item.mesures;
      if(asr)element('p','Neon sur la synthèse : '+asr.transcript,d);
      if(acoustics?.status==='ok')element('p','Mouvement final : original '+acoustics.reference.delta_st+' demi-tons, synthèse '+acoustics.candidate.delta_st+' demi-tons.',d);
      else if(acoustics?.reason)element('p','Mesure incertaine : '+acoustics.reason,d);
      const trace=element('details','',d);element('summary','Consulter les mesures et les traces',trace);
      element('pre',JSON.stringify(item.mesures,null,2),trace);
    }
  }
  document.getElementById('results').hidden=false;
}
async function load() {
  campaign=await api('');
  const list=document.getElementById('phrases');list.replaceChildren();
  for(const p of campaign.phrases){
    const article=element('article','',list);element('h2',p.title,article);
    const grid=element('div','',article);grid.className='tracks';
    for(const label of ['Original','A','B','C'])track(grid,label,p.tracks[label],p.title);
    voting(p,article);
  }
  finish.hidden=campaign.closed;finish.disabled=!campaign.phrases.every(p=>p.vote);
  statusBox.textContent=campaign.closed?'Écoutes clôturées.':'';
  if(campaign.closed)await reveal();
}
finish.onclick=async()=>{finish.disabled=true;try{await api('/cloture',{campaign:campaign.campaign});await load();}
  catch(err){statusBox.textContent=err.message;finish.disabled=false;}};
load().catch(e=>{statusBox.textContent=e.message;});
