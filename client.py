
#!/usr/bin/env python3
import socket
import ssl
import select
import sys

"""
TLS-enabled Quiz Client
Usage:
    python3 client.py <HOSTNAME> <PORT> [--cafile <cert.pem>] [--insecure]
"""

if len(sys.argv) < 3:
    print("Usage: python3 client.py <HOSTNAME> <PORT> [--cafile <cert.pem>] [--insecure]")
    sys.exit(1)

HOST = str(sys.argv[1])
PORT = int(sys.argv[2])
CAFILE = None
INSECURE = False

# parse optional args
i = 3
while i < len(sys.argv):
    if sys.argv[i] == '--cafile' and i+1 < len(sys.argv):
        CAFILE = sys.argv[i+1]; i += 2
    elif sys.argv[i] == '--insecure':
        INSECURE = True; i += 1
    else:
        i += 1

# TLS context
if INSECURE:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
else:
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
    if CAFILE:
        context.load_verify_locations(CAFILE)

# Connect to server/gateway
raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client = context.wrap_socket(raw, server_hostname=None if INSECURE else HOST)
client.connect((HOST, PORT))

try:
    while True:
        sockets_list = [sys.stdin, client]
        read_sockets, _, _ = select.select(sockets_list, [], [])
        for sock in read_sockets:
            if sock == client:
                data = sock.recv(2048)
                if not data:
                    print("Disconnected from server.")
                    sys.exit(0)
                # Print server/gateway text as-is
                print(data.decode(errors='ignore'), end='')
            else:
                message = sys.stdin.readline()
                client.sendall(message.encode())
except KeyboardInterrupt:
    pass
finally:
    try:
        client.close()
    except Exception:
        pass
