"""Persistent, local Telegram configuration. Never print the token."""
import argparse
import os
import re
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

ENV = Path(__file__).resolve().parents[1] / '.env'
KEY = 'TELEGRAM_BOT_TOKEN'


def valid(token):
    return bool(re.fullmatch(r'[0-9]+:[a-zA-Z0-9_-]+', token))


def load_token():
    if ENV.exists():
        for line in ENV.read_text(encoding='utf-8-sig').splitlines():
            key, _, value = line.partition('=')
            if key.strip() == KEY and value.strip():
                return value.strip().strip('"').strip("'").strip()
    return os.getenv(KEY, '').strip()


def setup(replace=False):
    if not replace and valid(load_token()):
        return
    token = getpass('Токен от BotFather (Enter — оставить без изменений): ').strip()
    if not token:
        return
    if not valid(token):
        raise SystemExit('Проверьте формат токена и повторите запуск.')
    lines = ENV.read_text(encoding='utf-8-sig').splitlines() if ENV.exists() else []
    lines = [line for line in lines if line.partition('=')[0].strip() != KEY]
    out = NamedTemporaryFile('w', encoding='utf-8', dir=ENV.parent, prefix='.env.',
                             suffix='.tmp', delete=False)
    temp = Path(out.name)
    try:
        with out:
            out.write('\n'.join(lines + [KEY+'='+token, '']))
        temp.replace(ENV)
    finally:
        temp.unlink(missing_ok=True)
    print('Токен сохранён в .env.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Настройка Telegram-бота')
    parser.add_argument('--replace', action='store_true', help='Заменить сохранённый токен')
    setup(parser.parse_args().replace)
