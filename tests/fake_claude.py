"""Simulates a Claude Code permission prompt for tests (reads one raw key)."""
import sys, termios, tty, time
box = """╭──────────────────────────────────────────────╮
│ Bash command                                 │
│   {cmd:<42} │
│ Do you want to proceed?                      │
│ ❯ 1. Yes                                     │
│   2. Yes, and don't ask again                │
│   3. No, and tell Claude what to do (esc)    │
╰──────────────────────────────────────────────╯"""
cmd = sys.argv[1] if len(sys.argv) > 1 else "npm test"
print("✻ Working on the checkout fix…"); sys.stdout.flush(); time.sleep(1)
print(box.format(cmd=cmd)); sys.stdout.flush()
fd = sys.stdin.fileno(); old = termios.tcgetattr(fd)
try:
    tty.setraw(fd); ch = sys.stdin.read(1)
finally:
    termios.tcsetattr(fd, termios.TCSADRAIN, old)
print(f"\nYou chose: {ch}")
if ch == "1":
    for i in range(3):
        print(f"  running tests {i+1}/3 …"); sys.stdout.flush(); time.sleep(1)
    print("✓ 12 tests passed. Done.")
sys.stdout.flush()
