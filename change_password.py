from getpass import getpass
from app.access import initialize

if __name__ == '__main__':
    password = getpass('Новый пароль: ')
    if password != getpass('Повторите пароль: '):
        raise SystemExit('Пароли не совпадают')
    try:
        initialize(password)
    except ValueError as error:
        raise SystemExit(str(error))
    print('Пароль обновлён. Войдите в панель заново.')
