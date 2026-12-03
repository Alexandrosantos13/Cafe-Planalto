.PHONY: up down zabbix agents telegram
up:
	sudo python3 lab/manage.py up
down:
	sudo python3 lab/manage.py down
zabbix:
	sudo python3 lab/zabbix.py
agents:
	sudo python3 lab/manage.py agents
telegram:
	sudo python3 lab/manage.py telegram
