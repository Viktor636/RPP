# Как запустить (по шагам)

1. Установите Docker Desktop и запустите его. Для make_requests.py нужен Python.
2. Распакуйте архив, откройте терминал в папке coffee.
3. Выполните: docker compose up --build   (окно не закрывайте)
4. Откройте второй терминал в той же папке и выполните: python make_requests.py
   Повторите 3-4 раза с паузой около 10 секунд.

## Снимки для отчёта
1. http://localhost:9090/targets - цель app в состоянии UP.
2. Логи: docker compose logs app. Скопируйте id выполненного заказа и найдите все строки с ним.
3. http://localhost:3000 (логин admin, пароль admin) - Dashboards, "Кофейня".
4. Выполните: docker compose stop app
   Подождите около минуты, снимите http://localhost:9090/alerts (ServiceDown = Firing).
5. docker compose start app - через 20 секунд снимите снятое оповещение.
6. Снова stop app, снимите Firing, затем start app.

## Экспорт панели (задание VI.5)
В Grafana откройте панель, нажмите Export, затем Export as JSON,
сохраните файл вместо grafana/dashboard.json.

Выключить всё: docker compose down
