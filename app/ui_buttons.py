"""Registry of every inline button the Telegram bot shows on its screens."""
import copy

STYLES = ('default', 'primary', 'success', 'danger')
LABEL_LIMIT = 64

DEFAULTS = {
    'home_open': {'label': 'Перейти к номинациям', 'style': 'default'},
    'menu_home': {'label': '← Главное меню', 'style': 'default'},
    'menu_prev': {'label': '← Назад', 'style': 'default'},
    'menu_next': {'label': 'Далее →', 'style': 'default'},
    'desc_vote': {'label': 'Голосовать', 'style': 'primary'},
    'desc_change': {'label': 'Изменить выбор', 'style': 'primary'},
    'desc_suggest': {'label': 'Предложить номинанта', 'style': 'primary'},
    'suggest_back': {'label': 'Вернуться в меню номинаций', 'style': 'default'},
    'desc_back': {'label': '← К номинациям', 'style': 'default'},
    'ballot_confirm': {'label': 'Подтвердить выбор', 'style': 'primary'},
    'ballot_back': {'label': '← К номинациям', 'style': 'default'},
    'ballot_prev': {'label': '← Назад', 'style': 'default'},
    'ballot_next': {'label': 'Далее →', 'style': 'default'},
}

SCREENS = (
    {
        'id': 'home',
        'title': 'Приветствие',
        'icon': 'home',
        'note': 'Первый экран после команды /start. Участник видит приветствие и одну кнопку.',
        'variant': 'default',
        'items': (
            ('home_open', 'Переход к номинациям',
             'Единственная кнопка на приветствии. Открывает меню номинаций.', 'default'),
        ),
        'dynamic': None,
    },
    {
        'id': 'menu',
        'title': 'Меню номинаций',
        'icon': 'list',
        'note': 'Список всех номинаций и переходы по страницам. На экране до 10 кнопок номинаций.',
        'variant': 'clean',
        'items': (
            ('menu_home', 'Возврат на приветствие',
             'Показывается под списком номинаций и открывает приветственный экран.', 'clean'),
            ('menu_prev', 'Назад по страницам',
             'Появляется, если номинаций больше 10 и открыта не первая страница.', 'paged'),
            ('menu_next', 'Вперёд по страницам',
             'Появляется, если номинаций больше 10 и есть следующая страница.', 'paged'),
        ),
        'dynamic': {
            'kind': 'categories',
            'title': 'Кнопки номинаций',
            'note': 'Название, цвет и порядок кнопок номинаций меняются в разделе «Номинации». '
                    'Здесь они сразу видны в предпросмотре, включая отметку ✓.',
            'href': '#cats',
            'action': 'Открыть номинации',
        },
    },
    {
        'id': 'description',
        'title': 'Номинация',
        'icon': 'file',
        'note': 'Экран описания номинации. Кнопки зависят от того, голосовал ли уже участник.',
        'variant': 'fresh',
        'items': (
            ('desc_vote', 'Начать голосование',
             'Основная кнопка, пока участник не сделал выбор в номинации.', 'fresh'),
            ('desc_change', 'Изменить выбор',
             'Показывается вместо «Начать голосование», если голос уже есть, '
             'а переголосование разрешено.', 'change'),
            ('desc_suggest', 'Предложить номинанта',
             'Показывается вместо кнопки голосования, когда включён режим предложки.',
             'suggest'),
            ('suggest_back', 'Возврат после предложения',
             'Показывается на экране после отправки предложения и открывает меню номинаций.',
             'sent'),
            ('desc_back', 'Назад к списку',
             'Возвращает в меню номинаций.', 'fresh'),
        ),
        'dynamic': None,
    },
    {
        'id': 'ballot',
        'title': 'Выбор номинанта',
        'icon': 'people',
        'note': 'Список номинантов. До 10 кнопок на странице, выбранный номинант становится зелёным.',
        'variant': 'choose',
        'items': (
            ('ballot_confirm', 'Подтвердить выбор',
             'Появляется после выбора номинанта.', 'selected'),
            ('ballot_back', 'Назад к списку',
             'Возвращает в меню номинаций.', 'choose'),
            ('ballot_prev', 'Назад по страницам',
             'Появляется, если номинантов больше 10 и открыта не первая страница.', 'paged'),
            ('ballot_next', 'Вперёд по страницам',
             'Появляется, если номинантов больше 10 и есть следующая страница.', 'paged'),
        ),
        'dynamic': {
            'kind': 'candidates',
            'title': 'Кнопки номинантов',
            'note': 'Имена номинантов задаются в разделе «Номинации» → «Номинанты». '
                    'Выбранный номинант подсвечивается зелёным.',
            'href': '#cats',
            'action': 'Открыть номинации',
        },
    },
)


def catalog():
    """Return screen metadata and defaults for the admin button editor."""
    screens = []
    for screen in SCREENS:
        items = []
        for key, title, hint, variant in screen['items']:
            items.append({
                'key': key,
                'title': title,
                'hint': hint,
                'variant': variant,
                'default': copy.deepcopy(DEFAULTS[key]),
            })
        screens.append({
            'id': screen['id'],
            'title': screen['title'],
            'icon': screen['icon'],
            'note': screen['note'],
            'variant': screen['variant'],
            'dynamic': copy.deepcopy(screen['dynamic']),
            'items': items,
        })
    return screens


def load(c):
    """Effective button settings: saved values with defaults for missing rows."""
    saved = {}
    for key, label, style in c.execute('SELECT key,label,style FROM bot_buttons'):
        if key in DEFAULTS and style in STYLES and isinstance(label, str) and label.strip():
            saved[key] = {'label': label, 'style': style}
    return {key: dict(saved.get(key, default)) for key, default in DEFAULTS.items()}
