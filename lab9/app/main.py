"""Сервис заказов кофейни."""
import asyncio
import json
import logging
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import (CONTENT_TYPE_LATEST, Counter, Gauge, Histogram,
                               generate_latest)
from pydantic import BaseModel, Field


# ---------- Логи: каждая запись - одна строка JSON ----------
class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            "order_id": getattr(record, "order_id", None),
        }
        return json.dumps(data, ensure_ascii=False)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
for name in ("coffee", "uvicorn", "uvicorn.error"):
    log = logging.getLogger(name)
    log.handlers = [handler]
    log.setLevel(logging.INFO)
    log.propagate = False
logger = logging.getLogger("coffee")

# ---------- Метрики ----------
HTTP_REQUESTS = Counter("http_requests_total", "Число HTTP-запросов",
                        ["method", "path", "status"])
HTTP_DURATION = Histogram("http_request_duration_seconds",
                          "Длительность обработки запроса", ["method", "path"])
ORDERS_CREATED = Counter("orders_created_total", "Число созданных заказов",
                         ["drink"])
ORDERS_IN_PROGRESS = Gauge("orders_in_progress", "Заказы в работе")

# ---------- Данные ----------
PRICES = {"espresso": 150, "cappuccino": 220, "tea": 120}
orders = {}  # заказы хранятся в памяти

app = FastAPI(title="Кофейня")


class NewOrder(BaseModel):
    drink: Literal["espresso", "cappuccino", "tea"]
    quantity: int = Field(ge=1, le=10)


@app.middleware("http")
async def collect_metrics(request: Request, call_next):
    if request.url.path in ("/metrics", "/health"):
        return await call_next(request)
    start = time.perf_counter()
    status = 500  # если внутри произойдет ошибка
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # берем шаблон маршрута, а не адрес с номером заказа
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        HTTP_REQUESTS.labels(request.method, path, str(status)).inc()
        HTTP_DURATION.labels(request.method, path).observe(
            time.perf_counter() - start)


async def pay():
    """Имитация оплаты: 200 мс, всегда успешно."""
    await asyncio.sleep(0.2)


@app.post("/orders", status_code=201)
async def create_order(new: NewOrder):
    order_id = str(uuid.uuid4())  # номер создается до оплаты
    await pay()
    order = {"id": order_id, "drink": new.drink, "quantity": new.quantity,
             "total": PRICES[new.drink] * new.quantity,
             "status": "in_progress"}
    orders[order_id] = order
    ORDERS_CREATED.labels(new.drink).inc()
    ORDERS_IN_PROGRESS.inc()
    logger.info("order_created", extra={"order_id": order_id})
    return order


@app.post("/orders/{order_id}/complete")
async def complete_order(order_id: str):
    order = orders.get(order_id)
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    if order["status"] == "completed":
        raise HTTPException(409, "Заказ уже выполнен")
    order["status"] = "completed"
    ORDERS_IN_PROGRESS.dec()
    logger.info("order_completed", extra={"order_id": order_id})
    return order


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
