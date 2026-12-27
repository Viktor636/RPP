"""Делает 5 заказов и выполняет 3 из них. Запуск: python make_requests.py"""
import json
import urllib.request

URL = "http://localhost:8000"


def post(path, data=None):
    body = json.dumps(data).encode() if data else b""
    req = urllib.request.Request(URL + path, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        result = json.load(resp)
        print(resp.status, path, result)
        return result


drinks = ["espresso", "cappuccino", "tea", "cappuccino", "espresso"]
ids = [post("/orders", {"drink": d, "quantity": n})["id"]
       for n, d in enumerate(drinks, start=1)]
for order_id in ids[:3]:
    post(f"/orders/{order_id}/complete")
