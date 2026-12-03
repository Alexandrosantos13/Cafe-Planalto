FROM alpine:3.22
RUN apk add --no-cache iproute2 net-snmp net-snmp-tools iputils traceroute
COPY snmpd.conf /etc/snmp/snmpd.conf
CMD ["snmpd","-f","-Lo"]
