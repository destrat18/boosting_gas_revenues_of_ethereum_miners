import subprocess
import socket
import time
import random

def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        return s.getsockname()[1]

port = find_free_port()

time.sleep(random.random() / 10) 

print(port)
