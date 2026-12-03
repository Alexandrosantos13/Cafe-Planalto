# Café Planalto

Loja virtual e laboratório de monitoramento para Projeto e Administração de Redes. A filial acessa a matriz pela WAN. As duas plataformas observam o mesmo ambiente.

## Subir o laboratório

Em uma VM Linux com Docker Engine, Containerlab, Python 3.10+, iproute2, nsenter, GNU Make e sudo, reserve 4 vCPUs, 8 GB de RAM e 40 GB de disco. O usuário precisa conseguir executar Docker e Containerlab como root. A primeira execução baixa imagens e dependências. O kernel da VM deve oferecer bridges, veth, namespaces de rede e `sch_netem`. Use um Docker local com driver de logs `json-file` ou `local`.

Opcionalmente, antes de subir, copie `.env.example` para `.env` e preencha bot e chat reais do Telegram. A dupla deve abrir uma conversa com o bot ou adicioná-lo ao grupo. O arquivo fica fora do versionamento. Em um laboratório já rodando, aplique o mesmo arquivo com `make telegram` para o Alertmanager e `make zabbix` para o Zabbix. Sem esses dados, os alertas aparecem nas ferramentas, e o envio externo fica pendente.

```sh
cd cafe-planalto
make up
```

O comando constrói as imagens locais, gera a topologia, cria as bridges, implanta o laboratório, aplica as rotas versionadas, inicia os agentes e exporters e provisiona o Zabbix pela API. Execute `make down` para remover o laboratório. A reconstrução é voltada a ensaios descartáveis e pode substituir contêineres e dados. As senhas são de demonstração e as interfaces publicadas chegam apenas ao loopback da VM. Se usar uma VM remota, abra as portas por encaminhamento local do SSH.

| Interface | Endereço na VM |
|---|---|
| Loja para navegar no browser | http://127.0.0.1:8080 |
| Zabbix | http://127.0.0.1:8081 — `Admin` / `zabbix` |
| Grafana | http://127.0.0.1:3000 — acesso de leitura, pasta Café Planalto |
| Prometheus | http://127.0.0.1:9090 — Status / Targets |
| Alertmanager | http://127.0.0.1:9093 |

Na filial use o endereço interno, pela WAN:

```sh
sudo docker exec clab-cafeplanalto-cliente-carga dig @172.20.10.10 loja.cafeplanalto.lab
sudo docker exec clab-cafeplanalto-cliente-carga traceroute -n 172.20.10.20
sudo docker exec clab-cafeplanalto-cliente-carga curl -fsS http://loja.cafeplanalto.lab/health
sudo docker exec clab-cafeplanalto-cliente-carga curl -fsS http://loja.cafeplanalto.lab/produtos
```

Confira os saltos em `172.20.20.1` e no roteador da matriz, tipicamente `10.0.0.1`. O acesso pelo loopback serve ao navegador da VM. Provas de WAN, DNS e disponibilidade externa vêm da filial. DNS, sondas, scrapes, fping, SNMP e cenário web apontam para a rede de dados.

## Usar a loja

Escolha os cafés, ajuste as quantidades no pedido e confirme. O Nginx serve a interface e encaminha catálogo e pedidos para Flask. A API consulta preços no PostgreSQL e grava pedido e itens em uma transação. A interface mostra o número do pedido após a confirmação. Cada compra gera contadores de pedidos e valor e gera log. Os pedidos da carga contam no faturamento simulado.

| Método e rota da API | Uso |
|---|---|
| GET /produtos | Lista produtos |
| POST /pedidos | Recebe `{"itens":[{"produto_id":1,"quantidade":1}]}` |
| GET /health | Faz uma consulta simples ao PostgreSQL |
| GET /metrics | Expõe as métricas para Prometheus |
| POST /admin/caos | Ajusta `latencia_ms` ou `taxa_erro`; restaure para 0 após o ensaio |

Métricas e controle de falhas ficam na API, acessível pela rede interna. O cliente da filial tenta cerca de 10 requisições por segundo, com 25% de pedidos. Quando a rede falha, o limite de 40 solicitações pendentes evita uma fila ilimitada.

## Ensaio e arguição

Aguarde o preenchimento dos painéis e confirme o estado inicial saudável. Use o horário UTC do alerta para cruzar métricas e logs. O painel RED oferece um link para preservar o intervalo no painel de logs. Para recuperar, aplique o comando inverso indicado pelo script.

```sh
sudo python3 lab/fault.py wan injetar
sudo python3 lab/fault.py wan recuperar
```

Os cenários são `wan`, `rota`, `wan-lenta`, `banco`, `api-lenta`, `api-erros` e `dns`. O script pausa o banco e o DNS durante os ensaios para manter os enlaces e possibilitar recuperação imediata. Para reproduzir literalmente `docker stop` do catálogo, suba novamente o contêiner com `docker start` e confira as interfaces. Se o Docker recriar o namespace e o enlace desaparecer, a recuperação do laboratório é `make down` seguido de `make up`.

Os alertas do Prometheus exigem 20 s de persistência mais o intervalo de avaliação e o agrupamento do Alertmanager. Para a apresentação use as séries de 1–2 min e deixe os SLOs de 24 h como contexto. Confirme em ambas as ferramentas a detecção e a recuperação, e no Telegram o disparo e a resolução. O procedimento e os sinais esperados estão no relatório.

## Arquivos

| Caminho | Conteúdo |
|---|---|
| `lab/topology.py` | Inventário de rede, com a topologia versionada em `lab/cafeplanalto.clab.yml`. Gera `.runtime/cafeplanalto.clab.yml` e `routes.json`. |
| `app/`, `web/` | API, dependências, interface e Nginx |
| `lab/store.sql`, `lab/load.py` | Banco da loja e gerador de carga |
| `lab/zabbix.py`, `obs/zabbix-template.json` | Configuração via API e template ICMP versionado |
| `obs/` | Prometheus, regras, Blackbox, Loki, Alloy e dashboards JSON |
| `docs/Relatorio-Cafe-Planalto.pdf` | Relatório técnico |
| `docs/relatorio.md` | Fonte editável do relatório |

A exportação da instância Zabbix fica em `.runtime/zabbix-export.json` após a implantação. Para a entrega, confira a exportação e versione a cópia revisada em `obs/`. O projeto usa o [Zabbix 8.0 LTS](https://www.zabbix.com/life_cycle_and_release_policy), [Containerlab](https://containerlab.dev/manual/kinds/bridge/) e [Grafana Alloy](https://grafana.com/docs/alloy/latest/monitor/monitor-docker-containers/).
