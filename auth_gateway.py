
#!/usr/bin/env python3
import socket
import ssl
import threading
import argparse
import hmac
import time
import sys

# --- Simple token bucket rate limiter per client ---
class RateLimiter:
    def __init__(self, capacity=10, refill_time=5.0):
        self.capacity = capacity
        self.refill_time = refill_time
        self.tokens = capacity
        self.last = time.time()
    def allow(self) -> bool:
        now = time.time()
        elapsed = now - self.last
        self.tokens = min(self.capacity, self.tokens + (elapsed * self.capacity / self.refill_time))
        self.last = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False

join_lock = threading.Lock()
player_counter = 0
username_set = set()

def log(msg: str):
    with join_lock:
        print(msg, flush=True)

def log_to_file(line, path="quiz_log.txt"):
    try:
        with open(path, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass

def recv_line(sock, max_bytes=1024):
    data = bytearray()
    while len(data) < max_bytes:
        ch = sock.recv(1)
        if not ch:
            break
        data += ch
        if ch == b'\n':
            break
    return data.decode(errors='ignore').strip()

def send_text(sock, text: str):
    try:
        sock.sendall(text.encode())
    except Exception:
        pass

def pipe(src, dst, limiter: RateLimiter = None):
    try:
        while True:
            buf = src.recv(4096)
            if not buf:
                break
            if limiter and not limiter.allow():
                continue
            dst.sendall(buf)
    except Exception:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except Exception:
            pass

# Global TLS contexts (initialized in main)
BACKEND_TLS_CTX = None
BACKEND_SNI = None
LISTEN_TLS_CTX = None

def handle_client(client_sock, backend_addr, room_pin):
    global player_counter
    try:
        # Clear banner & newline-flushed prompts (visible immediately)
        send_text(client_sock, "=== Quiz Gateway (TLS) ===\n")
        send_text(client_sock, "Enter your Username and Room PIN to join.\n")
        send_text(client_sock, "Username: \n")
        username = recv_line(client_sock)
        if not username or len(username) > 40:
            send_text(client_sock, "Authentication failed.\n")
            client_sock.close()
            return
        with join_lock:
            if username in username_set:
                send_text(client_sock, "Authentication failed: username already taken.\n")
                client_sock.close()
                return
        send_text(client_sock, "Room PIN: \n")
        pin = recv_line(client_sock)
        if not pin or not hmac.compare_digest(pin, room_pin):
            send_text(client_sock, "Authentication failed.\n")
            client_sock.close()
            return
        with join_lock:
            username_set.add(username)
            player_counter += 1
            assigned_player_num = player_counter
        send_text(client_sock, "Authenticated.\n")
        send_text(client_sock, f"Identified as Player {assigned_player_num} ({username}).\n")
    except Exception:
        try:
            client_sock.close()
        except Exception:
            pass
        return

    # TLS connect to backend quiz server
    try:
        raw_backend = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        backend_sock = BACKEND_TLS_CTX.wrap_socket(raw_backend, server_hostname=BACKEND_SNI)
        backend_sock.connect(backend_addr)
    except Exception as e:
        send_text(client_sock, f"Gateway error: cannot reach quiz server: {e}\n")
        try:
            client_sock.close()
        except Exception:
            pass
        return

    # Send identification to backend BEFORE piping
    try:
        backend_sock.sendall(f"[ID] {username}\n".encode())
    except Exception:
        pass

    log_msg = f"[JOIN] Player {assigned_player_num} = {username} connected via gateway to {backend_addr[0]}:{backend_addr[1]}"
    log(log_msg)
    log_to_file(log_msg)
    send_text(client_sock, "Connected. Type to buzz; then answer a/b/c/d.\n")

    # Start bidirectional piping
    limiter = RateLimiter(capacity=10, refill_time=5.0)
    t_up = threading.Thread(target=pipe, args=(client_sock, backend_sock, limiter), daemon=True)
    t_dn = threading.Thread(target=pipe, args=(backend_sock, client_sock), daemon=True)
    t_up.start(); t_dn.start()
    try:
        t_up.join(); t_dn.join()
    except Exception:
        pass
    try:
        backend_sock.close()
    except Exception:
        pass
    try:
        client_sock.close()
    except Exception:
        pass
    with join_lock:
        if username in username_set:
            username_set.remove(username)
    log_msg = f"[LEAVE] Player {assigned_player_num} = {username}"
    log(log_msg)
    log_to_file(log_msg)

def main():
    parser = argparse.ArgumentParser(description="TLS Auth Gateway for Quiz")
    parser.add_argument("listen_ip", help="Gateway IP to bind (e.g., 127.0.0.1)")
    parser.add_argument("listen_port", type=int, help="Gateway port (e.g., 6000)")
    parser.add_argument("--backend", required=True, help="Backend quiz TLS server host:port (e.g., localhost:9100)")
    parser.add_argument("--pin", required=True, help="Room PIN required to join")
    # TLS options for listening side
    parser.add_argument("--listen-cert", default="gateway.crt", help="Gateway TLS certificate (PEM)")
    parser.add_argument("--listen-key", default="gateway.key", help="Gateway TLS private key (PEM)")
    # TLS options for backend connection
    parser.add_argument("--backend-ca", default="server.crt", help="CA or server certificate to trust (PEM)")
    parser.add_argument("--backend-sni", default="localhost", help="SNI hostname (should match backend certificate)")
    args = parser.parse_args()

    host_port = args.backend.split(":")
    if len(host_port) != 2:
        print("Invalid --backend format. Use host:port (e.g., localhost:9100)")
        sys.exit(1)
    backend_addr = (host_port[0], int(host_port[1]))

    global BACKEND_TLS_CTX, BACKEND_SNI, LISTEN_TLS_CTX
    BACKEND_TLS_CTX = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
    BACKEND_TLS_CTX.load_verify_locations(args.backend_ca)
    BACKEND_SNI = args.backend_sni

    LISTEN_TLS_CTX = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    LISTEN_TLS_CTX.load_cert_chain(certfile=args.listen_cert, keyfile=args.listen_key)

    gw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    gw.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    gw.bind((args.listen_ip, args.listen_port))
    gw.listen(100)
    print(f"[GATEWAY TLS] Listening on {args.listen_ip}:{args.listen_port} -> Backend {backend_addr[0]}:{backend_addr[1]}")
    print("[GATEWAY TLS] Features: Username auth, PIN check, duplicate username protection, rate limiting, identification mapping, TLS on both sides")

    try:
        while True:
            raw_client, addr = gw.accept()
            try:
                client_tls = LISTEN_TLS_CTX.wrap_socket(raw_client, server_side=True)
            except ssl.SSLError as e:
                print(f"[TLS] Client handshake failed from {addr}: {e}")
                try:
                    raw_client.close()
                except Exception:
                    pass
                continue
            t = threading.Thread(target=handle_client, args=(client_tls, backend_addr, args.pin), daemon=True)
            t.start()
    except KeyboardInterrupt:
        print("\n[GATEWAY TLS] Shutting down...")
    finally:
        try:
            gw.close()
        except Exception:
            pass

if __name__ == "__main__":
    main()
