from rune import items, number, row, finish
import os


def gb(n):
    return f"{n / 1e9:.1f} GB"


def check(path, warn, bad):
    try:
        st = os.statvfs(path)
    except OSError as e:
        return row(path, "bad", f"cannot look: {e.strerror}", title=path)
    total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    used = 100 * (total - free) / total if total else 0
    inodes = 100 * (st.f_files - st.f_favail) / st.f_files if st.f_files else 0
    worst = max(used, inodes)
    state = "bad" if worst >= bad else "behind" if worst >= warn else "ok"
    summary = f"{used:.0f}% used, {gb(free)} free" + (f"; {inodes:.0f}% of inodes" if inodes >= warn else "")
    facts = {"used": f"{used:.1f}%", "free": gb(free), "total": gb(total), "inodes": f"{inodes:.1f}%"}
    return row(path, state, summary, title=path, facts=facts)


warn, bad = number("warnPercent", 80), number("badPercent", 90)
finish([check(p, warn, bad) for p in items("paths") or ["/"]])
