import concurrent.futures
import json
import random
import time
import urllib.error
import urllib.request

URL = "http://loja.cafeplanalto.lab"


def hit(sequence):
    try:
        if sequence % 4 == 0:
            data = json.dumps({"itens": [{"produto_id": random.randint(1, 3), "quantidade": 1}]}).encode()
            request = urllib.request.Request(URL + "/pedidos", data, {"Content-Type": "application/json"})
        else:
            request = urllib.request.Request(URL + "/produtos")
        with urllib.request.urlopen(request, timeout=4) as response:
            response.read()
    except (OSError, urllib.error.URLError) as error:
        print(json.dumps({"nivel": "error", "erro": str(error)}), flush=True)


with concurrent.futures.ThreadPoolExecutor(max_workers=40) as workers:
    pending = set()
    sequence = 0
    while True:
        pending = {job for job in pending if not job.done()}
        if len(pending) < 40:
            pending.add(workers.submit(hit, sequence))
            sequence += 1
        time.sleep(.1)
