"""
Сервис (экземпляр) для лабораторной работы №7.

Что делает:
  GET  /health   - сообщает, что экземпляр жив
  GET  /process  - сообщает, какой экземпляр обработал запрос
  POST /visits   - увеличивает счётчик посещений на 1
  GET  /visits   - показывает значение счётчика

Настройки берутся из переменных окружения:
  INSTANCE_ID - имя экземпляра (например, instance-1)
  PORT        - порт, на котором слушает экземпляр
  STORAGE     - где хранить счётчик: "memory" (в памяти, раздел II)
                или "postgres" (в базе данных, разделы IV-VI)
"""

import logging
import os
import threading #запуск в отдельном потоке
import time

import psycopg2
from flask import Flask, jsonify

# ---------------------------------------------------------------
# 1. Настройки
# ---------------------------------------------------------------
INSTANCE_ID = os.environ.get("INSTANCE_ID", "instance-1")
PORT = int(os.environ.get("PORT", "5001"))
STORAGE = os.environ.get("STORAGE", "postgres")

# Параметры подключения к PostgreSQL
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = os.environ.get("DB_PORT", "5432")
DB_NAME = os.environ.get("DB_NAME", "lab_db")
DB_USER = os.environ.get("DB_USER", "lab")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "lab_password")

# Раздел V: ключ блокировки. Он ОДИНАКОВЫЙ у всех экземпляров -
# именно поэтому блокировка работает.
JOB_LOCK_KEY = 7001
JOB_INTERVAL = 10  # задача запускается каждые 10 секунд

# Журнал (лог): время, уровень, сообщение
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("service")

app = Flask(__name__)

# Счётчик в памяти процесса (используется только при STORAGE=memory).
visits_in_memory = 0


# ---------------------------------------------------------------
# 2. Работа с базой данных
# ---------------------------------------------------------------
def get_connection():
    """Открывает новое подключение к PostgreSQL."""
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
    )


# ---------------------------------------------------------------
# 3. Счётчик посещений
# ---------------------------------------------------------------
def increase_visits():
    """Увеличивает счётчик на 1 и возвращает новое значение."""
    global visits_in_memory

    if STORAGE == "memory":
        # Раздел II: счётчик лежит в переменной. У каждого экземпляра
        # (процесса) своя переменная - поэтому значения будут разными.
        visits_in_memory = visits_in_memory + 1
        return visits_in_memory

    # Разделы IV-VI: счётчик лежит в таблице counters.
    # Увеличение - ОДНИМ SQL-запросом, как требует методичка.
    # RETURNING value сразу возвращает новое значение.
    conn = get_connection()
    try:
        with conn:  # в конце блока сам сделает COMMIT
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE counters SET value = value + 1 "
                    "WHERE name = 'visits' RETURNING value"
                )
                return cur.fetchone()[0]
    finally:
        conn.close()


def read_visits():
    """Возвращает текущее значение счётчика."""
    if STORAGE == "memory":
        return visits_in_memory

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM counters WHERE name = 'visits'")
            return cur.fetchone()[0]
    finally:
        conn.close()


# ---------------------------------------------------------------
# 4. Эндпоинты
# ---------------------------------------------------------------
@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "instance": INSTANCE_ID})


@app.route("/process", methods=["GET"])
def process():
    return jsonify({"instance": INSTANCE_ID})


@app.route("/visits", methods=["POST"])
def post_visits():
    value = increase_visits()
    return jsonify({"visits": value, "instance": INSTANCE_ID})


@app.route("/visits", methods=["GET"])
def get_visits():
    return jsonify({"visits": read_visits(), "instance": INSTANCE_ID})


# ---------------------------------------------------------------
# 5. Раздел V: периодическая задача, которую делает ТОЛЬКО ОДИН экземпляр
# ---------------------------------------------------------------
def run_job_once():
    """Одна попытка выполнить задачу. Всё происходит в ОДНОЙ транзакции."""

    # Начало текущего 10-секундного интервала. Например, время 12:00:07
    # и 12:00:03 дадут один и тот же slot (12:00:00).
    slot = int(time.time()) // JOB_INTERVAL * JOB_INTERVAL

    conn = get_connection()
    try:
        with conn:  # транзакция: COMMIT при выходе из блока
            with conn.cursor() as cur:

                # Шаг 1. Пробуем захватить блокировку (не ждём!).
                # Она сама снимется при COMMIT.
                cur.execute("SELECT pg_try_advisory_xact_lock(%s)", (JOB_LOCK_KEY,))
                got_lock = cur.fetchone()[0]

                # Шаг 2. Блокировка занята - значит, задачу делает другой экземпляр.
                if not got_lock:
                    log.info("[%s] блокировка занята, пропускаю запуск (slot=%s)",
                             INSTANCE_ID, slot)
                    return

                # Шаг 3. Блокировка у нас. Проверяем: может, в этом интервале
                # задачу уже выполнили (раньше нас, а потом блокировку сняли).
                cur.execute("SELECT 1 FROM job_runs WHERE slot = %s", (slot,))
                if cur.fetchone() is not None:
                    log.info("[%s] в этом интервале задача уже выполнена, пропускаю (slot=%s)",
                             INSTANCE_ID, slot)
                    return

                # Шаг 4. Выполняем саму задачу (здесь она учебная - просто сообщение)
                log.info("[%s] ВЫПОЛНЯЮ ЗАДАЧУ (slot=%s)", INSTANCE_ID, slot)

                # ...и записываем, что интервал занят.
                cur.execute(
                    "INSERT INTO job_runs (slot, instance_id) VALUES (%s, %s)",
                    (slot, INSTANCE_ID),
                )
    finally:
        conn.close()


def job_loop():
    """Бесконечный цикл: попытка -> пауза 10 секунд -> попытка -> ..."""
    while True:
        try:
            run_job_once()
        except Exception as error:
            # Если база недоступна, сервис не должен падать - просто пишем в лог
            log.error("[%s] ошибка периодической задачи: %s", INSTANCE_ID, error)
        time.sleep(JOB_INTERVAL)


# ---------------------------------------------------------------
# 6. Запуск
# ---------------------------------------------------------------
if __name__ == "__main__":
    if STORAGE == "postgres":
        # daemon=True: поток закроется вместе с программой
        threading.Thread(target=job_loop, daemon=True).start()
    else:
        log.info("[%s] режим memory: периодическая задача не запускается", INSTANCE_ID)

    log.info("[%s] запуск на порту %s, хранилище: %s", INSTANCE_ID, PORT, STORAGE)

    # debug=False обязательно: иначе Flask стартует дважды и потоков станет два
    app.run(host="0.0.0.0", port=PORT, debug=False)
