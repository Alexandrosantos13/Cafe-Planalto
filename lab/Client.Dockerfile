FROM python:3.12-alpine
RUN apk add --no-cache iproute2 traceroute curl bind-tools
COPY load.py /
CMD ["python","/load.py"]
