# Café Planalto
## Monitoramento e observabilidade de uma loja distribuída

**Projeto e Administração de Redes**
**Bacharelado em Sistemas de Informação · IFBA · Vitória da Conquista**

Dupla: Alexandro Costa Santos, Nickolas Gabriel Aquino Miranda

**Resumo**
O laboratório representa uma torrefação com uma matriz que hospeda a loja e uma filial que compra pela WAN. A arquitetura permite distinguir indisponibilidade da rede, falhas de dependências e degradação da API. A dupla observa o mesmo ambiente com Zabbix e Prometheus + Grafana.

**Escopo**
A loja possui catálogo, carrinho e confirmação de pedidos. A rede virtual tem duas unidades, três LANs e roteamento estático. As configurações, dashboards e regras acompanham o código do laboratório.

**Estado deste relatório**
Na VM Ubuntu 24.04, a filial acessou /health pelo DNS interno e recebeu status ok. O Zabbix registrou a recuperação dos agentes de DNS, web, API e banco após a correção da configuração. O Grafana exibiu métricas de pedidos e faturamento, e o Loki mostrou respostas HTTP 200 e 201 da API. O Telegram recebeu o teste manual e o alerta automático de lentidão do Zabbix, incluindo a recuperação. Os sete cenários foram executados e registrados. As notificações automáticas de abertura e recuperação chegaram ao Telegram pelo Zabbix e pelo Alertmanager. Preencher os nomes antes da entrega.
===

# Arquitetura e topologia

O enlace WAN é o único caminho de dados entre as unidades. O gerador e as sondas ficam na filial. O acesso pelo navegador na VM serve à demonstração da loja. As medições internas usam os IPs das LANs e da WAN.

[DIAGRAMA]

**Separação das redes**
A LAN Serviços hospeda DNS, proxy, API e banco. A LAN Gerência hospeda a pilha de monitoramento. A LAN Filial contém o cliente de carga e a sonda. A rede 172.30.0.0/24, em eth0, é utilizada para administração e saída para serviços externos.

**Decisões de projeto**
Containerlab descreve os nós e veths. Três bridges representam os switches e dois contêineres Linux roteiam IPv4. Os comandos de implantação configuram as interfaces a partir do inventário versionado. CoreDNS publica a zona cafeplanalto.lab. A coleta e as sondas usam a rede de dados para que a queda da WAN seja detectável.
===

# Endereçamento e rotas

|Segmento|Rede|Principais endereços|
|WAN|10.0.0.0/30|matriz .1, filial .2|
|Serviços|172.20.10.0/24|gateway .1, DNS .10, web .20, API .21, banco .22|
|Gerência|172.20.99.0/24|gateway .1, Zabbix server .10, web .11, banco .12|
|Gerência|172.20.99.0/24|Prometheus .20, Alertmanager .21, Grafana .22, Loki .23, Alloy .24, cAdvisor .25|
|Filial|172.20.20.0/24|gateway .1, cliente .20, sonda .30|
|Fora de banda|172.30.0.0/24|eth0, alocação automática|

|Origem|Destino|Próximo salto|
|r-matriz|172.20.20.0/24|10.0.0.2|
|r-filial|172.20.10.0/24|10.0.0.1|
|r-filial|172.20.99.0/24|10.0.0.1|
|Hosts de cada LAN|172.20.0.0/16|Gateway .1 da própria LAN|
|Hosts de cada LAN|10.0.0.0/30|Gateway .1 da própria LAN|

A rede diretamente conectada prevalece pelo prefixo mais específico.

**Verificações da rede**
Na filial, consultar a zona e executar traceroute até 172.20.10.20. Espera-se que o primeiro salto seja r-filial e o segundo r-matriz. Validar o HTTP por loja.cafeplanalto.lab e a perda de acesso quando o enlace cai.
===

# Loja e instrumentação

**Fluxo de pedido**
O Nginx serve a página e encaminha consultas e pedidos para Flask. O preço vem do PostgreSQL. A API persiste a compra e seus itens na mesma transação e retorna o identificador do pedido. A filial gera aproximadamente dez requisições por segundo, misturando consultas e pedidos.

**Métricas, logs e diagnósticos**
O contador http_requests_total agrega por rota, método e status. O histograma http_request_duration_seconds registra a distribuição por rota. Os contadores de negócio registram pedidos confirmados e reais simulados. O gauge do pool conta conexões que estão em uso. Rotas sem correspondência são agrupadas e identificadores de pedido ficam fora dos labels.

Logs JSON registram horário UTC, nível, rota, status e duração. Alloy lê os logs do Docker e envia ao Loki. O painel RED encaminha para o painel de logs no mesmo intervalo. Os traces com OpenTelemetry são opcionais no enunciado e não foram implementados.

**Teste de saúde e falhas**
O /health consulta o banco. O /admin/caos permite introduzir atraso e erros nas rotas da loja. O Nginx publica para a interface apenas catálogo, pedidos e saúde. O controle de caos e as métricas permanecem no endereço interno da API.

**Dashboards**
USE acompanha utilização, saturação e erros. RED mostra taxa, erros e duração. Negócio acompanha pedidos por minuto e faturamento simulado. A matriz recebe métricas da API e também o resultado das sondas HTTP, DNS e ICMP originadas na filial.
===

# SLOs e alertas

A janela de 24 horas é compatível com a retenção local e permite acompanhar a tendência durante os ensaios. Amostras são produzidas a cada 10 s. A janela reflete as amostras disponíveis desde a inicialização.

**Disponibilidade da loja pela filial / meta 99,5%**
SLI: proporção das sondas de catálogo que retornam HTTP 200. A perda da comunicação com a sonda conta como falha enquanto o Prometheus estiver coletando resultados de scrape. Em uma janela completa, 0,5% equivale a cerca de 7 min e 12 s. A meta de 99,5% limita a indisponibilidade percebida na filial e permite quantificar o impacto de cada interrupção. A sonda do catálogo percorre DNS, WAN, proxy, API e banco. O sucesso da criação de pedidos também é verificado pelo cenário web no Zabbix.

**Latência da loja pela filial / 95% abaixo de 300 ms**
SLI: proporção das sondas que retornam HTTP 200 em menos de 300 ms. Falhas também consomem este orçamento. O gráfico p95 da API é usado para diagnóstico e mede os tempos registrados dentro do serviço. A medição externa inclui caminho e resolução DNS. A meta de 300 ms deixa margem acima da latência normal observada e evidencia a degradação vista pela filial.

**Orçamento de erro**
Orçamento restante = 1 - (1 - SLI) / (1 - meta). Um valor negativo indica orçamento excedido. O período medido exige o Prometheus em funcionamento. Uma indisponibilidade da própria coleta deve ser registrada no ensaio.

**Notificações**
Zabbix monitora estado da WAN e usa dependências para evitar uma cascata de problemas da filial. Prometheus alerta por sintomas, como loja inacessível ou API com erros. Alertmanager agrupa por alerta e severidade. Ambos podem notificar por Telegram com bot e chat reais.
===

# Ensaios de falhas

**Estado de execução**
Em cada cenário, registrar injeção, detecção, causa e recuperação, com os respectivos horários e capturas.

**1 / WAN fora**
Observado em 30/11/2026: o Zabbix abriu Enlace WAN fora às 16h59min21s (UTC-3) e resolveu às 17h01min36s. O Alertmanager enviou SondaFilialInacessivel e LojaInacessivelPelaFilial. Após a recuperação física, o Zabbix ainda abriu alertas de ICMP da filial. Após repor as rotas, o health e a sonda HTTP voltaram. Às 17h07, o Telegram confirmou a resolução dos alertas da filial no Zabbix e dos dois alertas do Alertmanager.
**2 / Rota estática removida**
Observado em 30/11/2026: Filial inacessível abriu às 17h11 (UTC-3) e resolveu às 17h12min15s, após 1 min e 15 s. O Alertmanager notificou a perda e a recuperação da sonda e do acesso à loja. As capturas não mostram o alerta de enlace físico observado no ensaio 1.
**3 / Atraso e perdas na WAN**
Observado em 30/11/2026, por volta das 17h15-17h18 (UTC-3): a sonda HTTP da filial ficou em cerca de 900 ms, com pico de 1,7 s, e voltou ao patamar anterior. O p95 interno da API permaneceu abaixo de 300 ms e não houve pico de 5xx. No Zabbix, a latência ICMP de r-filial atingiu 300 ms e voltou a cerca de 0,15 ms após o ensaio. A perda ICMP teve dois picos de 33,3%, média de 2,381% na janela exibida e última amostra de 0%. O netem foi configurado para perda aleatória de 5%.
===

# Ensaios da loja e do DNS

**4 / PostgreSQL parado**
Observado em 30/11/2026, entre 16h47 e 16h49 (UTC-3): a pausa do PostgreSQL gerou respostas 503 no Loki, aumento do p95 e falha da sonda da filial. O Zabbix confirmou a indisponibilidade do PostgreSQL às 16h48min11s e a recuperação às 16h49min08s. O Alertmanager enviou BancoIndisponivel e sua resolução. Os alertas da loja e da API foram efeitos da mesma falha.
**5 / API lenta**
Observado em 30/11/2026: Zabbix abriu Loja lenta às 16h04min47s (UTC-3). No Grafana, a sonda da filial chegou a cerca de 800 ms e o p95 do catálogo se aproximou de 1 s. O evento foi resolvido às 16h07min31s, após 2 min e 44 s. No segundo teste, o Telegram recebeu a abertura às 16h11min17s (818 ms) e a recuperação 14 s depois, ambas do Zabbix. Em nova execução, o Alertmanager entregou ApiLenta às 16h17. O Telegram recebeu a resolução do Alertmanager às 16h19 (UTC-3).
**6 / Erros na API**
Observado em 30/11/2026, entre 16h43 e 16h45 (UTC-3): o painel RED exibiu pico de 5xx e retorno a zero. O Loki mostrou erros em produtos e pedidos. O Zabbix enviou eventos intermitentes Loja fora e suas resoluções. O Alertmanager enviou ApiComErros às 16h43. O operador confirmou o recebimento da notificação de resolução no Telegram.
**7 / DNS fora**
Observado em 30/11/2026: o Zabbix abriu DNS da loja fora às 16h54min58s (UTC-3) e resolveu às 16h56min26s, após 1 min e 28 s. O Alertmanager enviou a abertura e a resolução de DnsIndisponivel e LojaInacessivelPelaFilial. No Grafana, o tráfego caiu e a sonda HTTP atingiu o limite de 4 s.
===

# Comparação e recomendação

**Modelo de coleta e de dados**
O Zabbix organiza hosts, itens, templates e triggers. O laboratório usa o modo passivo do Agent 2, SNMP, ICMP e cenário web. Agentes ativos são outra opção do produto. Prometheus busca endpoints no modelo pull. Exporters traduzem dados da infraestrutura e séries temporais recebem labels consultáveis em PromQL.

**Rede, aplicação e alertas**
O Zabbix oferece descoberta e mapa de interfaces, severidade e dependência entre falhas. Prometheus e Grafana permitem explorar percentis, tráfego de aplicação, impacto no faturamento e SLOs. O Loki associa erros registrados ao horário da métrica. O Zabbix distinguiu a queda física pela leitura do IF-MIB. O Prometheus mostrou o impacto comum à queda física e à rota removida pela perda da sonda. Para os alertas, o Zabbix usa dependências entre gatilhos. O Alertmanager agrupa notificações por alerta e severidade.

**Operação e recursos**
A curva de aprendizado do Zabbix concentra-se em templates, dependências e macros. Prometheus exige familiaridade com PromQL, labels e histogramas. No Zabbix, o servidor e o PostgreSQL sustentam a coleta e o histórico, enquanto o frontend e os agentes têm funções separadas. Na pilha Prometheus + Grafana, a cardinalidade e a retenção afetam o custo das séries. A retenção e o volume de logs afetam o Loki. A comparação de recursos é qualitativa. O painel USE mostrou CPU e memória por contêiner, e os ensaios não registraram totais de CPU, memória e disco por pilha.

**Recomendação à Café Planalto**
Usar Zabbix para rede e infraestrutura e Prometheus + Grafana + Loki para saúde percebida pelo usuário, desempenho e investigação da loja. Transformar a disponibilidade da filial em sinal primário de atendimento e cruzá-la com o estado do enlace, DNS e banco antes de atribuir a causa. Revisar limiares depois dos ensaios.

**Referências**
Enunciado do trabalho, páginas 4-15. Documentação oficial do Containerlab, Zabbix 8.0, Grafana Alloy, Prometheus e Alertmanager. Links operacionais no README do repositório.
