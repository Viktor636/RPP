# Лабораторная работа №7 «Масштабирование ПО»

Три экземпляра Flask-сервиса за балансировщиком нагрузки (Round Robin),
счётчик в PostgreSQL и периодическая задача, которую выполняет только один
экземпляр (advisory lock).

## Что где лежит

```
lab7/
├── docker-compose.db.yml   # Раздел I: только PostgreSQL (для запуска вручную)
├── docker-compose.yml      # Раздел VI: всё приложение в Docker
├── init.sql                # таблицы counters и job_runs
├── check.py                # помощник для проверок (9 запросов, 30 POST и т.д.)
├── service/
│   ├── app.py              # сервис (Раздел II, IV, V)
│   ├── Dockerfile
│   └── requirements.txt
└── balancer/
    ├── balancer.py         # балансировщик (Раздел III)
    ├── Dockerfile
    └── requirements.txt
```

## Что нужно установить

- Python 3.12+ — https://www.python.org
- Docker Desktop — https://www.docker.com (должен быть запущен)

Один раз установите библиотеки (в папке `lab7`):

```
pip install flask requests psycopg2-binary
```

> Команды ниже одинаковы для Windows (PowerShell), Linux и macOS, кроме
> места, где указано отдельно. В Windows вместо `python` может понадобиться `py`.

---

## Часть 1. Запуск вручную (разделы I–V)

### Раздел I. PostgreSQL

```
docker compose -f docker-compose.db.yml up -d
```

Docker скачает `postgres:16`, создаст базу `lab_db` и таблицы из `init.sql`.
Проверка: `docker ps` — должен быть контейнер `lab7_postgres`.

### Раздел II–III. Три экземпляра (счётчик в памяти)

Откройте **3 отдельных окна терминала** в папке `lab7`. Настройки передаются
через переменные окружения.

**Windows (PowerShell):**

```powershell
# окно 1
$env:STORAGE="memory"; $env:INSTANCE_ID="instance-1"; $env:PORT="5001"; python service/app.py
# окно 2
$env:STORAGE="memory"; $env:INSTANCE_ID="instance-2"; $env:PORT="5002"; python service/app.py
# окно 3
$env:STORAGE="memory"; $env:INSTANCE_ID="instance-3"; $env:PORT="5003"; python service/app.py
```

**Linux / macOS:**

```bash
STORAGE=memory INSTANCE_ID=instance-1 PORT=5001 python3 service/app.py
STORAGE=memory INSTANCE_ID=instance-2 PORT=5002 python3 service/app.py
STORAGE=memory INSTANCE_ID=instance-3 PORT=5003 python3 service/app.py
```

В **4-м окне** запустите балансировщик (по умолчанию он ждёт экземпляры на
localhost:5001–5003):

```
python balancer/balancer.py
```

Балансировщик слушает порт **8000**. Дальше всё делаем через него.

**Проверка Round Robin (раздел III, п. 4):**

```
python check.py process
```

Ожидаемо: instance-1, instance-2, instance-3, instance-1, … (9 запросов по кругу).

**Состояние пула:** `python check.py instances`
(или в браузере: http://localhost:8000/instances)

**Отказ и возвращение экземпляра (раздел III, п. 5):**

1. В окне экземпляра 2 нажмите `Ctrl+C`.
2. Подождите 5–6 секунд (проверка идёт раз в 5 секунд).
3. `python check.py instances` — порт 5002 «недоступен».
   `python check.py process` — запросы чередуются только 1 и 3.
4. Запустите экземпляр 2 снова той же командой, подождите 5–6 секунд —
   он снова «доступен» и запросы идут по трём.

**Управление пулом вручную** (PowerShell использует `curl.exe`):

```
curl.exe -X POST http://localhost:8000/instances -H "Content-Type: application/json" -d "{\"host\":\"localhost\",\"port\":5004}"
curl.exe -X DELETE http://localhost:8000/instances/localhost:5004
```

(в Linux/macOS: `-d '{"host":"localhost","port":5004}'`)

### Раздел IV. Счётчик без хранения состояния в процессе

**Шаг 1. Показываем проблему.** Экземпляры всё ещё работают в режиме `memory`:

```
python check.py visits
```

Каждый экземпляр считает свои посещения отдельно, поэтому три `GET /visits`
вернут **10, 10, 10**, а не 30. Зафиксируйте это в отчёте (значения счётчика
и `instance`).

**Шаг 2. Переносим счётчик в PostgreSQL.** Остановите все три экземпляра
(`Ctrl+C`) и запустите заново, **без** `STORAGE=memory` (по умолчанию
используется `postgres`):

```powershell
# Windows PowerShell, в каждом окне
$env:INSTANCE_ID="instance-1"; $env:PORT="5001"; python service/app.py
```

```bash
# Linux / macOS
INSTANCE_ID=instance-1 PORT=5001 python3 service/app.py
```

(и так же для instance-2 / 5002 и instance-3 / 5003). Если окно ранее
запускалось с `$env:STORAGE="memory"`, выполните `Remove-Item Env:STORAGE`.

Счётчик увеличивается одним SQL-запросом:
`UPDATE counters SET value = value + 1 WHERE name = 'visits'`.

**Шаг 3. Обнуляем счётчик и повторяем проверку:**

```
docker exec -it lab7_postgres psql -U lab -d lab_db -c "UPDATE counters SET value = 0 WHERE name = 'visits';"
python check.py visits
```

Теперь все три `GET /visits` вернут **30**.

**Шаг 4. Перезапуск.** Остановите и снова запустите три экземпляра, затем:

```
curl.exe http://localhost:8000/visits
```

Значение 30 сохранилось — оно лежит в PostgreSQL, а не в памяти процесса.

### Раздел V. Периодическая задача только на одном экземпляре

Код уже в `service/app.py` (запускается автоматически в режиме `postgres`).
Каждые 10 секунд каждый экземпляр пытается выполнить задачу, в логах видно:

- `ВЫПОЛНЯЮ ЗАДАЧУ` — этот экземпляр выполнил задачу;
- `блокировка занята, пропускаю запуск` — задачу делает другой экземпляр;
- `в этом интервале задача уже выполнена, пропускаю` — интервал уже отработан.

**Запустите три экземпляра на 2 минуты и посмотрите таблицу:**

```
docker exec -it lab7_postgres psql -U lab -d lab_db -c "SELECT slot, instance_id, started_at FROM job_runs ORDER BY slot;"
```

Проверка «ровно одна запись на интервал» (должно вернуть пустой результат):

```
docker exec -it lab7_postgres psql -U lab -d lab_db -c "SELECT slot, count(*) FROM job_runs GROUP BY slot HAVING count(*) > 1;"
```

**Отказ исполнителя:** посмотрите последнюю запись
(`... ORDER BY slot DESC LIMIT 1`), остановите (`Ctrl+C`) экземпляр,
указанный в `instance_id`, подождите 30 секунд и снова выполните запрос —
новые записи будут от другого экземпляра.

**Бонус из методички (проверка блокировки в psql):** откройте два окна
`docker exec -it lab7_postgres psql -U lab -d lab_db` и выполните команды
из раздела 3.2 дополнительного материала.

Остановить PostgreSQL после части 1:
`docker compose -f docker-compose.db.yml down`

---

## Часть 2. Всё в Docker (раздел VI)

Остановите всё, что запущено вручную (окна с Python и `docker-compose.db.yml`),
иначе будут заняты порты. Затем:

```
docker compose up --build
```

Поднимутся 5 контейнеров: `postgres`, `service1`, `service2`, `service3`,
`balancer`. Сервисы стартуют только после того, как PostgreSQL прошёл
проверку готовности (`healthcheck`). Наружу открыт **только порт 8000**
(балансировщик): экземпляры и база с компьютера недоступны.

Проверки из разделов III–V — те же самые:

```
python check.py process        # Round Robin по трём контейнерам
python check.py instances      # состояние пула
python check.py visits         # 30 x POST и 3 x GET => везде 30
```

Имена экземпляров в балансировщике здесь `service1:5001` и т.д. (имена
контейнеров, а не `localhost`).

**Отказ экземпляра:**

```
docker compose stop service2     # подождать 5-6 секунд, повторить check.py process
docker compose start service2    # снова вернётся в пул
```

**Логи периодической задачи:** `docker compose logs -f service1 service2 service3`

**Таблица job_runs:**

```
docker compose exec postgres psql -U lab -d lab_db -c "SELECT slot, instance_id, started_at FROM job_runs ORDER BY slot;"
```

**Остановить исполнителя последнего запуска:** найдите его в `job_runs`
(например, `instance-1` → контейнер `service1`) и выполните
`docker compose stop service1`.

**Обнулить счётчик:**

```
docker compose exec postgres psql -U lab -d lab_db -c "UPDATE counters SET value = 0 WHERE name = 'visits';"
```

**Полная остановка:** `docker compose down`
(данные БД при этом удаляются, при следующем запуске таблицы создаются заново).

---

## Как это работает (коротко, для защиты)

- **Балансировщик** хранит список экземпляров (пул). Фоновый поток каждые
  5 секунд делает `GET /health` с таймаутом 1 секунда: ответ 200 — экземпляр
  «доступен», иначе — «недоступен». Запросы идут только на доступные.
- **Round Robin:** номер экземпляра `i = n mod k`, где `n` — номер запроса,
  `k` — число доступных экземпляров.
- **Состояние в памяти** не годится для нескольких экземпляров: у каждого
  процесса своя переменная. Поэтому счётчик вынесен в PostgreSQL, а
  увеличивается одним атомарным запросом `UPDATE ... SET value = value + 1`.
- **Advisory lock** `pg_try_advisory_xact_lock(7001)` — блокировка по числу-ключу
  на сервере PostgreSQL. Кто получил её, тот вправе выполнить задачу; остальные
  не ждут и пропускают запуск. Блокировка снимается сама при COMMIT.
- **Таблица `job_runs` с уникальным `slot`** защищает от повторного выполнения
  после снятия блокировки: если запись за текущий 10-секундный интервал
  уже есть, задача не выполняется.
- **`debug=False`** в `app.run` нужен, чтобы Flask не стартовал дважды
  (иначе фоновых потоков было бы два).

## Частые проблемы

| Проблема | Решение |
|---|---|
| `port is already allocated` / порт занят | Остановите ручные запуски Python и `docker-compose.db.yml`, затем `docker compose up` |
| `connection refused` к PostgreSQL | Docker не запущен или контейнер не поднялся: `docker ps` |
| Экземпляры сразу после запуска «недоступны» | Подождите до 5 секунд — идёт проверка `/health` |
| Нужно сохранить счётчик между запусками в Docker | Используйте `docker compose stop` / `start` вместо `down` (`down` удаляет контейнеры вместе с данными БД) |
