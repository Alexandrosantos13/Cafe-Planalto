"""Generate the provisioned Grafana dashboard JSON files."""
import json
from pathlib import Path

OUTPUT = Path(__file__).parent / "grafana" / "dashboards"
PROM = dict(type="prometheus", uid="prometheus")
LOKI = dict(type="loki", uid="loki")


def dashboard(uid, title, sections):
    panels = []
    for index, (name, expr, unit, legend) in enumerate(sections):
        logs = unit == "logs"
        source = LOKI if logs else PROM
        panel = dict(id=index + 1, title=name, type="logs" if logs else "timeseries",
                     gridPos=dict(x=index % 2 * 12, y=index // 2 * 8, w=12, h=8),
                     datasource=source,
                     targets=[dict(refId="A", datasource=source, expr=expr, legendFormat=legend)])
        if not logs:
            panel["fieldConfig"] = {"defaults": {"unit": unit}, "overrides": []}
        if name == "Respostas 5xx por rota":
            panel["fieldConfig"]["defaults"]["links"] = [{
                "title": "Logs no intervalo exibido",
                "url": "/d/loja-logs/logs?from=${__from}&to=${__to}",
                "targetBlank": False,
            }]
        panels.append(panel)
    data = dict(uid=uid, title=title, schemaVersion=39, refresh="10s", panels=panels,
                time={"from": "now-15m", "to": "now"}, tags=["cafe-planalto"])
    (OUTPUT / f"{uid}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


dashboard("infra-use", "Infraestrutura · USE", [
    ("CPU utilizada por contêiner", 'sum by (name) (rate(container_cpu_usage_seconds_total{name=~"clab-cafeplanalto-.+"}[2m]))', "none", "{{name}}"),
    ("Memória residente por contêiner", 'container_memory_working_set_bytes{name=~"clab-cafeplanalto-.+"}', "bytes", "{{name}}"),
    ("Saturação · throttling de CPU", 'sum by(name)(rate(container_cpu_cfs_throttled_periods_total{name=~"clab-cafeplanalto-.+"}[2m])) / sum by(name)(rate(container_cpu_cfs_periods_total{name=~"clab-cafeplanalto-.+"}[2m]))', "percentunit", "{{name}}"),
    ("Erros de interface", 'sum by(instance)(rate(node_network_receive_errs_total[2m])+rate(node_network_transmit_errs_total[2m]))', "none", "{{instance}}"),
    ("Sondas HTTP, DNS e ICMP", 'probe_success{job="sondas"} or (0 * up{job="sondas"})', "none", "{{teste}} · {{instance}}"),
    ("PostgreSQL e Nginx", 'pg_up or nginx_up or up{job=~"nginx|postgres"}', "none", "{{__name__}} {{instance}}"),
])
dashboard("loja-red", "Aplicação · RED", [
    ("Requisições por segundo", 'sum by(rota)(rate(http_requests_total{rota=~"/produtos|/pedidos"}[1m]))', "reqps", "{{rota}}"),
    ("Respostas 5xx por rota", 'sum by(rota)(rate(http_requests_total{status=~"5..",rota=~"/produtos|/pedidos"}[1m]))', "reqps", "{{rota}}"),
    ("Latência p95 por rota", 'histogram_quantile(.95,sum by(rota,le)(rate(http_request_duration_seconds_bucket{rota=~"/produtos|/pedidos"}[2m])))', "s", "{{rota}}"),
    ("Latência HTTP vista da filial", 'probe_duration_seconds{teste="loja"}', "s", "Filial"),
    ("Conexões do pool em uso", "db_pool_conexoes_em_uso", "none", "Em uso"),
    ("Logs da API no intervalo", '{container="api"} | json | nivel="error"', "logs", ""),
])
dashboard("loja-negocio", "Negócio · Pedidos e faturamento", [
    ("Pedidos por minuto", "sum(rate(pedidos_criados_total[2m])) * 60", "none", "Pedidos/min"),
    ("Faturamento no intervalo (R$)", "sum(increase(pedidos_valor_reais_total[$__range]))", "none", "R$"),
])
dashboard("loja-slo", "Loja · SLOs de 24 horas", [
    ("Disponibilidade da filial · meta 99,5%", "avg_over_time(loja:filial_http_ok[24h])", "percentunit", "SLI"),
    ("Sondas bem-sucedidas em menos de 300 ms · meta 95%", "avg_over_time(loja:filial_http_rapido[24h])", "percentunit", "SLI"),
    ("Orçamento de indisponibilidade restante", "1 - (1 - avg_over_time(loja:filial_http_ok[24h])) / 0.005", "percentunit", "Restante"),
    ("Orçamento de latência restante", "1 - (1 - avg_over_time(loja:filial_http_rapido[24h])) / 0.05", "percentunit", "Restante"),
    ("Meta de disponibilidade", "vector(0.995)", "percentunit", "99,5%"),
    ("Meta de sondas rápidas", "vector(0.95)", "percentunit", "95%"),
])
dashboard("loja-logs", "Logs · API", [
    ("Erros da API no intervalo", '{container="api"} | json | nivel="error"', "logs", ""),
    ("Requisições no intervalo", '{container="api"} | json | rota!=""', "logs", ""),
])
