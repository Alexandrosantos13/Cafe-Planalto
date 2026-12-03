import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

from topology import BRIDGES, ROOT, inventory

PREFIX = "clab-cafeplanalto-"
RUNTIME = ROOT / ".runtime"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def sidecar(host, role, image, *options, command=()):
    name = f"{PREFIX}{host}-{role}"
    subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    run("docker", "run", "-d", "--name", name, "--network", f"container:{PREFIX}{host}", *options, image, *command)


def env_file():
    settings = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                settings[key.strip()] = value.strip()
    return settings


CONFIG = RUNTIME / "alertmanager.yml"
TOKEN_PATH = "/tmp/cafeplanalto-token"


def alert_config(chat=None, token_path=TOKEN_PATH):
    receiver = {"name": "laboratorio"}
    if chat:
        receiver["telegram_configs"] = [{
            "bot_token_file": token_path, "chat_id": int(chat), "send_resolved": True,
        }]
    return json.dumps({
        "route": {"receiver": "laboratorio", "group_by": ["alertname", "severity"],
                  "group_wait": "10s", "group_interval": "1m", "repeat_interval": "1h"},
        "receivers": [receiver],
    }, indent=2)


def alerts(settings):
    token = settings.get("TELEGRAM_BOT_TOKEN")
    chat = settings.get("TELEGRAM_CHAT_ID")
    configured = bool(token and chat)
    config = alert_config(chat if configured else None)
    if configured:
        RUNTIME.chmod(0o700)
        token_file = RUNTIME / "telegram.token"
        token_file.write_text(token)
        token_file.chmod(0o444)
    CONFIG.write_text(config)
    return configured


def reload_alertmanager():
    request = Request("http://127.0.0.1:9093/-/reload", method="POST")
    with urlopen(request, timeout=10) as response:
        response.read()


def telegram():
    settings = env_file()
    token = settings.get("TELEGRAM_BOT_TOKEN")
    chat = settings.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise SystemExit("Preencha TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env.")
    int(chat)
    previous = CONFIG.read_text()
    container = PREFIX + "alertmanager"
    token_path = run(
        "docker", "exec", "-i", container, "/bin/sh", "-ec",
        'umask 077; file=$(mktemp /tmp/cafeplanalto-telegram.XXXXXX); cat > "$file"; printf "%s" "$file"',
        input=token, capture_output=True,
    ).stdout
    try:
        # Preserve the inode behind the existing single-file Docker mount.
        CONFIG.write_text(alert_config(chat, token_path))
        run("docker", "exec", container, "/bin/amtool", "check-config",
            "/etc/alertmanager/alertmanager.yml")
        reload_alertmanager()
    except Exception:
        CONFIG.write_text(previous)
        raise
    print("Telegram configurado no Alertmanager. Valide com um alerta do Prometheus.")


def up():
    run("docker", "info", stdout=subprocess.DEVNULL)
    settings = env_file()
    RUNTIME.mkdir(exist_ok=True)
    notification = alerts(settings)
    for image, path, dockerfile in (("api", "app", "Dockerfile"), ("router", "lab", "Router.Dockerfile"),
                                    ("client", "lab", "Client.Dockerfile")):
        run("docker", "build", "-t", f"cafeplanalto/{image}:local", "-f", f"{path}/{dockerfile}", path)
    run("python3", "lab/topology.py")
    topology = RUNTIME / "cafeplanalto.clab.yml"
    if notification:
        data = json.loads(topology.read_text())
        data["topology"]["nodes"]["alertmanager"]["binds"].append(
            f"{RUNTIME}/telegram.token:/tmp/cafeplanalto-token:ro")
        topology.write_text(json.dumps(data, indent=2))
    for bridge in BRIDGES.values():
        if not Path("/sys/class/net", bridge).exists():
            run("ip", "link", "add", bridge, "type", "bridge")
        run("ip", "link", "set", bridge, "up")
    run("containerlab", "deploy", "-t", str(topology), "--reconfigure")
    for name, config in inventory.items():
        pid = run("docker", "inspect", "-f", "{{.State.Pid}}", PREFIX + name, capture_output=True).stdout.strip()
        for iface, address in config["addresses"].items():
            run("nsenter", "-t", pid, "-n", "ip", "addr", "replace", address, "dev", iface)
            run("nsenter", "-t", pid, "-n", "ip", "link", "set", iface, "up")
        for subnet, gateway in config["routes"].items():
            run("nsenter", "-t", pid, "-n", "ip", "route", "replace", subnet, "via", gateway)
    for host in inventory:
        sidecar(host, "node", "prom/node-exporter:v1.9.1",
                command=("--collector.disable-defaults", "--collector.cpu", "--collector.meminfo",
                         "--collector.netdev", "--collector.loadavg", "--collector.uname"))
    agents()
    sidecar("db", "exporter", "quay.io/prometheuscommunity/postgres-exporter:v0.17.1",
            "-e", "DATA_SOURCE_NAME=postgresql://loja:loja@localhost:5432/loja?sslmode=disable")
    sidecar("web", "exporter", "nginx/nginx-prometheus-exporter:1.4.2",
            command=("--nginx.scrape-uri=http://127.0.0.1/stub_status",))
    run("python3", "lab/zabbix.py")


def agents():
    for host in ("dns", "web", "api", "db"):
        options = ["--pid", f"container:{PREFIX}{host}", "-e", f"ZBX_HOSTNAME={host}",
                   "-e", "ZBX_SERVER_HOST=172.20.99.10", "-e", "ZBX_ACTIVE_ALLOW=false"]
        sidecar(host, "agent", "zabbix/zabbix-agent2:alpine-8.0-latest", *options)


def down():
    entries = run("docker", "ps", "-a", "--format", "{{.Names}}", capture_output=True).stdout.splitlines()
    for name in entries:
        if name.startswith(PREFIX) and name.endswith(("-node", "-agent", "-exporter")):
            run("docker", "rm", "-f", name)
    run("containerlab", "destroy", "-t", str(RUNTIME / "cafeplanalto.clab.yml"), "--cleanup")
    for bridge in BRIDGES.values():
        if Path("/sys/class/net", bridge).exists():
            run("ip", "link", "delete", bridge)


if __name__ == "__main__":
    os.chdir(ROOT)
    {"up": up, "down": down, "agents": agents, "telegram": telegram}[sys.argv[1]]()
