
#!/usr/bin/env python3
import os

def save_score(username, score, file_path='leaderboard.txt'):
    try:
        with open(file_path, 'a') as f:
            f.write(f"{username},{score}\n")
    except Exception:
        pass

def display_leaderboard(file_path='leaderboard.txt'):
    if not os.path.exists(file_path):
        print("No leaderboard data yet.")
        return
    scores = []
    with open(file_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line or ',' not in line:
                continue
            name, score = line.split(',', 1)
            try:
                scores.append((name, int(score)))
            except ValueError:
                continue
    scores.sort(key=lambda x: x[1], reverse=True)
    print("=== Leaderboard ===")
    for i, (name, score) in enumerate(scores[:10], start=1):
        print(f"{i}. {name} - {score} points")

if __name__ == '__main__':
    display_leaderboard()
