'use strict';
const $ = id => document.getElementById(id);
const paths = {
  edit:'M4 20l5-1L21 7l-4-4L5 15l-1 5z M14 6l4 4',
  download:'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',
  logout:'M10 4H4v16h6 M9 12h12 M16 7l5 5-5 5',
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  cup:'M6 3h12v6a6 6 0 0 1-12 0z M6 5H2q0 7 5 7 M18 5h4q0 7-5 7 M12 15v5 M8 21h8',
  chart:'M4 3v18h17 M9 16v-5 M14 16V5 M19 16V8',
  send:'M3 3l19 9-19 9 3-9z M6 12h15',
  settings:'M3 7h4m6 0h8M3 17h8m6 0h4 M7 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M11 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  plane:'M2 11 22 3l-4 18-7-6 6-7-9 6z M11 15v4l2-2',
  calendar:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2 M3 10h18 M8 3v4 M16 3v4',
  refresh:'M20 4v6h-6 M20 10a8 8 0 1 0 0 5', plus:'M12 4v16 M4 12h16',
  check:'M20 11v8q0 2-2 2H5q-2 0-2-2V6q0-2 2-2h10 M8 11l4 4L22 4',
  people:'M5 8a4 4 0 1 0 8 0 4 4 0 0 0-8 0 M2 20q0-5 7-5t7 5 M16 4q6 4 0 8 M18 15q4 1 4 5',
  arrow:'M4 12h16m-6-6 6 6-6 6', save:'M4 12l5 5L20 6',
  trash:'M3 6h18 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7',
  up:'M6 15l6-6 6 6', down:'M6 9l6 6 6-6', grip:'M9 6h.2 M15 6h.2 M9 12h.2 M15 12h.2 M9 18h.2 M15 18h.2',
  home:'M3 11l9-8 9 8 M5 10v10h14V10 M10 20v-6h4v6',
  list:'M8 6h13 M8 12h13 M8 18h13 M3.5 6h.01 M3.5 12h.01 M3.5 18h.01',
  file:'M14 3H6v18h12V7z M14 3v4h4 M9 12h6 M9 16h6',
  pointer:'M9 9l5 12 1.8-5.2L21 14z M7.2 2.2 8 5.1 M5.1 8 2.2 7.2 M14 4.1 12 6.2 M6.2 12 4.1 14',
  bell:'M6 10a6 6 0 0 1 12 0c0 5 2 6.5 2 6.5H4S6 15 6 10 M10.3 20a2 2 0 0 0 3.4 0',
  chevron:'M6 9l6 6 6-6', image:'M3 5h18v14H3z M3 16l5-5 4 4 3-3 6 6 M15.5 9h.01',
  eye:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
  eyeOff:'M3 3l18 18 M10.6 5.1A10.6 10.6 0 0 1 12 5c6 0 10 7 10 7a17.6 17.6 0 0 1-3.4 4.2 M6.2 6.3A17.5 17.5 0 0 0 2 12s4 7 10 7a10.5 10.5 0 0 0 5.8-1.7 M10 10a3 3 0 0 0 4 4'
};
const icon = name => `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
const repeat = (n, draw) => Array.from({length:n}, (_, i) => draw(i)).join('');
const number = n => n.toLocaleString('ru-RU');
function escapeText(text) {
  const span = document.createElement('span');
  span.textContent = text;
  return span.innerHTML;
}
const today = new Date().toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long',year:'numeric'});
$('date').textContent = today[0].toUpperCase()+today.slice(1);
document.querySelectorAll('[data-icon]').forEach(el => el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
$('mark').innerHTML = repeat(12, i=>`<path transform="rotate(${30*i})" d="M0 -24L5 -12 0 -6 -5 -12Z"/>`);
$('waves').innerHTML = repeat(23,i=>`<path d="M-10 ${46+6*i} C90 ${-80+12*i} 136 ${275-9*i} 270 ${157-5*i}"/>`);
document.querySelectorAll('.stats').forEach(box=>{
  const shapes=['<ellipse rx="24" ry="61"/>','<rect x="-45" y="-45" width="90" height="90" rx="9"/>','<circle cx="22" r="38"/>'];
  [...box.children].filter(child=>child.tagName==='ARTICLE').forEach((card,i)=>{
    if(i>2) return;
    card.insertAdjacentHTML('beforeend',`<svg class="art" aria-hidden="true" viewBox="-65 -65 130 130">${repeat(18,j=>`<g transform="rotate(${[10,5,20][i]*j})">${shapes[i]}</g>`)}</svg>`);
  });
});

let state, selected, timer, editingCandidate, sending=false, refreshVersion=0;
const drafts = new Map();
function notify(text) {
  clearTimeout(timer);
  const toast = $('toast');
  (document.querySelector('dialog[open]') || document.body).append(toast);
  toast.textContent = text;
  toast.hidden = false;
  timer = setTimeout(()=>toast.hidden=true,3500);
}
function action(control, work) {
  return async event => {
    event.preventDefault();
    if (control.disabled) return;
    control.disabled = true;
    try { await work(event); }
    catch (error) { notify(error.message); }
    finally { control.disabled = false; if (control.id==='send') updateSend(); }
  };
}
function submit(id, work) {
  $(id).onsubmit = action($(id).querySelector('button:not([type=button])'), work);
}
let idleTimer, lastRequest=0;
function markActivity(now) {
  if (now<lastRequest) return;
  lastRequest=now;
  clearTimeout(idleTimer);
  idleTimer=setTimeout(()=>location.replace('/'),Math.max(0,now+1801000-Date.now()));
}
// Renew while someone is typing or navigating locally, never from an idle poll.
for (const type of ['keydown','pointerdown','input']) {
  document.addEventListener(type,event=>{
    if(!event.isTrusted || !state || Date.now()-lastRequest<240000) return;
    lastRequest=Date.now();
    api('activity',{}).catch(err=>notify(err.message));
  },{passive:true});
}
async function api(path, data) {
  const requestedAt=Date.now();
  const response = await fetch('/api/'+path,data ? {
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
  } : {cache:'no-store'});
  markActivity(requestedAt);
  if (response.status===401) {
    location.replace('/');
    throw Error('Войдите в панель заново');
  }

  if (response.status===429) throw Error('Слишком много попыток. Подождите минуту.');
  if (!response.ok) {
    const error=await response.json().catch(()=>({}));
    throw Error(error.error || 'Не удалось выполнить запрос. Проверьте данные и подключение.');
  }
  return response.json();
}
function navigate() {
  const links = [...document.querySelectorAll('nav a')];
  const current = links.find(a=>a.hash===location.hash) || links[0];
  links.forEach(a=>a.removeAttribute('aria-current'));
  current.setAttribute('aria-current','page');
  document.querySelectorAll('section').forEach(el=>el.hidden='#'+el.id!==current.hash);
  $('heading').textContent = current.textContent;
  document.title = current.textContent+' · awardbot';
  $('new').hidden = !['#cats','#overview'].includes(current.hash);
  current.scrollIntoView({block:'nearest',inline:'nearest'});
  window.scrollTo(0,0);
  if (current.hash==='#home' && typeof refreshHomeLoad==='function') refreshHomeLoad();
  if (state && current.hash==='#results') refresh().catch(e=>notify(e.message));
  if (state && current.hash==='#buttons') renderButtonEditor();
}
window.addEventListener('hashchange',navigate);
window.addEventListener('pageshow',event=>{ if(event.persisted) location.reload(); });
const empty = `<div class="empty">${icon('cup')}<b>Пока нет номинаций</b><button class="secondary" data-create>Создать номинацию</button></div>`;
function summary(cat, index) {
  return `<div class="entry"><span class="number">${String(index+1).padStart(2,'0')}</span>
    <div><b>${escapeText(cat.name)}</b><small>Номинантов · ${cat.candidates.length}</small></div>
    <div><b>${number(cat.total)}</b><small>Голоса</small></div></div>`;
}
function results(cat) {
  const scores = [...cat.candidates].sort((a,b)=>b.votes-a.votes).map(p=>{
    const pct = cat.total ? p.votes*100/cat.total : 0;
    return `<div class="score"><div class="row"><span>${escapeText(p.name)}</span>
      <b>${number(p.votes)} · ${number(Math.round(pct*10)/10)}%</b></div>
      <div class="track"><div style="width:${pct}%"></div></div></div>`;
  }).join('');
  return `<article><div class="row"><h2>${escapeText(cat.name)}</h2><small>Голоса · ${number(cat.total)}</small></div>
    ${scores || '<p>В этой номинации пока нет номинантов.</p>'}</article>`;
}
function renderEditor() {
  const cats = state.categories;
  const cat = cats.find(c=>c.id===selected) || cats[0];
  selected = cat?.id;
  $('list').innerHTML = cats.map((c,i)=>`<div class="choice ${c===cat?'active':''}" draggable="true" data-id="${c.id}">
    <button aria-pressed="${c===cat}" data-pick>${icon('grip')}<span>${escapeText(c.name)}</span></button>
    <div class="order"><button aria-label="Переместить вверх" data-step="-1" ${i?'':'disabled'}>${icon('up')}</button>
    <button aria-label="Переместить вниз" data-step="1" ${i===cats.length-1?'disabled':''}>${icon('down')}</button></div></div>`).join('') || empty;
  $('detail').hidden = !cat;
  if (!cat) return;
  const draft = drafts.get(selected) || cat;
  $('catTitle').textContent = cat.name;
  $('categoryName').value = draft.name;
  $('style').value = draft.style;
  $('desc').value = draft.description;
  $('media').value = draft.media;
  syncMediaPreview('media');
  const people = new Map(cat.candidates.map(p=>[p.id,p]));
  const candRows = (cat.candidate_rows?.length ? cat.candidate_rows : cat.candidates.map(p=>[p.id]))
    .map(row => row.map(id=>people.get(id)).filter(Boolean)).filter(row=>row.length);
  const candCard = p=>`<div class="cand-card" draggable="true" data-cand-id="${p.id}" title="Перетащите, чтобы изменить ряд или порядок">
    <span class="cand-grip" aria-hidden="true">${icon('grip')}</span>
    <span class="cand-sample st-${p.style || 'default'}">${escapeText(p.name)}</span>
    <span class="cand-actions">
      <button type="button" data-rename="${p.id}" title="Редактировать" aria-label="Редактировать номинанта">${icon('edit')}</button>
      <button type="button" class="danger" title="Удалить" data-remove="${p.id}" aria-label="Удалить номинанта">${icon('trash')}</button>
    </span>
  </div>`;
  const candAdd = `<button type="button" class="cand-add" data-add-candidate>${icon('plus')}<span>Добавить номинанта</span></button>`;
  const candLayout = candRows.length ? `<div class="cand-layout" data-cand-layout>
    <div class="cand-layout-head">
      <b>Раскладка кнопок номинантов</b>
      <small>Перетащите кнопку на другую — она встанет слева или справа от неё, а остальные сдвинутся. В одном ряду может быть сколько угодно кнопок. Чтобы вынести кнопку в отдельный ряд, перетащите её в пустое место внизу.</small>
    </div>
    <div class="cand-layout-grid">${candRows.map(row=>`<div class="cand-row" data-cand-row>${row.map(candCard).join('')}</div>`).join('')}</div>
    <div class="cand-new" hidden>Отпустите здесь, чтобы создать новый ряд</div>
  </div>` : '<p class="cand-hint">Добавьте первого номинанта.</p>';
  $('candidates').innerHTML = candLayout + candAdd;
  showDraft(cat,draft);
}
function showDraft(cat,draft){
  const dirty=['name','style','description','media'].some(k=>draft[k]!==cat[k]);
  $('draft').textContent=dirty?'Есть несохранённые изменения':'';
  $('style').dataset.color=draft.style;
}
function remember() {
  const draft={name:$('categoryName').value,style:$('style').value,description:$('desc').value,media:$('media').value};
  drafts.set(selected,draft);
  showDraft(state.categories.find(c=>c.id===selected),draft);
}
$('detail').oninput = remember;
$('welcome').oninput = ()=> $('length').textContent = $('welcome').value.length+' / 4096';
const botStates={
  disabled:['Токен не задан','Токен не задан. Пока доступна только панель.'],
  connecting:['Подключение…','Проверяем соединение с Telegram. Обновите данные через несколько секунд.'],
  online:['На связи','Бот получает обновления от Telegram.'],
  offline:['Нет связи','Нет связи с Telegram. Бот попробует подключиться снова.'],
  invalid:['Ошибка токена','Не удалось войти в Telegram. Проверьте токен.'],
  conflict:['Конфликт','Telegram сообщает о конфликте. Проверьте, не запущена ли вторая копия бота.']
};
function updateSend(){
  $('send').disabled=sending || !state?.users || state.bot_status!=='online';
}
async function refresh() {
  const version=++refreshVersion;
  const next = await api('state');
  if(version!==refreshVersion) return;
  if (!state || $('welcome').value===state.welcome) $('welcome').value = next.welcome;
  if (!state || $('welcomeMedia').value===(state.welcome_media||'')) $('welcomeMedia').value = next.welcome_media || '';
  if (!state || $('menuMedia').value===(state.menu_media||'')) $('menuMedia').value = next.menu_media || '';
  syncMediaPreview('welcomeMedia');
  syncMediaPreview('menuMedia');
  state = next;
  $('welcome').oninput();
  $('count').textContent = number(state.categories.length);
  $('total').textContent = number(state.total);
  $('people').textContent = number(state.categories.reduce((n,c)=>n+c.candidates.length,0));
  $('users').textContent = number(state.users);
  $('homeVotes').textContent = number(state.total);
  $('homeUsers').textContent = number(state.users);
  $('homeCats').textContent = number(state.categories.length);
  $('botToken').placeholder = state.configured ? 'Токен сохранён — вставьте новый для замены' : 'Вставьте токен от BotFather';
  updateSend();
  const status=botStates[state.bot_status] || botStates.offline;
  $('audience').textContent = state.bot_status==='online' ? 'Участники, написавшие боту. Доставка зависит от доступности чата.' : status[1];
  $('connection').textContent=status[0];
  $('status').textContent=status[1];
  if(!$('revote').disabled) $('revote').checked = state.revote;
  if(!$('suggest').disabled) $('suggest').checked = state.suggest;
  if(!$('suggestOnce').disabled) $('suggestOnce').checked = state.suggest_once;
  $('summary').innerHTML = state.categories.map(summary).join('') || empty;
  updateScope();
  $('scores').innerHTML = state.categories.map(results).join('') || `<article>${empty}</article>`;
  renderSuggestions();
  renderEditor();
  renderButtonEditor();
  if(location.hash==='#results' && state.categories.length && $('filters').checkValidity()) {
    await showHours().catch(err=>notify(err.message));
  }
}
$('refresh').onclick = action($('refresh'),async()=>{
  await refresh();
  if (typeof refreshHomeLoad==='function') await refreshHomeLoad();
  notify('Данные обновлены');
});
function editName(){
  $('dialogTitle').textContent='Новая номинация';
  $('nameLabel').textContent='Название кнопки в меню';
  $('name').maxLength=80;
  $('name').placeholder='Например, Событие года';
  $('name').value='';
  $('saveName').textContent='Создать';
  $('dialog').showModal();
  $('name').select();
}
$('new').onclick = ()=>editName();
$('cancel').onclick = ()=>$('dialog').close();
document.addEventListener('click',e=>{if(e.target.closest('[data-create]')) $('new').click();});
function required(id) {
  if (!$(id).value.trim()) throw Error('Заполните поле');
  return $(id).value.trim();
}
submit('create',async()=>{
  const name=required('name');
  const result=await api('category',{name});
  $('dialog').close(); $('create').reset();
  selected=result.id;
  await refresh();
  location.hash='cats';
  notify('Номинация создана');
});
submit('greeting',async()=>{
  required('welcome');
  const value = $('welcome').value;
  const media = $('welcomeMedia').value.trim();
  await api('welcome',{value, media});
  state.welcome=value;
  state.welcome_media=media;
  syncMediaPreview('welcomeMedia');
  notify('Приветствие сохранено');
});
submit('menuMediaForm',async()=>{
  const media = $('menuMedia').value.trim();
  const result = await api('menu_media',{media});
  state.menu_media = result.media;
  syncMediaPreview('menuMedia');
  $('menuMediaState').textContent = '';
  notify('Фотография меню сохранена');
});
function syncMediaPreview(inputId) {
  const input = $(inputId);
  if (!input) return;
  const url = input.value.trim();
  const preview = $(inputId + 'Preview');
  const uploadBtn = document.querySelector(`[data-upload="${inputId}"]`);
  const clearBtn = document.querySelector(`[data-clear-media="${inputId}"]`);
  if (url) {
    preview.src = url;
    preview.hidden = false;
    if (uploadBtn) uploadBtn.textContent = 'Заменить фото';
    if (clearBtn) clearBtn.hidden = false;
  } else {
    preview.removeAttribute('src');
    preview.hidden = true;
    if (uploadBtn) uploadBtn.textContent = 'Загрузить фото';
    if (clearBtn) clearBtn.hidden = true;
  }
}
for (const id of ['media', 'welcomeMedia', 'menuMedia']) {
  $(id).addEventListener('input', () => syncMediaPreview(id));
}
document.addEventListener('click', e => {
  const uploadBtn = e.target.closest('[data-upload]');
  if (uploadBtn) {
    $(uploadBtn.dataset.upload + 'File').click();
    return;
  }
  const clearBtn = e.target.closest('[data-clear-media]');
  if (clearBtn) {
    const id = clearBtn.dataset.clearMedia;
    $(id).value = '';
    syncMediaPreview(id);
    if (id === 'media') remember();
  }
});
for (const id of ['media', 'welcomeMedia', 'menuMedia']) {
  $(id + 'File').addEventListener('change', async e => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!['image/png','image/jpeg','image/webp','image/gif'].includes(file.type)) {
      return notify('Поддерживаются только изображения PNG, JPEG, WebP и GIF.');
    }
    if (file.size > 5 * 1024 * 1024) {
      return notify('Размер изображения должен быть не больше 5 МБ.');
    }
    const uploadBtn = document.querySelector(`[data-upload="${id}"]`);
    if (uploadBtn) uploadBtn.disabled = true;
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(Error('Не удалось прочитать файл'));
        reader.readAsDataURL(file);
      });
      const base64 = dataUrl.split(',')[1] || '';
      const result = await api('upload', {filename: file.name, content_type: file.type, data: base64});
      $(id).value = result.media;
      syncMediaPreview(id);
      if (id === 'media') remember();
      notify('Фотография загружена');
    } catch (err) {
      notify(err.message);
    } finally {
      if (uploadBtn) uploadBtn.disabled = false;
    }
  });
}
document.querySelectorAll('.tools').forEach(toolbar => {
  toolbar.onclick = e => {
    const tag = e.target.closest('button')?.dataset.tag;
    if (!tag) return;
    const field = $(toolbar.dataset.target);
    const a = field.selectionStart, b = field.selectionEnd;
    const selectedText = field.value.slice(a, b);
    const open = `<${tag}>`, close = `</${tag}>`;
    if (selectedText.startsWith(open) && selectedText.endsWith(close) && selectedText.length >= open.length + close.length) {
      const inner = selectedText.slice(open.length, selectedText.length - close.length);
      field.setRangeText(inner, a, b);
      field.focus();
      field.setSelectionRange(a, a + inner.length);
    } else {
      const text = selectedText || 'текст';
      if (field.value.length - (b - a) + text.length + open.length + close.length > field.maxLength) {
        return notify('Сообщение слишком длинное');
      }
      const wrapped = `${open}${text}${close}`;
      field.setRangeText(wrapped, a, b);
      field.focus();
      if (selectedText) {
        field.setSelectionRange(a, a + wrapped.length);
      } else {
        field.setSelectionRange(a + open.length, a + open.length + text.length);
      }
    }
    if (field.id === 'desc') remember();
    if (field.id === 'welcome') $('welcome').oninput();
  };
});
submit('edit',async()=>{
  const id=selected, draft=drafts.get(id);
  await api('edit_category',{id,name:required('categoryName'),style:$('style').value,description:$('desc').value,media:$('media').value.trim()});
  if(draft && drafts.get(id)===draft){
    Object.assign(draft,{name:draft.name.trim(),description:draft.description.trim(),media:draft.media.trim()});
  }
  await refresh(); notify('Номинация сохранена');
});
function openCandidate(person=null){
  editingCandidate=person;
  $('candTitle').textContent=person?'Редактировать номинанта':'Новый номинант';
  $('candName').value=person?.name || '';
  $('candStyle').value=person?.style || 'default';
  $('candStyle').dataset.color=$('candStyle').value;
  $('candDialog').showModal();
  $('candName').select();
}
$('cancelCand').onclick=()=>$('candDialog').close();
$('candStyle').onchange=()=>{$('candStyle').dataset.color=$('candStyle').value;};
submit('candForm',async()=>{
  const name=required('candName'), style=$('candStyle').value;
  if(editingCandidate) await api('edit_candidate',{id:editingCandidate.id,name,style});
  else await api('candidate',{id:selected,name,style});
  $('candDialog').close(); $('candForm').reset();
  $('candStyle').dataset.color=$('candStyle').value;
  await refresh();
  notify(editingCandidate?'Номинант сохранён':'Номинант добавлен');
});
$('remove').onclick = action($('remove'),async()=>{
  if (!confirm('Удалить «'+$('catTitle').textContent+'» вместе с номинантами и всеми голосами?')) return;
  const id=selected;
  await api('delete_category',{id}); drafts.delete(id); await refresh();
});
let candDrag = null, candBusy = false;
function clearCandOver() {
  $('candidates').querySelectorAll('.is-over,.is-drop-before,.is-drop-after')
    .forEach(node=>node.classList.remove('is-over','is-drop-before','is-drop-after'));
}
function showCandNewRow(visible) {
  $('candidates').querySelectorAll('.cand-new').forEach(node=>{ node.hidden = !visible; });
}
function finishCandDrag() {
  clearCandOver();
  showCandNewRow(false);
  $('candidates').querySelectorAll('.is-dragging').forEach(node=>node.classList.remove('is-dragging'));
  candDrag = null;
}
function candDropPlacement(card, event) {
  const rect = card.getBoundingClientRect();
  return event.clientX < rect.left + rect.width / 2 ? 'before' : 'after';
}
function readCandRows() {
  return [...$('candidates').querySelectorAll('.cand-row')]
    .map(row => [...row.querySelectorAll('.cand-card')].map(card=>Number(card.dataset.candId)))
    .filter(row=>row.length);
}
function removeCandFromRows(rows, id) {
  for (let r=0; r<rows.length; r++) {
    const c = rows[r].indexOf(id);
    if (c >= 0) {
      rows[r].splice(c, 1);
      if (!rows[r].length) rows.splice(r, 1);
      return true;
    }
  }
  return false;
}
function moveCand(id, targetId, placement) {
  if (id === targetId) return null;
  const rows = readCandRows();
  if (!removeCandFromRows(rows, id)) return null;
  if (targetId == null) {
    rows.push([id]);
    return rows;
  }
  for (const row of rows) {
    const index = row.indexOf(targetId);
    if (index >= 0) {
      row.splice(index + (placement === 'after' ? 1 : 0), 0, id);
      return rows;
    }
  }
  return null;
}
async function saveCandRows(categoryId, rows, focusId) {
  candBusy = true;
  try {
    await api('candidate_layout', {id:categoryId, rows});
    await refresh();
    if (selected === categoryId) {
      $('candidates').querySelector(`[data-cand-id="${focusId}"] [data-rename]`)?.focus({preventScroll:true});
    }
    notify('Раскладка номинантов сохранена');
  } catch (err) { notify(err.message); }
  finally { candBusy = false; }
}
$('candidates').onclick = e=>{
  if (e.target.closest('[data-add-candidate]')) return openCandidate();
  const btn=e.target.closest('button');
  if(!btn) return;
  const id=Number(btn.dataset.rename||btn.dataset.remove);
  const person=state.categories.find(c=>c.id===selected).candidates.find(p=>p.id===id);
  if(btn.dataset.rename) return openCandidate(person);
  if (confirm('Удалить «'+person.name+'» и все голоса за этого номинанта?')) action(btn,async()=>{
    await api('delete_candidate',{id:+btn.dataset.remove});await refresh();
  })(e);
};
$('candidates').ondragstart = e => {
  const card = e.target.closest('.cand-card');
  if (!card || candBusy) return;
  if (e.target.closest('button')) { e.preventDefault(); return; }
  candDrag = Number(card.dataset.candId);
  card.classList.add('is-dragging');
  clearCandOver();
  showCandNewRow(true);
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', String(candDrag));
  }
};
$('candidates').ondragover = e => {
  if (!candDrag || candBusy) return;
  const target = e.target.closest('.cand-card, .cand-row, .cand-new');
  if (!target) return;
  if (target.classList.contains('cand-card')) {
    if (Number(target.dataset.candId) === candDrag) { clearCandOver(); return; }
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
    const placement = candDropPlacement(target, e);
    clearCandOver();
    target.classList.add(placement === 'before' ? 'is-drop-before' : 'is-drop-after');
    return;
  }
  if (target.classList.contains('cand-row')) {
    const cards = [...target.querySelectorAll('.cand-card')]
      .filter(card => Number(card.dataset.candId) !== candDrag);
    if (!cards.length) return;
  }
  e.preventDefault();
  if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
  clearCandOver();
  target.classList.add('is-over');
};
$('candidates').ondragleave = e => {
  if (!e.relatedTarget || !$('candidates').contains(e.relatedTarget)) clearCandOver();
};
$('candidates').ondrop = e => {
  if (!candDrag || candBusy) return;
  const target = e.target.closest('.cand-card, .cand-row, .cand-new');
  if (!target) return;
  const source = candDrag;
  let rows = null;
  if (target.classList.contains('cand-card')) {
    const targetId = Number(target.dataset.candId);
    if (targetId === source) { finishCandDrag(); return; }
    e.preventDefault();
    rows = moveCand(source, targetId, candDropPlacement(target, e));
  } else if (target.classList.contains('cand-new')) {
    e.preventDefault();
    rows = moveCand(source, null, null);
  } else if (target.classList.contains('cand-row')) {
    const cards = [...target.querySelectorAll('.cand-card')]
      .filter(card => Number(card.dataset.candId) !== source);
    if (!cards.length) { finishCandDrag(); return; }
    e.preventDefault();
    rows = moveCand(source, Number(cards[cards.length - 1].dataset.candId), 'after');
  }
  finishCandDrag();
  if (rows) saveCandRows(selected, rows, source);
};
$('candidates').ondragend = finishCandDrag;
async function move(a,b) {
  if (!a || !b || a===b) return;
  await api('reorder',{a,b}); await refresh();
  $('list').querySelector(`[data-id="${a}"] [data-pick]`)?.focus();
  notify('Порядок кнопок сохранён');
}
const list=$('list');
list.onclick = e=>{
  const btn=e.target.closest('button'), row=e.target.closest('.choice');
  if (!btn || !row) return;
  const id=+row.dataset.id;
  if (btn.dataset.step) {
    const index=state.categories.findIndex(c=>c.id===id);
    action(btn,()=>move(id,state.categories[index+Number(btn.dataset.step)]?.id))(e);
  } else {
    selected=id; renderEditor();
    $('desc').focus({preventScroll:true});
    $('detail').scrollIntoView({block:'nearest'});
  }
};
list.ondragstart=e=>e.dataTransfer.setData('text/plain',e.target.closest('.choice').dataset.id);
function clearOver() {list.querySelector('.over')?.classList.remove('over');}
list.ondragover=e=>{e.preventDefault();clearOver();e.target.closest('.choice')?.classList.add('over');};
list.ondragend=clearOver;
list.ondrop=e=>{
  e.preventDefault();clearOver();
  move(+e.dataTransfer.getData('text/plain'),Number(e.target.closest('.choice')?.dataset.id)).catch(err=>notify(err.message));
};
$('revote').onchange=action($('revote'),async()=>{
  const value=$('revote').checked;
  try {await api('revote',{value});state.revote=value;notify('Настройки сохранены');}
  catch(err) {$('revote').checked=!value;throw err;}
});
$('suggest').onchange=action($('suggest'),async()=>{
  const value=$('suggest').checked;
  try {await api('suggest',{value});state.suggest=value;notify('Настройки сохранены');}
  catch(err) {$('suggest').checked=!value;throw err;}
});
$('suggestOnce').onchange=action($('suggestOnce'),async()=>{
  const value=$('suggestOnce').checked;
  try {await api('suggest_once',{value});state.suggest_once=value;notify('Настройки сохранены');}
  catch(err) {$('suggestOnce').checked=!value;throw err;}
});
function renderSuggestions() {
  const data = state.suggestions || [];
  $('suggestGroups').innerHTML = data.map(group => `<div class="suggest-group">
    <h3>${escapeText(group.name)}</h3>
    ${group.items.map(item => `<div class="suggest-item"><span>${escapeText(item.name)}</span>
      <button type="button" class="danger" data-delete-suggestion="${item.id}" title="Удалить предложение" aria-label="Удалить предложение">${icon('trash')}</button></div>`).join('')}
  </div>`).join('') || '<p>Предложений пока нет.</p>';
}
$('suggestGroups').onclick = e => {
  const btn = e.target.closest('[data-delete-suggestion]');
  if (!btn) return;
  if (!confirm('Удалить предложение?')) return;
  action(btn, async () => {
    await api('delete_suggestion', {id: +btn.dataset.deleteSuggestion});
    await refresh();
    notify('Предложение удалено');
  })(e);
};
submit('mail',async()=>{
  required('message');
  if (!confirm('Отправить сообщение всем участникам ('+number(state.users)+')?')) return;
  const text=$('message').value;
  sending=true;
  $('delivery').textContent='Идёт отправка…';
  try {
    const {sent,total}=await api('broadcast',{text});
    $('delivery').textContent='Отправлено '+number(sent)+' из '+number(total)+(sent!==total?'. При повторной отправке возможны дубликаты.':'');
    if(sent===total && $('message').value===text) $('message').value='';
  } catch(err){ $('delivery').textContent=err.message; }
  finally { sending=false; }
});
function setTokenVisibility(visible){
  const input=$('botToken'), eye=$('tokenEye');
  input.type=visible?'text':'password';
  eye.setAttribute('aria-pressed',String(visible));
  eye.setAttribute('aria-label',visible?'Скрыть токен':'Показать токен');
  eye.title=visible?'Скрыть токен':'Показать токен';
  eye.innerHTML=icon(visible?'eyeOff':'eye');
}
$('tokenEye').onclick=()=>setTokenVisibility($('botToken').type==='password');
submit('tokenForm',async()=>{
  const token=$('botToken').value.trim();
  if(!/^\d+:[A-Za-z0-9_-]{1,254}$/.test(token)) throw Error('Проверьте формат токена: он должен иметь вид 123456789:AAA…');
  $('tokenState').textContent='';
  const result=await api('token',{token});
  $('tokenForm').reset();
  setTokenVisibility(false);
  state.configured=true;
  state.bot_status=result.bot_status || 'connecting';
  $('botToken').placeholder='Токен сохранён — вставьте новый для замены';
  $('status').textContent=botStates[state.bot_status]?.[1] || botStates.connecting[1];
  $('connection').textContent=botStates[state.bot_status]?.[0] || botStates.connecting[0];
  $('tokenState').textContent='Токен сохранён. Бот подключается…';
  notify('Токен сохранён');
  setTimeout(()=>refresh().catch(()=>{}),3000);
  setTimeout(()=>refresh().catch(()=>{}),8000);
});
document.addEventListener('DOMContentLoaded',()=>{
  navigate();
  refresh().catch(()=>{ $('connection').textContent='Нет данных'; notify('Не удалось загрузить данные. Нажмите «Обновить».'); });
});
