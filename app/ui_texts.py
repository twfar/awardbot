"""Registry of every fixed text line the Telegram bot shows or answers."""
import copy
import re

_VAR = re.compile(r'\{([a-z]+)\}')

# Variables available in texts, with a short human description for the editor.
VARS = {
    'done': 'сколько номинаций пройдено',
    'total': 'сколько всего номинаций',
    'page': 'номер текущей страницы',
    'pages': 'сколько всего страниц',
    'name': 'имя номинанта',
    'category': 'название номинации',
}

DEFAULTS = {
    'menu_title': 'Номинации',
    'menu_progress': 'Пройдено {done} из {total}',
    'menu_empty': 'Номинации пока не добавлены.',
    'pager': ' · {page} из {pages}',
    'desc_voted': '✓ Ваш голос — {name}',
    'desc_locked': 'Переголосование закрыто.',
    'desc_suggested': '✓ Ваше предложение — {name}',
    'desc_suggest_locked': 'Повторное предложение недоступно.',
    'ballot_title': 'Выберите номинанта',
    'ballot_empty': 'Пока нет номинантов',
    'ballot_current': 'Сейчас ваш голос — {name}',
    'ballot_pick': 'Ваш выбор — {name}',
    'suggest_prompt': 'Напишите, кого вы предлагаете в номинации «{category}».',
    'suggest_sent': 'Предложение отправлено',
    'notice_voted': 'Ваш голос учтён',
    'notice_suggest_empty': 'Введите название номинанта',
    'notice_suggest_too_long': 'Слишком длинное название — не больше 100 символов',
    'notice_suggest_already': 'Вы уже предложили номинанта в этой номинации',
    'notice_gone': 'Выбор больше недоступен',
    'notice_already_voted': 'Вы уже голосовали в этой номинации',
    'notice_stale': 'Откройте номинацию заново',
    'notice_category_gone': 'Номинация недоступна',
    'notice_private': 'Откройте личный чат с ботом',
    'notice_old_menu': 'Это старое меню. Откройте текущее через /start.',
    'notice_changed': 'Экран уже изменился. Используйте текущие кнопки.',
}

# key → (title, hint, variables in required order, length limit, preview variant).
# Every listed variable must stay in the text; the bot substitutes real values
# at render time, which is what keeps the screens informative.
INFO = {
    'menu_title': ('Заголовок меню',
                   'Название списка номинаций над кнопками.', (), 64, 'clean'),
    'menu_progress': ('Прогресс голосования',
                      'Строка под заголовком меню: сколько номинаций уже пройдено.',
                      ('done', 'total'), 128, 'progress'),
    'pager': ('Номер страницы',
              'Добавляется к заголовку меню и к списку номинантов, '
              'когда страниц несколько.', ('page', 'pages'), 64, 'paged'),
    'menu_empty': ('Пустое меню',
                   'Заменяет заголовок и прогресс, когда номинаций ещё нет.',
                   (), 96, 'empty'),
    'desc_voted': ('Текущий голос',
                   'Строка внизу описания номинации, когда выбор уже сделан.',
                   ('name',), 128, 'change'),
    'desc_locked': ('Переголосование закрыто',
                    'Вторая строка под текущим голосом, когда менять выбор нельзя.',
                    (), 128, 'locked'),
    'desc_suggested': ('Ваше предложение',
                       'Строка внизу описания номинации, когда участник уже предложил номинанта.',
                       ('name',), 128, 'suggested'),
    'desc_suggest_locked': ('Повторное предложение закрыто',
                            'Вторая строка под предложением, когда повторно предлагать нельзя.',
                            (), 128, 'suggested'),
    'ballot_title': ('Заголовок списка',
                     'Приглашение выбрать номинанта над кнопками списка.',
                     (), 64, 'choose'),
    'ballot_empty': ('Нет номинантов',
                     'Показывается вместо заголовка, если в номинации нет участников.',
                     (), 64, 'empty'),
    'ballot_current': ('Текущий голос в списке',
                       'Подсказка над кнопками, когда участник меняет выбор.',
                       ('name',), 128, 'current'),
    'ballot_pick': ('Выбранный номинант',
                    'Подсказка после нажатия на номинанта, перед подтверждением.',
                    ('name',), 128, 'selected'),
    'suggest_prompt': ('Запрос предложения',
                       'Показывается после нажатия кнопки предложения номинанта.',
                       ('category',), 300, 'prompt'),
    'suggest_sent': ('Предложение отправлено',
                     'Экран после того, как участник написал имя номинанта.',
                     (), 300, 'sent'),
    'notice_voted': ('Голос учтён',
                     'После подтверждения выбора номинанта.', (), 190, 'default'),
    'notice_suggest_empty': ('Пустое предложение',
                             'Если участник отправил пустое название.',
                             (), 190, 'default'),
    'notice_suggest_too_long': ('Слишком длинное предложение',
                                'Если название номинанта длиннее 100 символов.',
                                (), 190, 'default'),
    'notice_suggest_already': ('Уже есть предложение',
                               'Повторное нажатие кнопки предложения при запрете повторных предложений.',
                               (), 190, 'default'),
    'notice_gone': ('Выбор недоступен',
                    'Нажатие кнопки номинанта, которого уже удалили.',
                    (), 190, 'default'),
    'notice_already_voted': ('Уже есть голос',
                             'Повторное голосование при запрете переголосования.',
                             (), 190, 'default'),
    'notice_stale': ('Экран устарел',
                     'Нажатие кнопки от уже сменённого экрана номинации.',
                     (), 190, 'default'),
    'notice_category_gone': ('Номинация удалена',
                             'Открытие номинации, которой больше нет.',
                             (), 190, 'default'),
    'notice_private': ('Только личный чат',
                       'Команда боту в группе, а не в личной переписке.',
                       (), 190, 'default'),
    'notice_old_menu': ('Старое меню',
                        'Нажатие кнопки из прежнего меню того же чата.',
                        (), 190, 'default'),
    'notice_changed': ('Экран изменился',
                       'Повторное нажатие кнопки уже сменённого экрана.',
                       (), 190, 'default'),
}

# Groups shown in the editor. The first three ids merge into the matching
# button screens; "notices" becomes its own tab.
SCREENS = (
    {
        'id': 'menu',
        'title': 'Меню номинаций',
        'icon': 'list',
        'note': 'Заголовок, прогресс и нумерация страниц списка номинаций.',
        'variant': 'clean',
        'texts_title': 'Тексты экрана',
        'items': ('menu_title', 'menu_progress', 'pager', 'menu_empty'),
    },
    {
        'id': 'description',
        'title': 'Номинация',
        'icon': 'file',
        'note': 'Строки о текущем голосе в описании номинации.',
        'variant': 'fresh',
        'texts_title': 'Тексты экрана',
        'items': ('desc_voted', 'desc_locked', 'desc_suggested', 'desc_suggest_locked',
                  'suggest_prompt', 'suggest_sent'),
    },
    {
        'id': 'ballot',
        'title': 'Выбор номинанта',
        'icon': 'people',
        'note': 'Заголовки и подсказки списка номинантов.',
        'variant': 'choose',
        'texts_title': 'Тексты экрана',
        'items': ('ballot_title', 'ballot_empty', 'ballot_current', 'ballot_pick'),
    },
    {
        'id': 'notices',
        'title': 'Уведомления',
        'icon': 'bell',
        'note': 'Короткие всплывающие подсказки, которые Telegram показывает '
                'после нажатия кнопок.',
        'variant': 'default',
        'texts_title': 'Тексты уведомлений',
        'items': ('notice_voted', 'notice_suggest_empty',
                  'notice_suggest_too_long', 'notice_suggest_already', 'notice_gone',
                  'notice_already_voted', 'notice_stale',
                  'notice_category_gone', 'notice_private', 'notice_old_menu',
                  'notice_changed'),
    },
)


def catalog():
    """Return text group metadata and defaults for the admin editor."""
    screens = []
    for screen in SCREENS:
        items = []
        for key in screen['items']:
            title, hint, variables, limit, variant = INFO[key]
            items.append({
                'key': key,
                'title': title,
                'hint': hint,
                'variables': [{'name': name, 'label': VARS[name]} for name in variables],
                'limit': limit,
                'default': DEFAULTS[key],
                'variant': variant,
            })
        screens.append({
            'id': screen['id'],
            'title': screen['title'],
            'icon': screen['icon'],
            'note': screen['note'],
            'variant': screen['variant'],
            'texts_title': screen['texts_title'],
            'items': items,
        })
    return screens


class Texts(dict):
    """Effective texts plus the set of keys hidden by the administrator."""

    def __init__(self, items=(), disabled=()):
        super().__init__(items)
        self.disabled = set(disabled)


def check(key, value, enabled=True):
    """Validate one text; return the cleaned value or raise ValueError.

    A disabled text is never shown by the bot, so its variables are not
    required while it is off; the length limit still applies.
    """
    if key not in DEFAULTS:
        raise ValueError('Неизвестный текст. Обновите страницу.')
    _, _, variables, limit, _ = INFO[key]
    if not isinstance(value, str) or '\x00' in value:
        raise ValueError('Введите текст.')
    cleaned = value.replace('\r\n', '\n').replace('\r', '\n')
    if len(cleaned) > limit:
        raise ValueError(f'Превышена максимальная длина текста ({limit}).')
    if not enabled:
        return cleaned
    if not cleaned.strip():
        raise ValueError('Текст не может быть пустым.')
    tokens = _VAR.findall(cleaned)
    unknown = sorted(set(tokens) - set(variables))
    if unknown:
        names = ', '.join('{' + name + '}' for name in unknown)
        raise ValueError(f'Уберите лишние переменные: {names}.')
    missing = [name for name in variables if name not in tokens]
    if missing:
        names = ', '.join('{' + name + '}' for name in missing)
        raise ValueError(f'Добавьте переменные: {names}.')
    residual = _VAR.sub('', cleaned)
    if '{' in residual or '}' in residual:
        raise ValueError('Фигурные скобки используются только для переменных.')
    return cleaned


def load(c):
    """Effective texts: saved values with defaults for missing or invalid rows."""
    saved = {}
    disabled = set()
    for key, value, enabled in c.execute('SELECT key,value,enabled FROM bot_texts'):
        if key in DEFAULTS:
            is_on = bool(enabled)
            try:
                saved[key] = check(key, value, is_on)
            except ValueError:
                continue  # A corrupt row falls back to the default below.
            if not is_on:
                disabled.add(key)
    texts = Texts(((key, saved.get(key, default)) for key, default in DEFAULTS.items()), disabled)
    return texts


def fill(texts, key, **values):
    """Substitute variables into a validated text; hidden texts render empty."""
    if key in getattr(texts, 'disabled', ()):
        return ''
    return texts[key].format_map(values)
