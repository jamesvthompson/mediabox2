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
  photo:'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2Zm-2 13 5-5 3 3 5-6 5 6M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  channels:'M4 6h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V8q0-2 2-2Zm4-4 4 4 4-4m-6 8 5 3-5 3Z',
  document:'M5 2h9l5 5v15H5Zm9 0v6h5M9 12h6m-6 4h4',
  alert:'M5 16q2-3 2-8a5 5 0 0 1 10 0q0 5 2 8H5Zm5 4q2 2 4 0',
  unpack:'M12 3 3 8l9 5 9-5-9-5ZM3 8v9l9 5 9-5V8m-9 5v9m-5-16 10 5',
  music:'M9 18V5l12-2v13M9 9l12-2M9 18a3.5 3 0 1 1-7 0 3.5 3 0 0 1 7 0m12-2a3.5 3 0 1 1-7 0 3.5 3 0 0 1 7 0',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 5 2.25L12 13v1m0 3v.1',
  captions:'M5 4h14a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3Zm5 6a2.5 2.5 0 1 0 0 4m8-4a2.5 2.5 0 1 0 0 4',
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
// Match the manager's public errors only. Never infer commands from log output.
function nextStep(message) {
  if (session?.role!=='admin') return '';
  if (/storage changed|paths changed|storage is missing|mount changed|mount the media disk|pool membership changed|pool member mount/i.test(message))
    return 'Reconnect the original drives at their saved paths. Check the folders in Storage before restarting any apps.';
  if (/disk full|insufficient free space|no space left/i.test(message))
    return 'Free space on the affected drive. Keep a verified backup and check available space before retrying.';
  if (/cannot write to|cannot read |check permissions for|permission denied|read-only file system/i.test(message))
    return 'Check the folder owner and the server account’s access. Grant only the permissions this app needs.';
  if (/port is already in use|duplicate published port|address already in use/i.test(message))
    return 'Choose a different port in the review screen if available, or identify the service using it before making changes.';
  if (/unable to download the selected images|docker pull failed/i.test(message))
    return 'Check that the server can reach the image registry and has enough free space. Retry once access is restored.';
  if (/docker \w+ failed|worker restarted|could not complete the operation/i.test(message))
    return 'Check that Docker is running on the server. Refresh the stack and check which apps are running before retrying.';
  if (/legacy app directory|legacy.*(running|stop)|stop.*legacy/i.test(message))
    return 'Verify the source folders and a current backup. Stop the old containers before importing and keep the original data intact.';
  return '';
}
function error(text) {
  const root=dialog.open?dialog:app;
  $('#error')?.remove();
  const el=document.createElement('div');
  el.id='error';
  el.className='alert error';
  el.setAttribute('role','alert');
  el.tabIndex=-1;
  const tip=nextStep(text);
  el.textContent=tip?text+'\n\n'+tip:text;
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
      ${setupProgress()}${page==='stacks'&&!state.stacks.length?landscape(title,subtitle):
        `<div class="page-title"><div><h1>${esc(title)}</h1>${subtitle?`<p>${esc(subtitle)}</p>`:''}</div>${actions}</div>`}
      <div data-errors></div>
      ${admin?jobBanner():''}
      ${admin?issueBanner():''}
      ${body}
    </main>
  </div>`;
}


const actionNames = {
  'manager-update':'Update manager','manager-rollback':'Roll back manager','retire-storage':'Retire storage',
  'backup-policy':'Backup schedule','scheduled-backup':'Scheduled backup',recover:'Recover stack',
  'scan-updates':'Check for updates','setup-task':'Setup progress',
  start:'Start',stop:'Stop',restart:'Restart',logs:'View logs',doctor:'Run diagnostics',
  benchmark:'Measure performance',backup:'Create backup',backups:'Check backup space',restore:'Restore backup',
  'gpu-test':'Test encoder','vpn-check':'Check VPN',connect:'Connect apps',probe:'Check connections',
  'storage-check':'Check storage','plex-claim':'Claim Plex',jellyfin:'Set up Jellyfin',apply:'Apply changes',install:'Install apps',
  update:'Update apps',import:'Import server',forget:'Forget stack',deploy:'Deploy stack',register:'Register stack'
};
const jobTitle = j => [actionNames[j.action]||j.action,j.stack&&j.stack!==stack?j.stack:''].filter(Boolean).join(' · ');
const latest = () => state.jobs?.find(pending)||state.jobs?.find(j=>j.id===activeJob)||state.jobs?.[0];
const jobLabel = j => ({success:['manager-update','manager-rollback','retire-storage'].includes(j.action)?'Request sent':'Complete',failed:'Failed',queued:'Queued',running:'In progress'})[j.status]||j.status;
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
  const tips=[...new Set(state.issues.map(nextStep).filter(Boolean))];
  return `<div id="issues" class="alert" role="alert">${icon('warning')}<div><b>Needs attention</b>${listText(state.issues)}${tips.map(tip=>`<p>${esc(tip)}</p>`).join('')}</div></div>`;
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
  const failed=j.status==='failed';
  const diagnostics=failed && catalogScope() && state.installed && (!j.stack || j.stack===stack);
  const claim=j.action==='plex-claim';
  const tip=failed && !claim && (nextStep(j.message) || (diagnostics?'Run diagnostics to check Docker and your apps. You can also download a report in Maintenance.':'Check the stack status and the task details before retrying.'));
  const checkPlex=claim && !pending(j) && catalogScope() && j.stack===stack && idOf('plex')?.selected;
  modal(jobTitle(j),`<p>${esc(jobLabel(j))} · ${esc(when(j.started))}</p>
    ${j.message?`<p>${esc(j.message)}</p>`:''}
    ${tip?`<div class="hint"><b>What to try</b><p>${esc(tip)}</p></div>`:''}
    ${j.output?(failed?details('Task details',`<pre>${esc(j.output)}</pre>`):`<pre>${esc(j.output)}</pre>`):''}
    ${pending(j)?'<p>Work continues if you close this window. Refresh to see the latest status.</p>':''}
    <div class="actions">${btn('close','Close')}${checkPlex?btn('plex-account','Plex account','right','primary'):diagnostics?btn('action','Run diagnostics','activity','','doctor'):''}${pending(j)?btn('refresh-job','Refresh','refresh','primary',id):''}</div>`);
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
  if (data.action==='setup-task' && $('#media-checklist')) $('#media-checklist').open=true;
  if (state && pending(latest())) notice(data.action==='plex-claim'?'Linking Plex. We’ll check the server automatically.':'Task started. You can close this window.');
}
const appGlyphs={syncthing:'route','calibre-web-automated':'book',mealie:'household','paperless-office':'document',immich:'photo',paperless:'document',dispatcharr:'channels',unpackerr:'unpack',
  scrutiny:'storage',gotify:'alert',gluetun:'shield',tailscale:'route',tracearr:'activity','filebrowser-quantum':'folder'};
function mark(a) {
  const hue=[...a.id].reduce((v,ch)=>v+ch.charCodeAt(0),0)%7;
  const monogram=(a.name.match(/[A-Z\d]/g)||[]).slice(0,2).join('')||a.name.slice(0,2).toUpperCase();
  const image=/^[\w.-]+\.png$/i.test(a.icon)?`<img alt="" loading="lazy" src="/icons/${esc(a.icon)}">`:'';
  return `<span class="mark color-${hue}" aria-hidden="true">${icon(appGlyphs[a.id])||esc(monogram)}${image}</span>`;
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
function tunnelPort(a) {
  if (session.role!=='admin' || !a?.selected || !a.local || !healthy(a)) return '';
  const port=/^https?:\/\/127\.0\.0\.1:([1-9]\d{0,4})\/(?:filebrowser\/)?$/.exec(a.url)?.[1];
  return port>=1024 && port<=65535 && a.published?.includes('local:'+port+'/tcp') ? port : '';
}
function privateAccess(id) {
  const a=idOf(id), port=tunnelPort(a), host=state.host;
  // Use only the server the browser is connected to and its declared loopback binding.
  if (!port || host!==location.hostname || !/^\d{1,3}(?:\.\d{1,3}){3}$/.test(host))
    return error('Check the server address and refresh the app status before opening a tunnel.');
  modal('Open '+a.name,`<p>This app stays private on the server. If you’re browsing on the server, use the link below directly.</p>
    <h3>From another computer</h3>
    <p>Use an account with SSH access to ${esc(host)}. Enter your password only in your terminal.</p>
    ${field('SSH username','sshUser','autocomplete="off" autocapitalize="none" spellcheck="false" aria-describedby="ssh-status"')}
    <textarea id="ssh-command" aria-label="SSH command" readonly rows="3" placeholder="Enter your username to prepare the command."></textarea>
    <div class="buttons"><button type="button" id="ssh-copy" disabled>Copy command</button><small role="status" id="ssh-status"></small></div>
    <p>Run the command in a terminal on this computer. Verify the server identity, sign in and leave the terminal open. Press Ctrl+C to disconnect.</p>
    ${details('On a phone or tablet',`<p>In an SSH app on this device, connect to ${esc(host)} and set up local forwarding. Bind 127.0.0.1 on port ${port} and forward to 127.0.0.1 on port ${port}. Keep the connection open.</p>`)}
    <div class="actions"><a class="button primary" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">Open ${esc(a.name)} ${icon('external')}</a></div>
    <small>Use ${esc(a.url)} only on the server or after the tunnel connects.</small>`);
  const user=$('[name=sshUser]',dialog), command=$('#ssh-command'), copyButton=$('#ssh-copy'), feedback=$('#ssh-status');
  user.addEventListener('input',()=>{
    const valid=/^[A-Za-z_][A-Za-z0-9_.-]{0,31}$/.test(user.value);
    user.setAttribute('aria-invalid',String(!!user.value && !valid));
    command.value=valid?`ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:${port}:127.0.0.1:${port} ${user.value}@${host}`:'';
    copyButton.disabled=!valid;
    feedback.textContent=user.value && !valid?'Start with a letter or underscore. Use up to 32 letters, numbers, dots, hyphens or underscores.':'';
  });
  copyButton.addEventListener('click',async()=>{
    try {
      await navigator.clipboard.writeText(command.value);
      feedback.textContent='Copied. Paste into your terminal.';
    } catch {
      command.focus();
      command.select();
      feedback.textContent='Copy the selected command manually.';
    }
  });
}
function launcher(a,url) {
  const open=url && (healthy(a) || (!a.status&&session.role==='household'));
  const name=`<span class="app-name">${esc(a.name)}</span>`;
  const guide=tunnelPort(a)?btn('private-access','How to open','right','access',a.id):'';
  const primary=`${mark(a)}<span class="app-meta">${name}${a.status?appStatus(a):''}${guide}</span>`;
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
      ${btn('scan','Check for updates','refresh')}
      ${state.updates?.changed.length?btn('update-changed','Review available updates','right'):btn('update-all','Update stack','refresh')}
      <a href="${href('apps')}">${icon('apps')}Manage apps <small>${running}/${apps.length} running</small></a>
      <a href="${href('storage')}">${icon('storage')}Storage <small>${esc(bytes(state.space?.free))} free</small></a>
      <a href="${href('maintenance')}">${icon('maintenance')}Maintenance <small>${backups} backup${backups===1?'':'s'}</small></a>
      ${btn('checklist','Setup checklist','check')}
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
  const intro='A stack is a group of apps that work together. Start with what you need today and add more anytime.';
  const name=nextStackName(items);
  const start=`<div class="start-options">
    <button type="button" class="start-card guided" data-do="new-stack" data-key="guide">
      ${icon('route')}<b>Guide me</b>
      <span>Tell us what you want to do. We’ll match the right tools to each feature you choose.</span>
      <strong>Start walkthrough ${icon('right')}</strong>
    </button>
    <button type="button" class="start-card" data-do="new-stack" data-key="browse">
      ${icon('stacks')}<b>Browse stacks</b>
      <span>Choose a setup for streaming, photos, documents or server health, or pick your own apps.</span>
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
    <p>To recover a stack on a replacement server, put its verified snapshot in the matching stack’s backups folder. Open that stack and choose Restore from a backup.</p>
    <p>Already have a Docker Compose project? Register its folder to manage the stack using your existing files.</p>
    ${btn('new-compose','Use Docker Compose','layers')}${discovered}
  </details>`;
  if (items.length) {
    shell('Stacks','',stats+section('Your stacks')+`<div class="projects">${cards}</div>`+
      section('Add a stack',intro)+start,'',live()?'<small class="status up">Live</small>':'');
  } else wizardShell('Set up your server',intro,start);
}
function setupProgress() {
  if (page!=='setup'||!mediaPreset(draft?.preset)) return '';
  const view=draft.trail.at(-1);
  const steps=[['players','Player'],...(draft.level==='essential'?[]:[['features','Add-ons'],['configure','Apps']]),['storage','Folders']];
  const active=steps.findIndex(([key])=>key===(view==='client'?'features':view));
  if (active<0) return '';
  return `<ol class="steps" aria-label="Media setup">${steps.map(([,label],i)=>
    `<li ${i===active?'aria-current="step"':i<active?'class="done"':''}><span>${i<active?icon('check'):i+1}</span>${label}</li>`).join('')}</ol>`;
}
function landscape(title,sub) {
  return `<div class="panorama">${$('#landscape').innerHTML}<div class="hero-copy">
    <h1>${esc(title)}</h1>${sub?`<p>${esc(sub)}</p>`:''}
  </div></div>`;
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
function setupSteps(all=false) {
  return Object.entries(state.setup||{}).map(([id,done])=>{
    if (done&&!all) return '';
    const row=(name,tip,action,status='')=>`<div class="setup-row"><div><b>${esc(name)}</b> ${status}<p>${esc(tip)}</p></div>
      <div class="buttons">${done?'':action}${btn('toggle-task',done?'Reopen':'Done',done?'refresh':'check','',id)}</div></div>`;
    if (id==='connections') return row('Library connections',
      'Test the links. Choose Connect apps to add missing links or enter downloader sign-in details.',
      btn('action','Test','activity','','probe')+btn('action','Connect apps','route','','connect'));
    if (id==='backups') return row('Protect this stack',
      'Schedule backups or run one manually in Maintenance. Keep a copy off this server, back up media separately and test a restore.',
      btn('schedule','Backup settings','time'));
    if (id==='playback') return row('Test playback',
      'On another device, play a title in each player. Check sound, picture and seeking.', '');
    const a=idOf(id);
    if (!a) return '';
    const target=id==='paperless-office'?(idOf('paperless')||a):a;
    const url=launchUrl(target);
    const setup=id==='plex'&&healthy(a)?btn('plex-account','Plex account','right'):
      id==='jellyfin'&&state.jellyfinNew&&healthy(a)?btn('jellyfin','Set up','right'):
      url&&healthy(target)?`<a class="button" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Set up ${icon('external')}</a>`:
      tunnelPort(target)?btn('private-access','How to open','right','',target.id):btn('setup-app','View app','right','',target.id);
    return row(a.name,a.tip||'Open the app and confirm it is ready.',setup,appStatus(a));
  }).join('');
}
function mediaChecklist() {
  const steps=setupSteps();
  const count=Object.values(state.setup||{}).filter(done=>!done).length;
  return steps?`<details id="media-checklist"><summary>Finish setting up your apps · ${count} left</summary>${steps}</details>`:'';
}
function alertSummary() {
  const alerts=state.alerts||[];
  return alerts.length?`<details class="alerts"><summary>${icon('alert')} ${alerts.length} notification${alerts.length===1?'':'s'}</summary>
    ${listText(alerts)}<a href="${href('maintenance')}">Open Maintenance</a></details>`:'';
}
function home() {
  const admin=session.role==='admin';
  const apps=admin?selected().filter(a=>a.id!=='paperless-office'):state.apps;
  let tasks='';
  if (admin) {
    const jelly=apps.find(a=>a.id==='jellyfin');
    if (state.jellyfinNew && !state.setup?.jellyfin && jelly && healthy(jelly))
      tasks+=`<div class="feature"><div><h2>Set up Jellyfin</h2><p>Create the first account and choose which media to scan.</p></div><button id="setup-jellyfin" type="button" data-do="jellyfin" class="primary">Set up Jellyfin ${icon('right')}</button></div>`;
  }
  // Polling can complete while a keyboard user is moving through Settings.
  const checklistOpen=$('#media-checklist')?.open, alertsOpen=$('.alerts')?.open;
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
      ${landscape(title,admin?`${apps.filter(healthy).length} of ${apps.length} running · ${stack}`:'Choose an app to open it in a new tab.')}
      ${apps.length?'':`<div class="empty">${emptyText}</div>`}
      ${grid(links)}
      ${services.length&&links.length?section('Other services'):''}${grid(services)}
      ${tasks}
      ${admin?alertSummary()+mediaChecklist():''}
      ${admin&&!urgent?jobBanner():''}
    </main>
  </div>`;
  if (alertsOpen && $('.alerts')) $('.alerts').open=true;
  if (checklistOpen && $('#media-checklist')) $('#media-checklist').open=true;
  if (admin && menu) {
    const updated=$('#launcher-settings');
    updated.open=true;
    $$('summary,a,button',updated)[focused]?.focus({preventScroll:true});
  }
}
function appDialog(id) {
  const a=idOf(id), url=launchUrl(a);
  const tip=a.tip;
  const helpers=a.companions?.map(h=>h.name)||[];
  const remote=(state.privateApps||[]).map(key=>nameOf(key)+' · HTTPS '+state.remotePorts[key]);
  const lastPlayer=playerApps.includes(id)&&selected().filter(app=>playerApps.includes(app.id)).length===1;
  modal(a.name,`<div class="app-intro">${mark(a)}<div>${appStatus(a)}<p>${esc(a.description)}</p></div></div>
    <div id="app-advice" class="advice"></div>
    ${tip?`<div class="hint">${esc(tip)}</div>`:''}
    ${helpers.length?details('Managed with this app',listText(helpers)):''}
    ${id==='tailscale'&&remote.length?details('Shared on your private network',listText(remote)):''}
    ${id==='scrutiny'?`<p>${state.monitored?.length?'Monitoring '+esc(state.monitored.join(', ')):'No disks selected. Choose disks to start monitoring.'}</p>`:''}
    ${id==='gluetun'?'<p>For the first sign-in, read the temporary admin password in the gluetun-qbit container log on the server. Change it in qBittorrent.</p>':''}
    ${a.local?'<p>This app is available only on the server or through a private SSH tunnel.</p>':''}
    <div class="buttons">${url&&healthy(a)?`<a class="button primary" target="_blank" rel="noopener noreferrer" href="${esc(url)}">Open ${esc(a.name)}${icon('external')}</a>`:''}
    ${tunnelPort(a)?btn('private-access','How to open','right','primary',id):''}
    ${id==='plex'&&healthy(a)?btn('plex-account','Plex account','right'):''}
    ${id==='jellyfin'&&state.jellyfinNew&&healthy(a)?btn('jellyfin','Set up Jellyfin','right'):''}
    ${a.status==='running'?btn('stop','Stop','minus','',id)+btn('restart','Restart','refresh','',id):btn('start','Start','play','',id)}
    ${['tailscale','scrutiny','gluetun'].includes(id)?btn('app-options',id==='tailscale'?'Choose shared apps':id==='gluetun'?'VPN credentials':'Choose disks','settings','',id):''}
    ${btn('logs','Logs','activity','',id)}${btn('update','Review update','refresh','',id)}</div>
    ${lastPlayer?'<p class="hint">To replace this media server, add another one to the stack first.</p>':''}
    <div class="actions">${lastPlayer?'':btn('remove','Remove application','minus','danger',id)}${btn('close','Close')}</div>`);
  showAdvice($('#app-advice'),[id]);
}
// Maintained alternatives familiar to users of the original installer.
const classicTools={
  sickchill:'Manage TV series with SickChill. Open it on the server and check the download folders.',
  ombi:'Collect requests from your household. Connect your player and library managers in Ombi.',
  jackett:'Connect your existing tracker searches to compatible library apps.',
  nzbhydra2:'Search several Usenet indexers together from a single page.',
  nzbget:'Keep a familiar Usenet download queue. Requires a Usenet provider.',
  requestrr:'Let friends send requests from Discord. Requires your own bot and request service.'
};
const isClassic=id=>Object.hasOwn(classicTools,id);
const catalogApps=()=>state.apps.filter(a=>a.risk!=='legacy'||a.selected);
const appGroups=[
  ['Media players',['plex','jellyfin','emby']],
  ['Live TV',['dispatcharr','tunarr']],
  ['Music & books',['audiobookshelf','komga','calibre-web-automated','navidrome']],
  ['Library automation',['sonarr','radarr','lidarr','sickchill','headphones','couchpotato','bazarr','profilarr','cleanuparr','maintainerr']],
  ['Requests & invites',['seerr','overseerr','jellyseerr','ombi','requestrr','wizarr']],
  ['Search & indexers',['jackett','nzbhydra2','prowlarr','byparr','flaresolverr']],
  ['Downloads',['autobrr','delugevpn','metube','nzbget','qbittorrentvpn','sabnzbd','tubesync','unpackerr']],
  ['Media conversion',['fileflows','tdarr-node','tdarr']],
  ['Watch history & stats',['watchstate','tautulli','tracearr']],
  ['Photos, recipes & documents',['immich','mealie','paperless','paperless-office']],
  ['Files & backups',['duplicati','filebrowser-quantum','filebrowser','minio','syncthing']],
  ['Network & VPN',['tailscale','speedtest','gluetun']],
  ['Monitoring & alerts',['dozzle','glances','gotify','netdata','scrutiny','uptimekuma']],
  ['Server tools',['portainer','watchtower','sqlitebrowser']]
];
const categories=new Map(appGroups.flatMap(([title,ids])=>ids.map(id=>[id,title])));
const categoryOf=a=>categories.get(a.id)||a.category;
function catalogCards(setup=false) {
  const ids=setup?draft.config.services:state.config.services;
  const choices=catalogApps().filter(a=>!setup||draft.preset!=='private'||state.remotePorts?.[a.id]);
  const groups=[...new Set(choices.map(categoryOf))].sort();
  const rows=choices.map(a=>{
    const id=esc(a.id), included=ids.includes(a.id);
    const risk=a.risk==='legacy'?'Legacy':a.risk==='admin'?'Administrative':'';
    const desc=classicTools[a.id]||a.description?.replace(a.name+' - ','');
    return `<article class="app-card" data-classic="${isClassic(a.id)}" data-filter="${esc([a.id,a.name,a.description,desc,categoryOf(a),isClassic(a.id)?'legacy classic original mediabox':''].join(' ').toLowerCase())}" data-group="${esc(categoryOf(a))}" data-installed="${included}">
      ${mark(a)}<div class="app-meta"><div class="inline"><b>${esc(a.name)}</b>${risk?`<small class="risk">${risk}</small>`:''}</div>
      <small class="category-label">${esc(categoryOf(a))}</small><p>${esc(desc)}</p>${supportWarning(a.id)?`<small class="risk">${esc(supportWarning(a.id))}</small>`:''}${included&&!setup?appStatus(a):''}</div>
      ${setup?`<label class="check"><input type="checkbox" aria-label="Select ${esc(a.name)}" name="app" value="${id}" ${included?'checked':''}></label>`:
         (included?btn('app','Manage','','',a.id):btn('add','Add','plus','',a.id))}
      </article>`;
  });
  return `<div class="filters"><label class="search">${icon('search')}<input id="search" type="search" aria-label="Search applications" placeholder="Search applications"></label>
    <select id="category" aria-label="Filter by category">${options({'':'All categories','classic':'Mediabox classics',...Object.fromEntries(groups.map(g=>[g,g]))},'')}</select></div>
    <div class="catalog">${rows.join('')}</div><p class="empty" id="no-results" hidden>No matching applications.</p>`;
}
function filterApps() {
  if (!$('#search')) return;
  const term=$('#search').value.trim().toLowerCase(), group=$('#category').value;
  let found=0;
  for (const el of $$('.app-card')) {
    el.hidden=(page==='apps'&&filter==='installed'&&el.dataset.installed!=='true')||
      !el.dataset.filter.includes(term) || !!(group==='classic'?el.dataset.classic!=='true':group&&el.dataset.group!==group);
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
const plexChannels={latest:'Latest (default)',public:'Public · check on startup',beta:'Plex Pass · Beta'};
function plexRelease(c) {
  return `<label class="field">Plex release<select name="channel">${options(plexChannels,c.channel)}</select>
    <small>For Plex Pass, claim the server after setup with a subscribed account. Restart Plex to check for beta releases.</small></label>`;
}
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
  sickchill:['2026-12-24','https://github.com/SickChill/sickchill/releases/tag/2026.12.24'],
  watchstate:['2026-12-19','https://github.com/arabcoders/watchstate/releases/tag/v1.11.3'],
  profilarr:['2026-10-21','https://github.com/Dictionarry-Hub/profilarr/releases/tag/v2.3.1'],
  sonarr:['2026-09-16','https://github.com/Sonarr/Sonarr/releases/tag/v4.0.20.3014'],
  tubesync:['2026-12-28','https://github.com/meeb/tubesync/releases/tag/v0.20.2']
};

const retired={
  couchpotato:['This container image is no longer supported.','radarr','https://docs.linuxserver.io/deprecated_images/docker-couchpotato/'],
  headphones:['This container image is no longer supported.','lidarr','https://info.linuxserver.io/issues/2023-10-17-headphones/'],
  overseerr:['Overseerr and Jellyseerr have merged into Seerr.','seerr','https://docs.seerr.dev/blog/seerr-release/'],
  jellyseerr:['Jellyseerr and Overseerr have merged into Seerr.','seerr','https://docs.seerr.dev/blog/seerr-release/'],
  filebrowser:['Upstream File Browser is archived. FileBrowser Quantum uses a separate folder and requires manual migration.','filebrowser-quantum','https://github.com/filebrowser/filebrowser']
};
const roles=[
  ['media servers',playerApps],
  ['request portals',['seerr','ombi','jellyseerr','overseerr']],
  ['Usenet downloaders',['sabnzbd','nzbget']],
  ['torrent downloaders',['qbittorrentvpn','delugevpn','gluetun']],
  ['playback analytics',['tautulli','tracearr']],
  ['file managers',['filebrowser','filebrowser-quantum']],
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
  if (id==='minio') return 'Silo uses separate storage on this host. Export old MinIO objects separately.';
  if (id==='watchtower') return 'Docker access required. Use Settings → Update stack for pinned Mediabox apps.';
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
      const movable=[a,b].some(id=>idOf(id)?.flexible&&!idOf(id)?.selected);
      if ((common&&!movable) || exclusive) conflicts.push({a,b,port:common?.split(':')[1]});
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
    if (ids.includes('sickchill')&&ids.includes('sonarr'))
      messages.push('<div class="caution">Use one TV organizer per folder to avoid competing renames or imports.</div>');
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
function storageTools() {
  const locations=state.manager?.storage||[];
  const rows=locations.map(d=>{
    const used=d.stacks.length?`<p>Used by ${esc(d.stacks.join(', '))} · ${esc(joinNames(d.apps))}</p>`:'<small>Unused by catalog stacks</small>';
    const action=d.issue?'':d.stacks.length?
      (d.stacks.includes(stack)&&locations.length>1?btn('replace-location','Replace location','route','',d.path):''):
      btn('retire','Retire','minus','',d.path);
    return `<div class="row"><div><b>${esc(d.path)}</b>${used}${warn(d.issue)}${warn(d.warning)}</div>${action}</div>`;
  }).join('');
  return `<div class="panel">${section('Storage locations','Review which stacks use a drive before disconnecting it.',btn('add-location','Add location','plus'))}
    ${rows||'<p>Your default content folder is available. Approve another location to use an external disk.</p>'}
    ${details('Move a library safely',`<ol><li>Make a backup and stop every app that uses either folder.</li>
      <li>Prepare an empty folder on a second approved drive. On the server, run this command with your own paths.
      <pre>bash install.sh --copy-storage /old/Movies /new/Movies</pre></li>
      <li>After verification, change the library path above or replace the whole location. Check playback before retiring the old drive. Your original files stay in place.</li></ol>`)}
  </div>`;
}
function replaceLocation(from) {
  const choices=Object.fromEntries(state.manager.storage.filter(r=>r.path!==from&&!r.issue).map(r=>[r.path,r.path]));
  task={from};
  modal('Replace location',`<form id="replace-location">
    <p>Switch matching paths in ${esc(stack)} from <code>${esc(from)}</code>. Other stacks keep their current paths.</p>
    <label class="field">New location<select name="target" required>${options({'':'Choose an approved location',...choices},'')}</select></label>
    <label class="check"><input type="checkbox" required>I have copied and verified the files. This changes paths only.</label>
    <div class="actions">${btn('close','Cancel')}${submit('Review changes')}</div></form>`);
}
async function remapLocation(from,to) {
  const change=edit(), c=change.config;
  const replace=p=>p===from||p.startsWith(from+'/')?to+p.slice(from.length):p;
  for (const key in c.paths) c.paths[key]=replace(c.paths[key]);
  for (const key in c.extra) c.extra[key]=c.extra[key].map(replace);
  if (Object.entries(c.members).some(([k,paths])=>k!==replace(k)||paths.some(p=>p!==replace(p))))
    throw new Error('Update the storage pool and its member disks separately before switching locations.');
  if (JSON.stringify(c)===JSON.stringify(state.config)) throw new Error('No folders match this location.');
  change.replaceLocation={from,to,verified:true};
  return review(change,false);
}
function storage() {
  if (!draft) draft=edit();
  const fields=storageInputs(draft.config);
  shell('Storage','Check mounted disks and application folders.',
    driveList()+(fields?`<form id="storage">${fields}<div class="actions">${submit('Review changes','review')}</div></form>`:
      '<p class="empty">This stack needs no additional folders.</p>')+storageTools(),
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
// The guide and the ready-made stacks use the same feature definitions.
const features={
  automation:{icon:'route',title:'Automate my library',apps:['sonarr','radarr','prowlarr'],
    text:'Track shows and movies, download new releases and organize the files.'},
  requests:{icon:'household',title:'Let people request titles',apps:['seerr'],
    text:'Give family a search page. Approve requests and send them to your library.'},
  subtitles:{icon:'captions',title:'Find subtitles',apps:['sonarr','radarr','bazarr'],
    text:'Search for missing subtitles in the languages you choose.'},
  monitoring:{icon:'activity',title:'Tell me when an app goes offline',apps:['uptimekuma'],
    text:'Monitor your apps and get alerts when a service stops responding.'},
  music:{icon:'music',title:'Stream my music',apps:['navidrome'],
    text:'Browse your music folder by album, artist and playlist in a dedicated music app.'},
  audiobooks:{icon:'book',title:'Listen to audiobooks',apps:['audiobookshelf'],
    text:'Keep books and podcasts together and pick up where you left off.'}
};
function featureApps(keys) {
  const ids=new Set();
  for (const key of keys) {
    if (key==='requests') features.automation.apps.forEach(id=>ids.add(id));
    features[key].apps.forEach(id=>ids.add(id));
  }
  return [...ids];
}
const presets={
  cloud:{bundle:true,name:'Personal cloud',icon:'folder',apps:['syncthing','filebrowser-quantum'],
    optional:{tailscale:'Reach the Syncthing console privately with Tailscale'},
    description:'Keep files in sync across trusted devices and browse the shared folder on your server.',
    needs:'Pair your devices in Syncthing and choose /var/syncthing/Shared. FileBrowser opens that same folder under Shared. Sync also copies deletions, so keep backups.'},
  books:{bundle:true,name:'Digital library',icon:'book',apps:['calibre-web-automated','komga','audiobookshelf'],
    description:'Collect ebooks, comics, audiobooks and podcasts in one project.',
    needs:'Use copies for ebook imports. Set your Calibre-Web Automated password on the server first. Choose the Other media folder next. Komga reads books, and Audiobookshelf uses audiobooks and podcasts inside it.'},
  office:{bundle:true,name:'Home office',icon:'document',apps:['paperless','syncthing'],
    optional:{'paperless-office':'Support Office documents and emails'},
    description:'Find scanned paperwork by its contents and sync working files between devices.',
    needs:'Import a copy into Paperless. Keep the originals in Syncthing so document processing cannot delete your synced files.'},
  organizer:{bundle:true,name:'Family organizer',icon:'household',apps:['mealie'],
    optional:{immich:'Include photo and video backups with Immich'},
    description:'Plan meals, save recipes and share grocery lists. Add your family photos if you like.',
    needs:'Change the initial Mealie sign-in on the server. If you add photos, allow space for originals and a separate backup.'},
  protection:{bundle:true,name:'Server protection',icon:'shield',apps:['duplicati','scrutiny','gotify','uptimekuma'],
    description:'Schedule encrypted backups, watch your drives and receive alerts when apps go offline.',
    needs:'Choose monitored drives at review and connect Gotify alerts after setup. Duplicati only sees this stack’s shared snapshots. To protect an existing stack, add Duplicati there instead.'},
  photos:{bundle:true,name:'Family photos',icon:'photo',apps:['immich'],
    description:'Back up phone photos and videos, search by face or place, and share albums privately.',
    needs:'Create the first Immich account after installation. Photos live in this stack, so allow room for uploads and a separate backup.'},
  documents:{bundle:true,name:'Digital filing cabinet',icon:'document',apps:['paperless'],optional:{'paperless-office':'Support Office documents and emails'},
    description:'Turn scanned receipts, bills and PDFs into a searchable document library.',
    needs:'Paperless-ngx stores documents privately in this stack. Upload a sample file after creating your account.'},
  health:{bundle:true,name:'Server health',icon:'activity',apps:['uptimekuma','dozzle','scrutiny','gotify'],
    description:'Check uptime, read container logs, watch disk health and send alerts to your phone.',
    needs:'Choose the drives Scrutiny can read during review. Dozzle needs Docker access. Use a Gotify token to connect your alerts after setup.'},
  live:{bundle:true,name:'Live TV & channels',icon:'channels',features:[],apps:['dispatcharr','tunarr'],
    description:'Organize a TV subscription or turn your library into scheduled channels.',
    needs:'Dispatcharr needs your own authorized TV source. Tunarr creates channels from your existing library. Keep either or both.'},
  private:{bundle:true,name:'Private remote access',icon:'shield',apps:['tailscale'],
    description:'Reach selected apps on your devices through Tailscale. Choose exactly what to share.',
    needs:'Choose apps for this new stack below. To share an existing stack, open its Settings and add Tailscale there.'},
  essential:{name:'Stream your library',icon:'play',features:[],
    description:'Watch movies and shows from your own folders. Add files yourself.'},
  standard:{name:'Automated library',icon:'route',features:['automation'],
    description:'Track new releases, download them and organize the files automatically.'},
  family:{name:'Family requests',icon:'household',features:['automation','requests'],
    description:'Let people request movies and shows. You approve what gets added.'},
  complete:{name:'Complete media',icon:'stacks',features:['automation','requests','subtitles','monitoring'],
    description:'Combine streaming, downloads and family requests with subtitles and alerts.'},
  monitoring:{name:'Server monitoring',icon:'activity',apps:['uptimekuma','dozzle'],
    description:'Check which services are online and read container logs when something goes wrong.',
    needs:'Dozzle needs Docker access and opens on the server only. No media server required.'},
  custom:{name:'Pick individual apps',icon:'apps',apps:[],
    description:'Start with an empty stack and search for the apps you want.',
    needs:'Select one or more apps. We’ll include their required companion apps.'}
};
const goals=[
  ['media','play','Watch movies and TV','Choose your player first. Then we’ll help you decide what else you need.'],
  ['monitoring','activity','Keep an eye on my server','Check which services are online and read logs when something goes wrong.'],
  ['custom','apps','Choose my own apps','Build a stack from the catalog, including storage, backups and other tools.']
];
const playerChoices={
  plex:'Already use Plex? Sign in with your Plex account and connect the apps on your devices.',
  jellyfin:'Want local control? Create accounts on your own server and manage who can watch.',
  emby:'Already use Emby apps? Connect them to this server and manage profiles for your household.'
};
const playerTips={
  local:['I’m starting fresh','Jellyfin is a good starting point. You can create your first local account and scan your folders right here in Mediabox.'],
  plex:['I have a Plex account','Choose Plex to keep using your Plex account and familiar apps. Sign in once the server is running.'],
  emby:['My devices use Emby','Choose Emby to keep using those apps. Connect them to the new library after installation.']
};
const clientChoices={
  gluetun:'Use Proton VPN with WireGuard or OpenVPN, or connect to NordVPN or PIA with OpenVPN.',
  sabnzbd:'Start here if you have a Usenet account and want to manage downloads in your browser.',
  nzbget:'Choose this if you already use NZBGet or want to keep its familiar download queue.',
  qbittorrentvpn:'Use the qBittorrent web interface with a Private Internet Access VPN connection.',
  delugevpn:'Use this if you prefer Deluge and have a Private Internet Access VPN account.'
};
const appRoles={
  ...clientChoices,...classicTools,
  dispatcharr:'Combines TV playlists and program guides for your player.',
  tunarr:'Turns your library into channels with a schedule.',
  gotify:'Delivers private alerts from your applications.',
  scrutiny:'Checks disk health on drives you explicitly select.',
  unpackerr:'Extracts finished downloads for your library managers.',
  tailscale:'Shares only the apps you choose over your private network.',
  tracearr:'Shows active streams and playback history across players.',
  watchstate:'Keeps watched episodes and playback progress in sync across servers.',
  profilarr:'Keeps quality profiles consistent in Sonarr and Radarr.',
  sonarr:'Tracks TV series and organizes episodes.',radarr:'Tracks movies and organizes movie files.',
  prowlarr:'Shares your search sources with Sonarr and Radarr.',seerr:'Collects requests for your approval.',
  bazarr:'Finds and saves subtitles for movies and shows.',uptimekuma:'Checks whether your apps are online and sends alerts.',
  dozzle:'Shows live container logs on the server.',navidrome:'Streams music from your music folder.',
  audiobookshelf:'Plays audiobooks and podcasts from your other media folder.',
  plex:'Streams your library to Plex apps.',jellyfin:'Streams your library using accounts on this server.',
  emby:'Streams your library to Emby apps.'
};
const mediaPreset=id=>!!presets[id]?.features;
const needsClient=()=>draft.features?.some(key=>key==='automation'||key==='requests')||false;
const missingPlayer=()=>mediaPreset(draft.preset)&&!draft.config.services.some(id=>playerApps.includes(id));
const missingClient=()=>needsClient()&&!draft.config.services.some(id=>Object.hasOwn(clientChoices,id));
const joinNames=ids=>ids.map(nameOf).join(', ');
function beginSetup(key) {
  const preset=presets[key];
  if (key!==draft.preset) {
    draft.preset=key;
    draft.explicitApps=null;
    draft.features=[...(preset.features||[])];
    draft.level=key==='live'?'advanced':'recommended';
    draft.savedExtras=null;
    draft.client='';
    draft.config=copy(state.config);
    draft.config.services=[...featureApps(draft.features),...(preset.apps||[])];
  }
  wizardStep(preset.features?'players':'configure');
}
function changeFeatures(keys) {
  // Retain independent catalog selections and apps shared by several add-ons.
  const previous=featureApps(draft.features);
  const needed=featureApps(keys);
  const added=featureApps(keys.filter(key=>!draft.features.includes(key)));
  const hadDownloads=needsClient();
  draft.features=keys;
  const dropClient=hadDownloads&&!needsClient();
  const services=draft.config.services.filter(id=>
    (!previous.includes(id)||needed.includes(id))&&(!dropClient||id!==draft.client));
  if (dropClient) draft.client='';
  draft.config.services=[...new Set([...services,...added])];
}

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
function stackCard(id) {
  const p=presets[id];
  const items=[...(p.features?['Your player']:[]),...featureApps(p.features||[]).map(nameOf),...(p.apps||[]).map(nameOf),...(p.features?.includes('automation')?['Your downloader']:[])];
  return `<button type="button" class="recipe" data-do="${p.bundle?'bundle':'preset'}" data-key="${id}">
    <span class="project-title"><span class="stat-symbol">${icon(p.icon)}</span><b>${p.name}</b></span>
    <span>${p.description}</span>
    ${items.length?`<small>${esc(items.join(' · '))}</small>`:''}
    <strong>${p.features?'Choose players':items.length?'See apps':'Open catalog'} ${icon('right')}</strong>
  </button>`;
}
const setupBack=()=>btn('setup-back','Back','left','back-button');
const adviceBox='<div id="advice" class="advice" aria-live="polite"></div>';
function chooseStack(view) {
  const recovery=state.backups?.length?details('Restore from a backup',snapshotRows()):'';
  const advanced=`<details id="advanced-stacks"><summary>Advanced stacks <span>Files, books, home office, family, TV and server tools</span></summary>
    <p>Choose a project. We’ll include the databases and background services it needs.</p>
    <div class="recipes">${Object.keys(presets).filter(id=>presets[id].bundle).map(stackCard).join('')}</div></details>`;
  if (view==='browse') {
    const group=media=>Object.keys(presets).filter(id=>!presets[id].bundle&&mediaPreset(id)===media).map(stackCard).join('');
    wizardShell('Choose a stack','Pick a starting point. Your player and add-ons are yours to choose.',
      `<div class="recipes">${group(true)}</div>
        ${section('Other setups','These work without a media server.')}
        <div class="recipes">${group(false)}</div>${advanced}${recovery}`,setupBack());
  } else {
    const rows=goals.map(([key,glyph,label,description])=>
      `<button type="button" class="option-row" data-do="answer" data-key="${key}">
        <span class="stat-symbol">${icon(glyph)}</span><span><b>${label}</b><small>${description}</small></span>${icon('chevron')}
      </button>`).join('');
    wizardShell('What would you like to do?','Choose a goal and we’ll walk you through the tools that fit.',
      `<div class="guide">${rows}${advanced}${recovery}</div>`,setupBack());
  }
}
function choiceGroup(key,choices) {
  const cards=Object.entries(choices).map(([id,text])=>
    `<label class="preset">
      <input type="${key==='player'?'checkbox':'radio'}" name="${key}" value="${id}"
        ${(key==='player'?draft.config.services.includes(id):draft.client===id)?'checked':''}>
      ${mark(idOf(id))}<span><b>${esc(nameOf(id))}</b><small>${esc(text)}</small></span>
    </label>`).join('');
  return `<div class="presets ${key}">${cards}</div>`;
}
const nextBar=(key,label)=>`<div class="next-bar">
  <div id="step-note" role="status"></div>
  <button class="primary" id="continue-${key}" data-do="continue-${key}" type="button">${label} ${icon('right')}</button>
</div>`;
const levels={
  essential:['Essential','Just players and folders'],
  recommended:['Recommended','Choose helpful add-ons'],
  advanced:['Advanced','VPN, analytics, live TV and more']
};
function choosePlayers() {
  const levelPicker=draft.preset==='live'?'':`<fieldset class="setup-level"><legend>How much do you want to set up?</legend>
    <div>${Object.entries(levels).map(([id,[title,help]])=>`<label>
      <input type="radio" name="level" value="${id}" ${draft.level===id?'checked':''}>
      <span><b>${title}</b><small>${help}</small></span></label>`).join('')}</div></fieldset>`;
  const help=`<details id="player-help" class="coach"><summary>${icon('help')} Help me choose ${icon('chevron')}</summary>
    <div class="buttons">${Object.entries(playerTips).map(([key,[label]])=>btn('player-help',label,'','',key)).join('')}</div>
    <p id="player-tip" role="status">Choose the option that sounds like you for a suggestion.</p></details>`;
  wizardShell('Choose your player','This is where you’ll watch your movies and shows. Pick one or more to share the same library.',
    help+choiceGroup('player',playerChoices)+`<div id="plex-release">${plexRelease(draft.config)}</div>`+levelPicker+adviceBox+nextBar('players','Choose add-ons'),setupBack());
  playerStatus();
}
function playerStatus() {
  const ids=draft.config.services.filter(id=>playerApps.includes(id));
  $('#plex-release').hidden=!ids.includes('plex');
  $('#continue-players').disabled=!ids.length;
  $('#continue-players').innerHTML=(draft.level==='essential'?'Choose folders':'Choose add-ons')+' '+icon('right');
  $('#step-note').textContent=ids.length?joinNames(ids):'Select at least one player.';
  showAdvice($('#advice'),ids);
}
function optionalTool(id,title,description) {
  const app=idOf(id);
  if (!app||app.risk==='legacy'||releaseInfo(id).archived) return '';
  return `<label class="addon" data-tool="${id}">
    <input type="checkbox" name="tool" value="${id}" ${draft.config.services.includes(id)?'checked':''}>
    ${mark(app)}<span><b>${esc(title||app.name)}</b><span>${esc(description||classicTools[id])}</span>
      ${title?`<small>${esc(app.name)}</small>`:''}</span></label>`;
}
function advancedFeatures() {
  const tools=[
    ['tracearr','See who’s watching','Track active streams across players. Use this instead of a second analytics tool.'],
    ['unpackerr','Unpack downloads','Extract finished archives for Sonarr and Radarr.'],
    ['gotify','Get private alerts','Have your monitoring tools send you a message when something needs attention.'],
    ['scrutiny','Watch drive health','Choose which disks may share hardware readings during review.'],
    ['dispatcharr','Bring in live TV','Use an authorized TV playlist and program guide with your player.'],
    ['tunarr','Build my own channels','Schedule shows from your library like a TV station.'],
    ['tailscale','Watch away from home','Share only the apps you choose with your private Tailscale network.']
  ];
  const cards=tools.map(args=>optionalTool(...args)).join('');
  return `<details id="extra-tools" ${draft.level==='advanced'?'open':''}><summary>Advanced tools</summary>
    <p>Optional tools for streaming, access and server health. We’ll handle supporting services.</p>
    <div class="addons">${cards}</div></details>`;
}
function chooseFeatures() {
  const cards=Object.entries(features).map(([key,f])=>`<label class="addon">
    <input type="checkbox" name="feature" value="${key}" ${draft.features.includes(key)?'checked':''}>
    <span class="stat-symbol">${icon(f.icon)}</span><span><b>${f.title}</b><span>${f.text}</span>
    <small>${esc(joinNames(f.apps))}${key==='requests'?' + library automation':key==='automation'?' + your downloader':''}</small></span>
  </label>`).join('');
  const suggested=draft.preset==='live'?'We included Dispatcharr and Tunarr below. Keep either TV source or use both.':presets[draft.preset].features.length?`We’ve marked the features in ${presets[draft.preset].name}. Keep only what you’ll use.`:
    'Just playing your own files? You can leave everything off and add features later.';
  wizardShell('What else should your server do?',suggested,
    `<div class="addons">${cards}
      ${optionalTool('watchstate','Sync my watch history','Keep your place when switching players. Match your users and folders after setup.')}
      ${optionalTool('profilarr','Choose my video quality','Use the same quality preferences across Sonarr and Radarr. Review changes before syncing.')}
    </div>
    ${advancedFeatures()}
    <div id="feature-help" class="coach-note"></div>
    <details id="classics">
      <summary>Mediabox classics</summary>
      <p>Pick familiar tools from the original Mediabox. You’ll connect them yourself after setup. Leave similar features above unchecked if you only want these apps.</p>
      <div class="addons">${Object.keys(classicTools).map(id=>optionalTool(id)).join('')}</div>
    </details>
    ${nextBar('features','See my apps')}`,setupBack());
  featureStatus();
}
function selectFeature(el) {
  const keys=new Set(draft.features);
  if (el.checked) keys.add(el.value);
  else keys.delete(el.value);
  changeFeatures([...keys]);
  featureStatus();
}
function featureStatus() {
  const requests=draft.features.includes('requests');
  const automation=$('[name=feature][value=automation]');
  automation.disabled=requests;
  automation.checked=requests||draft.features.includes('automation');
  const ids=draft.config.services;
  const tools=ids.filter(id=>!playerApps.includes(id));
  const multiple=ids.filter(id=>playerApps.includes(id)).length>1;
  const managers=ids.includes('sonarr')||ids.includes('radarr');
  for (const [id,eligible] of [['watchstate',multiple],['profilarr',managers]]) {
    const card=$(`[data-tool="${id}"]`);
    if (card) card.hidden=!eligible&&!ids.includes(id);
  }
  const suggested=[['tracearr',multiple],['unpackerr',managers],['gotify',ids.includes('uptimekuma')],['scrutiny',state.disks?.length>1]];
  for(const [id,match] of suggested){
    const card=$(`[data-tool="${id}"]`);
    if(card) card.classList.toggle('suggested',!!match);
  }
  const matches=suggested.filter(([id,match])=>match&&!ids.includes(id)).map(([id])=>nameOf(id));
  $('#extra-tools summary').textContent='Advanced tools'+(matches.length?' · Suggestions for you':'');
  const count=tools.length;
  const notes=[];
  if(matches.length) notes.push('Under Advanced tools, consider '+matches.join(', ')+'.');
  if (ids.includes('watchstate')&&!multiple) notes.push('WatchState needs another server to sync with. You can also connect an existing server.');
  if (ids.includes('profilarr')&&!managers) notes.push('Profilarr needs an existing Sonarr or Radarr server. Uncheck it if you don’t have one.');
  if (requests) notes.push('Requests include library automation. Deselect requests to change automation separately.');
  if (needsClient()) notes.push('Next, choose how to download files. You can skip downloads if you don’t have a provider.');
  else if (draft.features.includes('subtitles')) notes.push('Sonarr and Radarr tell Bazarr which shows and movies you own. You can use them without downloads.');
  $('#feature-help').textContent=notes.join(' ');
  $('#step-note').textContent=count?`${count} supporting app${count===1?'':'s'} · ${joinNames(tools)}`:'Playback only';
  $('#continue-features').innerHTML=(needsClient()?'Choose downloader':'See my apps')+' '+icon('right');
}
function chooseClient() {
  const group=(title,desc,keys)=>`<section class="download-group">${section(title,desc)}
    ${choiceGroup('client',Object.fromEntries(keys.map(id=>[id,clientChoices[id]])))}</section>`;
  const body=group('I use Usenet','Add your Usenet provider details in the downloader after installation.',['sabnzbd','nzbget'])+
    group('I use torrents with a VPN','PIA users can choose either built-in client. Gluetun also supports Proton VPN and NordVPN.',
      ['qbittorrentvpn','delugevpn',...(draft.level==='advanced'||draft.client==='gluetun'?['gluetun']:[])])+
    (draft.level==='advanced'||draft.client==='gluetun'?'':btn('vpn-options','Show more VPN providers','shield'))+
    `<div class="skip-download"><div><b>Don’t have either?</b><p>Skip downloads and requests for now. Your player and other add-ons stay selected.</p></div>
    ${btn('skip-downloads','Skip downloads')}</div>${nextBar('client','See my apps')}`;
  wizardShell('How will you download files?','Choose one downloader for your setup. You’ll also need to connect your own search sources in Prowlarr.',body,setupBack());
  clientStatus();
}
function clientStatus() {
  $('#continue-client').disabled=missingClient();
  $('#step-note').textContent=missingClient()?'Choose a downloader or skip this step.':nameOf(draft.client);
}
function appChecklist(ids,selectedIds,name) {
  const groups=new Map();
  for (const id of ids) {
    const group=categoryOf(idOf(id));
    if (!groups.has(group)) groups.set(group,[]);
    groups.get(group).push(id);
  }
  return [...groups].map(([title,keys])=>`<section><h2>${esc(title)}</h2><div class="included">${keys.map(id=>{
    const a=idOf(id);
    const desc=appRoles[id]||a.description.replace(a.name+' - ','');
    return `<label class="pick-app" data-filter="${esc([id,a.name,title,desc].join(' ').toLowerCase())}">
      <input type="checkbox" name="${name}" value="${esc(id)}" ${selectedIds.includes(id)?'checked':''}>
      ${mark(a)}<span><b>${esc(a.name)}</b><small>${esc(desc)}</small><small class="required-by"></small></span>
    </label>`;
  }).join('')}</div></section>`).join('');
}
function syncChoices(inputs,ids) {
  for (const input of inputs) {
    const parents=ids.filter(id=>idOf(id)?.depends?.includes(input.value));
    input.checked=ids.includes(input.value);
    input.disabled=!!parents.length;
    input.title=parents.length?'Required by '+joinNames(parents):'';
    const note=input.closest('.pick-app')?.querySelector('.required-by');
    if (note) note.textContent=input.title;
  }
}
function projectSummary(ids) {
  draft.shown=[...new Set([...(draft.shown||[]),...ids])];
  return appChecklist(draft.shown,ids,'summary-app');
}
function editReview() {
  const initial=draft.config.services;
  const choices=new Set(draft.explicitApps||initial);
  const others=catalogApps().map(a=>a.id).filter(id=>!initial.includes(id));
  modal('Edit apps',`<input id="review-search" type="search" placeholder="Search all apps or categories" aria-label="Search all apps or categories">
    <div id="review-list">
      ${appChecklist(initial,initial,'review-app')}
      <details id="other-apps"><summary>Add other apps</summary>${appChecklist(others,initial,'review-app')}</details>
      <p id="no-matches" hidden>No matching apps.</p>
    </div>
    <p role="status" id="review-status"></p>
    <div class="actions">${btn('close','Cancel')}<button type="button" class="primary" id="update-review">Update review</button></div>`);
  const search=$('#review-search'), more=$('#other-apps'), save=$('#update-review');
  const inputs=$$('[name=review-app]');
  search.oninput=()=>{
    const query=search.value.trim().toLowerCase();
    if (query) more.open=true;
    for (const label of $$('#review-list label')) label.hidden=!label.dataset.filter.includes(query);
    for (const group of $$('#review-list section')) group.hidden=!group.querySelector('label:not([hidden])');
    more.hidden=!more.querySelector('section:not([hidden])');
    $('#no-matches').hidden=!!$('#review-list section:not([hidden])');
  };
  function refreshChoices() {
    const ids=withDependencies(choices);
    syncChoices(inputs,ids);
    const conflict=incompatible(ids)[0];
    const problem=!ids.length?'Choose at least one app.':
      mediaPreset(draft.preset)&&!ids.some(id=>playerApps.includes(id))?'Choose Plex, Jellyfin or Emby.':
      needsClient()&&!ids.some(id=>Object.hasOwn(clientChoices,id))?'Choose a downloader.':
      ids.includes('tailscale')&&!ids.some(id=>state.remotePorts?.[id])?'Choose an app to reach privately.':
      conflict?nameOf(conflict.a)+' conflicts with '+nameOf(conflict.b)+'. Choose one.':'';
    $('#review-status').textContent=problem||`${ids.length} app${ids.length===1?'':'s'} selected`;
    save.disabled=!!problem;
    const paths=pathKeys(initial);
    const foldersChanged=[...pathKeys(ids)].some(k=>!paths.has(k))||
      (ids.includes('plex')&&!initial.includes('plex'))||
      (ids.some(id=>encoderApps.includes(id))&&!initial.some(id=>encoderApps.includes(id)));
    save.textContent=foldersChanged?'Choose folders':'Update review';
    save.onclick=()=>perform(()=>{
      if (problem) return;
      draft.explicitApps=[...choices];
      draft.config.services=ids;
      if (!ids.includes(draft.client)) draft.client=ids.find(id=>Object.hasOwn(clientChoices,id))||'';
      dismiss();
      if (draft.trail.at(-1)==='storage'&&!pathKeys(ids).size) draft.trail.pop();
      if (foldersChanged&&draft.trail.at(-1)!=='storage') return wizardStep('storage');
      setup();
      if (foldersChanged) return focusMain();
      draft.explicitApps=[...choices];
      draft.config.services=ids;
      return review(draft);
    });
  }
  for (const input of inputs) input.onchange=()=>{
    if (input.checked) choices.add(input.value);
    else choices.delete(input.value);
    refreshChoices();
  };
  refreshChoices();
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
  if (view==='players') return choosePlayers();
  if (view==='features') return chooseFeatures();
  if (view==='client') return chooseClient();
  if (view==='storage') {
    const playback=performanceOptions(draft.config);
    wizardShell('Choose your folders','Use the suggested folders or find the files you already have.',
      `<form id="storage">${storageInputs(draft.config)}
        ${playback?details('Playback options',playback):''}
        <div class="actions">${btn('back','Back','left')}${submit('Review setup','review')}</div></form>${driveList()}`);
    return;
  }
  if (view!=='configure') return chooseStack(view);
  if (draft.explicitApps) {
    draft.config.services=draft.explicitApps;
    draft.explicitApps=null;
  }
  draft.shown=[];
  const p=presets[draft.preset];
  const body=`<div id="project-summary"></div>
    ${['custom','private'].includes(draft.preset)?'':`<div class="buttons">${btn('browse-apps','Add other apps','plus')}</div>`}
    ${p.optional?`<fieldset class="service-options extras"><legend>Optional features</legend>
      ${Object.entries(p.optional).map(([id,title])=>check('option',title,draft.config.services.includes(id),id)).join('')}
      ${p.optional['paperless-office']?'<p>We’ll manage Apache Tika and Gotenberg for you. Leave this off for scans and PDFs.</p>':''}</fieldset>`:''}
    <div class="selection-wrap">
      <div class="panel selection">
        <div><b id="selection-count" aria-live="polite"></b><p id="selection-names"></p></div>
        <button class="primary" type="button" id="choose-storage" data-do="next">Continue ${icon('right')}</button>
      </div>
      ${adviceBox}
    </div>
    <details id="customize" ${['custom','private'].includes(draft.preset)?'open':''}><summary>${draft.preset==='private'?'Choose apps for private access':'Customize apps'}</summary>${catalogCards(true)}</details>`;
  wizardShell(p.features?'Your media setup':p.name,p.needs||'Here’s what each app will do for you. Go back to change features or customize the list below.',body,setupBack());
  countSelected();
}
function countSelected() {
  const resolved=withDependencies(draft.config.services);
  const count=resolved.length;
  const omitted=featureApps(draft.features).filter(id=>!resolved.includes(id));
  const names=missingPlayer()?'Choose Plex, Jellyfin or Emby. You can select more than one.':
    missingClient()?'Choose a downloader to continue.':
    omitted.length?'Your custom list leaves out '+joinNames(omitted)+'. Some features may need these apps.':
    count?joinNames(resolved):'Choose at least one app below.';
  if (draft.preset!=='custom') $('#project-summary').innerHTML=projectSummary(resolved);
  syncChoices($$('[name=app],[name=option],[name=summary-app]'),resolved);
  $('#selection-names').textContent=names;
  $('#selection-count').textContent=`${count} app${count===1?'':'s'} selected`;
  const missingShare=resolved.includes('tailscale')&&!resolved.some(id=>state.remotePorts?.[id]);
  if (missingShare) $('#selection-names').textContent='Choose an app to reach privately, such as Immich, Paperless-ngx or a media player.';
  $('#choose-storage').disabled=missingShare||!count||missingPlayer()||missingClient()||!!incompatible(resolved).length;
  showAdvice($('#advice'),resolved,'setup');
  $('#choose-storage').innerHTML=(pathKeys(resolved).size?'Choose folders':'Review setup')+' '+icon('right');
}
function selectApps(el) {
  const services=new Set(draft.explicitApps||draft.config.services);
  draft.explicitApps=null;
  if (el.name==='client') {
    services.delete(draft.client);
    draft.client=el.value;
  }
  if (el.checked) services.add(el.value);
  else services.delete(el.value);
  draft.config.services=[...services];
  if (el.name==='player') return playerStatus();
  if (el.name==='client') return clientStatus();
  if (!services.has(draft.client)) draft.client=draft.config.services.find(id=>Object.hasOwn(clientChoices,id))||'';
  if (el.name==='tool') return featureStatus();
  countSelected();
  if (el.name==='summary-app') document.querySelector('[name=summary-app][value="'+el.value+'"]')?.focus({preventScroll:true});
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
  MINIO_PASS:'Silo root password (at least 8 characters)',SPEEDTEST_KEY:'Speedtest application key',
  TDARR_API_KEY:'Tdarr API key',TDARR_ADMIN_PASS:'Tdarr administrator password'
};
function credentialFields(keys) {
  return keys.map(k=>k==='MB_REGION'?
    `<div class="regions">${field(secretLabels[k],k,'type="text" autocomplete="off" autocapitalize="none"')}
       ${btn('regions','Load regions from PIA','refresh')}</div>`:
    field(secretLabels[k]||k,esc(k),'type="password" autocomplete="off"')).join('');
}
const providers={'':'Choose a VPN provider',protonvpn:'Proton VPN · OpenVPN','proton-wg':'Proton VPN · WireGuard',
  nordvpn:'NordVPN · OpenVPN','private internet access':'Private Internet Access · OpenVPN'};
const adminPasswords={SYNCTHING_PASS:'Syncthing',GOTIFY_PASS:'Gotify',UNPACKERR_PASS:'Unpackerr',QUANTUM_PASS:'FileBrowser Quantum'};
function serviceFields(keys,ids) {
  let html='';
  for (const [key,title] of Object.entries(adminPasswords)) {
    if (keys.delete(key)) html+=pw(title+' administrator password · 12 characters minimum',key);
  }
  if (keys.has('GLUETUN_PASS')||keys.has('GLUETUN_PROVIDER')) {
    for (const k of ['GLUETUN_PROVIDER','GLUETUN_USER','GLUETUN_PASS']) keys.delete(k);
    html+=`<fieldset class="service-options"><legend>Protect qBittorrent</legend>
      <label class="field">Connection<select name="GLUETUN_PROVIDER" required>${options(providers,state.vpnProvider)}</select></label>
      <p id="vpn-help"></p>
      ${field('OpenVPN service username','GLUETUN_USER','required autocomplete="off"')}
      <label class="field"><span id="vpn-label"></span><input type="password" name="GLUETUN_PASS" required autocomplete="off"></label>
    </fieldset>`;
  }
  if (keys.delete('MB_DISKS')) {
    html+=`<fieldset class="service-options"><legend>Which drives should Scrutiny monitor?</legend>
      <p>Only selected drives get raw read access. NVMe also requires the SYS_ADMIN capability. You can leave this empty and add drives later.</p>
      ${(state.disks||[]).map(d=>check('MB_DISKS','/dev/'+d,state.monitored?.includes(d),d)).join('')||'<p>No supported disks detected.</p>'}</fieldset>`;
  }
  if (keys.delete('TS_APPS')) {
    const share=ids.filter(id=>state.remotePorts?.[id]);
    html+=`<fieldset class="service-options"><legend>Choose private links</legend>
      <p>Only these apps will be shared on your Tailscale network. Enable HTTPS in Tailscale and review who can access the device.</p>
      ${share.map(id=>check('TS_APPS',nameOf(id)+' · HTTPS '+state.remotePorts[id],state.privateApps?.includes(id),id)).join('')}
      ${keys.delete('TS_AUTHKEY')?field('One-time Tailscale auth key','TS_AUTHKEY','type="password" required autocomplete="off" placeholder="tskey-auth-…"'):''}</fieldset>`;
  }
  return html+credentialFields([...keys]);
}
function vpnFields() {
  const select=$('[name=GLUETUN_PROVIDER]');
  if(!select) return;
  const wire=select.value==='proton-wg';
  const user=$('[name=GLUETUN_USER]');
  user.disabled=user.closest('label').hidden=wire;
  $('#vpn-label').textContent=wire?'WireGuard private key':'OpenVPN service password';
  $('#vpn-help').textContent=wire?'Copy PrivateKey from your Proton WireGuard configuration.':'Use service credentials supplied by your VPN provider. These can differ from your account password.';
  $('[name=GLUETUN_PASS]').value='';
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
  if (ids.includes('scrutiny')||change.options==='scrutiny') required.add('MB_DISKS');
  if (change.options==='gluetun') required.add('GLUETUN_PROVIDER');
  if (change.config.services.includes('tailscale') &&
      (change.options==='tailscale'||state.privateApps?.some(id=>!change.config.services.includes(id)))) {
    required.add('TS_APPS');
    for (const k of idOf('tailscale').requires) required.add(k);
  }
  if (required.has('TS_APPS')&&!change.config.services.some(id=>state.remotePorts?.[id])) {
    modal('Choose an app to share',`<p>${state.config.services.includes('tailscale')?
      'Remove Tailscale before removing the last shared app, or add another supported app first.':
      'Add a supported app first. You can share '+esc(joinNames(Object.keys(state.remotePorts||{})))+'.'}</p>
      <div class="actions">${btn('close','Go back')}</div>`);
    return;
  }
  if ((ask||required.has('TS_APPS')) && !change.legacy && required.size) {
    const title=required.has('TS_APPS')||required.has('MB_DISKS')?'Application settings':'Application credentials';
    modal(title,`<form id="secrets">
      <p>Choose the sign-in details and access for your selected applications.</p>
      ${serviceFields(required,change.config.services)}
      <div class="actions">${btn('close','Cancel')}${submit('Review changes')}</div></form>`);
    vpnFields();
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
  const collection=proposed.preset==='live'?'live':presets[proposed.preset]?.bundle?'custom':mediaPreset(proposed.preset)?
    (proposed.features.includes('requests')?'family':proposed.features.includes('automation')?'standard':'essential'):proposed.preset;
  let plan;
  try {
    plan=await api('plan',{stack,collection,autoConnect:!state.installed&&!proposed.legacy,legacyServices:proposed.legacyServices,
      config:proposed.config,legacy:proposed.legacy,update:proposed.update,replaceLocation:proposed.replaceLocation,secrets});
  } catch (err) {
    if (busyPort(err.message,proposed.legacyServices||proposed.config.services)) return;
    throw err;
  }
  currentPlan=plan;
  expiry=Date.now()+600000;
  const helpers=(state.apps||[]).flatMap(a=>a.companions||[]);
  const visible=ids=>(ids||[]).filter(id=>!helpers.some(h=>h.id===id));
  const managed=helpers.filter(h=>plan.companions?.includes(h.id)).map(h=>h.name);
  const diff=[['Add',plan.add],['Remove',plan.remove],['Change',plan.change]].map(([title,all])=>{
    const ids=visible(all);
    return ids.length?`<div class="diff"><b>${title}</b><span>${esc(ids.map(nameOf).join(', '))}</span></div>`:'';
  }).join('');
  const r=plan.resources;
  const size=n=>bytes(n*1024*1024);
  const budget=r?`<div class="budget"><div><small>Estimated RAM</small><b>${size(r.memory)}</b>
    <small>${r.installedMemory?size(r.installedMemory)+' installed':'Small installation'}</small></div>
    <div><small>Starting disk space</small><b>${size(r.storage)}</b><small>${size(r.freeStorage)} available</small></div>
    ${r.cpus?`<div><small>Processor</small><b>${esc(r.cpus)} logical CPUs</b><small>${r.gpu==='none'?'Software encoding':esc(r.gpu.toUpperCase())+' available'}</small></div>
    <div><small>Network</small><b>Ports checked</b><small>${plan.ports?.length||0} bindings</small></div>`:''}
    <p>Allow extra space for uploads and backups, and more memory for transcoding.</p></div>`:'';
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
    ['Plex release',before.channel,plan.plexChannel||before.channel,v=>plexChannels[v]],
    ['Shared parent',before.optimized,after.optimized,v=>v?'Enabled':'Disabled'],
    ['Libraries',before.enabledPaths,after.enabledPaths,ids=>ids.map(k=>folders[k]).join(', ')||'None']
  ].filter(([,old,value])=>JSON.stringify(old)!==JSON.stringify(value))
   .map(([title,old,value,format])=>`<div class="diff"><b>${title}</b><span>${esc(format(old))} → ${esc(format(value))}</span></div>`).join('');
  modal('Review changes',`<p>${esc(plan.summary)}</p>${diff}
    ${proposed===draft&&draft.preset&&!state.installed&&!proposed.legacy?btn('edit-review','Edit apps','plus'):''}
    ${settings}${budget}
    ${plan.autoConnect?`<div class="managed">${check('autoConnect','Connect supported apps after installation',proposed.autoConnect??true)}
    <small>Add missing library folders and link Prowlarr or SABnzbd to Sonarr and Radarr. Existing settings stay in place. You can finish account sign-ins later.</small></div>`:''}
    ${managed.length?`<div class="managed"><b>Managed automatically</b><p>${esc(managed.join(' · '))}</p>
      <small>Starts, updates and backs up with the app. Only the main app appears on Home.</small></div>`:''}
    ${plan.updates?.length?'<p>Compatibility checks passed for the current configuration. Images are checked before any services stop.</p>':''}
    <div id="review-advice" class="advice" aria-live="polite"></div>
    ${plan.warnings?.map(warn).join('')||''}
    ${plan.services?.length?details('Applications after changes',listText(visible(plan.services).map(nameOf))):''}
    ${paths?details('Storage paths',paths):''}
    ${access?details('Folder access by app','<p>Server path → path inside the app</p>'+access):''}
    ${plan.ports?.length?details('Network ports',listText(plan.ports)):''}
    <div class="actions">${btn('close',plan.unchanged?'Close':'Go back')}
      ${plan.unchanged?'':`<button class="primary" id="apply" type="button" data-do="apply">${state.installed?'Apply changes':proposed.legacy?'Import server':'Install applications'}${icon('check')}</button>`}</div>`);
  showAdvice($('#review-advice'),visible(plan.services));
}


function performanceOptions(c) {
  if (!c.services.some(id=>encoderApps.includes(id))) return '';
  const gpuLabels={none:'Software only',intel:'Intel Quick Sync',amd:'AMD',nvidia:'NVIDIA'};
  const choices=[...new Set(['none',...(state.gpus||[]),c.gpu])];
  return `<div class="panel">${section('Playback','Software playback works without a GPU. Set up hardware encoding in your media app after installation.')}
    <div class="columns"><label class="field">Hardware acceleration<select name="gpu">${options(Object.fromEntries(choices.map(key=>[key,gpuLabels[key]||key])),c.gpu)}</select></label>
    ${c.services.includes('plex')?plexRelease(c):''}</div></div>`;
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
    ${!state.installed?managerPanel():''}
    <div class="panel">${section('System information')}<p>Mediabox ${esc(state.version)}</p><code>${esc(state.project||state.host)}</code></div>`);
}
const actions={
  'manager-update':'Switch to the prepared version. Sign back in after the brief interruption to check the result. Running apps stay online.',
  'manager-rollback':'Restore the previous manager version. The menu will be offline briefly. Application data stays in place.',
  'scan-updates':'Compare installed images with their registries. This sends image names to the registries and leaves your apps running.',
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
function managerPanel() {
  const m=state.manager;
  if (!m) return '';
  return `<div class="panel">${section('Mediabox manager',m.release+' · '+m.current)}
    ${m.status?`<p>${esc(m.status)}</p>`:''}
    ${m.busy?'<p>A manager or storage task is running. Refresh in a moment.</p>':`
      ${m.prepared?`<div class="row"><b>Ready · ${esc(m.prepared)}</b>${btn('action','Update manager','refresh','','manager-update')}</div>`:
        details('How to prepare an update','<p>On the server, open the reviewed version and run <code>bash install.sh --prepare-update</code>. Refresh this page to confirm the switch.</p>')}
      ${m.previous?`<div class="row"><b>Previous · ${esc(m.previous)}</b>${btn('action','Roll back manager','left','','manager-rollback')}</div>`:''}`}
  </div>`;
}
function scheduleSummary() {
  const p=state.backupPolicy;
  if (!p) return '';
  return `<div class="row"><div><b>${esc(({off:'Manual backups',daily:'Daily backup',weekly:'Sunday backup'})[p.frequency])}</b>
    <small>${p.next?'Next · '+esc(when(p.next))+' local time':'Choose a time for automatic backups.'}</small>
    ${p.lastSuccess?`<small>Last verified · ${esc(when(p.lastSuccess))}</small>`:''}
    ${p.export?`<small>${p.published?'Shared with Duplicati · '+esc(p.published):'Waiting for the next verified backup'}</small>`:''}
    </div>${btn('schedule','Backup settings','time')}</div>${warn(p.lastError)}`;
}
function backupSettings() {
  const p=state.backupPolicy, available=!!idOf('duplicati')?.selected;
  modal('Backup settings',`<form id="backup-settings">
    <p>Scheduled backups briefly pause this stack. Keep media files backed up separately. Automatic backups follow your retention setting.</p>
    <label class="field">Schedule<select name="frequency">${options({off:'Manual only',daily:'Every day',weekly:'Every Sunday'},p.frequency)}</select></label>
    ${field('Time in UTC','time',`type="time" required value="${esc(p.time)}"`)}
    ${available?`${check('export','Share the latest verified backup with Duplicati',p.export)}
      <p>This copy contains all backed-up app data and secrets. In Duplicati, back up <code>/mediabox/latest</code> to an encrypted destination on another machine. Schedule it after this backup and store the passphrase separately.</p>`:
      '<p>To send an encrypted copy off this server, add Duplicati to this stack.</p>'}
    <div class="actions">${btn('close','Cancel')}${submit('Save backup settings')}</div></form>`);
}
async function recoverStack(snapshot) {
  const info=await api(scoped('recovery','snapshot='+encodeURIComponent(snapshot)));
  task={action:'recover',snapshot,digest:info.digest};
  modal('Recover on this server',`<form id="recovery">
    <p>Restore ${esc(info.project)} from ${esc(info.address)} to ${esc(state.host)} · ${bytes(info.bytes)}.</p>
    <p>${esc(joinNames(info.services.filter(id=>idOf(id))))}</p>
    ${info.folders.length?'<p>Map each library to its existing folder on this server. Approve external locations with the installer first.</p>':''}
    ${info.folders.map((old,i)=>field(old,'folder-'+i,`required data-original="${esc(old)}" value="${esc(old)}"`)).join('')}
    ${warn('Use a trusted backup and the same Linux user and group IDs. This resets household sharing, GPU and disk choices. Review backup schedules after recovery.')}
    <label class="check"><input type="checkbox" name="confirmed" required>I trust this backup and the original server is offline.</label>
    <div class="actions">${btn('close','Cancel')}${submit('Recover stack')}</div></form>`);
}
async function downloadReport() {
  const data=await api(scoped('diagnostics'));
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  const link=document.createElement('a');
  link.download='mediabox-diagnostics.json';
  link.href=url;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function snapshotRows() {
  return (state.backups||[]).map(b=>
    `<div class="row"><div><b>${esc(b.id)}</b><small>${b.automatic?'Automatic':'Manual'}</small></div>${state.installed?btn('restore','Restore','','',b.id):btn('recover','Review recovery','','',b.id)+btn('restore','Restore in place','','',b.id)}</div>`).join('');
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
   `${installed?`<div class="panel">${section('Diagnostics','The report includes app status and task results. It excludes logs, paths, network details and credentials.',btn('diagnostics','Download report','document'))}
    ${tests.map(actionRow).join('')}</div>
    <div class="panel" id="updates">${section('App updates','Checks the tags you use, including latest. Pinned tags stay on their current release line. No apps restart during a check.',btn('scan','Check for updates','refresh'))}
    ${state.config.services.includes('plex')&&state.config.channel!=='latest'?'<p>Plex also checks for server releases on startup.</p>':''}
    ${state.updates?.checked?`<small>Last checked · ${esc(when(state.updates.checked))}</small>
    <p>${state.updates.changed.length?'Updates available for '+esc(joinNames(state.updates.changed)):state.updates.unknown.length?'No updates confirmed. Some checks were incomplete.':'All checked images are up to date.'}</p>
    ${state.updates.changed.length?btn('update-changed','Review available updates','right','primary'):''}
    ${state.updates.unknown.length?warn('Could not check '+joinNames(state.updates.unknown)):''}`:''}</div>`:''}
    ${installed||snapshots?`<div class="panel">${section('Backups')}
      ${installed?scheduleSummary()+actionRow('backup')+actionRow('backups'):''}${snapshots||'<p>No backups yet.</p>'}</div>`:''}
    ${installed?`<div class="panel">${section('All applications in this stack','The manager stays available. Stopping or restarting apps interrupts active sessions.')}
      <div class="buttons">${btn('start','Start all','play')}${btn('restart','Restart all','refresh')}${btn('stop','Stop all','minus','danger')}</div></div>`:''}
    ${managerPanel()}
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
    const clients=selected().filter(a=>['qbittorrentvpn','delugevpn','nzbget','gluetun'].includes(a.id));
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
async function plexAccount() {
  const info=await api(scoped('plex'));
  const beta=state.config.channel==='beta';
  const summary=`<p>${esc(plexChannels[state.config.channel])}${info.version?' · Server '+esc(info.version):''}</p>`;
  if (info.claimed) {
    return modal('Plex account',summary+`<p>This server is already linked. Manage the account in Plex.</p>
      ${beta?'<p>Restart Plex to check for a Plex Pass release. Active streams will stop.</p>':''}
      <div class="actions">${btn('close','Close')}${beta?btn('restart','Restart Plex','refresh','','plex'):''}</div>`);
  }
  modal('Claim Plex',summary+`<form id="plex-claim" autocomplete="off" method="post">
    <p>Sign in at <a href="https://www.plex.tv/claim" target="_blank" rel="noopener noreferrer">plex.tv/claim ${icon('external')}</a> with the account that will own this server. Paste the temporary code here right away.</p>
    ${field('Plex claim code','claimCode','required type="password" autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="134" placeholder="claim-…"')}
    <small>We send the code once, wait up to 90 seconds for Plex, then verify the link. You can close this window after submitting.</small>
    ${beta?'<p>After claiming, restart Plex to check for Plex Pass releases.</p>':''}
    <div class="actions">${btn('close','Cancel')}${submit('Claim Plex')}</div></form>`);
  $('#plex-claim').dataset.revision=info.revision;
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
    case 'replace-location': return remapLocation(task.from,data.get('target'));
    case 'backup-settings':
      return enqueue('action',{action:'backup-policy',frequency:data.get('frequency'),time:data.get('time'),export:data.has('export')});
    case 'recovery':
      return enqueue('action',{...task,confirmed:data.has('confirmed'),
        folders:Object.fromEntries($$('[data-original]',form).map(input=>[input.dataset.original,input.value.trim()]))});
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
    case 'secrets': {
      const secrets=Object.fromEntries([...data].filter(([,value])=>value));
      if(form.querySelector('[name=MB_DISKS]')) secrets.MB_DISKS=data.getAll('MB_DISKS').join(',');
      if(form.querySelector('[name=TS_APPS]')) {
        if(!data.has('TS_APPS')) throw new Error('Choose at least one app for private access.');
        secrets.TS_APPS=data.getAll('TS_APPS').join(',');
      }
      return requestPlan(secrets);
    }
    case 'plex-claim': {
      const claimCode=data.get('claimCode').trim();
      form.reset();
      if (!/^claim-[A-Za-z0-9_-]{12,128}$/.test(claimCode)) throw new Error('Paste a fresh claim code from plex.tv/claim.');
      return enqueue('action',{action:'plex-claim',claimCode,revision:form.dataset.revision});
    }
    case 'jellyfin':
      return enqueue('action',{action:'jellyfin',username:data.get('username').trim(),password,libraries:data.getAll('libraries'),localOnly:data.has('localOnly')});
  }
}
async function handleClick(control) {
  const {do:op,key}=control.dataset;
  switch(op) {
    case 'retry': return boot();
    case 'add-location':
      return modal('Add storage',`<p>Mount the new disk on the server. From the Mediabox checkout, approve the folder you need, then refresh this page.</p>
        <pre>bash install.sh --storage /mnt/new-library</pre><p>Only approve folders that this manager may read and write.</p>
        <div class="actions">${btn('close','Close')}</div>`);
    case 'replace-location': return replaceLocation(key);
    case 'retire':
      task={action:'retire-storage',path:key};
      return modal('Retire storage',`<p>Remove this storage approval for <code>${esc(key)}</code> after checking for other users. This briefly restarts the manager. Files stay on disk.</p>${warn(state.manager.storage.find(d=>d.path===key)?.warning)}
        <div class="actions">${btn('close','Cancel')}${btn('confirm','Retire location','minus','danger')}</div>`);
    case 'checklist': return modal('Setup checklist',setupSteps(true)||'<p>No setup required.</p>');
    case 'toggle-task': return enqueue('action',{action:'setup-task',task:key,done:!state.setup[key]});
    case 'diagnostics': return downloadReport();
    case 'schedule': return backupSettings();
    case 'recover': return recoverStack(key);
    case 'select-legacy':
      for (const input of $$('[name=legacyApp]')) input.checked=key==='all';
      return legacyCredentials();
    case 'new-stack': return startStack(key);
    case 'new-import': return nameImport();
    case 'answer': return beginSetup(key==='media'?'essential':key);
    case 'setup-back': return wizardStep();
    case 'bundle': case 'preset': return beginSetup(key);
    case 'player-help':
      for (const button of $$('[data-do=player-help]')) button.setAttribute('aria-pressed',String(button.dataset.key===key));
      $('#player-tip').textContent=playerTips[key][1];
      return;
    case 'continue-players':
      if (!missingPlayer()&&draft.level==='essential') {
        draft.savedExtras??={features:draft.features,client:draft.client,apps:draft.config.services.filter(id=>!playerApps.includes(id))};
        draft.config.services=draft.config.services.filter(id=>playerApps.includes(id));
        draft.features=[];
        draft.client='';
        return wizardStep('storage');
      }
      if (!missingPlayer()&&draft.savedExtras) {
        draft.config.services.push(...draft.savedExtras.apps);
        draft.features=draft.savedExtras.features;
        draft.client=draft.savedExtras.client;
        draft.savedExtras=null;
      }
      if (!missingPlayer()) return wizardStep('features');
      return;
    case 'continue-features': return wizardStep(needsClient()?'client':'configure');
    case 'vpn-options': draft.level='advanced'; return chooseClient();
    case 'continue-client':
      if (!missingClient()) return wizardStep('configure');
      return;
    case 'skip-downloads':
      changeFeatures(draft.features.filter(key=>!['automation','requests'].includes(key)));
      draft.trail.pop();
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
    case 'plex-account': return plexAccount();
    case 'jellyfin': return jellyfin();
    case 'regions': {
      const {regions}=await api('regions');
      const input=$('input[name=MB_REGION]',control.closest('.regions'));
      const names=[...new Set([input.value,...regions])].filter(Boolean);
      input.outerHTML=`<select name="MB_REGION">${options({'':'Use existing profile',...Object.fromEntries(names.map(name=>[name,name]))},input.value)}</select>`;
      control.remove();
      return;
    }
    case 'private-access': return privateAccess(key);
    case 'setup-app': case 'app': return appDialog(key);
    case 'app-options': return review({...edit(),options:key});
    case 'action': return confirmAction(key);
    case 'start': case 'stop': case 'restart': case 'logs': return confirmAction(op,key);
    case 'restore': return confirmAction('restore','',key);
    case 'confirm': return enqueue('action',task);
    case 'scan':
      if (page!=='maintenance') {
        history.replaceState(null,'',href('maintenance'));
        page='maintenance';
      }
      return enqueue('action',{action:'scan-updates'});
    case 'update-changed':
      if (!state.updates?.changed.length) throw new Error('Check for updates again.');
      return review({...edit(),update:[...state.updates.changed]});
    case 'add': case 'remove': case 'update': case 'update-all': {
      const change=edit(), c=change.config;
      if (op==='add') c.services=withDependencies([...c.services,key]);
      else if (op==='remove') {
        const dependent=c.services.find(id=>idOf(id)?.depends.includes(key));
        if (dependent) throw new Error('Remove '+nameOf(dependent)+' first. It needs '+nameOf(key)+'.');
        c.services=c.services.filter(id=>id!==key);
        c.shared=c.shared.filter(id=>id!==key);
      } else change.update=op==='update'?[key]:[...c.services];
      return review(change,op==='add');
    }
    case 'browse-apps':
      $('#customize').open=true;
      $('#search').focus();
      return;
    case 'edit-review':
      draft.autoConnect=$('[name=autoConnect]')?.checked;
      return editReview();
    case 'apply':
      if (Date.now()>expiry) throw new Error('This review has expired. Go back to check the plan again.');
      return enqueue('apply',{id:currentPlan.id,autoConnect:!!$('[name=autoConnect]')?.checked});
    case 'drop-choice':
      selectApps({name:'app',value:key,checked:false});
      $('#choose-storage:enabled, #advice button, #customize summary')?.focus();
      return;
    case 'next':
      if (incompatible(withDependencies(draft.config.services)).length) throw new Error('Resolve the app conflict before continuing.');
      if (missingPlayer()) throw new Error('Choose Plex, Jellyfin or Emby to continue.');
      if (missingClient()) throw new Error('Choose a downloader to continue.');
      draft.explicitApps??=[...draft.config.services];
      draft.config.services=withDependencies(draft.config.services);
      if (!pathKeys(draft.config.services).size) return review(draft);
      return wizardStep('storage');
    case 'back':
      if (draft.explicitApps) {
        draft.config.services=draft.explicitApps;
        draft.explicitApps=null;
      }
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
  const surprise=event.target.closest('.lake button');
  if (surprise) {
    surprise.setAttribute('aria-pressed',String(surprise.getAttribute('aria-pressed')!=='true'));
    return;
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
  if (el.name==='GLUETUN_PROVIDER') vpnFields();
  if (el.name==='channel' && el.closest('#plex-release')) draft.config.channel=el.value;
  if (el.name==='level') {
    draft.level=el.value;
    $('.steps').outerHTML=setupProgress();
    playerStatus();
  }
  if (el.name==='feature') selectFeature(el);
  if (['summary-app','app','player','client','tool','option'].includes(el.name)) selectApps(el);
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

