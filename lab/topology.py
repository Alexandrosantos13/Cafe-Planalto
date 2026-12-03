"""Compile the versioned network inventory into the Containerlab topology."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRIDGES = {"10": "cp-servicos", "99": "cp-gerencia", "20": "cp-filial"}

nodes = {name: {"kind": "bridge"} for name in BRIDGES.values()}
links = []


def link(a, b):
    links.append({"endpoints": [a, b]})


def files(*bindings):
    return [f"__LAB_ROOT__/{source}:{destination}:ro" for source, destination in bindings]


def linux(image, **options):
    return dict(kind="linux", image=image, **options)


def host(name, lan, address, image, **options):
    bridge = BRIDGES[lan]
    nodes[name] = linux(image, **options)
    link(f"{name}:eth1", f"{bridge}:cp{lan}n{address}")
    gateway = f"172.20.{lan}.1"
    # Containerlab executes these commands using Docker, not the image's entrypoint.
    # The deploy helper configures the data plane from the Linux host via nsenter.
    inventory[name] = dict(addresses={"eth1": f"172.20.{lan}.{address}/24"},
                           routes={"172.20.0.0/16": gateway, "10.0.0.0/30": gateway})


inventory = {
    "r-matriz": dict(addresses={"eth1": "10.0.0.1/30", "eth2": "172.20.10.1/24", "eth3": "172.20.99.1/24"},
                    routes={"172.20.20.0/24": "10.0.0.2"}),
    "r-filial": dict(addresses={"eth1": "10.0.0.2/30", "eth2": "172.20.20.1/24"},
                    routes={"172.20.10.0/24": "10.0.0.1", "172.20.99.0/24": "10.0.0.1"}),
}
for name in inventory:
    nodes[name] = linux("cafeplanalto/router:local", sysctls={"net.ipv4.ip_forward": "1"})
link("r-matriz:eth1", "r-filial:eth1")
link("r-matriz:eth2", "cp-servicos:cp10r")
link("r-matriz:eth3", "cp-gerencia:cp99r")
link("r-filial:eth2", "cp-filial:cp20r")

host("dns", "10", 10, "coredns/coredns:1.12.1", cmd="-conf /Corefile",
     binds=files(("lab/Corefile", "/Corefile"), ("lab/cafeplanalto.zone", "/etc/cafeplanalto.zone")))
host("web", "10", 20, "nginx:1.28-alpine", ports=["127.0.0.1:8080:80"],
     binds=files(("web", "/usr/share/nginx/html"), ("web/default.conf", "/etc/nginx/conf.d/default.conf")))
host("api", "10", 21, "cafeplanalto/api:local")
host("db", "10", 22, "postgres:16-alpine", env={"POSTGRES_USER": "loja", "POSTGRES_PASSWORD": "loja",
     "POSTGRES_DB": "loja"}, binds=files(("lab/store.sql", "/docker-entrypoint-initdb.d/store.sql")))

zdb = dict(DB_SERVER_HOST="172.20.99.12", POSTGRES_USER="zabbix", POSTGRES_PASSWORD="zabbix", POSTGRES_DB="zabbix")
host("zabbix-db", "99", 12, "postgres:16-alpine", env={key: value for key, value in zdb.items() if key != "DB_SERVER_HOST"})
host("zabbix-server", "99", 10, "zabbix/zabbix-server-pgsql:alpine-8.0-latest",
     env=dict(zdb, ZBX_CACHESIZE="64M", ZBX_TIMEOUT="5", ZBX_STARTPINGERS="3"))
host("zabbix-web", "99", 11, "zabbix/zabbix-web-nginx-pgsql:alpine-8.0-latest",
     ports=["127.0.0.1:8081:8080"], env=dict(zdb, ZBX_SERVER_HOST="172.20.99.10", PHP_TZ="America/Sao_Paulo"))
host("prometheus", "99", 20, "prom/prometheus:v3.5.0", ports=["127.0.0.1:9090:9090"],
     binds=files(("obs/prometheus.yml", "/etc/prometheus/prometheus.yml"), ("obs/rules.yml", "/etc/prometheus/rules.yml")),
     cmd="--config.file=/etc/prometheus/prometheus.yml --storage.tsdb.path=/prometheus --storage.tsdb.retention.time=7d")
host("alertmanager", "99", 21, "prom/alertmanager:v0.28.1", ports=["127.0.0.1:9093:9093"],
     binds=files((".runtime/alertmanager.yml", "/etc/alertmanager/alertmanager.yml")),
     cmd="--config.file=/etc/alertmanager/alertmanager.yml --storage.path=/alertmanager")
host("grafana", "99", 22, "grafana/grafana:12.1.0", ports=["127.0.0.1:3000:3000"],
     binds=files(("obs/grafana/provisioning", "/etc/grafana/provisioning"), ("obs/grafana/dashboards", "/var/lib/grafana/dashboards")),
     env={"GF_AUTH_ANONYMOUS_ENABLED": "true", "GF_AUTH_ANONYMOUS_ORG_ROLE": "Viewer"})
host("loki", "99", 23, "grafana/loki:3.5.3", binds=files(("obs/loki.yml", "/etc/loki/config.yaml")),
     cmd="-config.file=/etc/loki/config.yaml")
host("alloy", "99", 24, "grafana/alloy:v1.10.0",
     binds=files(("obs/config.alloy", "/etc/alloy/config.alloy")) + ["/var/run/docker.sock:/var/run/docker.sock:ro"],
     cmd="run /etc/alloy/config.alloy --storage.path=/tmp/alloy")
host("cadvisor", "99", 25, "gcr.io/cadvisor/cadvisor:v0.52.1",
     binds=["/:/rootfs:ro", "/var/run:/var/run:ro", "/sys:/sys:ro", "/var/lib/docker:/var/lib/docker:ro"],
     cmd="--docker_only=true --housekeeping_interval=15s")
host("cliente-carga", "20", 20, "cafeplanalto/client:local", dns={"servers": ["172.20.10.10"]})
host("sonda", "20", 30, "prom/blackbox-exporter:v0.27.0",
     binds=files(("obs/blackbox.yml", "/etc/blackbox_exporter/config.yml")),
     cmd="--config.file=/etc/blackbox_exporter/config.yml", dns={"servers": ["172.20.10.10"]})

if __name__ == "__main__":
    output = ROOT / ".runtime"
    output.mkdir(exist_ok=True)
    (output / "routes.json").write_text(json.dumps(inventory, indent=2))
    topology = json.dumps({
        "name": "cafeplanalto", "mgmt": {"network": "cp-mgmt", "ipv4-subnet": "172.30.0.0/24"},
        "topology": {"nodes": nodes, "links": links},
    }, indent=2) + "\n"
    (output / "cafeplanalto.clab.yml").write_text(topology.replace("__LAB_ROOT__", str(ROOT)))
    if "--snapshot" in sys.argv:
        (ROOT / "lab/cafeplanalto.clab.yml").write_text(topology.replace("__LAB_ROOT__", ".."))
