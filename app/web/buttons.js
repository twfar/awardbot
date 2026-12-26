'use strict';
// Screen editor: every fixed inline button and system text line of the Telegram
// bot, grouped by screen, with an interactive Telegram-like preview powered by
// the current form drafts (labels, colors and text templates).

const STYLE_NAMES = {
  default: 'Обычный',
  primary: 'Синий',
  success: 'Зелёный',
  danger: 'Красный'
};
const STYLE_ORDER = ['default', 'primary', 'success', 'danger'];
const LABEL_LIMIT = 64;
const PREVIEW_PAGE = 10;
const PREVIEW_STATES = {
  home: [{id: 'default', label: 'Приветствие'}],
  menu: [
    {id: 'clean', label: 'Без голосов'},
    {id: 'progress', label: 'С голосами'},
    {id: 'paged', label: 'По страницам'},
    {id: 'empty', label: 'Без номинаций'}
  ],
  description: [
    {id: 'fresh', label: 'До голосования'},
    {id: 'change', label: 'Можно изменить'},
    {id: 'locked', label: 'Голос зафиксирован'},
    {id: 'suggest', label: 'Режим предложки'},
    {id: 'suggested', label: 'Уже предложено'},
    {id: 'sent', label: 'Предложение отправлено'}
  ],
  ballot: [
    {id: 'choose', label: 'Выбор'},
    {id: 'selected', label: 'Выбран'},
    {id: 'current', label: 'Текущий голос'},
    {id: 'paged', label: 'По страницам'},
    {id: 'empty', label: 'Без номинантов'}
  ],
  notices: [{id: 'default', label: 'Пример'}]
};

const SAMPLE_PEOPLE = [
  'Анна Соколова', 'Михаил Орлов', 'Екатерина Лебедева', 'Дмитрий Волков', 'Ольга Кузнецова',
  'Сергей Никитин', 'Мария Смирнова', 'Алексей Фёдоров', 'Ирина Белова', 'Павел Морозов',
  'Наталья Егорова', 'Артём Захаров', 'Юлия Романова', 'Иван Крылов', 'Светлана Гусева',
  'Роман Титов', 'Елена Ковалёва', 'Максим Лебедев', 'Татьяна Виноградова', 'Кирилл Соловьёв', 'Вера Комарова'
];
const SAMPLE_CATEGORY_DATA = [
  ['Событие года', 'primary'], ['Лучший проект', 'default'], ['Открытие года', 'default'],
  ['Приз зрительских симпатий', 'success'], ['Лучший автор', 'default'], ['Специальная номинация', 'danger'],
  ['Выбор редакции', 'default'], ['За вклад в сообщество', 'default'], ['Партнёр года', 'default'],
  ['Народный выбор', 'primary'], ['Лучшее исследование', 'default'], ['Медиа года', 'default'],
  ['Наставник года', 'default'], ['Команда года', 'default'], ['Инновация года', 'default'],
  ['Дебют сезона', 'default'], ['Культурное событие', 'default'], ['Лучшая публикация', 'default'],
  ['Образовательный проект', 'default'], ['Волонтёр года', 'default'], ['Легенда сообщества', 'default']
];
function sampleCategory([name, style], i, prefixed = false) {
  return {
    id: -(1000 + i),
    name: prefixed ? 'Пример · ' + name : name,
    style,
    description: i === 0
      ? '<b>Главное событие года.</b> Выберите проект, который запомнился больше всего.'
      : 'Номинация для примера. Здесь появится описание из раздела «Номинации».',
    media: '',
    candidates: [0, 7, 14].map((shift, j) => ({
      id: -(2000 + i * 3 + j),
      name: SAMPLE_PEOPLE[(i + shift) % SAMPLE_PEOPLE.length]
    }))
  };
}
const SAMPLE_ALL_CATEGORIES = SAMPLE_CATEGORY_DATA.map((entry, i) => sampleCategory(entry, i));
// A short clean sample for the default views; paged views add more rows on demand.
const SAMPLE_CATEGORIES = SAMPLE_ALL_CATEGORIES.slice(0, 5);
const SAMPLE_EXTRA_CATEGORIES = SAMPLE_ALL_CATEGORIES.slice(5);

let buttonScreen = 'home';
let buttonSelected = null;
let textSelected = null;
let buttonDrafts = new Map();
let textDrafts = new Map();
let layoutDrafts = new Map();
let layoutDrag = null;
let buttonBusy = false;
let previewReady = false;
let toastFlash = null;
let toastTimer = 0;

const pv = {
  screen: 'home',
  variant: 'default',
  categoryId: null,
  menuPage: 0,
  ballotPage: 0,
  selected: null,
  votes: new Map(),
  revote: false,
  usePaged: false,
  demo: false,
  emptyMenu: false,
  emptyBallot: false,
  suggestMode: false,
  suggestSuggested: false,
  suggestPrompt: false,
  suggestSent: false
};

function plural(n, one, few, many) {
  const a = Math.abs(n) % 100, b = a % 10;
  return n + ' ' + (a > 10 && a < 20 ? many : b === 1 ? one : b > 1 && b < 5 ? few : many);
}
function escapeAttr(value) {
  return String(value).replaceAll('&', '&amp;').replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;').replaceAll('>', '&gt;');
}
function normalizeLabel(value) {
  return String(value).replace(/\s+/g, ' ').trim();
}
function tgFill(template, values) {
  // Same rule as the bot: known variables are replaced, unknown ones stay
  // visible so a removed variable is easy to spot while editing.
  return String(template).replace(/\{([a-z]+)\}/g, (whole, name) =>
    Object.prototype.hasOwnProperty.call(values, name) ? values[name] : whole);
}

/* ---------- catalog + drafts ---------- */

function buttonScreens() {
  return state?.button_screens || [];
}
function textScreens() {
  return state?.text_screens || [];
}
function mergedScreens() {
  const list = [];
  const byId = new Map();
  for (const screen of buttonScreens()) {
    const entry = {
      id: screen.id, title: screen.title, icon: screen.icon, note: screen.note,
      variant: screen.variant, dynamic: screen.dynamic, layout: screen.layout,
      buttonItems: screen.items, textItems: [], textsTitle: ''
    };
    list.push(entry);
    byId.set(screen.id, entry);
  }
  for (const group of textScreens()) {
    const known = byId.get(group.id);
    if (known) {
      known.textItems = group.items;
      known.textsTitle = group.texts_title || 'Тексты экрана';
      continue;
    }
    const entry = {
      id: group.id, title: group.title, icon: group.icon, note: group.note,
      variant: group.variant, dynamic: null, layout: null,
      buttonItems: [], textItems: group.items, textsTitle: group.texts_title || 'Тексты'
    };
    list.push(entry);
    byId.set(group.id, entry);
  }
  return list;
}
function screenDef(id) {
  return mergedScreens().find(screen => screen.id === id) || null;
}
function buttonItem(key) {
  for (const screen of buttonScreens()) {
    const item = screen.items.find(entry => entry.key === key);
    if (item) return {...item, screen: screen.id, screenTitle: screen.title};
  }
  return null;
}
function textItem(key) {
  for (const group of textScreens()) {
    const item = group.items.find(entry => entry.key === key);
    if (item) return {...item, screen: group.id, screenTitle: group.title};
  }
  return null;
}
function savedButton(key) {
  const item = buttonItem(key);
  return state?.buttons?.[key] || item?.default || {label: '', style: 'default'};
}
function effectiveButton(key) {
  return buttonDrafts.get(key) || savedButton(key);
}
function isButtonDirty(key) {
  const draft = buttonDrafts.get(key);
  if (!draft) return false;
  const saved = savedButton(key);
  return draft.label !== saved.label || draft.style !== saved.style;
}
function dirtyButtonKeys() {
  return [...buttonDrafts.keys()].filter(isButtonDirty);
}
function isAtDefault(key) {
  const item = buttonItem(key), value = effectiveButton(key);
  return !!item && item.default.label === value.label && item.default.style === value.style;
}
function setButtonDraft(key, patch) {
  if (!buttonItem(key)) return;
  const next = {...effectiveButton(key), ...patch};
  const saved = savedButton(key);
  if (next.label === saved.label && next.style === saved.style) buttonDrafts.delete(key);
  else buttonDrafts.set(key, next);
}
function cloneLayout(rows) {
  return (rows || []).map(row => row.slice());
}
function savedLayout(screenId) {
  const screen = screenDef(screenId);
  return state?.button_layout?.[screenId] || screen?.layout || [];
}
function effectiveLayout(screenId) {
  return layoutDrafts.has(screenId) ? layoutDrafts.get(screenId) : savedLayout(screenId);
}
function isLayoutDirty(screenId) {
  const draft = layoutDrafts.get(screenId);
  if (!draft) return false;
  return JSON.stringify(draft) !== JSON.stringify(savedLayout(screenId));
}
function dirtyLayoutScreens() {
  return [...layoutDrafts.keys()].filter(isLayoutDirty);
}
function setLayoutDraft(screenId, rows) {
  const clean = cloneLayout(rows).filter(row => row.length);
  if (JSON.stringify(clean) === JSON.stringify(savedLayout(screenId))) layoutDrafts.delete(screenId);
  else layoutDrafts.set(screenId, clean);
}
function previewFixedRows(screenId, buttons) {
  const rows = [];
  for (const row of effectiveLayout(screenId)) {
    const out = [];
    for (const key of row) {
      const html = typeof buttons[key] === 'function' ? buttons[key]() : buttons[key];
      if (html) out.push(html);
    }
    if (out.length) rows.push(out);
  }
  return rows;
}
function savedText(key) {
  const item = textItem(key);
  return state?.texts?.[key] ?? item?.default ?? '';
}
function savedTextEnabled(key) {
  return !(state?.texts_disabled || []).includes(key);
}
function effectiveTextValue(key) {
  return textDrafts.has(key) ? textDrafts.get(key).value : savedText(key);
}
function effectiveTextEnabled(key) {
  return textDrafts.has(key) ? textDrafts.get(key).enabled : savedTextEnabled(key);
}
function effectiveText(key) {
  return effectiveTextValue(key);
}
function txt(key) {
  return effectiveTextEnabled(key) ? effectiveTextValue(key) : '';
}
function isTextDirty(key) {
  const draft = textDrafts.get(key);
  if (!draft) return false;
  return draft.value !== savedText(key) || draft.enabled !== savedTextEnabled(key);
}
function dirtyTextKeys() {
  return [...textDrafts.keys()].filter(isTextDirty);
}
function isTextAtDefault(key) {
  const item = textItem(key);
  return !!item && effectiveTextValue(key) === item.default && effectiveTextEnabled(key);
}
function setTextDraft(key, patch) {
  if (!textItem(key)) return;
  const next = {value: effectiveTextValue(key), enabled: effectiveTextEnabled(key), ...patch};
  if (next.value === savedText(key) && next.enabled === savedTextEnabled(key)) textDrafts.delete(key);
  else textDrafts.set(key, next);
}
function textError(key) {
  const item = textItem(key);
  if (!item) return 'Неизвестный текст. Обновите страницу.';
  const value = effectiveTextValue(key);
  if ([...value].length > item.limit) return `Не больше ${item.limit} символов.`;
  if (!effectiveTextEnabled(key)) return null;
  if (!value.trim()) return 'Текст не может быть пустым.';
  const used = [...value.matchAll(/\{([a-z]+)\}/g)].map(match => match[1]);
  const allowed = item.variables.map(variable => variable.name);
  const unknown = [...new Set(used)].filter(name => !allowed.includes(name));
  if (unknown.length) return 'Уберите лишние переменные: ' + unknown.map(name => `{${name}}`).join(', ') + '.';
  const missing = allowed.filter(name => !used.includes(name));
  if (missing.length) return 'Добавьте переменные: ' + missing.map(name => `{${name}}`).join(', ') + '.';
  const residual = value.replace(/\{[a-z]+\}/g, '');
  if (residual.includes('{') || residual.includes('}')) return 'Фигурные скобки — только для переменных.';
  return null;
}
function screenDirtyCount(screenId) {
  const screen = screenDef(screenId);
  if (!screen) return 0;
  return screen.buttonItems.filter(item => isButtonDirty(item.key)).length
    + screen.textItems.filter(item => isTextDirty(item.key)).length
    + (isLayoutDirty(screenId) ? 1 : 0);
}
function screenPartsLabel(screen) {
  const parts = [];
  if (screen.buttonItems.length) parts.push(plural(screen.buttonItems.length, 'кнопка', 'кнопки', 'кнопок'));
  if (screen.textItems.length) parts.push(plural(screen.textItems.length, 'текст', 'текста', 'текстов'));
  return parts.join(' · ');
}

/* ---------- preview simulation ---------- */

function previewReadyCheck() {
  return buttonScreens().length > 0 || textScreens().length > 0;
}
function previewExample() {
  return pv.demo || !state?.categories?.length;
}
function previewBaseCategories() {
  return previewExample() ? SAMPLE_CATEGORIES : state.categories;
}
function previewCategories() {
  if (pv.emptyMenu) return [];
  const base = previewBaseCategories();
  if (!pv.usePaged || base.length > 20) return base;
  const out = base.slice();
  if (pv.demo) {
    out.push(...SAMPLE_EXTRA_CATEGORIES);
    return out;
  }
  let i = 0;
  while (out.length < 21) {
    const source = SAMPLE_EXTRA_CATEGORIES[i % SAMPLE_EXTRA_CATEGORIES.length];
    out.push({...source, id: -(3000 + i), name: 'Пример · ' + source.name});
    i++;
  }
  return out;
}
function previewBallotCandidateRows(cat, people) {
  const byId = new Map(people.map(person => [person.id, person]));
  const used = new Set();
  const rows = [];
  for (const ids of cat?.candidate_rows || []) {
    const row = ids.map(id => byId.get(id)).filter(person => person && !used.has(person.id));
    if (row.length) {
      rows.push(row);
      row.forEach(person => used.add(person.id));
    }
  }
  for (const person of people) if (!used.has(person.id)) rows.push([person]);
  return rows;
}
function previewPageRows(rows, page, limit = PREVIEW_PAGE) {
  const pages = [];
  let current = [], count = 0;
  for (const row of rows) {
    if (current.length && count + row.length > limit) {
      pages.push(current);
      current = [];
      count = 0;
    }
    current.push(row);
    count += row.length;
  }
  if (current.length) pages.push(current);
  const pagesCount = Math.max(1, pages.length);
  page = Math.min(Math.max(page, 0), pagesCount - 1);
  return {page, pages: pagesCount, visible: pages[page] || []};
}
function previewBallotCandidates(cat) {
  const real = cat?.candidates || [];
  if (!pv.usePaged || real.length > 20) return real;
  const out = real.slice();
  while (out.length < 21) {
    out.push({
      id: -(4000 + out.length),
      name: real.length ? `Участник ${out.length + 1} · ${SAMPLE_PEOPLE[out.length % SAMPLE_PEOPLE.length]}` : SAMPLE_PEOPLE[out.length % SAMPLE_PEOPLE.length]
    });
  }
  return out;
}
function previewBallotCat() {
  if (pv.emptyBallot) {
    return {id: -9001, name: 'Пример · Номинация', style: 'default', description: '', media: '', candidates: []};
  }
  const cats = previewCategories();
  return cats.find(cat => cat.id === pv.categoryId)
    || cats.find(cat => (cat.candidates || []).length)
    || cats[0] || null;
}
function previewFirstWithPeople(preferDemo) {
  const base = preferDemo ? SAMPLE_CATEGORIES : previewBaseCategories();
  return base.find(cat => (cat.candidates || []).length) || null;
}

function applyPreviewVariant(screenId, variantId) {
  const base = () => previewExample() ? SAMPLE_CATEGORIES : state.categories;
  pv.screen = screenId;
  pv.variant = variantId;
  pv.categoryId = null;
  pv.menuPage = 0;
  pv.ballotPage = 0;
  pv.selected = null;
  pv.votes = new Map();
  pv.usePaged = false;
  pv.revote = !!state.revote;
  pv.demo = !(state.categories && state.categories.length);
  pv.emptyMenu = false;
  pv.emptyBallot = false;
  pv.suggestMode = screenId === 'description' && ['suggest', 'suggested'].includes(variantId);
  pv.suggestSuggested = screenId === 'description' && variantId === 'suggested';
  pv.suggestPrompt = false;
  pv.suggestSent = screenId === 'description' && variantId === 'sent';

  if (screenId === 'menu' && variantId === 'progress') {
    const cats = base();
    if (cats[0]) pv.votes.set(cats[0].id, {kind: 'vote', name: cats[0].candidates?.[0]?.name || 'Ваш выбор'});
    if (cats[1]) pv.votes.set(cats[1].id, {kind: 'vote', name: cats[1].candidates?.[0]?.name || 'Ваш выбор'});
  } else if (screenId === 'menu' && variantId === 'paged') {
    pv.usePaged = true;
    pv.menuPage = 1;
  } else if (screenId === 'menu' && variantId === 'empty') {
    pv.emptyMenu = true;
  } else if (screenId === 'description' && ['fresh', 'suggest', 'suggested', 'sent'].includes(variantId)) {
    const cat = base()[0];
    if (cat) pv.categoryId = cat.id;
  } else if (screenId === 'description' && (variantId === 'change' || variantId === 'locked')) {
    let cat = previewFirstWithPeople(false);
    if (!cat) {
      pv.demo = true;
      cat = previewFirstWithPeople(true);
    }
    if (cat) {
      pv.categoryId = cat.id;
      pv.votes.set(cat.id, {kind: 'vote', name: cat.candidates[0].name});
      pv.revote = variantId === 'change';
    }
  } else if (screenId === 'ballot') {
    if (variantId === 'empty') {
      pv.emptyBallot = true;
    } else {
      let cat = previewFirstWithPeople(false);
      if (!cat) {
        pv.demo = true;
        cat = previewFirstWithPeople(true);
      }
      if (cat) {
        pv.categoryId = cat.id;
        const people = cat.candidates || [];
        if (variantId === 'selected' && people[0]) pv.selected = people[0].id;
        if (variantId === 'current' && people[0]) {
          pv.votes.set(cat.id, {kind: 'vote', name: people[0].name});
          pv.revote = true;
        }
        if (variantId === 'paged') {
          pv.usePaged = true;
          pv.ballotPage = 1;
        }
      }
    }
  }
  previewReady = true;
}
function applyPreviewForButton(key) {
  const item = buttonItem(key);
  if (!item) return;
  const screen = screenDef(item.screen);
  const variant = item.variant || screen?.variant || PREVIEW_STATES[item.screen]?.[0]?.id || 'default';
  applyPreviewVariant(item.screen, variant);
}
function applyPreviewForText(key) {
  const item = textItem(key);
  if (!item) return;
  const screen = screenDef(item.screen);
  const variant = item.variant || screen?.variant || 'default';
  applyPreviewVariant(item.screen, variant);
}
function applyPreviewForSelection() {
  if (buttonSelected) return applyPreviewForButton(buttonSelected);
  if (textSelected) return applyPreviewForText(textSelected);
  const screen = screenDef(buttonScreen);
  if (screen) applyPreviewVariant(screen.id, screen.variant);
}

function previewGoMenuFor(categoryId) {
  const cats = previewCategories();
  const index = cats.findIndex(cat => cat.id === categoryId);
  pv.screen = 'menu';
  pv.variant = null;
  pv.menuPage = index >= 0 ? Math.floor(index / PREVIEW_PAGE) : 0;
  pv.selected = null;
  pv.suggestMode = false;
  pv.suggestSuggested = false;
  pv.suggestPrompt = false;
  pv.suggestSent = false;
}

function previewUsesSamples() {
  if (pv.demo || !pv.usePaged) return false;
  if (pv.screen === 'menu') return previewBaseCategories().length <= 20;
  if (pv.screen === 'ballot') {
    const cat = previewBallotCat();
    return ((cat?.candidates || []).length) <= 20;
  }
  return false;
}

/* ---------- preview rendering ---------- */

function tgFormat(text) {
  const tags = {b: 'b', strong: 'b', i: 'i', em: 'i', u: 'u', ins: 'u'};
  const re = /<(\/?)(b|i|u|strong|em|ins)\s*>/gi;
  let out = '', stack = [], pos = 0, match;
  while ((match = re.exec(text))) {
    out += escapeText(text.slice(pos, match.index));
    const tag = tags[match[2].toLowerCase()];
    if (!match[1]) {
      if (!stack.includes(tag)) {
        stack.push(tag);
        out += `<${tag}>`;
      }
    } else if (stack.includes(tag)) {
      while (stack.length) {
        const open = stack.pop();
        out += `</${open}>`;
        if (open === tag) break;
      }
    }
    pos = re.lastIndex;
  }
  out += escapeText(text.slice(pos));
  while (stack.length) out += `</${stack.pop()}>`;
  return out;
}
function tgPhoto(media) {
  if (!media) return '';
  if (media.startsWith('/uploads/')) {
    return `<img class="tg-photo" src="${escapeAttr(media)}" alt="Фотография к сообщению">`;
  }
  let host = 'ссылка на фото';
  try {
    host = new URL(media, location.origin).hostname.replace(/^www\./, '') || host;
  } catch (_) { /* keep the neutral caption */ }
  return `<div class="tg-photo-ph">${icon('image')}<span>Фотография<small>${escapeText(host)}</small></span></div>`;
}
function tgButton(key, action, label, style) {
  const focused = key && key === buttonSelected ? ' data-focus="true"' : '';
  return `<button type="button" class="tg-btn st-${style || 'default'}" data-pv="${escapeAttr(action)}"${focused}>${escapeText(label)}</button>`;
}
function tgMessage(textHtml, rows, options = {}) {
  const markup = rows.length
    ? `<div class="tg-keys">${rows.filter(row => row.length).map(row => `<div class="tg-row">${row.join('')}</div>`).join('')}</div>`
    : '';
  return `<div class="tg-msg">${options.photo ? tgPhoto(options.photo) : ''}<div class="tg-text">${textHtml}</div><div class="tg-meta">12:00</div></div>${markup}`;
}

function previewHome() {
  const raw = (state.welcome || '').trim() ? state.welcome : 'Добро пожаловать на премию!';
  const item = effectiveButton('home_open');
  const rows = previewFixedRows('home', {
    home_open: () => tgButton('home_open', 'menu', item.label, item.style)
  });
  return tgMessage(tgFormat(raw), rows, {photo: state.welcome_media || ''});
}

function previewMenu() {
  const cats = previewCategories();
  const pages = Math.max(1, Math.ceil(cats.length / PREVIEW_PAGE));
  const page = Math.min(Math.max(pv.menuPage, 0), pages - 1);
  pv.menuPage = page;
  const visible = cats.slice(page * PREVIEW_PAGE, (page + 1) * PREVIEW_PAGE);
  const rows = visible.map(cat => {
    const vote = pv.votes.get(cat.id);
    let label = cat.name, style = cat.style || 'default';
    if (vote) {
      label = '✓ ' + label;
      style = 'success';
    }
    return [tgButton(null, `open:${cat.id}`, label, style)];
  });
  const prev = effectiveButton('menu_prev');
  const next = effectiveButton('menu_next');
  const home = effectiveButton('menu_home');
  rows.push(...previewFixedRows('menu', {
    menu_prev: () => page > 0 ? tgButton('menu_prev', 'mprev', prev.label, prev.style) : null,
    menu_next: () => page + 1 < pages ? tgButton('menu_next', 'mnext', next.label, next.style) : null,
    menu_home: () => tgButton('menu_home', 'home', home.label, home.style)
  }));
  const done = cats.reduce((count, cat) => count + (pv.votes.has(cat.id) ? 1 : 0), 0);
  const heading = txt('menu_title') + (pages > 1 ? tgFill(txt('pager'), {page: page + 1, pages}) : '');
  const progress = cats.length ? tgFill(txt('menu_progress'), {done, total: cats.length}) : txt('menu_empty');
  return tgMessage(escapeText([heading, progress].filter(Boolean).join('\n\n') || '\u200b'), rows,
    {photo: state.menu_media || ''});
}

function previewDescription() {
  const cats = previewCategories();
  const cat = cats.find(entry => entry.id === pv.categoryId) || cats[0];
  if (!cat) return tgMessage(escapeText(txt('menu_empty')), []);
  const vote = pv.votes.get(cat.id);
  const current = vote?.kind === 'vote' ? vote.name : null;
  const locked = !!current && !pv.revote;
  let text = cat.description ? tgFormat(cat.description) : escapeText(cat.name);
  const rows = [];
  if (pv.suggestSent) {
    const item = effectiveButton('suggest_back');
    rows.push(...previewFixedRows('description', {
      suggest_back: () => tgButton('suggest_back', 'menu', item.label, item.style)
    }));
    return tgMessage(escapeText(txt('suggest_sent') || 'Предложение отправлено'), rows);
  }
  if (pv.suggestPrompt) {
    const prompt = tgFill(txt('suggest_prompt'), {category: cat.name}) || cat.name;
    const back = effectiveButton('desc_back');
    rows.push(...previewFixedRows('description', {
      desc_back: () => tgButton('desc_back', `back:${cat.id}`, back.label, back.style)
    }));
    return tgMessage(cat.description ? tgFormat(prompt) : escapeText(prompt), rows, {photo: cat.media || ''});
  }
  if (pv.suggestMode) {
    if (pv.suggestSuggested) {
      const example = cat.candidates?.[0]?.name || 'Анна Соколова';
      let status = tgFill(txt('desc_suggested'), {name: example});
      status = [status, txt('desc_suggest_locked')].filter(Boolean).join('\n');
      if (status) {
        status = cat.description ? tgFormat(status) : escapeText(status);
        if (text.length + status.length + 2 <= 4096) text += '\n\n' + status;
      }
    }
  } else if (current) {
    let status = tgFill(txt('desc_voted'), {name: current});
    if (locked) status = [status, txt('desc_locked')].filter(Boolean).join('\n');
    if (status) {
      // The bot renders this line as HTML when the nomination has a description.
      status = cat.description ? tgFormat(status) : escapeText(status);
      if (text.length + status.length + 2 <= 4096) text += '\n\n' + status;
      else rows.push([tgButton(null, `back:${cat.id}`, '✓ ' + current, 'success')]);
    }
  }
  const back = effectiveButton('desc_back');
  const suggest = effectiveButton('desc_suggest');
  const voteButton = effectiveButton(current ? 'desc_change' : 'desc_vote');
  rows.push(...previewFixedRows('description', {
    desc_suggest: () => pv.suggestMode && !pv.suggestSuggested
      ? tgButton('desc_suggest', `suggest:${cat.id}`, suggest.label, suggest.style) : null,
    desc_change: () => !pv.suggestMode && !locked && current
      ? tgButton('desc_change', `vote:${cat.id}`, voteButton.label, voteButton.style) : null,
    desc_vote: () => !pv.suggestMode && !locked && !current
      ? tgButton('desc_vote', `vote:${cat.id}`, voteButton.label, voteButton.style) : null,
    desc_back: () => tgButton('desc_back', `back:${cat.id}`, back.label, back.style)
  }));
  return tgMessage(text, rows, {photo: cat.media || ''});
}

function previewBallot() {
  const cat = previewBallotCat();
  if (!cat) return tgMessage(escapeText(txt('menu_empty')), []);
  const people = previewBallotCandidates(cat);
  const pageInfo = previewPageRows(previewBallotCandidateRows(cat, people), pv.ballotPage);
  const pages = pageInfo.pages;
  const page = pageInfo.page;
  pv.ballotPage = page;
  const names = new Map(people.map(person => [person.id, person.name]));
  let selected = people.some(person => person.id === pv.selected) ? pv.selected : 0;
  if (!people.length) selected = 0;
  const rows = pageInfo.visible.map(group => group.map(person => [
    person.id === selected
      ? tgButton(null, `pick:${person.id}`, '✓ ' + person.name, 'success')
      : tgButton(null, `pick:${person.id}`, person.name, person.style || 'default')
  ]));
  const vote = pv.votes.get(cat.id);
  const current = vote?.kind === 'vote' ? vote.name : null;
  let title = [cat.name, people.length ? txt('ballot_title') : txt('ballot_empty')].filter(Boolean).join('\n\n') || '\u200b';
  if (pages > 1) title += tgFill(txt('pager'), {page: page + 1, pages});
  if (current) {
    const hint = tgFill(txt('ballot_current'), {name: current});
    if (hint) title += '\n\n' + hint;
  }
  const prev = effectiveButton('ballot_prev');
  const next = effectiveButton('ballot_next');
  const back = effectiveButton('ballot_back');
  const confirm = effectiveButton('ballot_confirm');
  if (selected) {
    const hint = tgFill(txt('ballot_pick'), {name: names.get(selected)});
    if (hint) title += '\n\n' + hint;
  }
  rows.push(...previewFixedRows('ballot', {
    ballot_prev: () => page > 0 ? tgButton('ballot_prev', 'bprev', prev.label, prev.style) : null,
    ballot_next: () => page + 1 < pages ? tgButton('ballot_next', 'bnext', next.label, next.style) : null,
    ballot_back: () => tgButton('ballot_back', `back:${cat.id}`, back.label, back.style),
    ballot_confirm: () => selected ? tgButton('ballot_confirm', 'confirm', confirm.label, confirm.style) : null
  }));
  return tgMessage(escapeText(title), rows, {photo: cat.media || ''});
}

function previewNoteText() {
  if (pv.variant === null) {
    return 'Вы перешли по кнопке в макете. Нажмите «Сбросить», чтобы вернуться к примеру для выбранного поля.';
  }
  if (pv.screen === 'notices') {
    return 'Так Telegram показывает уведомление после нажатия кнопки. Отредактируйте текст слева — он обновится сразу.';
  }
  if (pv.demo) {
    return 'В базе пока нет подходящих данных — в макете показан пример. Нажимайте кнопки, чтобы пройти сценарий целиком.';
  }
  if (pv.screen === 'description' && (pv.suggestMode || pv.suggestPrompt || pv.suggestSent)) {
    if (pv.suggestSuggested) {
      return 'Пример: участник уже предложил номинанта в этой номинации, повторное предложение закрыто.';
    }
    return 'Пример режима предложки: кнопка голосования заменена кнопкой предложения, а участник вводит имя текстом.';
  }
  if (pv.screen === 'description' && pv.variant === 'change' && !state.revote) {
    return 'Пример для случая, когда переголосование разрешено. Сейчас в настройках оно выключено.';
  }
  if (pv.screen === 'description' && pv.variant === 'locked' && state.revote) {
    return 'Пример для случая, когда переголосование запрещено. Сейчас в настройках оно включено.';
  }
  if (previewUsesSamples()) {
    return 'Чтобы показать обе стрелки, в пример добавлены дополнительные строки. Нажимайте кнопки — макет работает как бот.';
  }
  return 'Нажимайте кнопки в макете — экран будет меняться, как в настоящем боте.';
}

function previewMarkup() {
  if (pv.screen === 'home') return previewHome();
  if (pv.screen === 'menu' || pv.screen === 'notices') return previewMenu();
  if (pv.screen === 'description') return previewDescription();
  if (pv.screen === 'ballot') return previewBallot();
  return '';
}

function firstNoticeKey() {
  const group = textScreens().find(entry => entry.id === 'notices');
  return group?.items[0]?.key || null;
}
function flashToast(text, ms = 2200) {
  toastFlash = {text, until: Date.now() + ms};
  clearTimeout(toastTimer);
  toastTimer = setTimeout(renderPreview, ms + 60);
}
function renderToast() {
  const chat = $('previewBody')?.closest('.tg-chat');
  if (!chat) return;
  let text = null;
  if (pv.screen === 'notices') {
    const key = textSelected && textItem(textSelected)?.screen === 'notices' ? textSelected : firstNoticeKey();
    if (key) text = txt(key);
  } else if (toastFlash && Date.now() < toastFlash.until) {
    text = toastFlash.text;
  } else {
    toastFlash = null;
  }
  let toast = chat.querySelector('.tg-toast');
  if (!text) {
    toast?.remove();
    return;
  }
  if (!toast) {
    toast = document.createElement('div');
    toast.className = 'tg-toast';
    chat.appendChild(toast);
  }
  toast.textContent = text;
}

function renderPreview() {
  if (!state || !previewReadyCheck()) return;
  const current = screenDef(pv.screen);
  if (!current) applyPreviewVariant(buttonScreen, 'clean');
  // Real data may have appeared while a sample screen was open: rebuild the sample variant.
  if (pv.demo && pv.variant !== null && state.categories && state.categories.length) {
    applyPreviewVariant(pv.screen, pv.variant);
  }
  const screen = screenDef(pv.screen) || current;
  $('previewTitle').textContent = screen.title;
  const variants = PREVIEW_STATES[pv.screen] || [];
  const box = $('previewVariants');
  box.hidden = variants.length <= 1;
  box.innerHTML = variants.map(variant =>
    `<button type="button" class="pv-chip" data-variant="${variant.id}" aria-pressed="${pv.variant === variant.id}">${escapeText(variant.label)}</button>`
  ).join('');
  const body = $('previewBody');
  body.innerHTML = previewMarkup();
  // Keep the button that is being edited visible inside the chat scroll area.
  const focus = body.querySelector('[data-focus]');
  if (focus) {
    const box = body.getBoundingClientRect(), target = focus.getBoundingClientRect();
    if (box.height) {
      if (target.bottom > box.bottom - 8) body.scrollTop += target.bottom - box.bottom + 12;
      else if (target.top < box.top + 8) body.scrollTop -= box.top - target.top + 12;
    }
  }
  renderToast();
  $('previewNote').textContent = previewNoteText();
  $('previewReset').classList.toggle('is-custom', pv.variant === null);
}

/* ---------- editor rendering ---------- */

function ensureButtonSelection() {
  const screens = mergedScreens();
  if (!screens.length) return false;
  if (!screenDef(buttonScreen)) buttonScreen = screens[0].id;
  const screen = screenDef(buttonScreen);
  if (!buttonSelected || buttonItem(buttonSelected)?.screen !== buttonScreen) {
    buttonSelected = screen.buttonItems[0]?.key || null;
  }
  if (!textSelected || textItem(textSelected)?.screen !== buttonScreen) {
    textSelected = screen.textItems[0]?.key || null;
  }
  return true;
}

function buttonDynamicHtml(screen) {
  const dynamic = screen.dynamic;
  if (!dynamic) return '';
  return `<div class="be-dynamic">
    <span class="be-dynamic-icon">${icon(dynamic.kind === 'categories' ? 'list' : 'people')}</span>
    <div>
      <b>${escapeText(dynamic.title)}</b>
      <p>${escapeText(dynamic.note)}</p>
      <a class="link" href="${escapeAttr(dynamic.href)}">${icon('arrow')}<span>${escapeText(dynamic.action)}</span></a>
    </div>
  </div>`;
}

function welcomeCardHtml() {
  return `<div class="be-dynamic">
    <span class="be-dynamic-icon">${icon('home')}</span>
    <div>
      <b>Текст приветствия</b>
      <p>Сообщение и фото этого экрана настраиваются в разделе «Обзор». Здесь они сразу видны в предпросмотре.</p>
      <a class="link" href="#overview">${icon('arrow')}<span>Открыть обзор</span></a>
    </div>
  </div>`;
}

function layoutCardHtml(key, screenId) {
  const item = buttonItem(key);
  const value = effectiveButton(key);
  if (!item) return '';
  return `<div class="be-layout-card" draggable="true" data-layout-key="${escapeAttr(key)}" data-layout-screen="${escapeAttr(screenId)}" title="Перетащите, чтобы поменять местами или объединить в ряд">
    <span class="be-layout-grip" aria-hidden="true">${icon('grip')}</span>
    <span class="be-layout-sample st-${value.style}${value.label.trim() ? '' : ' is-empty'}">${escapeText(value.label.trim() ? value.label : 'Без текста')}</span>
    <small>${escapeText(item.title)}</small>
  </div>`;
}
function layoutEditorHtml(screen) {
  if (!screen.buttonItems.length) return '';
  const rows = effectiveLayout(screen.id);
  const rowsHtml = rows.map(row => `<div class="be-layout-row" data-layout-screen="${escapeAttr(screen.id)}">
      ${row.map(key => layoutCardHtml(key, screen.id)).join('')}
    </div>`).join('');
  return `<div class="be-layout" data-layout-editor="${escapeAttr(screen.id)}">
    <div class="be-layout-head">
      <b>Раскладка кнопок</b>
      <small>Перетащите кнопку на другую — она встанет слева или справа от неё, а остальные сдвинутся. В одном ряду может быть сколько угодно кнопок. Чтобы вынести кнопку в отдельный ряд, перетащите её в пустое место внизу.</small>
    </div>
    <div class="be-layout-grid">${rowsHtml}</div>
    <div class="be-layout-new" data-layout-screen="${escapeAttr(screen.id)}" hidden>Отпустите здесь, чтобы создать новый ряд</div>
  </div>`;
}

function layoutPosition(rows, key) {
  for (let r = 0; r < rows.length; r++) {
    const c = rows[r].indexOf(key);
    if (c >= 0) return [r, c];
  }
  return null;
}
function removeLayoutKey(rows, key) {
  const pos = layoutPosition(rows, key);
  if (!pos) return false;
  rows[pos[0]].splice(pos[1], 1);
  if (!rows[pos[0]].length) rows.splice(pos[0], 1);
  return true;
}
function layoutMoveKey(screenId, key, targetKey, placement) {
  if (key === targetKey) return;
  const rows = cloneLayout(effectiveLayout(screenId));
  if (!layoutPosition(rows, key)) return;
  if (!targetKey) {
    removeLayoutKey(rows, key);
    rows.push([key]);
    setLayoutDraft(screenId, rows);
    return;
  }
  if (!layoutPosition(rows, targetKey)) return;
  removeLayoutKey(rows, key);
  const target = layoutPosition(rows, targetKey);
  if (!target) return;
  const index = target[1] + (placement === 'after' ? 1 : 0);
  rows[target[0]].splice(index, 0, key);
  setLayoutDraft(screenId, rows);
}

function buttonItemHtml(item) {
  const key = item.key;
  const value = effectiveButton(key);
  const dirty = isButtonDirty(key);
  const open = key === buttonSelected;
  const rawLength = [...value.label].length;
  const sample = value.label.trim() ? value.label : 'Без текста';
  const styles = STYLE_ORDER.map(style => `<label class="be-style-opt">
      <input type="radio" name="be-style-${key}" value="${style}" data-button-style="${key}" ${value.style === style ? 'checked' : ''}>
      <span class="be-style-face"><span class="swatch sw-${style}" aria-hidden="true"></span><span>${STYLE_NAMES[style]}</span></span>
    </label>`).join('');
  return `<div class="be-item${open ? ' open' : ''}${dirty ? ' dirty' : ''}" data-key="${key}">
    <button type="button" class="be-item-head" id="be-head-${key}" data-button="${key}" aria-expanded="${open}" aria-controls="be-body-${key}">
      <span class="be-sample st-${value.style}${value.label.trim() ? '' : ' is-empty'}">${escapeText(sample)}</span>
      <span class="be-item-meta">
        <span class="be-item-title">${escapeText(item.title)}</span>
        <small>По умолчанию: ${escapeText(item.default.label)}</small>
      </span>
      <span class="be-flag" ${dirty ? '' : 'hidden'}>Не сохранено</span>
      <span class="be-chev" aria-hidden="true">${icon('chevron')}</span>
    </button>
    <div class="be-item-body" id="be-body-${key}" role="region" aria-labelledby="be-head-${key}" ${open ? '' : 'hidden'}>
      <div class="be-field">
        <div class="be-label-row"><label for="be-label-${key}">Текст кнопки</label><span class="be-counter" aria-hidden="true">${rawLength} / ${LABEL_LIMIT}</span></div>
        <input type="text" id="be-label-${key}" data-button-label="${key}" value="${escapeAttr(value.label)}" maxlength="${LABEL_LIMIT}" autocomplete="off" spellcheck="false" aria-describedby="be-hint-${key}">
      </div>
      <fieldset class="be-styles">
        <legend>Цвет кнопки</legend>
        <div class="be-style-grid">${styles}</div>
      </fieldset>
      <p class="be-hint" id="be-hint-${key}">${escapeText(item.hint)}</p>
      <div class="be-item-foot">
        <button type="button" class="be-default" data-default-key="${key}" ${isAtDefault(key) ? 'disabled' : ''}>${icon('refresh')}<span>Вернуть исходный вид</span></button>
      </div>
    </div>
  </div>`;
}

function textItemHtml(item) {
  const key = item.key;
  const value = effectiveTextValue(key);
  const enabled = effectiveTextEnabled(key);
  const dirty = isTextDirty(key);
  const error = dirty ? textError(key) : null;
  const length = [...value].length;
  const vars = item.variables.length
    ? `<div class="be-text-vars">${item.variables.map(variable =>
        `<span class="var-item"><button type="button" class="var-chip" data-var-key="${escapeAttr(key)}" data-var="${escapeAttr('{' + variable.name + '}')}" title="Вставить в текст">${variable.name}</button><span>— ${escapeText(variable.label)}</span></span>`
      ).join('')}</div>`
    : '';
  const toggleTitle = enabled ? 'Отключить текст' : 'Включить текст';
  return `<div class="be-text${dirty ? ' dirty' : ''}${enabled ? '' : ' is-off'}" data-tkey="${escapeAttr(key)}">
    <div class="be-text-label">
      <label for="be-text-${escapeAttr(key)}">${escapeText(item.title)}</label>
      <span class="be-flag" ${dirty ? '' : 'hidden'}>Не сохранено</span>
    </div>
    <div class="be-text-row">
      <input type="text" id="be-text-${escapeAttr(key)}" data-text-label="${escapeAttr(key)}" value="${escapeAttr(value)}" maxlength="${item.limit}" autocomplete="off" spellcheck="false" aria-describedby="be-text-hint-${escapeAttr(key)}"${error ? ' aria-invalid="true"' : ''}${enabled ? '' : ' disabled'}>
      <span class="be-counter" aria-hidden="true">${length} / ${item.limit}</span>
      <button type="button" class="be-text-reset" data-text-default="${escapeAttr(key)}" ${isTextAtDefault(key) ? 'disabled' : ''} title="Вернуть исходный текст" aria-label="Вернуть исходный текст">${icon('refresh')}</button>
      <label class="be-toggle" title="${toggleTitle}">
        <input type="checkbox" role="switch" data-text-enabled="${escapeAttr(key)}" ${enabled ? 'checked' : ''} aria-label="Показывать текст «${escapeAttr(item.title)}»">
        <span class="be-toggle-track" aria-hidden="true"></span>
      </label>
    </div>
    ${vars}
    <p class="be-text-off"${enabled ? ' hidden' : ''}>Текст отключён: бот его не показывает.</p>
    <p class="be-hint" id="be-text-hint-${escapeAttr(key)}">${escapeText(item.hint)}</p>
    ${error ? `<p class="be-text-error">${escapeText(error)}</p>` : ''}
  </div>`;
}

function textListHtml(screen) {
  if (!screen.textItems.length) return '';
  return `<div class="be-texts">
    <div class="be-texts-head">
      <b>${escapeText(screen.textsTitle || 'Тексты экрана')}</b>
      <small>Переменные в фигурных скобках подставляются автоматически</small>
    </div>
    ${screen.textItems.map(textItemHtml).join('')}
  </div>`;
}

function renderScreenTabs() {
  const screens = mergedScreens();
  const tabs = $('screenTabs');
  if (!tabs) return;
  tabs.innerHTML = screens.map(screen => {
    const dirty = screenDirtyCount(screen.id);
    const parts = screenPartsLabel(screen);
    return `<button type="button" class="screen-tab" data-screen="${screen.id}" aria-pressed="${screen.id === buttonScreen}">
      <span class="tab-icon" aria-hidden="true">${icon(screen.icon)}</span>
      <span class="tab-copy"><b>${escapeText(screen.title)}</b><small class="${dirty ? 'has-dirty' : ''}">${dirty ? plural(dirty, 'правка', 'правки', 'правок') + ' без сохранения' : escapeText(parts)}</small></span>
    </button>`;
  }).join('');
}

function renderScreenHeader() {
  const screens = mergedScreens();
  const screen = screenDef(buttonScreen);
  if (!screen) return;
  const index = screens.findIndex(entry => entry.id === screen.id);
  $('beStep').textContent = `Экран ${index + 1} из ${screens.length}`;
  $('beScreenTitle').textContent = screen.title;
  $('beScreenNote').textContent = screen.note;
  $('beCount').textContent = screenPartsLabel(screen);
}

function renderButtonList() {
  const screen = screenDef(buttonScreen);
  if (!screen) return;
  let html = layoutEditorHtml(screen);
  html += screen.buttonItems.map(buttonItemHtml).join('');
  if (screen.id === 'home') html += welcomeCardHtml();
  html += buttonDynamicHtml(screen);
  html += textListHtml(screen);
  $('buttonList').innerHTML = html;
}

function renderSavebar() {
  const keys = dirtyButtonKeys();
  const textKeys = dirtyTextKeys();
  const layoutScreens = dirtyLayoutScreens();
  const invalidButton = keys.find(key => !normalizeLabel(effectiveButton(key).label));
  const invalidText = textKeys.find(key => textError(key));
  const dirty = keys.length > 0 || textKeys.length > 0 || layoutScreens.length > 0;
  const parts = [];
  if (keys.length) parts.push(plural(keys.length, 'кнопка', 'кнопки', 'кнопок'));
  if (textKeys.length) parts.push(plural(textKeys.length, 'текст', 'текста', 'текстов'));
  if (layoutScreens.length) parts.push(plural(layoutScreens.length, 'раскладка', 'раскладки', 'раскладок'));
  const text = $('beDirty');
  text.textContent = invalidButton ? 'Заполните текст кнопки'
    : invalidText ? textError(invalidText)
    : dirty ? `Не сохранено: ${parts.join(', ')}`
    : 'Все изменения сохранены';
  text.classList.toggle('dirty', dirty);
  text.classList.toggle('invalid', !!(invalidButton || invalidText));
  $('beSavebar').classList.toggle('dirty', dirty);
  $('beSave').disabled = !dirty || buttonBusy;
  $('beDiscard').disabled = !dirty || buttonBusy;
  $('buttonsResetAll').disabled = buttonBusy;
}

function renderButtonEditor() {
  if (!ensureButtonSelection()) return;
  const screen = screenDef(buttonScreen);
  if (!previewReady || !pv.screen) {
    applyPreviewForSelection();
  }
  if (!$('tgAvatar').childElementCount) {
    $('tgAvatar').innerHTML = repeat(12, i => `<path transform="rotate(${30 * i})" d="M0 -24L5 -12 0 -6 -5 -12Z"/>`);
  }
  renderScreenTabs();
  renderScreenHeader();
  renderButtonList();
  renderSavebar();
  renderPreview();
}

function updateOpenButtonItem(key) {
  const item = document.querySelector(`.be-item[data-key="${CSS.escape(key)}"]`);
  if (!item) return;
  const value = effectiveButton(key);
  const sample = item.querySelector('.be-sample');
  sample.textContent = value.label.trim() ? value.label : 'Без текста';
  sample.className = `be-sample st-${value.style}${value.label.trim() ? '' : ' is-empty'}`;
  item.querySelector('.be-counter').textContent = `${[...value.label].length} / ${LABEL_LIMIT}`;
  item.querySelector('.be-default').disabled = isAtDefault(key);
  item.classList.toggle('dirty', isButtonDirty(key));
  item.querySelector('.be-flag').hidden = !isButtonDirty(key);
  for (const card of document.querySelectorAll(`.be-layout-card[data-layout-key="${CSS.escape(key)}"]`)) {
    const label = card.querySelector('.be-layout-sample');
    if (!label) continue;
    label.textContent = value.label.trim() ? value.label : 'Без текста';
    label.className = `be-layout-sample st-${value.style}${value.label.trim() ? '' : ' is-empty'}`;
  }
}

function updateTextItem(key) {
  const item = document.querySelector(`.be-text[data-tkey="${CSS.escape(key)}"]`);
  const meta = textItem(key);
  if (!item || !meta) return;
  const value = effectiveTextValue(key);
  const enabled = effectiveTextEnabled(key);
  const input = item.querySelector('input[type=text]');
  if (input.value !== value) input.value = value;
  input.disabled = !enabled;
  const toggle = item.querySelector('[data-text-enabled]');
  if (toggle) {
    toggle.checked = enabled;
    toggle.closest('.be-toggle').title = enabled ? 'Отключить текст' : 'Включить текст';
  }
  item.classList.toggle('is-off', !enabled);
  item.querySelector('.be-text-off').hidden = enabled;
  item.querySelector('.be-counter').textContent = `${[...value].length} / ${meta.limit}`;
  const dirty = isTextDirty(key);
  item.classList.toggle('dirty', dirty);
  item.querySelector('.be-flag').hidden = !dirty;
  item.querySelector('.be-text-reset').disabled = isTextAtDefault(key);
  const message = dirty ? textError(key) : null;
  input.setAttribute('aria-invalid', message ? 'true' : 'false');
  let error = item.querySelector('.be-text-error');
  if (message) {
    if (error) error.textContent = message;
    else item.insertAdjacentHTML('beforeend', `<p class="be-text-error">${escapeText(message)}</p>`);
  } else if (error) {
    error.remove();
  }
}

function afterButtonChange(key) {
  updateOpenButtonItem(key);
  renderScreenTabs();
  renderSavebar();
  renderPreview();
}

function afterTextChange(key) {
  updateTextItem(key);
  renderScreenTabs();
  renderSavebar();
  renderPreview();
}

/* ---------- editor interactions ---------- */

$('screenTabs').addEventListener('click', event => {
  const tab = event.target.closest('[data-screen]');
  if (!tab || buttonBusy) return;
  const screen = screenDef(tab.dataset.screen);
  if (!screen) return;
  buttonScreen = screen.id;
  buttonSelected = screen.buttonItems[0]?.key || null;
  textSelected = screen.textItems[0]?.key || null;
  applyPreviewForSelection();
  renderButtonEditor();
  if (event.detail === 0) $('screenTabs').querySelector(`[data-screen="${screen.id}"]`)?.focus({preventScroll: true});
});

$('buttonList').addEventListener('click', event => {
  const layoutCard = event.target.closest('.be-layout-card');
  if (layoutCard) {
    const key = layoutCard.dataset.layoutKey;
    if (key !== buttonSelected) {
      buttonSelected = key;
      applyPreviewForButton(key);
      renderButtonEditor();
    }
    return;
  }
  const head = event.target.closest('.be-item-head');
  if (head) {
    const key = head.dataset.button;
    if (key !== buttonSelected) {
      buttonSelected = key;
      applyPreviewForButton(key);
      renderButtonEditor();
      if (event.detail === 0) document.querySelector(`.be-item[data-key="${CSS.escape(key)}"] .be-item-head`)?.focus({preventScroll: true});
    }
    return;
  }
  const reset = event.target.closest('[data-default-key]');
  if (reset) {
    const key = reset.dataset.defaultKey;
    const item = buttonItem(key);
    if (!item) return;
    setButtonDraft(key, {...item.default});
    renderButtonEditor();
    return;
  }
  const resetText = event.target.closest('[data-text-default]');
  if (resetText) {
    const key = resetText.dataset.textDefault;
    const item = textItem(key);
    if (!item) return;
    setTextDraft(key, {value: item.default, enabled: true});
    afterTextChange(key);
    return;
  }
  const chip = event.target.closest('[data-var]');
  if (chip) {
    const key = chip.dataset.varKey;
    const input = document.querySelector(`[data-text-label="${CSS.escape(key)}"]`);
    if (input && !input.disabled) {
      const a = input.selectionStart ?? input.value.length;
      const b = input.selectionEnd ?? a;
      input.setRangeText(chip.dataset.var, a, b, 'end');
      input.focus();
      input.dispatchEvent(new Event('input', {bubbles: true}));
    }
  }
});

function clearLayoutOver() {
  $('buttonList').querySelectorAll('.is-over,.is-drop-before,.is-drop-after')
    .forEach(node => node.classList.remove('is-over', 'is-drop-before', 'is-drop-after'));
}
function showLayoutNewRow(visible) {
  $('buttonList').querySelectorAll('.be-layout-new').forEach(node => { node.hidden = !visible; });
}
function layoutDropPlacement(card, event) {
  const rect = card.getBoundingClientRect();
  return event.clientX < rect.left + rect.width / 2 ? 'before' : 'after';
}
$('buttonList').addEventListener('dragstart', event => {
  const card = event.target.closest('.be-layout-card');
  if (!card || buttonBusy) return;
  layoutDrag = {key: card.dataset.layoutKey, screen: card.dataset.layoutScreen || buttonScreen};
  card.classList.add('is-dragging');
  clearLayoutOver();
  showLayoutNewRow(true);
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', layoutDrag.key);
  }
});
$('buttonList').addEventListener('dragover', event => {
  if (!layoutDrag) return;
  const target = event.target.closest('.be-layout-card, .be-layout-row, .be-layout-new');
  if (!target) return;
  if (target.dataset.layoutScreen && target.dataset.layoutScreen !== layoutDrag.screen) return;
  if (target.classList.contains('be-layout-card')) {
    if (target.dataset.layoutKey === layoutDrag.key) {
      clearLayoutOver();
      return;
    }
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
    const placement = layoutDropPlacement(target, event);
    clearLayoutOver();
    target.classList.add(placement === 'before' ? 'is-drop-before' : 'is-drop-after');
    return;
  }
  if (target.classList.contains('be-layout-row')) {
    const cards = [...target.querySelectorAll('.be-layout-card')]
      .filter(card => card.dataset.layoutKey !== layoutDrag.key);
    if (!cards.length) return;
  }
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
  clearLayoutOver();
  target.classList.add('is-over');
});
$('buttonList').addEventListener('dragleave', event => {
  if (!event.relatedTarget || !$('buttonList').contains(event.relatedTarget)) clearLayoutOver();
});
$('buttonList').addEventListener('drop', event => {
  if (!layoutDrag) return;
  const target = event.target.closest('.be-layout-card, .be-layout-row, .be-layout-new');
  if (!target) return;
  if (target.dataset.layoutScreen && target.dataset.layoutScreen !== layoutDrag.screen) return;
  const {key, screen} = layoutDrag;
  if (target.classList.contains('be-layout-card')) {
    const targetKey = target.dataset.layoutKey;
    if (targetKey === key) {
      clearLayoutOver();
      layoutDrag = null;
      showLayoutNewRow(false);
      return;
    }
    event.preventDefault();
    layoutMoveKey(screen, key, targetKey, layoutDropPlacement(target, event));
  } else if (target.classList.contains('be-layout-new')) {
    event.preventDefault();
    layoutMoveKey(screen, key, null, null);
  } else if (target.classList.contains('be-layout-row')) {
    const cards = [...target.querySelectorAll('.be-layout-card')]
      .filter(card => card.dataset.layoutKey !== key);
    if (!cards.length) {
      clearLayoutOver();
      layoutDrag = null;
      showLayoutNewRow(false);
      return;
    }
    event.preventDefault();
    layoutMoveKey(screen, key, cards[cards.length - 1].dataset.layoutKey, 'after');
  }
  clearLayoutOver();
  showLayoutNewRow(false);
  layoutDrag = null;
  buttonSelected = key;
  applyPreviewForButton(key);
  renderButtonEditor();
});
$('buttonList').addEventListener('dragend', () => {
  clearLayoutOver();
  showLayoutNewRow(false);
  $('buttonList').querySelectorAll('.is-dragging').forEach(node => node.classList.remove('is-dragging'));
  layoutDrag = null;
});

$('buttonList').addEventListener('input', event => {
  const input = event.target.closest('[data-button-label]');
  if (input) {
    const key = input.dataset.buttonLabel;
    setButtonDraft(key, {label: input.value});
    input.setAttribute('aria-invalid', normalizeLabel(input.value) ? 'false' : 'true');
    afterButtonChange(key);
    return;
  }
  const textField = event.target.closest('[data-text-label]');
  if (textField) {
    const key = textField.dataset.textLabel;
    setTextDraft(key, {value: textField.value});
    afterTextChange(key);
  }
});

$('buttonList').addEventListener('change', event => {
  const toggle = event.target.closest('[data-text-enabled]');
  if (toggle) {
    const key = toggle.dataset.textEnabled;
    setTextDraft(key, {enabled: toggle.checked});
    afterTextChange(key);
    return;
  }
  const radio = event.target.closest('[data-button-style]');
  if (!radio) return;
  const key = radio.dataset.buttonStyle;
  setButtonDraft(key, {style: radio.value});
  afterButtonChange(key);
});

$('buttonList').addEventListener('focusin', event => {
  const textField = event.target.closest('[data-text-label]');
  if (!textField) return;
  const key = textField.dataset.textLabel;
  if (textSelected === key) return;
  textSelected = key;
  // The preview switches to the screen state where this text is visible.
  if (screenDef(buttonScreen)?.textItems.some(item => item.key === key)) {
    applyPreviewForText(key);
    renderPreview();
  }
});

$('buttonList').addEventListener('focusout', event => {
  const input = event.target.closest('[data-button-label]');
  if (!input) return;
  const key = input.dataset.buttonLabel;
  const normalized = normalizeLabel(input.value);
  if (normalized !== input.value) {
    input.value = normalized;
    setButtonDraft(key, {label: normalized});
    input.setAttribute('aria-invalid', normalized ? 'false' : 'true');
    afterButtonChange(key);
  }
});

$('beDiscard').onclick = () => {
  if (buttonBusy || (!buttonDrafts.size && !textDrafts.size && !layoutDrafts.size)) return;
  buttonDrafts.clear();
  textDrafts.clear();
  layoutDrafts.clear();
  renderButtonEditor();
  notify('Несохранённые изменения отменены');
};

$('beSave').onclick = async () => {
  if (buttonBusy) return;
  const keys = dirtyButtonKeys();
  const textKeys = dirtyTextKeys();
  const layoutScreens = dirtyLayoutScreens();
  if (!keys.length && !textKeys.length && !layoutScreens.length) return;
  const payload = {};
  if (keys.length) {
    payload.buttons = {};
    for (const key of keys) {
      const value = effectiveButton(key);
      const label = normalizeLabel(value.label);
      if (!label) {
        notify('Введите текст кнопки');
        const input = document.querySelector(`[data-button-label="${CSS.escape(key)}"]`);
        if (input) {
          input.focus();
          input.setAttribute('aria-invalid', 'true');
        }
        return;
      }
      payload.buttons[key] = {label, style: value.style};
    }
  }
  if (layoutScreens.length) {
    payload.layout = {};
    for (const screenId of layoutScreens) payload.layout[screenId] = effectiveLayout(screenId);
  }
  if (textKeys.length) {
    payload.texts = {};
    for (const key of textKeys) {
      const error = textError(key);
      if (error) {
        notify(error);
        const input = document.querySelector(`[data-text-label="${CSS.escape(key)}"]`);
        if (input) {
          input.focus();
          input.setAttribute('aria-invalid', 'true');
        }
        return;
      }
      payload.texts[key] = {value: effectiveTextValue(key), enabled: effectiveTextEnabled(key)};
    }
  }
  buttonBusy = true;
  renderSavebar();
  try {
    const result = await api('buttons', payload);
    state.buttons = result.buttons;
    if (result.layout) state.button_layout = result.layout;
    if (result.texts) state.texts = result.texts;
    if (result.texts_disabled) state.texts_disabled = result.texts_disabled;
    for (const key of keys) {
      const draft = buttonDrafts.get(key);
      const sent = payload.buttons[key];
      if (!draft) continue;
      if (normalizeLabel(draft.label) === sent.label && draft.style === sent.style) buttonDrafts.delete(key);
      else if (draft.label === sent.label) buttonDrafts.set(key, {...draft, label: sent.label});
    }
    for (const key of textKeys) {
      const draft = textDrafts.get(key);
      if (!draft) continue;
      const sent = payload.texts[key];
      const saved = {value: result.texts?.[key] ?? sent.value,
        enabled: !(result.texts_disabled || []).includes(key)};
      if (draft.value === saved.value && draft.enabled === saved.enabled) textDrafts.delete(key);
      else if (draft.value === sent.value && draft.enabled === sent.enabled) textDrafts.set(key, saved);
    }
    for (const screenId of layoutScreens) {
      const draft = layoutDrafts.get(screenId);
      const sent = payload.layout[screenId];
      const saved = result.layout?.[screenId] || sent;
      if (!draft) continue;
      if (JSON.stringify(draft) === JSON.stringify(saved)) layoutDrafts.delete(screenId);
      else if (JSON.stringify(draft) === JSON.stringify(sent)) layoutDrafts.set(screenId, cloneLayout(saved));
    }
    buttonBusy = false;
    renderButtonEditor();
    notify('Изменения сохранены');
  } catch (error) {
    buttonBusy = false;
    renderSavebar();
    notify(error.message);
  }
};

$('buttonsResetAll').onclick = async event => {
  if (buttonBusy) return;
  if (!confirm('Вернуть все кнопки, тексты и раскладку бота к исходным? Номинации, номинанты и приветствие не изменятся.')) return;
  const control = $('buttonsResetAll');
  control.disabled = true;
  buttonBusy = true;
  renderSavebar();
  try {
    const buttons = await api('reset_buttons', {});
    const texts = await api('reset_texts', {});
    state.buttons = buttons.buttons;
    if (buttons.layout) state.button_layout = buttons.layout;
    state.texts = texts.texts;
    state.texts_disabled = texts.texts_disabled || [];
    buttonDrafts.clear();
    textDrafts.clear();
    layoutDrafts.clear();
    buttonBusy = false;
    applyPreviewForSelection();
    renderButtonEditor();
    notify('Кнопки и тексты восстановлены');
    if (event.detail === 0) control.focus({preventScroll: true});
  } catch (error) {
    buttonBusy = false;
    renderSavebar();
    notify(error.message);
  }
};

/* ---------- preview interactions ---------- */

$('previewVariants').addEventListener('click', event => {
  const chip = event.target.closest('[data-variant]');
  if (!chip) return;
  const variant = chip.dataset.variant;
  applyPreviewVariant(pv.screen, variant);
  renderPreview();
  if (event.detail === 0) $('previewVariants').querySelector(`[data-variant="${variant}"]`)?.focus({preventScroll: true});
});

$('previewReset').onclick = () => {
  applyPreviewForSelection();
  renderPreview();
};

$('previewBody').addEventListener('click', event => {
  const button = event.target.closest('[data-pv]');
  if (!button) return;
  const [action, rawId] = button.dataset.pv.split(':');
  const id = rawId !== undefined && rawId !== '' ? Number(rawId) : null;
  if (handlePreviewAction(action, id)) {
    renderPreview();
    const body = $('previewBody');
    const same = [...body.querySelectorAll('.tg-btn')].find(entry => entry.dataset.pv === button.dataset.pv);
    (same || body.querySelector('.tg-btn') || body).focus({preventScroll: true});
  }
});

function handlePreviewAction(action, id) {
  if (action === 'menu') {
    pv.screen = 'menu';
    pv.variant = null;
    pv.menuPage = 0;
    pv.categoryId = null;
    pv.suggestMode = false;
    pv.suggestSuggested = false;
    pv.suggestPrompt = false;
    pv.suggestSent = false;
  } else if (action === 'home') {
    pv.screen = 'home';
    pv.variant = null;
    pv.suggestMode = false;
    pv.suggestSuggested = false;
    pv.suggestPrompt = false;
    pv.suggestSent = false;
  } else if (action === 'mprev' || action === 'mnext') {
    pv.menuPage += action === 'mprev' ? -1 : 1;
    pv.variant = null;
  } else if (action === 'open') {
    pv.categoryId = id;
    pv.screen = 'description';
    pv.variant = null;
    pv.suggestMode = false;
    pv.suggestSuggested = false;
    pv.suggestPrompt = false;
    pv.suggestSent = false;
  } else if (action === 'vote') {
    pv.categoryId = id;
    pv.screen = 'ballot';
    pv.variant = null;
    pv.suggestSuggested = false;
    pv.suggestPrompt = false;
    pv.suggestSent = false;
    pv.selected = null;
    pv.ballotPage = 0;
  } else if (action === 'suggest') {
    pv.suggestSuggested = false;
    pv.suggestPrompt = true;
    pv.variant = null;
  } else if (action === 'back') {
    if (!Number.isFinite(id)) return false;
    previewGoMenuFor(id);
  } else if (action === 'pick') {
    const cat = previewBallotCat();
    if (!cat || !previewBallotCandidates(cat).some(person => person.id === id)) return false;
    pv.selected = id;
    pv.variant = null;
  } else if (action === 'bprev' || action === 'bnext') {
    pv.ballotPage += action === 'bprev' ? -1 : 1;
    pv.variant = null;
  } else if (action === 'confirm') {
    const cat = previewBallotCat();
    if (!cat) return false;
    const person = previewBallotCandidates(cat).find(entry => entry.id === pv.selected);
    if (!person) return false;
    pv.votes.set(cat.id, {kind: 'vote', name: person.name});
    flashToast(txt('notice_voted'));
    previewGoMenuFor(cat.id);
  } else {
    return false;
  }
  return true;
}

window.addEventListener('beforeunload', event => {
  if (!dirtyButtonKeys().length && !dirtyTextKeys().length && !dirtyLayoutScreens().length) return;
  event.preventDefault();
  event.returnValue = '';
});

// Initialize once the deferred scripts are ready. Panel refreshes call renderButtonEditor().
document.addEventListener('DOMContentLoaded', () => {
  const screens = mergedScreens();
  if (screens.length) renderButtonEditor();
});
