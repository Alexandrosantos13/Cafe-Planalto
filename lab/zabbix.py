"""Provision the Zabbix configuration from the network inventory."""
import json
import subprocess
import time
import urllib.error
import urllib.request

from manage import env_file
from topology import ROOT, inventory

URL = "http://127.0.0.1:8081/api_jsonrpc.php"
TOKEN = ""


def api(method, **params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    headers = {"Content-Type": "application/json-rpc"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = urllib.request.Request(URL, body, headers)
    with urllib.request.urlopen(request, timeout=10) as response:
        result = json.load(response)
    if "error" in result:
        raise RuntimeError(f"{method}: {result['error']}")
    return result["result"]


def ensure(resource, field, value, key, **config):
    found = api(resource + ".get", filter={field: [value]})
    params = {field: value, **config}
    if found:
        api(resource + ".update", **{key: found[0][key]}, **params)
        return found[0][key]
    return api(resource + ".create", **params)[key + "s"][0]


def item(owner, key, label, kind=3, value_type=3, interface=None, **extra):
    found = api("item.get", hostids=[owner], filter={"key_": [key]})
    if found:
        return found[0]["itemid"]
    config = dict(hostid=owner, key_=key, name=label, type=kind, value_type=value_type, delay="15s", **extra)
    if interface:
        config["interfaceid"] = interface
    return api("item.create", **config)["itemids"][0]


def trigger(label, expression, priority, *dependencies):
    found = api("trigger.get", filter={"description": [label]})
    options = dict(description=label, expression=expression, priority=priority,
                   dependencies=[{"triggerid": value} for value in dependencies])
    if found:
        api("trigger.update", triggerid=found[0]["triggerid"], **options)
        return found[0]["triggerid"]
    return api("trigger.create", **options)["triggerids"][0]


def template(name):
    found = api("template.get", filter={"host": [name]})
    if not found:
        raise RuntimeError(f"Template oficial ausente: {name}")
    return {"templateid": found[0]["templateid"]}


def router(hostid, interfaceid):
    if api("discoveryrule.get", hostids=[hostid], filter={"key_": ["cp.if.discovery"]}):
        return
    ruleid, = api("discoveryrule.create", hostid=hostid, interfaceid=interfaceid, type=20,
                  name="Descoberta SNMP das interfaces", key_="cp.if.discovery", delay="30s",
                  snmp_oid="discovery[{#IFNAME},1.3.6.1.2.1.31.1.1.1.1]")["itemids"]
    prototypes = (
        ("in", "Entrada", "1.3.6.1.2.1.31.1.1.1.6", 0, "bps", True),
        ("out", "Saída", "1.3.6.1.2.1.31.1.1.1.10", 0, "bps", True),
        ("in.errors", "Erros Rx", "1.3.6.1.2.1.2.2.1.14", 0, "pps", True),
        ("out.errors", "Erros Tx", "1.3.6.1.2.1.2.2.1.20", 0, "pps", True),
        ("state", "Estado operacional", "1.3.6.1.2.1.2.2.1.8", 3, "", False),
    )
    for key, label, oid, value_type, units, delta in prototypes:
        preprocessing = [{"type": 10, "params": "", "error_handler": 0, "error_handler_params": ""}] if delta else []
        if units == "bps":
            preprocessing.append({"type": 1, "params": "8", "error_handler": 0, "error_handler_params": ""})
        api("itemprototype.create", ruleid=ruleid, hostid=hostid, interfaceid=interfaceid, type=20,
            value_type=value_type, delay="15s", name=f"{{#IFNAME}}: {label}", key_=f"cp.if.{key}[{{#SNMPINDEX}}]",
            snmp_oid=oid + ".{#SNMPINDEX}", units=units, preprocessing=preprocessing)


def main():
    global TOKEN
    for attempt in range(60):
        try:
            TOKEN = api("user.login", username="Admin", password="zabbix")
            break
        except (OSError, RuntimeError):
            if attempt == 59:
                raise
            time.sleep(5)

    found = api("hostgroup.get", filter={"name": ["Café Planalto"]})
    group = found[0]["groupid"] if found else api("hostgroup.create", name="Café Planalto")["groupids"][0]
    source = json.loads((ROOT / "obs/zabbix-template.json").read_text())
    api("configuration.import", format="json", source=json.dumps(source),
        rules={name: {"createMissing": True, "updateExisting": True} for name in ("template_groups", "templates", "items")})
    probes = template("Cafe Planalto ICMP")
    hosts = {}
    for name in inventory:
        address = next(iter(inventory[name]["addresses"].values())).split("/")[0]
        if name == "r-matriz":
            address = "172.20.99.1"
        is_router = name.startswith("r-")
        has_agent = name in {"dns", "web", "api", "db"}
        iface = dict(type=2 if is_router else 1, main=1, useip=1, ip=address, dns="",
                     port="161" if is_router else "10050")
        if is_router:
            iface["details"] = {"version": 2, "bulk": 1, "community": "cafeplanalto"}
        templates = [probes]
        macros = []
        if has_agent:
            templates.append(template("Linux by Zabbix agent"))
        if name == "web":
            templates.append(template("Nginx by Zabbix agent"))
            macros = [{"macro": "{$NGINX.STUB_STATUS.PATH}", "value": "stub_status"}]
        if name == "db":
            templates.append(template("PostgreSQL by Zabbix agent 2"))
            macros = [{"macro": "{$PG.CONNSTRING}", "value": "tcp://127.0.0.1:5432"},
                      {"macro": "{$PG.USER}", "value": "loja"}, {"macro": "{$PG.PASSWORD}", "value": "loja", "type": 1},
                      {"macro": "{$PG.DATABASE}", "value": "loja"}]
        existing = api("host.get", filter={"host": [name]}, selectInterfaces="extend")
        if existing:
            hosts[name] = existing[0]["hostid"]
        else:
            hosts[name], = api("host.create", host=name, interfaces=[iface], groups=[{"groupid": group}],
                               templates=templates, macros=macros)["hostids"]
        if is_router:
            interfaceid = api("hostinterface.get", hostids=[hosts[name]], filter={"type": 2})[0]["interfaceid"]
            router(hosts[name], interfaceid)

    matrix_interface = api("hostinterface.get", hostids=[hosts["r-matriz"]], filter={"type": 2})[0]["interfaceid"]
    # eth1 is the first data-plane link on this router, but its kernel index can
    # vary. Read the IF-MIB index when possible before provisioning the map.
    index = int(subprocess.check_output(["docker", "exec", "clab-cafeplanalto-r-matriz",
                                         "cat", "/sys/class/net/eth1/ifindex"], text=True))
    for key, label, oid, prep in (
        ("cp.wan.state", "Estado WAN (IF-MIB)", "1.3.6.1.2.1.2.2.1.8", []),
        ("cp.wan.rx", "WAN entrada", "1.3.6.1.2.1.31.1.1.1.6", [10, 1]),
        ("cp.wan.tx", "WAN saída", "1.3.6.1.2.1.31.1.1.1.10", [10, 1]),
    ):
        item(hosts["r-matriz"], key, label, 20, 0 if prep else 3, matrix_interface,
                          snmp_oid=f"{oid}.{index}", units="bps" if prep else "",
                          preprocessing=[dict(type=t, params="8" if t == 1 else "", error_handler=0,
                                              error_handler_params="") for t in prep])
    for address in ("10.0.0.1", "10.0.0.2"):
        for key, name, value_type in (("icmpping", "Resposta", 3), ("icmppingloss", "Perda", 0),
                                       ("icmppingsec", "Latência", 0)):
            item(hosts["r-matriz"], f"{key}[{address}]", f"WAN {address}: {name}", value_type=value_type)
    wan = trigger("Enlace WAN fora", "last(/r-matriz/cp.wan.state)<>1", 5)
    item(hosts["r-filial"], "icmpping[172.20.20.1]", "Acesso à LAN da filial")
    branch = trigger("Filial inacessível", "max(/r-filial/icmpping[172.20.20.1],#2)=0", 4, wan)
    for name in hosts.keys() - {"r-filial"}:
        deps = (wan, branch) if name in {"cliente-carga", "sonda"} else ()
        trigger(f"Host indisponível: {name}", f"max(/{name}/icmpping,#2)=0", 4, *deps)

    item(hosts["dns"], "net.dns[172.20.10.10,loja.cafeplanalto.lab,A]", "Resolução da loja", 0,
         interface=api("hostinterface.get", hostids=[hosts["dns"]])[0]["interfaceid"])
    trigger("DNS da loja fora", "last(/dns/net.dns[172.20.10.10,loja.cafeplanalto.lab,A])=0", 4)
    item(hosts["db"], "net.tcp.service[tcp,172.20.10.22,5432]", "Porta do PostgreSQL")
    trigger("PostgreSQL indisponível", "max(/db/net.tcp.service[tcp,172.20.10.22,5432],#2)=0", 4)
    item(hosts["api"], "net.tcp.service[tcp,172.20.10.21,8000]", "Porta da API")
    trigger("API indisponível", "max(/api/net.tcp.service[tcp,172.20.10.21,8000],#2)=0", 4)
    for name in ("dns", "web", "api", "db"):
        trigger(f"CPU alta: {name}", f"avg(/{name}/system.cpu.util[,idle],2m)<15", 2)
    scenario = "Loja Café Planalto"
    if not api("httptest.get", hostids=[hosts["web"]], filter={"name": [scenario]}):
        api("httptest.create", hostid=hosts["web"], name=scenario, delay="15s", steps=[
            {"name": "Catálogo", "url": "http://172.20.10.20/produtos", "no": 1,
             "required": "Planalto", "status_codes": "200"},
            {"name": "Pedido", "url": "http://172.20.10.20/pedidos", "no": 2,
             "headers": [{"name": "Content-Type", "value": "application/json"}],
             "posts": '{"itens":[{"produto_id":1,"quantidade":1}]}', "required": '"id"', "status_codes": "201"},
        ])
    trigger("Loja fora", f"last(/web/web.test.fail[{scenario}])>0", 4)
    trigger("Loja lenta", f"avg(/web/web.test.time[{scenario},Catálogo,resp],30s)>0.3", 2)

    provision_views(hosts, wan)
    provision_notifications(group)
    (ROOT / ".runtime" / "zabbix-export.json").write_text(api("configuration.export", format="json", options={
        "templates": [probes["templateid"]], "hosts": list(hosts.values()),
        "maps": [api("map.get", filter={"name": ["Topologia Café Planalto"]})[0]["sysmapid"]],
    }))
    print("Zabbix provisionado. Exportação em .runtime/zabbix-export.json")


def provision_views(hosts, wan):
    images = api("image.get", filter={"imagetype": 1}, sortfield="name")
    if not images:
        raise RuntimeError("O Zabbix não possui ícones de mapa.")
    icon = next((image["imageid"] for image in images if image["name"] == "Server_(48)"), images[0]["imageid"])
    coords = {
        "r-matriz": (300, 70), "r-filial": (860, 70),
        "LAN Serviços": (170, 200), "LAN Gerência": (435, 200), "LAN Filial": (860, 200),
        "dns": (30, 325), "web": (125, 325), "api": (220, 325), "db": (315, 325),
        "zabbix-server": (390, 310), "zabbix-web": (525, 310), "zabbix-db": (660, 310),
        "prometheus": (390, 410), "alertmanager": (525, 410), "grafana": (660, 410),
        "loki": (390, 510), "alloy": (525, 510), "cadvisor": (660, 510),
        "cliente-carga": (805, 325), "sonda": (990, 325),
    }
    ids = {name: str(index) for index, name in enumerate(coords, 1)}
    elements = [dict(selementid=ids[name], elements=[{"hostid": hosts[name]}] if name in hosts else [],
                     elementtype=0 if name in hosts else 4, iconid_off=icon, label=name, x=x, y=y)
                for name, (x, y) in coords.items()]
    links = [dict(selementid1=ids["r-matriz"], selementid2=ids["r-filial"],
                  label="WAN · Rx {?last(/r-matriz/cp.wan.rx)} · Tx {?last(/r-matriz/cp.wan.tx)}",
                  indicator_type=1,
                  linktriggers=[{"triggerid": wan, "drawtype": 2, "color": "B73535"}])]
    segments = (
        ("r-matriz", "LAN Serviços", ("dns", "web", "api", "db")),
        ("r-matriz", "LAN Gerência", ("zabbix-server", "zabbix-web", "zabbix-db", "prometheus", "alertmanager",
                                      "grafana", "loki", "alloy", "cadvisor")),
        ("r-filial", "LAN Filial", ("sonda", "cliente-carga")),
    )
    for router_name, segment, members in segments:
        links.append(dict(selementid1=ids[router_name], selementid2=ids[segment]))
        links.extend(dict(selementid1=ids[segment], selementid2=ids[name]) for name in members)
    mapid = ensure("map", "name", "Topologia Café Planalto", "sysmapid", width=1130, height=615,
                   label_type=0, selements=elements, links=links)
    fields = [{"type": 8, "name": "sysmapid.0", "value": mapid},
              {"type": 0, "name": "rf_rate", "value": 30},
              {"type": 1, "name": "reference", "value": "CPMAP"}]
    widgets = [
        dict(type="map", name="Topologia da rede", x=0, y=0, width=72, height=9, fields=fields),
        dict(type="problems", name="Problemas ativos", x=0, y=9, width=72, height=4, fields=[]),
    ]
    ensure("dashboard", "name", "Infraestrutura Café Planalto", "dashboardid", pages=[{"name": "Operação", "widgets": widgets}])


def provision_notifications(group):
    settings = env_file()
    token, chat = settings.get("TELEGRAM_BOT_TOKEN"), settings.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("Telegram pendente: preencha .env para ativar as notificações reais.")
        return
    media = api("mediatype.get", filter={"name": ["Telegram"]}, output=["mediatypeid", "parameters"])
    if not media:
        raise RuntimeError("Tipo oficial de mídia Telegram ausente.")
    params = media[0]["parameters"]
    for param in params:
        if param["name"] == "api_token":
            param["value"] = token
    mediatypeid = media[0]["mediatypeid"]
    api("mediatype.update", mediatypeid=mediatypeid, status=0, parameters=params)
    userid = api("user.get", filter={"username": ["Admin"]})[0]["userid"]
    api("user.update", userid=userid, medias=[{"mediatypeid": mediatypeid, "sendto": [chat],
                                             "active": 0, "severity": 63, "period": "1-7,00:00-24:00"}])
    operation = {"operationtype": 0, "opmessage": {"mediatypeid": mediatypeid, "default_msg": 1},
                 "opmessage_usr": [{"userid": userid}]}
    name = "Telegram Café Planalto"
    params = dict(name=name, status=0, operations=[operation], recovery_operations=[operation],
                  filter={"evaltype": 0, "conditions": [{"conditiontype": 0, "operator": 0, "value": group}]})
    existing = api("action.get", filter={"name": [name]})
    if existing:
        api("action.update", actionid=existing[0]["actionid"], **params)
    else:
        api("action.create", eventsource=0, **params)


if __name__ == "__main__":
    main()
