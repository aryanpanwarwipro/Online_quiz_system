
#!/usr/bin/env python3
import os
import re
from collections import OrderedDict
from typing import Optional, Tuple, List

LOG_FILE = 'quiz_log.txt'
LEADERBOARD_FILE = 'leaderboard.txt'

# --- Helpers to parse usernames from JOIN/LEAVE lines ---
JOIN_RE = re.compile(r'^\[JOIN\]\s*Player\s+\d+\s*=\s*(?P<user>.+?)(?:\s+connected.*|)$')
LEAVE_RE = re.compile(r'^\[LEAVE\]\s*Player\s+\d+\s*=\s*(?P<user>.+?)\s*$')

def extract_username(line: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Returns (event_type, username) where event_type is 'JOIN' or 'LEAVE'.
    If the line doesn't match either pattern, returns (None, None).
    """
    line = line.strip()
    m = JOIN_RE.match(line)
    if m:
        return 'JOIN', m.group('user').strip()
    m = LEAVE_RE.match(line)
    if m:
        return 'LEAVE', m.group('user').strip()
    return None, None

# --- Active users computation ---
def compute_active_usernames(file_path: str = LOG_FILE) -> List[str]:
    """
    Reads quiz_log.txt and processes JOIN/LEAVE in order to produce
    the list of usernames that are currently active.
    Preserves first-seen order.
    """
    if not os.path.exists(file_path):
        return []

    active = OrderedDict()  # username -> None; preserves insertion order
    with open(file_path, 'r') as f:
        for raw in f:
            evt, user = extract_username(raw)
            if not evt or not user:
                continue
            if evt == 'JOIN':
                # Add (or move to end) to preserve order of most recent join
                active.pop(user, None)
                active[user] = None
            elif evt == 'LEAVE':
                # Remove if present
                active.pop(user, None)
    return list(active.keys())

# --- Views ---
def view_active_usernames(file_path: str = LOG_FILE):
    users = compute_active_usernames(file_path)
    print("=== Active Players (Usernames) ===")
    if not users:
        print("No active players at the moment.")
        return
    for u in users:
        print(u)

def view_scores(file_path: str = LEADERBOARD_FILE):
    if not os.path.exists(file_path):
        print("No scores recorded yet.")
        return
    scores = []
    with open(file_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line or ',' not in line:
                continue
            name, score = line.split(',', 1)
            try:
                scores.append((name.strip(), int(score.strip())))
            except ValueError:
                continue
    scores.sort(key=lambda x: x[1], reverse=True)
    print("=== Scores (Leaderboard) ===")
    if not scores:
        print("No scores recorded yet.")
        return
    for name, score in scores:
        print(f"{name}: {score}")

def view_activity_log(file_path: str = LOG_FILE):
    print("=== Raw Activity Log ===")
    if not os.path.exists(file_path):
        print("No activity log yet.")
        return
    with open(file_path, 'r') as f:
        for line in f:
            print(line.rstrip())

# --- CLI ---
def main():
    print("Admin Dashboard")
    print("1. View Active Players (Usernames)")
    print("2. View Scores (Leaderboard)")
    print("3. View Raw Activity Log")
    choice = input("Enter choice: ").strip()
    if choice == '1':
        view_active_usernames()
    elif choice == '2':
        view_scores()
    elif choice == '3':
        view_activity_log()
    else:
        print("Invalid choice.")

if __name__ == '__main__':
    main()
