
#!/usr/bin/env python3
import socket
import ssl
import sys
import threading
import random
from _thread import start_new_thread

from leaderboard import save_score
from email_notify import send_email  # ensure the file is named email_notify.py

# Prefer time_module; fallback to timer_module if required
try:
    from time_module import QuestionTimer
except ModuleNotFoundError:
    from timer_module import QuestionTimer

"""
TLS-enabled Quiz Server with gateway-username mapping & shuffled questions

- Broadcasts question immediately when 3 players connect
- Uses RLock to avoid nested-lock deadlocks
- Adds debug logs for troubleshooting

Usage:
  python3 server.py <IP> <PORT> [--cert server.crt] [--key server.key]
"""

# --- Globals ---
list_of_clients = []
scores = []
bzr = [0, 0, 0]  # [buzzer_active, game_over, current_question_index]
client_meta = ["address", -1]  # [conn_of_buzzer_owner, index_of_buzzer_owner]
current_timer = None
state_lock = threading.RLock()  # <-- RLock fixes nested lock deadlock
SERVER_SOCK = None
conn_user = {}  # maps TLS socket -> username

questions = [
    "Which country did India defeat in the final of ICC Men's T20 World Cup 2024?\n a.Australia b.New Zealand c.South Africa d.England",
    "Who won the ICC T20 Men's World Cup in the year 2024?\n a.India b.Australia c.South Africa d.England",
    "What is the capital of france?\n a.Berlin b.London c.Paris d.Madrid",
    "How many states are there in India?\n a.24 b.29 c.30 d.31",
    "How many players are on the field in baseball?\n a.6 b.7 c.8 d.9",
    "What is the smallest continent?\n a.Asia b.Africa c.Australia d.Antarctic"
]
answers = ['c', 'a', 'c', 'b', 'd', 'c']


# --- Utilities ---
def log(msg: str):
    print(msg, flush=True)


def display_name(conn, idx):
    """Prefer gateway-provided username; else fall back to PlayerN."""
    return conn_user.get(conn, f"Player {idx + 1}")


def broadcast(message: str):
    """Send a message to all clients; remove dead ones; log count."""
    log(f"[DEBUG] broadcast -> {len(list_of_clients)} clients; msg len={len(message)}")
    dead = []
    for c in list_of_clients:
        try:
            c.sendall(message.encode())
        except Exception as e:
            log(f"[WARN] broadcast send failed: {e}")
            dead.append(c)
    for d in dead:
        remove(d)


# --- Game flow ---
def end_quiz():
    global current_timer, SERVER_SOCK
    with state_lock:
        if current_timer:
            try:
                current_timer.cancel()
            except Exception:
                pass
            current_timer = None

        broadcast("Game Over\n")
        bzr[1] = 1

        if not scores:
            return

        max_score = max(scores)
        winners = [i for i, s in enumerate(scores) if s == max_score]

        if len(winners) > 1:
            names = ", ".join(display_name(list_of_clients[w], w) for w in winners)
            broadcast(f"It's a TIE! {names} with {max_score} points!\n")
        else:
            w = winners[0]
            broadcast(f"{display_name(list_of_clients[w], w)} wins with {max_score} points!\n")

        # Per-player score + save
        for i, conn in enumerate(list_of_clients):
            name = display_name(conn, i)
            try:
                conn.sendall(f"You scored {scores[i]} points.\n".encode())
            except Exception as e:
                log(f"[WARN] send score failed: {e}")
            try:
                save_score(name, scores[i])
            except Exception as e:
                log(f"[WARN] save_score failed: {e}")

        # Email winners (mocked)
        for w in winners:
            name = display_name(list_of_clients[w], w)
            try:
                send_email(name, scores[w])
            except Exception as e:
                log(f"[WARN] send_email failed: {e}")

        try:
            if SERVER_SOCK:
                SERVER_SOCK.close()
        except Exception as e:
            log(f"[WARN] server close failed: {e}")


def send_question():
    """Broadcast current question (front of list) with a timer; log details."""
    global current_timer
    with state_lock:
        if not questions:
            log("[DEBUG] send_question: no questions remaining")
            return

        # Always use the first element after shuffle
        bzr[2] = 0
        try:
            q = questions[bzr[2]]
        except Exception:
            log("[ERROR] send_question: invalid index")
            return

        log(f"[DEBUG] send_question: idx={bzr[2]}, remaining={len(questions)}")
        log(f"[DEBUG] send_question: question text -> {q}")

        # Broadcast banner and question together (ensure newline)
        broadcast(f"\n--- New Question ---\n{q}\n")

        # Cancel previous timer if any
        if current_timer:
            try:
                current_timer.cancel()
            except Exception:
                pass

        def timeout_action():
            with state_lock:
                broadcast("Time's up! Moving to next question...\n")
                bzr[0] = 0
                # Remove the current (front) question and its answer
                if questions:
                    questions.pop(0)
                if answers:
                    answers.pop(0)
                if questions and answers:
                    send_question()
                else:
                    end_quiz()

        current_timer = QuestionTimer(15, on_timeout=timeout_action)
        current_timer.start()


def remove(conn):
    with state_lock:
        if conn in list_of_clients:
            try:
                list_of_clients.remove(conn)
            except Exception as e:
                log(f"[WARN] remove from list failed: {e}")
        try:
            conn.close()
        except Exception as e:
            log(f"[WARN] remove close failed: {e}")
        if conn in conn_user:
            try:
                del conn_user[conn]
            except Exception as e:
                log(f"[WARN] remove username failed: {e}")


def client_thread(conn, addr):
    """Per-client thread: handle buzzing & answering; log inputs."""
    global current_timer
    try:
        conn.sendall(b"Welcome to the quiz!\nPress any key as a buzzer.\n")
    except Exception as e:
        log(f"[WARN] welcome send failed: {e}")
        remove(conn)
        return

    while True:
        try:
            message = conn.recv(2048)
            if not message:
                log(f"[INFO] client {addr} disconnected")
                remove(conn)
                return

            text = message.decode(errors='ignore').strip()
            log(f"[DEBUG] recv from {addr}: '{text}'")

            # Gateway identification line: "[ID] <username>"
            if text.startswith("[ID] "):
                username = text[5:].strip()
                with state_lock:
                    conn_user[conn] = username
                try:
                    conn.sendall(f"Recognized as {username}.\n".encode())
                except Exception as e:
                    log(f"[WARN] recognized send failed: {e}")
                continue

            with state_lock:
                if not text:
                    continue
                player_index = list_of_clients.index(conn)

                # No one has buzzed yet -> this player wins buzzer
                if bzr[0] == 0:
                    client_meta[0] = conn
                    bzr[0] = 1
                    client_meta[1] = player_index
                    try:
                        conn.sendall(b"You buzzed first! Now type your answer (a/b/c/d):\n")
                    except Exception as e:
                        log(f"[WARN] buzz prompt failed: {e}")

                # Buzzer belongs to this player -> evaluate answer
                elif bzr[0] == 1 and player_index == client_meta[1]:
                    if current_timer:
                        try:
                            current_timer.cancel()
                        except Exception:
                            pass
                        current_timer = None

                    ans = text[:1].lower()
                    if ans not in {'a', 'b', 'c', 'd'}:
                        try:
                            conn.sendall(b"Invalid answer. Please type a/b/c/d.\n")
                        except Exception as e:
                            log(f"[WARN] invalid answer send failed: {e}")
                        continue

                    # Guard against empty answers list
                    try:
                        correct = ans == answers[bzr[2]]
                    except Exception:
                        correct = False

                    name = display_name(conn, player_index)
                    if correct:
                        scores[player_index] += 1
                        broadcast(f"{name} +1\n")
                        if scores[player_index] == 5:
                            broadcast(f"{name} WON!\n")
                            end_quiz()
                            return
                    else:
                        scores[player_index] -= 1
                        broadcast(f"{name} -1\n")

                    # Reset buzzer, remove current Q, move on
                    bzr[0] = 0
                    if questions:
                        questions.pop(0)
                    if answers:
                        answers.pop(0)
                    if not questions or not answers:
                        end_quiz()
                        return
                    send_question()

                # Someone else has the buzzer
                else:
                    name = display_name(list_of_clients[client_meta[1]], client_meta[1])
                    try:
                        conn.sendall(f"{name} pressed buzzer first.\n".encode())
                    except Exception as e:
                        log(f"[WARN] other pressed send failed: {e}")

        except (ConnectionResetError, OSError) as e:
            log(f"[INFO] client {addr} error: {e}")
            remove(conn)
            return
        except Exception as e:
            # Unexpected errors: log and continue
            log(f"[ERROR] client_thread unexpected: {e}")
            continue


# --- Server bootstrap ---
def parse_args(argv):
    if len(argv) < 3:
        print("Usage: python3 server.py <IP> <PORT> [--cert server.crt] [--key server.key]")
        sys.exit(1)
    ip = str(argv[1])
    port = int(argv[2])
    cert = 'server.crt'
    key = 'server.key'
    i = 3
    while i < len(argv):
        if argv[i] == '--cert' and i + 1 < len(argv):
            cert = argv[i + 1]; i += 2
        elif argv[i] == '--key' and i + 1 < len(argv):
            key = argv[i + 1]; i += 2
        else:
            i += 1
    return ip, port, cert, key


if __name__ == '__main__':
    IP_address, Port, CERT_FILE, KEY_FILE = parse_args(sys.argv)

    # TCP listening socket
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((IP_address, Port))
    server_sock.listen(100)
    SERVER_SOCK = server_sock

    # TLS context
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=CERT_FILE, keyfile=KEY_FILE)

    log(f"[TLS SERVER] Listening on {IP_address}:{Port} with cert {CERT_FILE}")
    try:
        while True:
            raw_conn, addr = server_sock.accept()
            try:
                conn = context.wrap_socket(raw_conn, server_side=True)
            except ssl.SSLError as e:
                log(f"[TLS] Handshake failed from {addr}: {e}")
                try:
                    raw_conn.close()
                except Exception as e2:
                    log(f"[WARN] raw_conn close failed: {e2}")
                continue

            with state_lock:
                list_of_clients.append(conn)
                scores.append(0)
                log(f"[INFO] {addr[0]} connected (TLS)")
            start_new_thread(client_thread, (conn, addr))

            # Shuffle questions once when the 3rd player joins, then start the quiz
            should_start = False
            with state_lock:
                if len(list_of_clients) == 3:
                    qa = list(zip(questions, answers))
                    random.shuffle(qa)
                    if qa:
                        # Unzip back into questions & answers
                        questions[:], answers[:] = zip(*qa)
                    else:
                        questions[:], answers[:] = [], []
                    broadcast("\n=== Quiz Starting (Randomized Order) ===\n")
                    log(f"[DEBUG] starting quiz: questions={len(questions)}")
                    should_start = True

            if should_start:
                send_question()

    except KeyboardInterrupt:
        log("\n[TLS SERVER] Shutting down...")
    finally:
        # Ensure server socket is closed
        try:
            server_sock.close()
        except Exception as e:
            log(f"[WARN] server_sock close failed: {e}")
