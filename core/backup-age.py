from rune import items, number, row, finish, fail
import glob, os, time
from datetime import datetime, timezone


def check(pattern, max_hours, min_bytes):
    files = [f for f in glob.glob(os.path.expanduser(pattern), recursive=True) if os.path.isfile(f)]
    if not files:
        return row(pattern, "bad", "no file", title=pattern)
    newest = max(files, key=os.path.getmtime)
    st = os.stat(newest)
    hours = (time.time() - st.st_mtime) / 3600
    facts = {"file": newest, "made": datetime.fromtimestamp(st.st_mtime, timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
             "hours": round(hours, 1), "bytes": st.st_size, "files": len(files)}
    if hours > max_hours:
        return row(pattern, "bad", f"newest is {hours:.0f} hours old", title=pattern, facts=facts)
    if st.st_size < min_bytes:
        return row(pattern, "bad", f"newest is {st.st_size} bytes", title=pattern, facts=facts)
    return row(pattern, "ok", f"{hours:.1f} hours old, {st.st_size / 1e6:.1f} MB", title=pattern, facts=facts)


patterns = items("patterns")
if not patterns:
    fail("patterns is required")
max_hours, min_bytes = number("maxHours", 26), number("minBytes", 1)
finish([check(p, max_hours, min_bytes) for p in patterns])
