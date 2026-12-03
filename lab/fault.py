"""Inject or recover one scenario in the locally named Café Planalto lab."""
import argparse
import subprocess

from topology import inventory

PREFIX = "clab-cafeplanalto-"


def execute(node, *args):
    subprocess.run(["docker", "exec", PREFIX + node, *args], check=True)


def chaos(field, value):
    relative = "/admin/caos"
    code = ("import urllib.request as u; "
            f"r=u.Request('http://127.0.0.1:8000{relative}', b'{{\"{field}\":{value}}}', "
            "{'Content-Type':'application/json'}); print(u.urlopen(r, timeout=5).read().decode())")
    execute("api", "python", "-c", code)


def operate(scenario, recover):
    match scenario:
        case "wan":
            execute("r-filial", "ip", "link", "set", "eth1", "up" if recover else "down")
            if recover:
                for subnet, gateway in inventory["r-filial"]["routes"].items():
                    execute("r-filial", "ip", "route", "replace", subnet, "via", gateway, "dev", "eth1")
        case "rota":
            if recover:
                execute("r-matriz", "ip", "route", "replace", "172.20.20.0/24", "via", "10.0.0.2")
            else:
                execute("r-matriz", "ip", "route", "del", "172.20.20.0/24")
        case "wan-lenta":
            if recover:
                execute("r-filial", "tc", "qdisc", "del", "dev", "eth1", "root")
            else:
                execute("r-filial", "tc", "qdisc", "replace", "dev", "eth1", "root",
                        "netem", "delay", "300ms", "loss", "5%")
        case "banco" | "dns":
            # A pausa preserva a interface do Containerlab, permitindo recuperar
            # a falha pelo comando inverso sem recriar o enlace.
            subprocess.run(["docker", "unpause" if recover else "pause",
                            PREFIX + ("db" if scenario == "banco" else "dns")], check=True)
        case "api-lenta":
            chaos("latencia_ms", 0 if recover else 800)
        case "api-erros":
            chaos("taxa_erro", 0 if recover else 0.2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["wan", "rota", "wan-lenta", "banco", "api-lenta", "api-erros", "dns"])
    parser.add_argument("operation", choices=["injetar", "recuperar"])
    args = parser.parse_args()
    operate(args.scenario, args.operation == "recuperar")
