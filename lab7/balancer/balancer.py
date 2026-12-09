"""
Балансировщик нагрузки для лабораторной работы №7.

Что делает:
  1. Принимает запросы клиента.
  2. Раздаёт их экземплярам сервиса по очереди (Round Robin).
  3. Каждые 5 секунд проверяет /health у всех экземпляров и
     не отправляет запросы на неработающие.

Служебные маршруты самого балансировщика:
  GET    /instances            - список экземпляров и их состояние
  POST   /instances            - добавить экземпляр (JSON: host, port)
  DELETE /instances/<host>:<port> - удалить экземпляр
Все остальные запросы пересылаются на экземпляры сервиса.
"""

import os
import threading
import time

import requests
from flask import Flask, Response, jsonify, request

PORT = int(os.environ.get("PORT", "8000"))

# Начальный список экземпляров: "host:port,host:port,..."
INSTANCES_ENV = os.environ.get(
    "INSTANCES", "localhost:5001,localhost:5002,localhost:5003"
)

CHECK_INTERVAL = 5   # проверка /health каждые 5 секунд
CHECK_TIMEOUT = 1    # ждём ответ на /health не больше 1 секунды

app = Flask(__name__)

# ---------------------------------------------------------------
# Общие данные
# ---------------------------------------------------------------
# Пул: список всех экземпляров. Каждый экземпляр - словарь:
#   {"host": "localhost", "port": 5001, "alive": True}
# alive=True  -> доступен (входит в АКТИВНЫЙ пул)
# alive=False -> недоступен (остаётся в списке, но запросы ему не идут)
pool = []

# Номер очередного запроса n (с нуля) для Round Robin
request_counter = 0

# Список читает и поток проверки, и обработчики запросов одновременно.
# Замок (lock) не даёт им мешать друг другу.
lock = threading.Lock()


# ---------------------------------------------------------------
# Проверка работоспособности (health check)
# ---------------------------------------------------------------
def check_instance(instance):
    """Спрашивает GET /health у одного экземпляра и обновляет его состояние."""
    url = f"http://{instance['host']}:{instance['port']}/health"
    try:
        answer = requests.get(url, timeout=CHECK_TIMEOUT)
        is_alive = (answer.status_code == 200)
    except requests.RequestException:
        # нет соединения, таймаут и т.п.
        is_alive = False

    with lock:
        instance["alive"] = is_alive


def health_check_loop():
    """Фоновый поток: проверяем все экземпляры, спим 5 секунд, повторяем."""
    while True:
        with lock:
            all_instances = list(pool)   # копия списка, чтобы не держать замок во время запросов
        for instance in all_instances:
            check_instance(instance)
        time.sleep(CHECK_INTERVAL)


# ---------------------------------------------------------------
# Round Robin
# ---------------------------------------------------------------
def choose_instance():
    """Выбирает следующий экземпляр из АКТИВНОГО пула: i = n mod k."""
    global request_counter

    with lock:
        active = [inst for inst in pool if inst["alive"]]
        if len(active) == 0:
            return None
        index = request_counter % len(active)   # n mod k
        request_counter = request_counter + 1
        return active[index]


# ---------------------------------------------------------------
# Маршруты управления пулом
# ---------------------------------------------------------------
@app.route("/instances", methods=["GET"])
def get_instances():
    with lock:
        result = []
        for inst in pool:
            result.append({
                "host": inst["host"],
                "port": inst["port"],
                "state": "доступен" if inst["alive"] else "недоступен",
            })
    return jsonify(result)


@app.route("/instances", methods=["POST"])
def add_instance():
    data = request.get_json(silent=True) or {}
    host = data.get("host")
    port = data.get("port")

    if not host or not port:
        return jsonify({"error": "нужны поля host и port"}), 400
    try:
        port = int(port)
    except ValueError:
        return jsonify({"error": "port должен быть числом"}), 400

    with lock:
        for inst in pool:
            if inst["host"] == host and inst["port"] == port:
                return jsonify({"error": "такой экземпляр уже есть"}), 409
        new_instance = {"host": host, "port": port, "alive": False}
        pool.append(new_instance)

    # Сразу проверяем, чтобы не ждать следующей проверки через 5 секунд
    check_instance(new_instance)
    return jsonify({"host": host, "port": port, "added": True}), 201


@app.route("/instances/<host>:<port>", methods=["DELETE"])
def delete_instance(host, port):
    with lock:
        for inst in pool:
            if inst["host"] == host and str(inst["port"]) == port:
                pool.remove(inst)
                return jsonify({"host": host, "port": port, "deleted": True})
    return jsonify({"error": "экземпляр не найден"}), 404


# ---------------------------------------------------------------
# Все остальные запросы: пересылаем на экземпляр
# ---------------------------------------------------------------
@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def proxy(path):
    instance = choose_instance()
    if instance is None:
        return jsonify({"error": "нет доступных экземпляров"}), 503

    url = f"http://{instance['host']}:{instance['port']}/{path}"

    try:
        answer = requests.request(
            method=request.method,
            url=url,
            params=request.args,
            data=request.get_data(),
            timeout=5,
        )
    except requests.RequestException:
        return jsonify({"error": f"экземпляр {instance['host']}:{instance['port']} не ответил"}), 502

    # Возвращаем клиенту ответ экземпляра без изменений
    return Response(
        answer.content,
        status=answer.status_code,
        content_type=answer.headers.get("Content-Type"),
    )


# ---------------------------------------------------------------
# Запуск
# ---------------------------------------------------------------
if __name__ == "__main__":
    # Заполняем пул из переменной окружения INSTANCES
    for item in INSTANCES_ENV.split(","):
        host, port = item.strip().split(":")
        pool.append({"host": host, "port": int(port), "alive": False})

    # Первая проверка сразу, чтобы пул не был пустым в первые секунды
    for inst in list(pool):
        check_instance(inst)

    # Фоновый поток проверки (daemon=True - закроется вместе с программой)
    threading.Thread(target=health_check_loop, daemon=True).start()

    # debug=False обязательно: иначе Flask стартует дважды и потоков станет два
    app.run(host="0.0.0.0", port=PORT, debug=False)
