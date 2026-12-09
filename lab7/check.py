"""
Небольшой помощник для проверок из методички (вместо ручного набора curl).
Все запросы идут через балансировщик (http://localhost:8000).

Запуск:
  python check.py process     - 9 запросов GET /process (раздел III, п. 4)
  python check.py visits      - 30 x POST /visits и 3 x GET /visits (раздел IV)
  python check.py instances   - состояние экземпляров в балансировщике
"""

import sys

import requests

BALANCER = "http://localhost:8000"


def show_process():
    for n in range(9):
        answer = requests.get(f"{BALANCER}/process")
        print(f"запрос {n}: {answer.json()}")


def show_visits():
    for n in range(30):
        answer = requests.post(f"{BALANCER}/visits")
        print(f"POST {n + 1}: {answer.json()}")
    print("--- читаем счётчик ---")
    for n in range(3):
        answer = requests.get(f"{BALANCER}/visits")
        print(f"GET {n + 1}: {answer.json()}")


def show_instances():
    answer = requests.get(f"{BALANCER}/instances")
    for item in answer.json():
        print(item)


commands = {"process": show_process, "visits": show_visits, "instances": show_instances}

if len(sys.argv) != 2 or sys.argv[1] not in commands:
    print(__doc__)
else:
    commands[sys.argv[1]]()
