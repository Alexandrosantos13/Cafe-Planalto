import json
import os
import random
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import psycopg
from flask import Flask, Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from psycopg_pool import ConnectionPool, PoolTimeout

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16384
pool = ConnectionPool(os.getenv("STORE_DSN", "postgresql://loja:loja@172.20.10.22/loja?connect_timeout=2"),
                      min_size=0, max_size=10, timeout=2, open=True)
requests = Counter("http_requests_total", "Respostas HTTP", ["rota", "metodo", "status"])
duration = Histogram("http_request_duration_seconds", "Duração HTTP", ["rota"],
                     buckets=(.01, .025, .05, .1, .2, .3, .5, .8, 1, 2, 5, 10, 30))
orders = Counter("pedidos_criados_total", "Pedidos confirmados")
revenue = Counter("pedidos_valor_reais_total", "Valor de pedidos confirmados em BRL")
busy = Gauge("db_pool_conexoes_em_uso", "Conexões retiradas do pool")
chaos = {"latencia_ms": 0, "taxa_erro": 0}
chaos_lock = threading.Lock()


@contextmanager
def database():
    with pool.connection() as connection:
        with busy.track_inprogress():
            yield connection


@app.before_request
def start():
    g.started = time.perf_counter()
    if request.endpoint in {"products", "place_order"}:
        with chaos_lock:
            delay, error = chaos["latencia_ms"], chaos["taxa_erro"]
        time.sleep(delay / 1000)
        if random.random() < error:
            g.reason = "erro_simulado"
            return {"erro": "Falha temporária. Tente novamente."}, 500


@app.after_request
def observe(response):
    route = request.url_rule.rule if request.url_rule else "desconhecida"
    if route != "/metrics":
        elapsed = time.perf_counter() - g.started
        method = request.method if request.method in {"GET", "POST", "HEAD", "OPTIONS", "PUT", "DELETE", "PATCH"} else "OUTRO"
        requests.labels(route, method, response.status_code).inc()
        duration.labels(route).observe(elapsed)
        entry = dict(timestamp=datetime.now(timezone.utc).isoformat(), rota=route,
                     nivel="error" if response.status_code >= 500 else "info",
                     status=response.status_code, duracao_ms=round(elapsed * 1000, 2))
        if hasattr(g, "reason"):
            entry["evento"] = g.reason
        print(json.dumps(entry), flush=True)
    return response


@app.errorhandler(psycopg.Error)
@app.errorhandler(PoolTimeout)
def database_error(error):
    g.reason = "banco_indisponivel"
    return {"erro": "Banco indisponível. Tente novamente."}, 503


@app.get("/health")
def health():
    with database() as db:
        db.execute("SELECT 1").fetchone()
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), content_type=CONTENT_TYPE_LATEST)


@app.get("/produtos")
def products():
    with database() as db:
        rows = db.execute("SELECT id, nome, perfil, descricao, preco FROM produtos ORDER BY id").fetchall()
    return jsonify([dict(id=i, nome=name, perfil=profile, descricao=description, preco=str(price))
                    for i, name, profile, description, price in rows])


@app.post("/pedidos")
def place_order():
    payload = request.get_json(silent=True)
    items = payload.get("itens") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= 25:
        return {"erro": "Informe de 1 a 25 itens."}, 400
    quantities = {}
    for item in items:
        product_id = item.get("produto_id") if isinstance(item, dict) else None
        quantity = item.get("quantidade") if isinstance(item, dict) else None
        if type(product_id) is not int or not 1 <= product_id <= 2147483647 or type(quantity) is not int or not 1 <= quantity <= 99:
            return {"erro": "Produto ou quantidade inválida."}, 400
        quantities[product_id] = quantities.get(product_id, 0) + quantity
    key = request.headers.get("Idempotency-Key")
    if key:
        try:
            key = UUID(key)
        except ValueError:
            return {"erro": "Identificador de confirmação inválido."}, 400
    with database() as db:
        prices = dict(db.execute("SELECT id, preco FROM produtos WHERE id = ANY(%s)", (list(quantities),)).fetchall())
        if len(prices) != len(quantities):
            return {"erro": "Produto indisponível."}, 400
        total = sum((prices[key] * qty for key, qty in quantities.items()), Decimal(0))
        inserted = db.execute(
            "INSERT INTO pedidos(total, confirmacao) VALUES (%s, %s) "
            "ON CONFLICT (confirmacao) DO NOTHING RETURNING id", (total, key)
        ).fetchone()
        if inserted is None:
            order_id, saved_total = db.execute(
                "SELECT id,total FROM pedidos WHERE confirmacao = %s", (key,)
            ).fetchone()
            return {"id": order_id, "total": str(saved_total)}, 201
        order_id, = inserted
        with db.cursor() as cursor:
            cursor.executemany("INSERT INTO pedido_itens VALUES (%s,%s,%s,%s)",
                               [(order_id, key, qty, prices[key]) for key, qty in quantities.items()])
    orders.inc()
    revenue.inc(float(total))
    return {"id": order_id, "total": str(total)}, 201


@app.post("/admin/caos")
def configure_chaos():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload or payload.keys() - chaos.keys():
        return {"erro": "Informe latencia_ms e/ou taxa_erro."}, 400
    if any(type(value) not in {int, float} or not 0 <= value <= (10000 if key == "latencia_ms" else 1)
           for key, value in payload.items()):
        return {"erro": "Use latencia_ms de 0 a 10000 e taxa_erro de 0 a 1."}, 400
    with chaos_lock:
        chaos.update(payload)
        return dict(chaos)
