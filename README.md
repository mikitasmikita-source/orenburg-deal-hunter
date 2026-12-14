# Orenburg Deal Hunter

Бесплатный прототип Telegram-уведомлений через GitHub Actions. Запуск по расписанию — примерно раз в 5 минут (GitHub может задерживать scheduled workflows).

## Настройка
1. Создайте Telegram-бота через @BotFather.
2. В GitHub откройте Settings → Secrets and variables → Actions → New repository secret.
3. Имя секрета: `BOT_TOKEN`; значение — токен бота.
4. В Telegram откройте своего бота и отправьте `/start`.
5. Добавьте разрешённые RSS/Atom-ленты в `config.json` в массив `feeds`.
6. Откройте Actions и включите workflows, если GitHub попросит.
7. Запустите workflow вручную через Actions → Orenburg Deal Hunter → Run workflow.

## Источники
Обычная ссылка на поиск Avito не является RSS. Используйте только официально разрешённые API/RSS или RSS-агрегаторы, условия которых допускают такой доступ. Бот не обходит CAPTCHA, авторизацию или ограничения сайтов. Пока `feeds` пуст, новых объявлений не будет.

## Важно
Не публикуйте токен в файлах репозитория. Храните его только в GitHub Secret `BOT_TOKEN`. Если токен уже отправляли в переписку или публиковали, безопаснее отозвать его через BotFather и создать новый.
