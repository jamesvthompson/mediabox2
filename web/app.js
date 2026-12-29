'use strict';

// All remote values are text. Never interpolate server output into event handlers or CSS.
const $ = (selector, root=document) => root.querySelector(selector);
const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({"'":'&#39;', '"':'&quot;', '&':'&amp;', '<':'&lt;', '>':'&gt;'})[c]);
const lines = values => values.map(item => `<li>${esc(item)}</li>`).join('');
const copy = data => JSON.parse(JSON.stringify(data));
const pageNames = {stacks:'Stacks', home:'Home', apps:'Applications', storage:'Storage', maintenance:'Maintenance', settings:'Settings'};
const validName = /^[a-z0-9][a-z0-9_-]{0,47}$/;
const href = (id, name=stack) => `#${id}${name&&id!=='stacks'?'/'+encodeURIComponent(name):''}`;
const catalogScope = () => !!(stack && state.config);
const scoped = (path,query='') => `${path}?stack=${encodeURIComponent(stack)}${query?'&'+query:''}`;
let stack='', navigation=0;
const folders = {MOVIEDIR:'Movies', TVDIR:'TV shows', MUSICDIR:'Music', MISCDIR:'Other media', DLDIR:'Downloads'};
const glyphs = {
  route:'M8 5H16a3.5 3.5 0 1 1 0 7H8a3.5 3.5 0 0 0 0 7h8M7 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0M15 16l4 3-4 3',
  stacks:'m2 8 10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5',
  home:'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-8H9v8H4a1 1 0 0 1-1-1Z',
  apps:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  storage:'M3 13 6 4h12l3 9v7H3zM3 13h18M7 16.5h.2m3 0h.2',
  maintenance:'M4 20a2.1 2.1 0 0 1 0-3l7-7a6 6 0 0 1 7-7l-4 4 3 3 4-4a6 6 0 0 1-7 7l-7 7a2.1 2.1 0 0 1-3 0Z',
  settings:'M10 2h4l.6 2.8 2.1 1.3 2.7-.8 2 3.4-2.1 2v2.6l2.1 2-2 3.4-2.7-.8-2.1 1.3L14 22h-4l-.6-2.8-2.1-1.3-2.7.8-2-3.4 2.1-2v-2.6l-2.1-2 2-3.4 2.7.8 2.1-1.3ZM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0',
  logout:'M11 3H4v18h7m5-14 5 5-5 5m5-5H9',
  refresh:'M21 12a9 9 0 1 1-3-6.7L21 8m0-6v6h-6',
  right:'M4 12h16m-6-6 6 6-6 6', left:'M20 12H4m6-6-6 6 6 6',
  close:'m6 6 12 12M18 6 6 18', external:'M13 4h7v7M20 4 9 15m0-11H4v16h16v-5',
  check:'m4 12 5 5L20 6', plus:'M12 4v16M4 12h16', play:'M6 3v18l15-9z',
  activity:'M2 12h5l3-8 4 16 3-8h5', layers:'m2 8 10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5',
  household:'M3 20v-2c0-6 12-6 12 0v2M9 4a3.5 3.5 0 1 0 .01 0M16 4c4 0 4 7 0 7m2 3q4 0 4 6',
  folder:'M3 5h7l2 3h9v12H3Z', search:'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
  warning:'M2 20 12 3l10 17H2Z M12 9v4m0 3v.3', time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
  server:'M3 4h18v6H3zM3 14h18v6H3zM7 7h.5M7 17h.5',
  shield:'M12 2 20 5v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-5',
  more:'M5 12h.5m6.5 0h.5m6.5 0h.5', chevron:'m9 5 7 7-7 7', minus:'M4 12h16',
};
const icon = name => glyphs[name] ? `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${glyphs[name]}"/></svg>` : '';
const brand = () => `<span class="brand">${$('#emblem').innerHTML}Mediabox</span>`;
const btn = (id, label, glyph='', flavor='', key='') =>
  `<button type="button" class="${flavor}" data-do="${id}" data-key="${esc(key)}">${icon(glyph)}${esc(label)}</button>`;
const tool = (id, title, glyph, key='') =>
  `<button type="button" class="tool" title="${esc(title)}" aria-label="${esc(title)}" data-do="${id}" data-key="${esc(key)}">${icon(glyph)}</button>`;
const submit = (label, id='') => `<button type="submit" class="primary" ${id?`id="${id}"`:''}>${esc(label)}${icon('right')}</button>`;
const options = (object, value) => Object.entries(object).map(([key,label]) =>
  `<option value="${esc(key)}" ${key===value?'selected':''}>${esc(label)}</option>`).join('');
const details = (label, text) => `<details><summary>${esc(label)}</summary>${text}</details>`;
const field = (label, name, attrs) => `<label class="field">${esc(label)}<input name="${name}" ${attrs}></label>`;
const pw = (label='New password', name='password', current=false, optional=false) =>
  field(label,name,`type="password" maxlength="256" ${current?'':'minlength="12"'} ${optional?'':'required'} autocomplete="${current?'current':'new'}-password"`);
const credentials = () => `${pw('Password · 12 characters minimum')}${pw('Confirm password','confirm')}`;
const check = (name,label,on=false,value='1') => `<label class="check"><input type="checkbox" name="${name}" value="${esc(value)}" ${on?'checked':''}>${esc(label)}</label>`;
const warn = message => message?`<div class="alert">${icon('warning')}<div>${esc(message)}</div></div>`:'';
const listText = values => values?.length?`<ul>${lines(values)}</ul>`:'';
const section = (title, text='', actions='') =>
  `<div class="section-title"><div><h2>${esc(title)}</h2>${text?`<p>${esc(text)}</p>`:''}</div>${actions}</div>`;
const bytes = n => {
  if (!Number.isFinite(n)) return 'Unknown';
  const i = Math.min(5, Math.max(0, Math.floor(Math.log(Math.max(1,n))/Math.log(1024))));
  return `${Number((n/1024**i).toFixed(1))} ${['B','KiB','MiB','GiB','TiB','PiB'][i]}`;
};
const when = t => Number.isFinite(new Date(t).getTime())?new Date(t).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'';
const idOf = id => state.apps?.find(a=>a.id===id);
const nameOf = id => idOf(id)?.name || id;
const selected = () => (state.apps||[]).filter(a=>a.selected);
const healthy = a => a.status==='running' && !['starting','unhealthy'].includes(a.health);
const pending = j => ['running','queued'].includes(j?.status);
const app = $('#app'), dialog = $('#dialog');
let session, state, page, draft, proposed, currentPlan, picker, task, activeJob, filter='installed';
let timer, noticeTimer, busy=false, expiry=0;

function notice(text) {
  clearTimeout(noticeTimer);
  $('#notice').textContent=text;
  noticeTimer=setTimeout(()=>$('#notice').textContent='',4200);
}
function error(text) {
  const root=dialog.open?dialog:app;
  $('#error')?.remove();
  const el=document.createElement('div');
  el.id='error';
  el.className='alert error';
  el.setAttribute('role','alert');
  el.tabIndex=-1;
  el.textContent=text;
  ($('[data-errors]',root)||root).prepend(el);
  el.focus();
}
function focusMain() {
  const main=$('#main');
  main?.focus({preventScroll:true});
  window.scrollTo(0,0);
}
function modal(title,html) {
  $('#error')?.remove();
  dialog.innerHTML=`<div class="modal-title"><h2 id="dialog-title">${esc(title)}</h2>${tool('close','Close','close')}</div><div data-errors></div>${html}`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop=0;
  $('input:not([type=checkbox]):not([type=radio]), #apply',dialog)?.focus({preventScroll:true});
}
function dismiss() {
  if (dialog.open) dialog.close();
  dialog.replaceChildren();
  proposed=currentPlan=picker=task=null;
}
async function api(path, data) {
  const opts={credentials:'same-origin',cache:'no-store',redirect:'error'};
  if (data!==undefined) {
    opts.method='POST';
    opts.headers={'Content-Type':'application/json','X-CSRF':session?.csrf||''};
    opts.body=JSON.stringify(data);
  }
  const response=await fetch('/api/'+path,opts);
  let body;
  try {body=await response.json();} catch {throw new Error('No response from the manager. Check the server and try again.');}
  if (response.status===401 && session?.role) {
    reset();
    session=await api('session');
    if (!session.role) auth();
  }
  if (!response.ok) throw new Error(body.error||'The request failed. Check your settings and try again.');
  return body;
}
function reset() {
  clearTimeout(timer);
  dismiss();
  session=state=draft=activeJob=undefined;
  stack='';
  navigation++;
  app.replaceChildren();
  filter='installed';
  $('#notice').textContent='';
  history.replaceState(null,'',location.pathname);
}
async function perform(fn) {
  if (busy) return;
  busy=true;
  $('#error')?.remove();
  const delay=setTimeout(()=>{document.body.classList.add('busy');},280);
  try {await fn();}
  catch(e) {error(e instanceof TypeError?'Could not reach the server. Check your connection and retry.':e.message);}
  finally {
    clearTimeout(delay);
    busy=false;
    document.body.classList.remove('busy');
    schedule();
  }
}
function auth() {
  document.title='Sign in · Mediabox';
  const paired=session.paired;
  const role=session.household?`<label class="field">Access<select name="role">${options({admin:'Administrator',household:'Household'},'admin')}</select></label>`:'';
  app.innerHTML=`<main class="auth" id="main" tabindex="-1">
    <div class="cover">${brand()}${$('#art').innerHTML}<div class="cover-label">${icon('server')} Your server, in one place</div></div>
    <div class="auth-body"><form id="${paired?'login':'pair'}">
      <div class="eyebrow">${paired?'Account access':'First connection'}</div>
      <h1>${paired?'Sign in':'Set up Mediabox'}</h1>
      <p>${paired?'Enter your password to open the server.':'Use the pairing code shown by the installer to create your administrator account.'}</p>
      <div data-errors></div>
      ${paired?role+pw('Password','password',true):
         field('Pairing code','code','required autocomplete="one-time-code" autocapitalize="none" spellcheck="false"')+credentials()}
      ${submit(paired?'Sign in':'Create administrator')}
    </form></div>
  </main>`;
}
function loading() {
  app.innerHTML=`<main id="main" class="waiting" data-errors><div class="wait-logo">Mediabox</div><p>Checking server status…</p>${btn('retry','Retry connection','refresh')}</main>`;
}
async function boot() {
  loading();
  session=await api('session');
  if (!session.role) return auth();
  await navigate();
}
// Remember the last launcher, but only open stacks still listed by this server.
function preferredStack(items) {
  const candidates=items.filter(item=>item.kind==='catalog' && !item.issue && item.services.length);
  let saved;
  try {saved=localStorage.getItem('mb-home');} catch { /* Private browsing */ }
  return candidates.find(item=>item.name===saved)||candidates[0];
}
async function navigate() {
  dismiss();
  const [id, name='']=location.hash.slice(1).split('/');
  page='stacks';
  stack='';
  if (session.role==='household') page='household';
  else if (id==='settings' && !name) page='settings';
  else if ((Object.hasOwn(pageNames,id) || ['compose','setup','import'].includes(id)) &&
           id!=='stacks' && validName.test(name)) {
    page=id;
    stack=name;
  }
  if (page!=='apps') filter='installed';
  draft=null;
  state=null;
  loading();
  try {await refresh(true);}
  catch (e) {
    if (session?.role && stack) {
      history.replaceState(null,'','#stacks');
      await navigate();
    }
    throw e;
  }
}
function route() {
  dismiss();
  if (catalogScope()) {
    if (!state.installed && !['maintenance','settings','import'].includes(page)) page='setup';
    if (state.installed && ['setup','import'].includes(page)) {
      page='home';
      history.replaceState(null,'',href(page));
    }
    if (page==='home' && state.installed) {
      try {localStorage.setItem('mb-home',stack);} catch { /* Remembering the stack is optional. */ }
    }
  }
  draft=null;
  render();
  focusMain();
}
const signOut = () => `<button type="button" id="logout" data-do="logout" class="tool" aria-label="Sign out" title="Sign out">${icon('logout')}</button>`;
function shell(title,subtitle,body,actions='',top='') {
  document.title=title+' · Mediabox';
  const admin=session.role==='admin';
  const nav=Object.entries(pageNames)
    .filter(([key])=>key==='stacks'||key==='settings'||catalogScope()&&(state.installed||key==='maintenance'))
    .map(([key,name])=>{
      const active=['compose','setup','import'].includes(page)?'stacks':page;
      return `<a href="${href(key,catalogScope()?stack:'')}" ${key===active?'aria-current="page"':''}>${icon(key)}${name}</a>`;
    }).join('');
  const breadcrumb=admin&&stack?`<a class="crumb" href="#stacks">Stacks</a>${icon('chevron')}<b>${esc(stack)}</b>`:
    `${icon('server')}${esc(state.host||'Server')}`;
  app.innerHTML=`<div class="shell ${admin?'':'household'}">
    <aside>${brand()}${admin?`<nav aria-label="Main">${nav}</nav>`:''}
      <div class="account"><span>${icon(admin?'shield':'household')}${admin?'Administrator':'Household'}</span>${signOut()}</div>
    </aside>
    <main id="main" tabindex="-1">
      <div class="bar"><span>${breadcrumb}</span>
        <div>${top}${tool('refresh','Refresh status','refresh')}</div>
      </div>
      <div class="page-title"><div><h1>${esc(title)}</h1>${subtitle?`<p>${esc(subtitle)}</p>`:''}</div>${actions}</div>
      <div data-errors></div>
      ${admin?jobBanner():''}
      ${admin?issueBanner():''}
      ${body}
    </main>
  </div>`;
}


const actionNames = {
  start:'Start',stop:'Stop',restart:'Restart',logs:'View logs',doctor:'Run diagnostics',
  benchmark:'Measure performance',backup:'Create backup',backups:'Check backup space',restore:'Restore backup',
  'gpu-test':'Test encoder','vpn-check':'Check VPN',connect:'Connect apps',probe:'Check connections',
  'storage-check':'Check storage',jellyfin:'Set up Jellyfin',apply:'Apply changes',install:'Install apps',
  update:'Update apps',import:'Import server',forget:'Forget stack',deploy:'Deploy stack',register:'Register stack'
};
const jobTitle = j => [actionNames[j.action]||j.action,j.stack&&j.stack!==stack?j.stack:''].filter(Boolean).join(' · ');
const latest = () => state.jobs?.find(pending)||state.jobs?.find(j=>j.id===activeJob)||state.jobs?.[0];
const jobLabel = j => ({success:'Complete',failed:'Failed',queued:'Queued',running:'In progress'})[j.status]||j.status;
function live() {
  try {return localStorage.getItem('mb-refresh')==='live';}
  catch {return false;}
}
function schedule() {
  clearTimeout(timer);
  if (!session?.role || !state || document.hidden || dialog.open) return;
  const working=pending(latest());
  if (!working && !(['home','stacks','compose'].includes(page)&&live())) return;
  timer=setTimeout(()=>perform(()=>refresh(false,true)),working?2400:30000);
}
async function refresh(initial=false,silent=false) {
  const previous=state, oldJob=state?latest():null;
  const request=++navigation;
  const endpoint=page==='household'?'state':stack&&page!=='compose'?scoped('state'):'stacks';
  const next=await api(endpoint);
  if (request!==navigation) return;
  if (initial && page==='stacks' && !location.hash) {
    const target=preferredStack(next.stacks);
    if (target) {
      stack=target.name;
      page='home';
      history.replaceState(null,'',href(page));
      return refresh(true);
    }
  }
  state=next;
  if (initial || !previous || previous.installed!==next.installed) {
    return route();
  }
  const latestJob=latest();
  if (pending(oldJob) && latestJob && !pending(latestJob)) notice(`${jobTitle(latestJob)} · ${jobLabel(latestJob)}`);
  if (page==='setup' && pending(oldJob) && !pending(latestJob)) return route();
  if (!silent && !pending(oldJob)) notice('Server status refreshed.');
  // Keep draft fields and their original revision while updating server observations.
  if (['storage','setup','settings','import'].includes(page) || document.activeElement?.matches('input,select') ||
      (silent && page==='stacks' && $('#stack-name[open],#advanced[open]'))) {
    for (const [selector,view] of [['#job',jobBanner],['#issues',issueBanner],['#drives',driveList]]) {
      const slot=$(selector);
      if (slot) slot.outerHTML=view();
    }
    return;
  }
  if (!dialog.open) render();
}
function issueBanner() {
  if (!state.issues?.length) return '<div id="issues" hidden></div>';
  return `<div id="issues" class="alert" role="alert">${icon('warning')}<div><b>Needs attention</b>${listText(state.issues)}</div></div>`;
}
function jobBanner() {
  const j=latest();
  if (!j) return '<div id="job"></div>';
  const status=j.status==='failed'?'error':pending(j)?'working':'done';
  return `<button id="job" type="button" class="job ${status}" data-do="job" data-key="${esc(j.id)}" data-state="${esc(j.status)}">
    ${pending(j)?'<span class="spinner"></span>':icon(j.status==='success'?'check':'warning')}
    <b>${esc(jobTitle(j))}</b><span>${esc(jobLabel(j))}</span>
    <small>${esc(when(j.started))}</small>${icon('chevron')}</button>`;
}
function showJob(id) {
  const j=state.jobs.find(row=>String(row.id)===id);
  if (!j) return;
  modal(jobTitle(j),`<p>${esc(jobLabel(j))} · ${esc(when(j.started))}</p>
    ${j.message?`<p>${esc(j.message)}</p>`:''}
    ${j.output?`<pre>${esc(j.output)}</pre>`:''}
    ${pending(j)?'<p>Work continues if you close this window. Refresh to see the latest status.</p>':''}
    <div class="actions">${btn('close','Close')}${pending(j)?btn('refresh-job','Refresh','refresh','primary',id):''}</div>`);
}
async function enqueue(path, data) {
  const job=await api(path,path==='action'?{...data,stack,...(page==='compose'?{kind:'compose'}:{})}:data);
  const returnToStacks=page==='stacks'||data.action==='forget';
  activeJob=job.id;
  dismiss();
  draft=null;
  if (returnToStacks) history.replaceState(null,'','#stacks');
  else if (catalogScope() && path==='apply') history.replaceState(null,'',href('home'));
  await navigate();
  if (state && pending(latest())) notice('Task started. You can close this window.');
}
function mark(a) {
  const hue=[...a.id].reduce((v,ch)=>v+ch.charCodeAt(0),0)%7;
  const monogram=(a.name.match(/[A-Z\d]/g)||[]).slice(0,2).join('')||a.name.slice(0,2).toUpperCase();
  const image=/^[\w.-]+\.png$/i.test(a.icon)?`<img alt="" loading="lazy" src="/icons/${esc(a.icon)}">`:'';
  return `<span class="mark color-${hue}" aria-hidden="true">${esc(monogram)}${image}</span>`;
}
document.addEventListener('error',e=>{if(e.target.matches?.('.mark img')) e.target.remove();},true);
function appStatus(a) {
  const good=healthy(a);
  const label=good?'Running':a.status==='running'?a.health:a.status||'Unknown';
  return `<span class="status ${good?'up':a.status==='stopped'?'':'caution'}">${esc(label)}</span>`;
}
function launchUrl(a) {
  try {
    const url=new URL(a.url);
    if (a.local || !/^https?:$/.test(url.protocol) || url.username || url.password ||
        /^(localhost|127\.|0\.0\.0\.0|\[::1\])/i.test(url.hostname)) return '';
    return url.href;
  } catch {return '';}
}
function launcher(a,url) {
  const open=url && (healthy(a) || (!a.status&&session.role==='household'));
  const name=`<span class="app-name">${esc(a.name)}</span>`;
  const primary=`${mark(a)}<span class="app-meta">${name}${a.status?appStatus(a):''}</span>`;
  const label=a.local?'Server only':url?'Unavailable':'No web page';
  return `<article class="launch">${open?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" data-launch="${esc(a.id)}">${primary}${icon('external')}</a>`:
    `<div>${primary}<small>${esc(label)}</small></div>`}
    ${session.role==='admin'?tool('app','Manage '+a.name,'more',a.id):''}</article>`;
}
function launcherSettings(apps) {
  const running=apps.filter(healthy).length, backups=state.backups?.length||0;
  return `<details id="launcher-settings">
    <summary>${icon('settings')}Settings${icon('chevron')}</summary>
    <nav aria-label="Stack settings">
      <a href="${href('apps')}" data-do="catalog">${icon('plus')}Add apps</a>
      ${btn('update-all','Update stack','refresh')}
      <a href="${href('apps')}">${icon('apps')}Manage apps <small>${running}/${apps.length} running</small></a>
      <a href="${href('storage')}">${icon('storage')}Storage <small>${esc(bytes(state.space?.free))} free</small></a>
      <a href="${href('maintenance')}">${icon('maintenance')}Maintenance <small>${backups} backup${backups===1?'':'s'}</small></a>
      <a href="${href('settings')}">${icon('settings')}Server settings</a>
    </nav>
  </details>`;
}
function closeLauncherSettings(event) {
  const menu=$('#launcher-settings[open]');
  if (!menu) return;
  if (event.key==='Escape') {
    menu.open=false;
    $('summary',menu).focus();
  } else if (!menu.contains(event.target) || event.type==='click' && event.target.closest('a,button')) {
    menu.open=false;
  }
}
document.addEventListener('click',closeLauncherSettings);
document.addEventListener('focusin',closeLauncherSettings);
document.addEventListener('keydown',event=>{if (event.key==='Escape') closeLauncherSettings(event);});

// Only a named catalog route loads a template configuration.
const nameInput = (name='') => field('Stack name','stack',
  `value="${esc(name)}" required maxlength="48" pattern="[a-z0-9][a-z0-9_\\-]{0,47}" title="Use lowercase letters, numbers, underscores or hyphens. Start with a letter or number." spellcheck="false" autocapitalize="none" autocomplete="off"`);
const stackLink = item => href(item.kind==='catalog'?'home':'compose',item.name);
function stacks() {
  const items=state.stacks||[];
  const services=items.flatMap(s=>s.services);
  const running=services.filter(s=>s.state==='running').length;
  const stats=items.length?`<div class="stats overview">
    ${[['layers',items.length,'Managed stacks'],['activity',running+' / '+services.length,'Services running'],['storage',bytes(state.space?.free),'Manager disk free']]
        .map(([glyph,value,label])=>`<div><span class="stat-symbol">${icon(glyph)}</span><div><strong>${esc(value)}</strong><small>${label}</small></div></div>`).join('')}
  </div>`:'';
  const cards=items.map(item=>{
    const services=item.services||[], up=services.filter(s=>s.state==='running').length;
    const label=item.kind==='catalog'?'App catalog':'Docker Compose';
    return `<a class="project" href="${stackLink(item)}">
      <span class="project-title"><span class="stat-symbol">${icon(item.kind==='catalog'?'apps':'layers')}</span>
        <span><b>${esc(item.name)}</b><small>${label}</small></span>${icon('chevron')}</span>
      <span class="status ${item.issue?'caution':up&&up===services.length?'up':''}">
      ${item.issue?'Needs attention':services.length?`${up} of ${services.length} running`:'No containers yet'}</span>
      <small>${esc(services.slice(0,5).map(s=>s.name).join(' · '))}${services.length>5?` · +${services.length-5}`:''}</small>
      ${item.issue?warn(item.issue):''}</a>`;
  }).join('');
  const discovered=state.unmanaged?.length?`<section class="panel">
    ${section('Other projects','These containers are visible to Docker and remain outside your managed stacks.')}
    ${state.unmanaged.map(item=>`<div class="row"><div><b>${esc(item.name)}</b><small>${esc(item.path)}</small></div>
      ${item.path?btn('new-compose','Register','plus','',item.path):'<small>Check the project directory</small>'}</div>`).join('')}</section>`:'';
  const intro='A stack is a group of apps you install and manage together. You can add more apps later.';
  const name=nextStackName(items);
  const start=`<div class="start-options">
    <button type="button" class="start-card guided" data-do="new-stack" data-key="guide">
      ${icon('route')}<b>Guide me</b>
      <span>Answer a few questions about your server. We’ll suggest a stack and explain each app.</span>
      <strong>Start walkthrough ${icon('right')}</strong>
    </button>
    <button type="button" class="start-card" data-do="new-stack" data-key="browse">
      ${icon('stacks')}<b>Browse stacks</b>
      <span>Compare ready-made setups for streaming, automation and monitoring, or pick apps yourself.</span>
      <strong>See all options ${icon('right')}</strong>
    </button>
  </div>
  <button type="button" class="option-row import-row" data-do="new-import">
    <span class="stat-symbol">${icon('folder')}</span>
    <span><b>Import Mediabox</b><small>Bring over settings and app data from the original Mediabox. Your media stays in place.</small></span>${icon('chevron')}
  </button>
  <details id="stack-name"><summary>Stack name · <span>${esc(name)}</span></summary>
    <p>Optional. Use lowercase letters, numbers, hyphens or underscores.</p>${nameInput(name)}
  </details>
  <details id="advanced"><summary>Advanced</summary>
    <p>Already have a Docker Compose project? Register its folder to manage the stack using your existing files.</p>
    ${btn('new-compose','Use Docker Compose','layers')}${discovered}
  </details>`;
  if (items.length) {
    shell('Stacks','',stats+section('Your stacks')+`<div class="projects">${cards}</div>`+
      section('Add a stack',intro)+start,'',live()?'<small class="status up">Live</small>':'');
  } else wizardShell('Set up your server',intro,start);
}
function wizardShell(title,subtitle,body,actions='') {
  shell(title,subtitle,body,actions);
  $('.shell').classList.add('onboarding');
}
function nextStackName(items) {
  const taken=new Set(items.map(s=>s.name));
  let name='my-stack';
  for (let i=2; taken.has(name); i++) name='my-stack-'+i;
  return name;
}
function startStack(mode) {
  const field=$('#stack-name input');
  if (!field.validity.valid || state.stacks.some(s=>s.name===field.value)) {
    $('#stack-name').open=true;
    field.focus();
    if (!field.reportValidity()) return;
  }
  checkName(field.value);
  location.hash=href('setup',field.value)+(mode==='browse'?'/browse':'');
}
function nameImport() {
  if (!state.legacy?.length) {
    modal('Import Mediabox',`<p>Approve the original installation folder and its media locations on the server first. If your library lives in the original content folder, rerun the installer with these options.</p>
      <pre>bash mediabox-install.sh --legacy "$HOME/mediabox" --storage "$HOME/mediabox/content"</pre>
      <p>Make an independent backup, stop the old stack and return here to review the import.</p>
      <div class="actions">${btn('close','Close')}</div>`);
    return;
  }
  modal('Import Mediabox',`<form id="name-stack">
    <p>Choose a name for the imported stack. Use lowercase letters, numbers, hyphens or underscores.</p>
    ${nameInput($('#stack-name input').value)}<div class="actions">${btn('close','Cancel')}${submit('Review services')}</div></form>`);
  $('[name=stack]',dialog).select();
}
function checkName(name) {
  if (!validName.test(name)) throw new Error('Enter a valid stack name.');
  if (state.stacks.some(s=>s.name===name)) throw new Error('That stack already exists. Open it from Stacks or choose a new name.');
}
function register(folder='') {
  const choices=state.available||[];
  const project=folder?choices.find(p=>p.path===folder):choices[0];
  if (!project) {
    modal('Use Docker Compose',`<p>Approve a trusted project folder on the server. Rerun the installer with the folder containing your Compose file.</p>
      <pre>bash mediabox-install.sh --project /srv/apps/example</pre>
      ${folder?`<p>Detected folder</p><code>${esc(folder)}</code>`:''}
      <p>The worker reads your files in place. Return here after the installer finishes.</p>
      <div class="actions">${btn('close','Close')}</div>`);
    return;
  }
  modal('Use Docker Compose',`<form id="register">
    <label class="field">Approved folder<select name="path" id="project-path">${choices.map(item=>`<option ${item===project?'selected':''} value="${esc(item.path)}">${esc(item.path)}</option>`).join('')}</select></label>
    ${nameInput(project.name)}
    <small>For an existing stack, match its Docker Compose project name.</small>
    <details ${project.files.length?'':'open'}><summary>Files, profiles and environment</summary>
      <label class="field">Compose files in order, one per line<textarea name="files" required spellcheck="false">${esc(project.files.join('\n'))}</textarea></label>
      <small>Use filenames relative to the approved folder. Include override files in the order you normally use them.</small>
      ${field('Profiles','profiles','placeholder="Separate names with commas" spellcheck="false" autocomplete="off"')}
      ${field('Environment file','envFile','placeholder="Default .env" spellcheck="false" autocomplete="off"')}</details>
    <p>Register to manage containers without starting them. Deploy to create or recreate services now.</p>
    ${warn('Only use files you trust. Check the Compose files, overrides and builds before granting them access to the server.')}
    <div class="actions"><button type="submit" value="register" class="primary">Review registration</button><button type="submit" value="deploy">Review deployment</button></div>
  </form>`);
}
async function reviewCompose(operation,params={}) {
  const name=params.stack||stack;
  const plan=await api('plan',{kind:'compose',stack:name,operation,...params});
  currentPlan=plan;
  expiry=Date.now()+600000;
  const label={register:'Register',deploy:'Deploy',update:'Update',restore:'Restore configuration'}[operation];
  const access=(plan.access||[]).map(bind=>`<div class="diff"><b>${esc(bind.app)} · ${bind.readonly?'Read only':'Read and write'}</b>
    <span><code>${esc(bind.source)}</code> → <code>${esc(bind.target)}</code></span></div>`).join('');
  const paths=Object.entries(plan.paths||{}).map(([k,v])=>`<div class="diff"><b>${esc(k)}</b><code>${esc(v)}</code></div>`).join('');
  modal(label+' · '+name,`<p>${esc(plan.summary)}</p>
    ${['add','change','remove'].map(k=>plan[k]?.length?`<div class="diff"><b>${({add:'Add',change:'Change',remove:'Remove'})[k]}</b><span>${esc(plan[k].join(', '))}</span></div>`:'').join('')}
    ${(plan.warnings||[]).map(warn).join('')}
    ${paths}
    ${plan.services?.length?details('Services',listText(plan.services)):''}
    ${plan.ports?.length?details('Network ports',listText(plan.ports)):''}
    ${access?details('Storage access',access):''}
    <div class="actions">${btn('close','Cancel')}<button class="primary" id="apply" type="button" data-do="apply">${label} ${icon('check')}</button></div>`);
}
function compose() {
  const item=state.stacks.find(s=>s.kind==='compose'&&s.name===stack);
  if (!item) return shell('Stack unavailable','',`<a href="#stacks" class="button">${icon('left')}View stacks</a>`);
  const controls=name=>`<div class="buttons">${btn('start','Start','play','',name)}${btn('restart','Restart','refresh','',name)}${btn('stop','Stop','minus','danger',name)}${btn('logs','Logs','activity','',name)}</div>`;
  const rows=item.services.map(s=>`<div class="row service"><div><b>${esc(s.name)}</b> ${appStatus({status:s.state})}
    <small>${esc((s.ports||[]).join(' · '))}</small></div>${controls(s.name)}</div>`).join('');
  const backups=(item.backups||[]).map(b=>`<div class="row"><b>${esc(b)}</b>${btn('restore-config','Restore','','',b)}</div>`).join('');
  shell(stack,'Docker Compose',`${item.issue?warn(item.issue):''}
    <div class="panel">${section('Project folder')}<code>${esc(item.path)}</code>
      <p>Deploy reads the current files and starts services. Update also pulls newer images. Start only starts existing containers.</p>
      ${controls('')}</div>
    <div class="panel">${section('Services')}${rows||'<p>Deploy this stack to create its containers.</p>'}</div>
    <div class="panel">${section('Configuration backups','Restore redeploys a saved configuration. The next deployment reads the original files again. Back up databases, application data and volumes separately.',btn('action','Back up configuration','layers','','backup'))}
      ${backups||'<p>No backups yet.</p>'}</div>
    <div class="panel">${section('Stop managing','Leave the project files and containers on the server.',btn('action','Forget stack','','danger','forget'))}</div>`,
    `<div class="inline">${btn('update-compose','Update','refresh')}${btn('deploy','Deploy','play','primary')}</div>`,
    live()?'<small class="status up">Live</small>':'');
}
function home() {
  const admin=session.role==='admin';
  const apps=admin?selected():state.apps;
  let tasks='';
  if (admin) {
    const jelly=apps.find(a=>a.id==='jellyfin');
    if (state.jellyfinNew && jelly && healthy(jelly))
      tasks+=`<div class="feature"><div><h2>Set up Jellyfin</h2><p>Create the first account and choose which media to scan.</p></div><button id="setup-jellyfin" type="button" data-do="jellyfin" class="primary">Set up Jellyfin ${icon('right')}</button></div>`;
    if (apps.some(a=>['sonarr','radarr'].includes(a.id)))
      tasks+=`<div class="row"><div><b>Library connections</b><p>Check your download client and media managers after signing in.</p></div>${btn('action','Check connections','activity','', 'probe')}</div>`;
  }
  // Polling can complete while a keyboard user is moving through Settings.
  const menu=$('#launcher-settings[open]');
  const focused=menu && $$('summary,a,button',menu).indexOf(document.activeElement);
  const links=[], services=[];
  for (const a of apps) {
    const url=launchUrl(a);
    (url?links:services).push(launcher(a,url));
  }
  const grid=cards=>cards.length?`<div class="launchers">${cards.join('')}</div>`:'';
  const title=admin?'Your apps':'Household apps';
  const emptyText=admin?'No applications installed. Open Settings to add apps.':'No apps are shared yet. Ask your administrator to choose apps in Settings.';
  const urgent=admin && (pending(latest()) || latest()?.status==='failed');
  document.title=`${admin?stack:title} · Mediabox`;
  app.innerHTML=`<div class="shell dashboard ${admin?'':'household'}">
    <header><div>${brand()}${admin?launcherSettings(apps):''}${signOut()}</div></header>
    <main id="main" tabindex="-1">
      <div class="bar">
        <span>${admin?`<a class="crumb" href="#stacks">${icon('stacks')} Stacks</a>${icon('chevron')}<b>${esc(stack)}</b>`:icon('household')+'Shared with you'}</span>
        <div>${admin&&live()?'<small class="status up">Live</small>':''}${tool('refresh','Refresh status','refresh')}</div>
      </div>
      <div data-errors></div>
      ${admin?issueBanner():''}${urgent?jobBanner():''}
      <h1>${title}</h1>
      ${apps.length?'':`<div class="empty">${emptyText}</div>`}
      ${grid(links)}
      ${services.length&&links.length?section('Other services'):''}${grid(services)}
      ${tasks}
      ${admin&&!urgent?jobBanner():''}
    </main>
  </div>`;
  if (admin && menu) {
    const updated=$('#launcher-settings');
    updated.open=true;
    $$('summary,a,button',updated)[focused]?.focus({preventScroll:true});
  }
}
function appDialog(id) {
  const a=idOf(id), url=launchUrl(a);
  const tip=a.tip;
  const lastPlayer=playerApps.includes(id)&&selected().filter(app=>playerApps.includes(app.id)).length===1;
  modal(a.name,`<div class="app-intro">${mark(a)}<div>${appStatus(a)}<p>${esc(a.description)}</p></div></div>
    <div id="app-advice" class="advice"></div>
    ${tip?`<div class="hint">${esc(tip)}</div>`:''}
    ${a.local?'<p>This page is local to the server. Use its browser or a trusted tunnel.</p>':''}
    <div class="buttons">${url&&healthy(a)?`<a class="button primary" target="_blank" rel="noopener noreferrer" href="${esc(url)}">Open ${esc(a.name)}${icon('external')}</a>`:''}
    ${id==='jellyfin'&&state.jellyfinNew&&healthy(a)?btn('jellyfin','Set up Jellyfin','right'):''}
    ${a.status==='running'?btn('stop','Stop','minus','',id)+btn('restart','Restart','refresh','',id):btn('start','Start','play','',id)}
    ${btn('logs','Logs','activity','',id)}${btn('update','Check for update','refresh','',id)}</div>
    ${lastPlayer?'<p class="hint">To replace this media server, add another one to the stack first.</p>':''}
    <div class="actions">${lastPlayer?'':btn('remove','Remove application','minus','danger',id)}${btn('close','Close')}</div>`);
  showAdvice($('#app-advice'),[id]);
}
const catalogApps=()=>state.apps.filter(a=>a.risk!=='legacy'||a.selected);
function catalogCards(setup=false) {
  const ids=setup?draft.config.services:state.config.services;
  const choices=catalogApps();
  const groups=[...new Set(choices.map(a=>a.category))].sort();
  const rows=choices.map(a=>{
    const id=esc(a.id), included=ids.includes(a.id);
    const risk=a.risk==='legacy'?'Legacy':a.risk==='admin'?'Administrative':'';
    const desc=a.description?.replace(a.name+' - ','');
    return `<article class="app-card" data-filter="${esc([a.id,a.name,a.description].join(' ').toLowerCase())}" data-group="${esc(a.category)}" data-installed="${included}">
      ${mark(a)}<div class="app-meta"><div class="inline"><b>${esc(a.name)}</b>${risk?`<small class="risk">${risk}</small>`:''}</div>
      <p>${esc(desc)}</p>${supportWarning(a.id)?`<small class="risk">${esc(supportWarning(a.id))}</small>`:''}${included&&!setup?appStatus(a):''}</div>
      ${setup?`<label class="check"><input type="checkbox" aria-label="Select ${esc(a.name)}" name="app" value="${id}" ${included?'checked':''}></label>`:
         (included?btn('app','Manage','','',a.id):btn('add','Add','plus','',a.id))}
      </article>`;
  });
  return `<div class="filters"><label class="search">${icon('search')}<input id="search" type="search" aria-label="Search applications" placeholder="Search applications"></label>
    <select id="category" aria-label="Filter by category">${options({'':'All categories',...Object.fromEntries(groups.map(g=>[g,g]))},'')}</select></div>
    <div class="catalog">${rows.join('')}</div><p class="empty" id="no-results" hidden>No matching applications.</p>`;
}
function filterApps() {
  if (!$('#search')) return;
  const term=$('#search').value.trim().toLowerCase(), group=$('#category').value;
  let found=0;
  for (const el of $$('.app-card')) {
    el.hidden=(page==='apps'&&filter==='installed'&&el.dataset.installed!=='true')||
      !el.dataset.filter.includes(term) || !!(group&&el.dataset.group!==group);
    if (!el.hidden) found++;
  }
  $('#no-results').hidden=found!==0;
}
function applications() {
  const tabs=`<div class="tabs">${[['installed','Installed',selected().length],['all','All apps',catalogApps().length]].map(([id,label,n])=>
   `<button type="button" aria-pressed="${id===filter}" data-do="filter" data-key="${id}">${label} · ${n}</button>`).join('')}</div>`;
  shell('Applications','Manage existing services or add more when you need them.',tabs+'<div id="installed-advice" class="advice" aria-live="polite"></div>'+catalogCards());
  showAdvice($('#installed-advice'),state.config.services);
  filterApps();
}


function withDependencies(ids) {
  const result=new Set(ids);
  for (const id of result) for (const dep of idOf(id)?.depends||[]) result.add(dep);
  return [...result];
}
function edit() {
  return {config:copy(state.config),update:[],legacy:''};
}
function poolFields(c) {
  const pools=[...new Set([...(state.drives||[]).filter(d=>d.pool).map(d=>d.mount||d.path),...Object.keys(c.members)])];
  return pools.map(path=>{
    const detected=state.drives?.find(d=>d.mount===path&&d.members?.length)?.members;
    return `<label class="field">Member disks for ${esc(path)} · one absolute path per line
      ${detected?`<small>Detected disks · ${esc(detected.join(', '))}</small>`:''}
      <textarea data-pool="${esc(path)}" spellcheck="false">${esc((c.members[path]||[]).join('\n'))}</textarea></label>`;
  }).join('');
}
function readPools(form,c) {
  for (const input of $$('[data-pool]',form)) {
    const paths=input.value.split('\n').map(line=>line.trim()).filter(Boolean);
    if (paths.length) c.members[input.dataset.pool]=paths;
    else delete c.members[input.dataset.pool];
  }
}
const pathKeys=ids=>new Set(ids.flatMap(id=>idOf(id)?.folderKeys||[]));
const playerApps=['plex','jellyfin','emby'];
const encoderApps=['plex','jellyfin'];
const optionalFolders=[...playerApps,'tdarr','tdarr-node','bazarr'];
// Dated upstream releases for offline comparisons. A live release supersedes the snapshot.
const releaseSnapshot={
  byparr:['2026-11-05','https://github.com/ThePhaseless/Byparr/releases/tag/v3.1.1'],
  delugevpn:['2025-04-28','https://pypi.org/project/deluge/2.2.0/'],
  emby:['2026-12-04','https://github.com/MediaBrowser/Emby.Releases/releases/tag/4.10.3.0'],
  filebrowser:['2026-07-27','https://github.com/filebrowser/filebrowser/releases/tag/v2.63.23'],
  flaresolverr:['2026-09-12','https://github.com/FlareSolverr/FlareSolverr/releases/tag/v3.5.2'],
  glances:['2026-12-24','https://github.com/nicolargo/glances/releases/tag/v5.0.1'],
  jackett:['2026-12-29','https://github.com/Jackett/Jackett/releases/tag/v0.25.350'],
  jellyfin:['2026-10-26','https://github.com/jellyfin/jellyfin/releases/tag/v12.4'],
  lidarr:['2026-10-26','https://github.com/Lidarr/Lidarr/releases/tag/v3.1.6.5079'],
  metube:['2026-12-25','https://github.com/alexta69/metube/releases/tag/2026.12.25'],
  netdata:['2026-12-29','https://github.com/netdata/netdata/releases/tag/v2.13.2'],
  nzbget:['2026-08-27','https://github.com/nzbgetcom/nzbget/releases/tag/v26.3'],
  nzbhydra2:['2026-12-21','https://github.com/theotherp/nzbhydra2/releases/tag/v9.6.0'],
  ombi:['2026-05-30','https://github.com/Ombi-app/Ombi/releases/tag/v4.53.10'],
  plex:['2026-12-01','https://forums.plex.tv/t/plex-media-server/30447/724'],
  prowlarr:['2026-12-20','https://github.com/Prowlarr/Prowlarr/releases/tag/v3.2.1.5871'],
  qbittorrentvpn:['2026-12-24','https://github.com/qbittorrent/qBittorrent/releases/tag/release-5.3.2'],
  radarr:['2026-12-20','https://github.com/Radarr/Radarr/releases/tag/v7.1.2.11103'],
  sabnzbd:['2026-12-14','https://github.com/sabnzbd/sabnzbd/releases/tag/5.2.0'],
  seerr:['2026-11-12','https://github.com/seerr-team/seerr/releases/tag/v3.5.2'],
  sonarr:['2026-09-16','https://github.com/Sonarr/Sonarr/releases/tag/v4.0.20.3014'],
  tubesync:['2026-12-28','https://github.com/meeb/tubesync/releases/tag/v0.20.2']
};

const retired={
  couchpotato:['This container image is no longer supported.','radarr','https://docs.linuxserver.io/deprecated_images/docker-couchpotato/'],
  headphones:['This container image is no longer supported.','lidarr','https://info.linuxserver.io/issues/2023-10-17-headphones/'],
  sickchill:['This container image is archived.','sonarr','https://github.com/linuxserver/docker-sickchill'],
  overseerr:['Overseerr and Jellyseerr have merged into Seerr.','seerr','https://docs.seerr.dev/blog/seerr-release/'],
  jellyseerr:['Jellyseerr and Overseerr have merged into Seerr.','seerr','https://docs.seerr.dev/blog/seerr-release/'],
  minio:['Original MinIO is archived. This template uses the Silo fork. Migrate objects separately.','','https://github.com/minio/minio'],
  filebrowser:['Upstream File Browser is archived and no longer receives security fixes.','','https://github.com/filebrowser/filebrowser']
};
const roles=[
  ['media servers',playerApps],
  ['request portals',['seerr','ombi','jellyseerr','overseerr']],
  ['Usenet downloaders',['sabnzbd','nzbget']],
  ['torrent downloaders',['qbittorrentvpn','delugevpn']],
  ['indexer managers',['prowlarr','jackett','nzbhydra2']],
  ['system monitors',['glances','netdata']],
  ['media processors',['fileflows','tdarr']],
  ['indexer helpers',['byparr','flaresolverr']],
  ['video downloaders',['metube','tubesync']],
  ['movie organizers',['couchpotato','radarr']],
  ['TV organizers',['sickchill','sonarr']],
  ['music organizers',['headphones','lidarr']]
];
const releases=new Map();
const lookups=new Map();
function releaseInfo(id) {
  const live=releases.get(id);
  const snapshot=releaseSnapshot[id];
  if (snapshot && !live?.archived && (!live?.date || (live.kind==='image' && live.date<=snapshot[0])))
    return {date:snapshot[0],source:snapshot[1],kind:'release',saved:true};
  return live||{};
}
function loadReleases(ids,refreshView) {
  const pendingIds=ids.filter(id=>!lookups.has(id) && !retired[id] && !releases.has(id));
  if (pendingIds.length) {
    const request=api('releases?apps='+pendingIds.join(',')).then(result=>{
      for (const id of pendingIds) {
        const info=result.apps?.[id];
        releases.set(id,info||{});
      }
    }).catch(()=>{}); // The installer also works offline.
    for (const id of pendingIds) lookups.set(id,request);
    request.then(()=>{
      for (const id of pendingIds) lookups.delete(id);
    });
  }
  const waiting=[...new Set(ids.map(id=>lookups.get(id)).filter(Boolean))];
  if (waiting.length) Promise.all(waiting).then(refreshView);
}
function supportWarning(id) {
  const info=releaseInfo(id);
  if (retired[id]) {
    const [message,alternative]=retired[id];
    return message+(alternative?` Consider ${nameOf(alternative)} for new setups.`:'');
  }
  if (info.archived) return 'The upstream repository is archived. Check for a supported replacement.';
  if (info.date && Date.now()-Date.parse(info.date)>365*86400000)
    return `Last known ${info.kind==='image'?'image update':'release'} was ${info.date}. Check maintenance status before using this app.`;
  return '';
}
function sourceLink(url,label) {
  return /^https:\/\/[a-z0-9.-]+\//i.test(url||'')?
    `<a target="_blank" rel="noopener noreferrer" href="${esc(url)}">${esc(label)}${icon('external')}</a>`:esc(label);
}
function newest(ids) {
  const eligible=ids.filter(id=>!retired[id]&&!releaseInfo(id).archived);
  const ranked=eligible.filter(id=>releaseInfo(id).date).sort((a,b)=>releaseInfo(b).date.localeCompare(releaseInfo(a).date));
  if (!ranked.length) return eligible.some(id=>lookups.has(id))?'Checking release dates…':'No comparable release dates available.';
  const info=releaseInfo(ranked[0]);
  const winners=ranked.filter(id=>releaseInfo(id).date===info.date);
  const mixed=ranked.some(id=>releaseInfo(id).kind!==info.kind);
  const label=mixed?'Latest activity':info.kind==='image'?'Newest image update':'Newest release';
  const partial=eligible.length>ranked.length;
  return `<b>${label}${partial?' with a known date':''} · ${esc(winners.map(nameOf).join(' / '))}</b>
    ${ranked.some(id=>releaseInfo(id).saved)?'<small>Includes saved release dates from Dec 29, 2026.</small>':''}
    ${partial?'<small>Some dates are unavailable.</small>':''}
    <small class="release-links">${ranked.map(id=>{
      const row=releaseInfo(id);
      return sourceLink(row.source,`${nameOf(id)} · ${row.kind==='image'?'image ':''}${row.date}`);
    }).join('')}</small>`;
}
function incompatible(ids) {
  const conflicts=[];
  for (let i=0;i<ids.length;i++) {
    const a=ids[i];
    for (const b of ids.slice(i+1)) {
      const common=idOf(a)?.published?.find(port=>idOf(b)?.published?.includes(port));
      const exclusive=state.exclusive?.some(pair=>pair.includes(a)&&pair.includes(b));
      if (common || exclusive) conflicts.push({a,b,port:common?.split(':')[1]});
    }
  }
  return conflicts;
}
function showAdvice(slot,ids,mode='review') {
  if (!slot) return;
  const conflicts=incompatible(ids);
  const draw=()=>{
    if (!slot.isConnected || slot._selection!==ids) return;
    const messages=[];
    for (const {a,b,port} of conflicts) {
      const text=port?`both need port ${port}`:'cannot run together in this stack';
      const controls=mode==='setup'?[a,b].map((id,i)=>btn('drop-choice','Keep '+nameOf(id),'','',i?a:b)).join(''):'';
      messages.push(`<div class="collision"><b>${esc(nameOf(a))} and ${esc(nameOf(b))} ${esc(text)}.</b>
        <p>${mode==='add'?'Remove one from this stack before adding the other.':'Choose one to continue.'}</p>
        ${newest([a,b])}${controls?`<div class="buttons">${controls}</div>`:''}</div>`);
    }
    for (const id of ids) {
      const reason=supportWarning(id);
      if (reason) messages.push(`<div class="caution"><b>${esc(nameOf(id))}</b> · ${esc(reason)}
        ${sourceLink(retired[id]?.[2]||releaseInfo(id).source,'Source')}</div>`);
    }
    for (const [role,group] of roles) {
      const matching=ids.filter(id=>group.includes(id));
      if (matching.length<2 || conflicts.some(({a,b})=>matching.includes(a)&&matching.includes(b))) continue;
      messages.push(`<div><b>${esc(matching.map(nameOf).join(', '))}</b> · ${role}
        <p>You can keep them together. If you only need one, consider the most recent option.</p>
        ${newest(matching)}</div>`);
    }
    const html=messages.join('');
    if (html!==slot.innerHTML) slot.innerHTML=html;
  };
  slot._selection=ids;
  loadReleases(ids,draw);
  draw();
}

function storageInputs(c) {
  const keys=pathKeys(c.services);
  if (!keys.size) return '';
  const required=pathKeys(c.services.filter(id=>!optionalFolders.includes(id)));
  const libraries=pathKeys(c.services.filter(id=>playerApps.includes(id)));
  const optimize=c.services.some(id=>['sonarr','radarr','lidarr'].includes(id));
  const paths=Object.entries(folders).filter(([key])=>keys.has(key)).map(([key,title])=>{
    const fixed=key==='DLDIR'||required.has(key);
    const enabled=fixed||c.enabledPaths.includes(key);
    return `<div class="path" data-path="${key}">
      ${fixed?`<span class="check">${title}</span>`:check('enabled',title,enabled,key)}
      <div class="path-input"><input name="${key}" aria-label="${title} path" spellcheck="false" pattern="/.*" title="Enter an absolute server path" required value="${esc(c.paths[key])}" ${enabled?'':'disabled'}>
        ${tool('browse','Browse '+title,'folder',key)}</div>
      ${!libraries.has(key)?'':details('Additional folders',`<label class="field">One path per line<textarea name="extra-${key}" spellcheck="false" ${enabled?'':'disabled'}>${esc((c.extra[key]||[]).join('\n'))}</textarea></label>`)}
    </div>`;
  }).join('');
  return `<div class="panel">
      ${section('Application folders','Choose existing folders or enter full paths on the server.')}
      ${btn('find-folders','Find existing folders','search')}
      ${libraries.size?'<p>Additional library folders are mounted read-only. Review the paths inside each container before applying.</p>':''}
      ${paths}
      ${optimize||poolFields(c)?details('Advanced storage',`<div class="stack">
        ${optimize?check('optimized','Use a shared parent folder for hardlinks',c.optimized)+
        '<p>Place libraries and downloads together under one parent. Name the download folder <code>downloads</code>. This shares the common parent with participating apps. Use <code>/data/downloads/completed</code> there.</p>':''}
        ${poolFields(c)}
      </div>`):''}
    </div>`;
}
function driveList() {
  if (!state.drives?.length) return '<div id="drives" hidden></div>';
  return `<div id="drives" class="panel">${section('Mounted storage')}
   ${state.drives.map(d=>`<div class="drive"><div><b>${esc(d.path)}</b><small>${esc(d.fs)}${d.pool?' · Pool':''}${d.readonly?' · Read only':''}</small></div>
     <div><small>${bytes(d.free)} free of ${bytes(d.total)}</small>
     ${d.total>0?`<meter aria-label="Disk usage" min="0" max="${esc(d.total)}" value="${esc(d.total-d.free)}"></meter>`:''}</div></div>`).join('')}</div>`;
}
function storage() {
  if (!draft) draft=edit();
  const fields=storageInputs(draft.config);
  shell('Storage','Check mounted disks and application folders.',
    driveList()+(fields?`<form id="storage">${fields}<div class="actions">${submit('Review changes','review')}</div></form>`:
      '<p class="empty">This stack needs no additional folders.</p>'),
    btn('action','Check storage','storage','','storage-check'));
}
function readStorage(form,c) {
  const data=new FormData(form);
  const split=s=>(s||'').split('\n').map(line=>line.trim()).filter(Boolean);
  const toggles=$$('[name=enabled]',form).map(node=>node.value);
  c.enabledPaths=Object.keys(folders).filter(k=>toggles.includes(k)?data.getAll('enabled').includes(k):c.enabledPaths.includes(k));
  if (form.elements.namedItem('optimized')) c.optimized=data.has('optimized');
  for (const key in folders) {
    if (data.has(key)) c.paths[key]=data.get(key).trim();
    if (!form.elements.namedItem('extra-'+key)) continue;
    const extra=split(data.get('extra-'+key));
    if (extra.length) c.extra[key]=extra;
    else delete c.extra[key];
  }
  readPools(form,c);
}
function folderSuggestions(result) {
  const aliases={MOVIEDIR:['movies'], TVDIR:['tv','tvshows','tv shows'], MUSICDIR:['music','mp3'],
    MISCDIR:['misc'], DLDIR:['downloads']};
  const children=result.folders.map(path=>({path,name:path.split('/').pop()}));
  picker.matches={};
  const rows=Object.entries(aliases).map(([key,names])=>{
    const candidates=children.filter(d=>names.includes(d.name.toLowerCase())).map(d=>d.path);
    // Queue names are literal bind targets. A differently cased queue needs manual review.
    if (key==='DLDIR' && !candidates.length) {
      const queue=children.filter(d=>['completed','incomplete'].includes(d.name.toLowerCase()));
      if (queue.length && queue.every(d=>d.name===d.name.toLowerCase())) candidates.push(result.path);
    }
    const input=$('#storage').elements.namedItem(key);
    if (!input) return '';
    const reason=input.disabled?'Unchecked':candidates.length>1?'Multiple matches':!candidates.length?'No match':'';
    if (reason) return `<div class="diff"><b>${esc(folders[key])}</b><span>${reason} · unchanged</span></div>`;
    picker.matches[key]=candidates[0];
    return `<div class="diff">${check('matched',folders[key],true,key)}<code>${esc(candidates[0])}</code></div>`;
  });
  return `<p>Choose which paths to fill in. You can edit them before review. No files will be changed.</p>${rows.join('')}`;
}
async function browse(path) {
  const title=picker.find?'Find existing folders':'Choose a folder';
  modal(title,'<p>Finding folders…</p>');
  let result;
  try {result=await api(scoped('browse','path='+encodeURIComponent(path)));}
  catch(e) {
    if (picker) modal(title,`<p>You can enter the full server path in the storage form.</p>
      <div class="actions">${btn('close','Enter path manually')}</div>`);
    throw e;
  }
  if (!dialog.open || !picker) return;
  const preview=picker.find && result.path?folderSuggestions(result):'';
  const accept=picker.find?(preview && Object.keys(picker.matches).length?btn('fill-folders','Use selected folders','check','primary'):''):
    result.path?btn('pick','Use this folder','check','primary',result.path):'';
  modal(title,`<p>${esc(result.path||(picker.find?'Choose the parent folder containing your libraries.':'Available locations'))}</p>
    ${preview}
    ${picker.find?`<div class="actions">${btn('close','Cancel')}${accept}</div>`:''}
    <div class="folders">${result.path?btn('navigate','Up one level','left','',result.parent||''):''}
    ${result.folders.map(dir=>btn('navigate',result.path?dir.split('/').pop():dir,'folder','',dir)).join('')||'<p>No accessible subfolders.</p>'}</div>
    ${picker.find?'':`<div class="actions">${btn('close','Enter path manually')}${accept}</div>`}`);
}
// Keep the recipes and guided recommendations in one place. The most
// complete recipe uses the worker's family collection with two extra apps.
const automation=['sonarr','radarr','prowlarr'];
const familyApps=[...automation,'seerr'];
const presets={
  essential:{name:'Stream your library',icon:'play',apps:[],media:true,
    description:'Watch movies and shows you already have. Share your folders with one or more media servers.',
    needs:'Existing files or a folder you’ll fill later. No downloader needed.'},
  standard:{name:'Automated library',icon:'route',apps:automation,media:true,downloads:true,
    description:'Track movies and TV shows, then download and organize new releases automatically.',
    needs:'Choose one or more media servers and a downloader. Connect your sources after installation.'},
  family:{name:'Family requests',icon:'household',apps:familyApps,media:true,downloads:true,
    description:'Give everyone a place to request movies and shows. You approve requests and the library handles downloads.',
    needs:'Choose one or more media servers and a downloader. Connect Seerr to your library and invite people.'},
  complete:{name:'Complete media',icon:'stacks',apps:[...familyApps,'bazarr','uptimekuma'],media:true,downloads:true,
    description:'Combine streaming, automated downloads and family requests with subtitle searches and service alerts.',
    needs:'Choose one or more media servers and a downloader. Set up sources, subtitle providers and alerts in the apps.'},
  monitoring:{name:'Server monitoring',icon:'activity',apps:['uptimekuma','dozzle'],
    description:'Check which services are online and read container logs when something goes wrong.',
    needs:'Dozzle needs Docker access and opens on the server only. No media server required.'},
  custom:{name:'Pick individual apps',icon:'apps',apps:[],
    description:'Build your own stack. Search by app name or browse categories and add only what you want.',
    needs:'Start with one app or combine several. We’ll include any required companion apps.'}
};
const questions={
  guide:{title:'What would you like to do?',answers:[
    ['media','play','Watch movies and TV','Stream your own library at home or share it with family.'],
    ['monitoring','activity','Keep an eye on my server','Check uptime and look at logs when an app stops working.'],
    ['custom','apps','Choose my own apps','Browse the full catalog for tools, downloads, backups and more.']
  ]},
  media:{title:'How will you add movies and shows?',answers:[
    ['essential','folder','I’ll manage my files','I have folders to stream from, or I’ll add files myself.'],
    ['automate','route','Find and organize releases for me','I’ll connect my own sources and a Usenet or torrent downloader.']
  ]},
  automate:{title:'Which extras would help?',answers:[
    ['standard','check','Just automate my library','Track and organize releases for me. I’ll choose what to add.'],
    ['family','household','Let my family request movies and shows','Give people a search page and let me approve requests.'],
    ['complete','stacks','Add requests, subtitles and alerts','I also want to find subtitles and know when a service goes offline.']
  ]}
};
const appRoles={
  sonarr:'Tracks TV shows and organizes episodes.',radarr:'Tracks movies and organizes files.',
  prowlarr:'Manages the sources your apps search.',seerr:'Lets people request movies and shows for approval.',
  bazarr:'Finds subtitles for your movies and shows.',uptimekuma:'Checks service availability and sends alerts.',
  dozzle:'Shows live container logs on the server.'
};
const playerChoices={
  plex:'Use Plex apps and sign in with your Plex account.',
  jellyfin:'Host your own accounts and library on this server.',
  emby:'Connect your library to the Emby apps on your devices.'
};
const clientChoices={
  sabnzbd:'Usenet · Manage downloads in a web browser.',
  nzbget:'Usenet · Use NZBGet for your download queue.',
  qbittorrentvpn:'Torrents · Run qBittorrent through a PIA VPN.',
  delugevpn:'Torrents · Run Deluge through a PIA VPN.'
};
const mediaPreset=id=>!!presets[id]?.media;
const needsClient=()=>!!presets[draft.preset]?.downloads;
const missingPlayer=()=>mediaPreset(draft.preset)&&!draft.config.services.some(id=>playerApps.includes(id));
const missingClient=()=>needsClient()&&!draft.config.services.some(id=>Object.hasOwn(clientChoices,id));

function legacyImport() {
  const info=state.legacyInfo||{};
  const ids=info.targets||[];
  const pools=poolFields(state.config);
  const issue=info.issue||(!state.legacy?.length?'Approve the legacy project with the installer first.':'');
  const skipped=(info.manual||[]).filter(id=>!['homer','dashy'].includes(id));
  const dashboards=skipped.length<(info.manual||[]).length;
  const manual=(dashboards?'<p class="hint">Home replaces the old dashboards. Mediabox skips Homer and Dashy and leaves their files in place.</p>':'')+
    (skipped.length?warn('Handle these services separately. Their data stays in the old project. '+skipped.join(', ')):'');
  const form=`<form id="import" class="panel">
    ${field('Approved project folder','legacy',`readonly value="${esc(state.legacy?.[0])}"`)}
    ${section('Choose services','Keep an independent backup and stop your old stack. The original files stay in place. Dependencies are included at review.')}
    <div id="legacy-advice" class="advice" aria-live="polite"></div>
    <div class="inline">${btn('select-legacy','Select all','','','all')}${btn('select-legacy','Clear selection')}</div>
    <div class="choices">${ids.map(id=>check('legacyApp',nameOf(id),true,id)).join('')}</div>
    ${pools?details('MergerFS member disks',pools):''}
    <details id="legacy-credentials"><summary>Missing credentials</summary>
      <p>Only fill in values missing from the old configuration. Keep existing encryption keys to access old data.</p>
      ${Object.keys(secretLabels).map(key=>`<div data-legacy-key="${key}">${credentialFields([key])}</div>`).join('')}
    </details>
    <div class="actions">${submit('Review import','review-import')}</div></form>`;
  shell('Import Mediabox','Review the applications and paths from your original installation.',
    manual+warn(issue)+(ids.length&&state.legacy?.length?form:''));
  if ($('#import')) legacyCredentials();
}
function legacyCredentials() {
  const ids=withDependencies($$('[name=legacyApp]:checked').map(el=>el.value));
  const keys=new Set(ids.flatMap(id=>idOf(id)?.requires||[]));
  const extra={duplicati:['DUPLICATI_KEY','DUPLICATI_PASS'],speedtest:['SPEEDTEST_KEY'],tdarr:['TDARR_API_KEY','TDARR_ADMIN_PASS'],
               sqlitebrowser:['SQLITE_PASS'],delugevpn:['PIAUNAME','PIAPASS','MB_REGION'],qbittorrentvpn:['PIAUNAME','PIAPASS','MB_REGION']};
  const missing=ids.flatMap(id=>state.legacyInfo.requires?.[id]||[]);
  for (const key of missing) keys.add(key);
  for (const id of ids) for (const k of extra[id]||[]) keys.add(k);
  for (const row of $$('[data-legacy-key]')) {
    row.hidden=!keys.has(row.dataset.legacyKey);
    for (const input of $$('input,select',row)) input.disabled=row.hidden;
  }
  $('#legacy-credentials').hidden=!$('[data-legacy-key]:not([hidden])');
  $('#legacy-credentials').open=missing.length>0;
  $('#review-import').disabled=!ids.length||!!incompatible(ids).length;
  showAdvice($('#legacy-advice'),ids);
}
function stackCard(id,recommended=false) {
  const p=presets[id];
  const items=[
    ...(p.media?['Your choice of media servers']:[]),
    ...p.apps.map(nameOf),
    ...(p.downloads?['Your downloader']:[])
  ];
  const count=items.length;
  return `<button type="button" class="recipe ${recommended?'recommended':''}" data-do="preset" data-key="${id}">
    <span class="project-title"><span class="stat-symbol">${icon(p.icon)}</span><b>${p.name}</b></span>
    <span>${p.description}</span>
    ${count?`<small><b>${p.media?'From ':''}${count} app${count===1?'':'s'}</b> · ${esc(items.join(' · '))}</small>`:''}
    <strong>${recommended?'Use this stack':count?'Choose stack':'Open catalog'} ${icon('right')}</strong>
  </button>`;
}
function includedApps(ids) {
  return `<div class="included">${ids.map(id=>`<div>${mark(idOf(id))}<span><b>${esc(nameOf(id))}</b>
    <small>${esc(appRoles[id]||idOf(id).description)}</small></span></div>`).join('')}</div>`;
}
function chooseStack(view) {
  const back=btn('setup-back','Back','left','back-button');
  const recovery=state.backups?.length?details('Restore from a backup',snapshotRows()):'';
  if (view==='browse') {
    const group=media=>Object.keys(presets).filter(id=>mediaPreset(id)===media).map(id=>stackCard(id)).join('');
    wizardShell('Choose a stack','Start with a ready-made selection. You can change the apps before installing.',
      `<div class="recipes">${group(true)}</div>
        ${section('Other setups','These work without a media server.')}
        <div class="recipes">${group(false)}</div>${recovery}`,back);
  } else if (questions[view]) {
    const q=questions[view];
    const rows=q.answers.map(([key,glyph,label,copy])=>
      `<button type="button" class="option-row" data-do="answer" data-key="${key}">
        <span class="stat-symbol">${icon(glyph)}</span><span><b>${label}</b><small>${copy}</small></span>${icon('chevron')}
      </button>`).join('');
    wizardShell(q.title,'Choose the closest match. You can go back and change your answers.',
      `<div class="guide"><div class="eyebrow">Guided setup · Question ${draft.trail.length}</div>
        ${rows}${recovery}</div>`,back);
  } else {
    const p=presets[view];
    wizardShell('Your suggested stack','Based on your answers, here’s a good place to start.',
      `<div class="guide">${stackCard(view,true)}
        <div class="panel">${section('What you’ll need',p.needs)}${includedApps(p.apps)}</div>
        <div class="actions">${btn('answer','Compare all stacks','layers','','browse')}</div></div>`,back);
  }
}
function choiceGroup(key,title,description,choices) {
  const cards=Object.entries(choices).map(([id,text])=>
    `<label class="preset">
      <input type="${key==='player'?'checkbox':'radio'}" name="${key}" value="${id}"
        ${(key==='player'?draft.config.services.includes(id):draft.client===id)?'checked':''}>
      ${mark(idOf(id))}<span><b>${esc(nameOf(id))}</b><small>${esc(text)}</small></span>
    </label>`).join('');
  return `<fieldset class="choice-group"><legend>${title}</legend><p>${description}</p>
    <div class="presets ${key}">${cards}</div></fieldset>`;
}
function setup() {
  if (pending(latest())) {
    wizardShell('Setting up your server','Select the task below for progress and logs.',
      '<div class="empty">Your apps will appear here when they’re ready.</div>');
    return;
  }
  if (!draft) {
    const start=location.hash.split('/')[2]==='browse'?'browse':'guide';
    draft={...edit(),trail:[start]};
  }
  const view=draft.trail.at(-1);
  if (view==='storage') {
    const playback=performanceOptions(draft.config);
    wizardShell('Choose your folders','Use the suggested folders or find the files you already have.',
      `<form id="storage">${storageInputs(draft.config)}
        ${playback?details('Playback options',playback):''}
        <div class="actions">${btn('back','Back','left')}${submit('Review setup','review')}</div></form>${driveList()}`);
    return;
  }
  if (view!=='configure') return chooseStack(view);
  const p=presets[draft.preset];
  const body=`${p.media?choiceGroup('player','Choose your media servers',
      'Pick at least one. You can run several side by side and point them at the same folders.',playerChoices):''}
    ${p.downloads?choiceGroup('client','Choose a downloader',
      'For Usenet, add your provider in the app after setup. For torrents, have your Private Internet Access (PIA) credentials ready.',clientChoices):''}
    ${p.apps.length?details('What does each app do?',includedApps(p.apps)):''}
    <div class="selection-wrap">
    <div class="panel selection">
      <div><b id="selection-count" aria-live="polite"></b><p id="selection-names"></p></div>
      <button class="primary" type="button" id="choose-storage" data-do="next">Continue ${icon('right')}</button>
    </div>
    <div id="advice" class="advice" aria-live="polite"></div></div>
    <details id="customize" ${draft.preset==='custom'?'open':''}><summary>Customize apps</summary>${catalogCards(true)}</details>`;
  wizardShell(p.name,p.needs,body,btn('setup-back','Back','left','back-button'));
  countSelected();
}
function countSelected() {
  const resolved=withDependencies(draft.config.services);
  const count=resolved.length;
  $('#selection-names').textContent=missingPlayer()?'Choose Plex, Jellyfin or Emby. You can select more than one.':
    missingClient()?'Choose a downloader to continue.':count?resolved.map(nameOf).join(', '):'Choose at least one app below.';
  $('#selection-count').textContent=`${count} app${count===1?'':'s'} selected`;
  $('#choose-storage').disabled=!count||missingPlayer()||missingClient()||!!incompatible(resolved).length;
  showAdvice($('#advice'),resolved,'setup');
  $('#choose-storage').innerHTML=(pathKeys(resolved).size?'Choose folders':'Review setup')+' '+icon('right');
}
function selectApps(el) {
  const services=new Set(draft.config.services);
  if (el.name==='client') {
    services.delete(draft.client);
    draft.client=el.value;
  }
  if (el.checked) services.add(el.value);
  else services.delete(el.value);
  draft.config.services=[...services];
  // Mirror the checklist and server tiles. Only the downloader shortcut is single-choice.
  const clients=$$('[name=client]');
  if (!services.has(draft.client)) draft.client=clients.find(input=>services.has(input.value))?.value||'';
  for (const input of clients) input.checked=input.value===draft.client;
  for (const input of $$('[name=app],[name=player]')) input.checked=services.has(input.value);
  countSelected();
}
function wizardStep(step) {
  if (step) draft.trail.push(step);
  else if (draft.trail.length>1) draft.trail.pop();
  else {
    location.hash='#stacks';
    return;
  }
  setup();
  focusMain();
}
const secretLabels={
  PIAUNAME:'Private Internet Access username',PIAPASS:'Private Internet Access password',
  MB_REGION:'VPN region · for example us_chicago',DUPLICATI_KEY:'Duplicati encryption key',
  DUPLICATI_PASS:'Duplicati web password',SQLITE_PASS:'SQLite Browser password',
  MINIO_PASS:'MinIO root password',SPEEDTEST_KEY:'Speedtest application key',
  TDARR_API_KEY:'Tdarr API key',TDARR_ADMIN_PASS:'Tdarr administrator password'
};
function credentialFields(keys) {
  return keys.map(k=>k==='MB_REGION'?
    `<div class="regions">${field(secretLabels[k],k,'type="text" autocomplete="off" autocapitalize="none"')}
       ${btn('regions','Load regions from PIA','refresh')}</div>`:
    field(secretLabels[k]||k,esc(k),'type="password" autocomplete="off"')).join('');
}
async function review(change,ask=true) {
  if (incompatible(change.config.services).length) {
    modal('These apps conflict',`<div id="review-advice" class="advice"></div>
      <div class="actions">${btn('close','Back to apps','left')}</div>`);
    showAdvice($('#review-advice'),change.config.services,'add');
    return;
  }
  proposed=change;
  const ids=change.config.services.filter(id=>!state.installed||!state.config.services.includes(id));
  const required=new Set(ids.flatMap(id=>idOf(id)?.requires||[]));
  required.delete('CIDR_ADDRESS');
  if (ids.some(id=>['delugevpn','qbittorrentvpn'].includes(id))) required.add('MB_REGION');
  if (ask && !change.legacy && required.size) {
    modal('Application credentials',`<form id="secrets">
      <p>${state.installed?'Leave a field blank to keep the current value.':'Provide the credentials required by your selected applications.'}</p>
      ${credentialFields([...required])}
      <div class="actions">${btn('close','Cancel')}${submit('Review changes')}</div></form>`);
    return;
  }
  await requestPlan({});
}
function busyPort(message,ids) {
  // The process using a host port may be outside Mediabox. Don't guess its name.
  const match=message.match(/^([\w-]+) needs [\d.]+:(\d+\/(?:tcp|udp))\. This port is already in use\./);
  if (!match || !idOf(match[1])) return false;
  const [,id,port]=match;
  const alternatives=(roles.find(([,group])=>group.includes(id))?.[1]||[]).filter(other=>
    other!==id && idOf(other) && !retired[other] && !idOf(other).published?.some(p=>p.endsWith(':'+port)) &&
    !incompatible([...new Set([...ids.filter(key=>key!==id),other])]).length);
  modal('Port already in use',`<p>${esc(nameOf(id))} needs port ${esc(port)}. Another service on this server is using it.
    Free the port or change your selection and review again.</p>
    ${alternatives.length?`<div id="alternatives" class="advice" aria-live="polite"></div>`:''}
    <div class="actions">${btn('close','Go back','left')}</div>`);
  const slot=$('#alternatives');
  if (slot) {
    const draw=()=>{
      if (!slot.isConnected) return;
      const choices=alternatives.filter(key=>!releaseInfo(key).archived);
      slot.innerHTML=choices.length?`<div>Similar apps using different ports · ${esc(choices.map(nameOf).join(', '))}
        <p>${newest(choices)}</p></div>`:'';
    };
    loadReleases(alternatives,draw);
    draw();
  }
  return true;
}
async function requestPlan(secrets) {
  const collection=proposed.preset==='complete'?'family':proposed.preset;
  let plan;
  try {
    plan=await api('plan',{stack,collection,legacyServices:proposed.legacyServices,
      config:proposed.config,legacy:proposed.legacy,update:proposed.update,secrets});
  } catch (err) {
    if (busyPort(err.message,proposed.legacyServices||proposed.config.services)) return;
    throw err;
  }
  currentPlan=plan;
  expiry=Date.now()+600000;
  const diff=[['Add',plan.add],['Remove',plan.remove],['Change',plan.change]].map(([title,ids])=>
    ids?.length?`<div class="diff"><b>${title}</b><span>${esc(ids.map(nameOf).join(', '))}</span></div>`:'').join('');
  const paths=Object.entries(plan.paths||{}).map(([key,path])=>
    `<div class="diff"><b>${esc(folders[key]||key)}</b><code>${esc(path)}</code></div>`).join('');
  const access=(plan.access||[]).map(bind=>{
    const mode=bind.source.endsWith('/docker.sock')?'Docker control':bind.readonly?'Read only':'Read and write';
    return `<div class="diff"><b>${esc(nameOf(bind.app))} · ${mode}</b>
      <span><code>${esc(bind.source)}</code> → <code>${esc(bind.target)}</code></span></div>`;
  }).join('');
  const before=state.config, after=proposed.config;
  const settings=[
    ['Shared apps',before.shared,after.shared,ids=>ids.map(nameOf).join(', ')||'None'],
    ['Backups',before.keep,after.keep,n=>n||'Keep all'],
    ['Encoder',before.gpu,after.gpu,String],
    ['Plex release',before.channel,after.channel,String],
    ['Shared parent',before.optimized,after.optimized,v=>v?'Enabled':'Disabled'],
    ['Libraries',before.enabledPaths,after.enabledPaths,ids=>ids.map(k=>folders[k]).join(', ')||'None']
  ].filter(([,old,value])=>JSON.stringify(old)!==JSON.stringify(value))
   .map(([title,old,value,format])=>`<div class="diff"><b>${title}</b><span>${esc(format(old))} → ${esc(format(value))}</span></div>`).join('');
  modal('Review changes',`<p>${esc(plan.summary)}</p>${diff}${settings}
    <div id="review-advice" class="advice" aria-live="polite"></div>
    ${plan.warnings?.map(warn).join('')||''}
    ${plan.services?.length?details('Applications after changes',listText(plan.services.map(nameOf))):''}
    ${paths?details('Storage paths',paths):''}
    ${access?details('Folder access by app','<p>Server path → path inside the app</p>'+access):''}
    ${plan.ports?.length?details('Network ports',listText(plan.ports)):''}
    <div class="actions">${btn('close',plan.unchanged?'Close':'Go back')}
      ${plan.unchanged?'':`<button class="primary" id="apply" type="button" data-do="apply">${state.installed?'Apply changes':proposed.legacy?'Import server':'Install applications'}${icon('check')}</button>`}</div>`);
  showAdvice($('#review-advice'),plan.services||[]);
}


function performanceOptions(c) {
  if (!c.services.some(id=>encoderApps.includes(id))) return '';
  const gpuLabels={none:'Software only',intel:'Intel Quick Sync',amd:'AMD',nvidia:'NVIDIA'};
  const choices=[...new Set(['none',...(state.gpus||[]),c.gpu])];
  return `<div class="panel">${section('Playback','Software playback works without a GPU. Set up hardware encoding in your media app after installation.')}
    <div class="columns"><label class="field">Hardware acceleration<select name="gpu">${options(Object.fromEntries(choices.map(key=>[key,gpuLabels[key]||key])),c.gpu)}</select></label>
    ${c.services.includes('plex')?`<label class="field">Plex release<select name="channel">${options({latest:'Latest',public:'Public',beta:'Beta'},c.channel)}</select></label>`:''}</div></div>`;
}
function readPerformance(data,c) {
  c.gpu=data.get('gpu')||c.gpu;
  c.channel=data.get('channel')||c.channel;
  if (data.has('keep')) c.keep=Number(data.get('keep'));
}
function settings() {
  draft=catalogScope()?edit():null;
  const c=draft?.config;
  const eligible=selected().filter(a=>a.shareable&&launchUrl(a));
  const sharing=state.installed?`<form id="sharing">
    ${section('Shared applications','Household members can open these links. Each app keeps its own sign-in and permissions.')}
    ${eligible.length?`<div class="choices">${eligible.map(a=>check('shared',a.name,c.shared.includes(a.id),a.id)).join('')}</div>
      <div class="actions">${submit('Review sharing')}</div>`:'<p>No eligible applications are installed yet.</p>'}</form>`:'';
  shell('Settings','Manage access and server preferences.',`
    <div class="panel">${section('Status refresh','On demand checks when you open or refresh the manager. Live refreshes visible stack overviews every 30 seconds. Tasks always report progress.')}
      <label class="field">This browser<select id="refresh-mode">${options({manual:'On demand',live:'Live'},live()?'live':'manual')}</select></label></div>
    <div class="panel">${section('Household access',session.household?'Enabled. Use the household password to open the shared menu.':'Off. Create a separate password for the household menu.')}
      ${sharing}
      <form id="household">${pw('Current administrator password','current',true)}${pw('Household password · 12 characters minimum')}${pw('Confirm household password','confirm')}
      <div class="actions">${session.household?btn('disable','Disable access','','danger'):''}${submit(session.household?'Change household password':'Enable household access')}</div></form>
    </div>
    <div class="panel">${section('Administrator password')}
      <form id="password">${pw('Current password','current',true)}${credentials()}<div class="actions">${submit('Change password')}</div></form>
    </div>
    ${state.installed?`<form id="preferences">
      ${performanceOptions(c)}
      <div class="panel">${section('Automatic backups','Keep 1 to 100 automatic backups or use 0 to keep all. Manual backups are unaffected.')}
      ${field('Backups to keep','keep',`type="number" required min="0" max="100" value="${esc(c.keep)}"`)}</div>
      <div class="actions">${submit('Review changes')}</div></form>`:''}
    <div class="panel">${section('System information')}<p>Mediabox ${esc(state.version)}</p><code>${esc(state.project||state.host)}</code></div>`);
}
const actions={
  doctor:'Check Docker, installed applications and server configuration.',
  benchmark:'Sample CPU, memory and network response times.',
  backup:'Pause applications to copy settings and app data. Back up media files separately.',
  backups:'Check disk space and automatic backup retention.',
  restore:'Replace the current settings and app data with the selected backup. This will interrupt running applications.',
  'storage-check':'Check application paths and disk access.',
  'gpu-test':'Run a short test encode using the configured CPU or GPU.',
  'vpn-check':'Compare public IP addresses through api.ipify.org. This sends a request from the host and the VPN container.',
  probe:'Inspect connections between supported services without changing them.',
  connect:'Configure connections between supported applications. Run Check connections first and review the results.',
  stop:'This interrupts active users until the application is started again.',
  restart:'Active sessions may be interrupted.',
  start:'Start the selected application.',
  logs:'View recent service output. Treat log information as private.'
};
function actionRow(id) {
  return `<div class="row"><div>${icon(id==='doctor'?'activity':id==='backup'?'layers':'server')}<p>${esc(actions[id])}</p></div>${btn('action',actionNames[id],'','',id)}</div>`;
}
function snapshotRows() {
  return (state.backups||[]).map(b=>
    `<div class="row"><div><b>${esc(b.id)}</b><small>${b.automatic?'Automatic':'Manual'}</small></div>${btn('restore','Restore','','',b.id)}</div>`).join('');
}
function maintenance() {
  const snapshots=snapshotRows();
  const jobs=(state.jobs||[]).map(j=>`<button class="row" type="button" data-do="job" data-key="${esc(j.id)}"><div><b>${esc(jobTitle(j))}</b><small>${esc(when(j.started))}</small></div>
      <span class="inline">${esc(jobLabel(j))}${icon('chevron')}</span></button>`).join('');
  const installed=state.installed;
  const tests=installed?['doctor']:[];
  if (installed) {
    tests.push('storage-check','benchmark');
    if (selected().some(a=>['plex','jellyfin'].includes(a.id))) tests.push('gpu-test');
    if (selected().some(a=>a.id.includes('vpn'))) tests.push('vpn-check');
    if (selected().some(a=>['sonarr','radarr','prowlarr','lidarr'].includes(a.id))) tests.push('probe','connect');
  }
  shell('Maintenance','Check server health and manage recovery.',
   `${installed?`<div class="panel">${section('Diagnostics')}${tests.map(actionRow).join('')}</div>`:''}
    ${installed||snapshots?`<div class="panel">${section('Backups')}
      ${installed?actionRow('backup')+actionRow('backups'):''}${snapshots||'<p>No backups yet.</p>'}</div>`:''}
    ${installed?`<div class="panel">${section('All applications in this stack','The manager stays available. Stopping or restarting apps interrupts active sessions.')}
      <div class="buttons">${btn('start','Start all','play')}${btn('restart','Restart all','refresh')}${btn('stop','Stop all','minus','danger')}</div></div>`:''}
    <div class="panel">${section('Task history','Open a task to view its output.')}${jobs||'<p>No tasks recorded yet.</p>'}</div>`,
    installed?btn('update-all','Update applications','refresh'):'');
}
function confirmAction(action,appId='',snapshot='') {
  task={action};
  if (appId) task.app=appId;
  if (snapshot) task.snapshot=snapshot;
  const wholeStack=!appId && ['start','stop','restart'].includes(action);
  const title=actionNames[action]+(appId?' '+nameOf(appId):wholeStack?' all services in '+stack:'');
  if (page==='compose') {
    const note={forget:'Remove this stack from the manager. Its containers and source files stay on the server.',
      backup:'Save the current Compose configuration. Back up application data and volumes separately.',
      start:'Start existing containers. Deploy to create containers or apply changes.'};
    modal(title,`<p>${esc(note[action]||actions[action])}</p><div class="actions">${btn('close','Cancel')}
      <button type="button" id="confirm-action" data-do="confirm" class="${action==='forget'?'danger':'primary'}">${esc(actionNames[action])}</button></div>`);
    return;
  }
  if (action==='connect') {
    const clients=selected().filter(a=>['qbittorrentvpn','delugevpn','nzbget'].includes(a.id));
    const choices={'':'Skip password-based clients',...Object.fromEntries(clients.map(a=>[a.id,a.name]))};
    modal(title,`<form id="connect"><p>${esc(actions[action])}</p>
      ${clients.length?`<label class="field">Download client<select name="clientId">${options(choices,'')}</select></label>
        ${field('Client username · optional for Deluge','clientUsername','autocomplete="off"')}
        ${field('Client password','clientPassword','type="password" autocomplete="off"')}`:''}
      <div class="actions">${btn('close','Cancel')}${submit('Connect apps','confirm-action')}</div></form>`);
    return;
  }
  modal(title,`<p>${esc(wholeStack?(action==='start'?'This will start all installed apps, including any you stopped individually.':'This interrupts active sessions. The management page stays online.'):actions[action])}</p>${snapshot?warn(snapshot):''}
    <div class="actions">${btn('close','Cancel')}<button type="button" id="confirm-action" data-do="confirm" class="${action==='restore'?'danger':'primary'}">${esc(actionNames[action])}</button></div>`);
}
function jellyfin() {
  const libraries={MOVIEDIR:'movies',TVDIR:'tv',MUSICDIR:'music'};
  const choices=state.config.enabledPaths.filter(k=>Object.hasOwn(libraries,k)).map(k=>check('libraries',folders[k],true,libraries[k])).join('');
  modal('Set up Jellyfin',`<form id="jellyfin">
    <p>Create the first administrator for Jellyfin. Use a different password from your Mediabox account.</p>
    ${field('Username','username','required autocomplete="username" autocapitalize="none"')}
    ${credentials()}
    ${choices?`<fieldset><legend>Libraries to scan</legend><div class="choices">${choices}</div></fieldset>`:''}
    ${choices?check('localOnly','Use local artwork and metadata only',false):''}
    <div class="actions">${btn('close','Cancel')}${submit('Set up Jellyfin')}</div></form>`);
}
function render() {
  const handlers={stacks,compose,import:legacyImport,setup,home,apps:applications,maintenance,settings,storage,household:home};
  handlers[page]();
}
async function handleForm(form,submitter) {
  const data=new FormData(form);
  const password=data.get('password'), current=data.get('current');
  if (data.has('confirm') && password!==data.get('confirm')) throw new Error('Passwords do not match. Enter the same password in both fields.');
  switch(form.id) {
    case 'name-stack': {
      const name=data.get('stack'), destination=href('import',name);
      checkName(name);
      dismiss();
      location.hash=destination;
      return;
    }
    case 'register': {
      const name=data.get('stack');
      checkName(name);
      return reviewCompose(submitter?.value==='deploy'?'deploy':'register',{
        stack:name,path:data.get('path'),envFile:data.get('envFile').trim(),
        files:data.get('files').split('\n').map(s=>s.trim()).filter(Boolean),
        profiles:data.get('profiles').split(/[\s,]+/).filter(Boolean)
      });
    }
    case 'login': case 'pair':
      session=await api(form.id,form.id==='login'?{role:data.get('role')||'admin',password}:{code:data.get('code').trim(),password});
      form.reset();
      loading();
      return navigate();
    case 'household': case 'password': case 'disable':
      session=await api(form.id==='disable'?'household':form.id,{current,password:password||''});
      form.reset();
      dismiss();
      notice(form.id==='disable'?'Household access disabled.':'Password saved.');
      if (!session.role) return auth();
      return refresh(true);
    case 'storage':
      readStorage(form,draft.config);
      readPerformance(data,draft.config);
      return review(draft);
    case 'import': {
      proposed={...edit(),legacy:data.get('legacy').trim(),legacyServices:data.getAll('legacyApp')};
      readPools(form,proposed.config);
      const secrets=Object.fromEntries([...data].filter(([k,value])=>Object.hasOwn(secretLabels,k)&&value));
      try {return await requestPlan(secrets);}
      finally {for (const el of $$('input[type=password]',form)) el.value='';}
    }
    case 'connect': {
      const request={action:'connect'};
      if (data.get('clientId')) {
        request.clientId=data.get('clientId');
        request.clientUsername=data.get('clientUsername');
        request.clientPassword=data.get('clientPassword');
      }
      return enqueue('action',request);
    }
    case 'sharing': case 'preferences': {
      const change=copy(draft);
      if (form.id==='sharing') change.config.shared=data.getAll('shared');
      else readPerformance(data,change.config);
      return review(change,false);
    }
    case 'secrets':
      return requestPlan(Object.fromEntries([...data].filter(([,value])=>value)));
    case 'jellyfin':
      return enqueue('action',{action:'jellyfin',username:data.get('username').trim(),password,libraries:data.getAll('libraries'),localOnly:data.has('localOnly')});
  }
}
async function handleClick(control) {
  const {do:op,key}=control.dataset;
  switch(op) {
    case 'retry': return boot();
    case 'select-legacy':
      for (const input of $$('[name=legacyApp]')) input.checked=key==='all';
      return legacyCredentials();
    case 'new-stack': return startStack(key);
    case 'new-import': return nameImport();
    case 'answer': return wizardStep(key);
    case 'setup-back': return wizardStep();
    case 'preset':
      if (draft.preset!==key) {
        draft.preset=key;
        draft.client='';
        draft.config=copy(state.config);
        draft.config.services=[...presets[key].apps];
      }
      return wizardStep('configure');
    case 'new-compose': return register(key);
    case 'deploy': return reviewCompose('deploy');
    case 'update-compose': return reviewCompose('update');
    case 'restore-config': return reviewCompose('restore',{backup:key});
    case 'refresh': return refresh();
    case 'close': return dismiss();
    case 'logout':
      await api('logout',{});
      reset();
      return boot();
    case 'job': return showJob(key);
    case 'refresh-job':
      await refresh(false,true);
      if (dialog.open) {
        if (!pending(latest()) && ['home','maintenance','compose','stacks'].includes(page)) render();
        showJob(key);
      }
      return;
    case 'jellyfin': return jellyfin();
    case 'regions': {
      const {regions}=await api('regions');
      const input=$('input[name=MB_REGION]',control.closest('.regions'));
      const names=[...new Set([input.value,...regions])].filter(Boolean);
      input.outerHTML=`<select name="MB_REGION">${options({'':'Use existing profile',...Object.fromEntries(names.map(name=>[name,name]))},input.value)}</select>`;
      control.remove();
      return;
    }
    case 'app': return appDialog(key);
    case 'action': return confirmAction(key);
    case 'start': case 'stop': case 'restart': case 'logs': return confirmAction(op,key);
    case 'restore': return confirmAction('restore','',key);
    case 'confirm': return enqueue('action',task);
    case 'add': case 'remove': case 'update': case 'update-all': {
      const change=edit(), c=change.config;
      if (op==='add') c.services=withDependencies([...c.services,key]);
      else if (op==='remove') {
        c.services=c.services.filter(id=>id!==key);
        c.shared=c.shared.filter(id=>id!==key);
      } else change.update=op==='update'?[key]:[...c.services];
      return review(change,op==='add');
    }
    case 'apply':
      if (Date.now()>expiry) throw new Error('This review has expired. Go back to check the plan again.');
      return enqueue('apply',{id:currentPlan.id});
    case 'drop-choice':
      selectApps({name:'app',value:key,checked:false});
      $('#choose-storage:enabled, #advice button, #customize summary')?.focus();
      return;
    case 'next':
      if (incompatible(withDependencies(draft.config.services)).length) throw new Error('Resolve the app conflict before continuing.');
      if (missingPlayer()) throw new Error('Choose Plex, Jellyfin or Emby to continue.');
      if (missingClient()) throw new Error('Choose a downloader to continue.');
      draft.config.services=withDependencies(draft.config.services);
      if (!pathKeys(draft.config.services).size) return review(draft);
      return wizardStep('storage');
    case 'back':
      readStorage($('#storage'),draft.config);
      readPerformance(new FormData($('#storage')),draft.config);
      return wizardStep();
    case 'find-folders': case 'browse':
      picker={find:op==='find-folders',key};
      return browse('');
    case 'navigate': return browse(key);
    case 'fill-folders':
      for (const input of $$('input[name=matched]:checked',dialog)) {
        $('#storage').elements.namedItem(input.value).value=picker.matches[input.value];
      }
      return dismiss();
    case 'pick':
      $('#storage').elements.namedItem(picker.key).value=key;
      return dismiss();
    case 'catalog':
      filter='all';
      return;
    case 'filter':
      filter=key;
      for (const button of $$('[data-do=filter]')) button.setAttribute('aria-pressed',String(button===control));
      return filterApps();
    case 'disable':
      modal('Disable household access',`<form id="disable"><p>Household members will lose access to the menu.</p>${pw('Administrator password','current',true)}
        <div class="actions">${btn('close','Cancel')}${submit('Disable access')}</div></form>`);
      return;
  }
}
document.addEventListener('submit',event=>{
  event.preventDefault();
  perform(()=>handleForm(event.target,event.submitter));
});
document.addEventListener('click',event=>{
  if (event.target.closest('.skip')) {
    event.preventDefault();
    return focusMain();
  }
  const control=event.target.closest('[data-do]');
  if (control) perform(()=>handleClick(control));
});
document.addEventListener('input',event=>{if (event.target.id==='search') filterApps();});
document.addEventListener('change',event=>{
  const el=event.target;
  if (el.id==='project-path') register(el.value);
  if (el.id==='category') filterApps();
  if (el.name==='legacyApp') legacyCredentials();
  if (el.id==='refresh-mode') {
    try {localStorage.setItem('mb-refresh',el.value);}
    catch {
      el.value='manual';
      return error('This browser blocks local storage. On-demand refresh is still available.');
    }
    schedule();
    notice('Refresh preference saved in this browser.');
  }
  if (el.name==='enabled') {
    for (const input of $$('.path-input input,.path-input button,textarea',el.closest('.path'))) input.disabled=!el.checked;
  }
  if (['app','player','client'].includes(el.name)) selectApps(el);
  if (el.matches('#stack-name input')) $('#stack-name summary span').textContent=el.value;
});
dialog.addEventListener('cancel',event=>{
  event.preventDefault();
  if (!busy) dismiss();
  schedule();
});
window.addEventListener('hashchange',()=>{
  if (!session?.role) return;
  if (busy) navigate().catch(err=>error(err.message)).finally(schedule);
  else perform(navigate);
});
document.addEventListener('visibilitychange',schedule);
perform(boot);

