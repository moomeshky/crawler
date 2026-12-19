"""Inspect all Read Aloud rows and non-PTEKing rows to spot any meta/guide/about-the-exam text."""

import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "data" / "pte_core.db"
conn = sqlite3.connect(str(DB))

print("=== ALL READ ALOUD QUESTIONS ===")
for r in conn.execute(
    "SELECT id, source_name, title, substr(prompt_text, 1, 150) FROM questions WHERE section = 'read_aloud' ORDER BY id"
):
    print(f"#{r[0]} [{r[1]}] {r[2][:45]} | {r[3]!r}")

print("\n=== ALL NON-PTEKING SOURCES BREAKDOWN ===")
for r in conn.execute(
    "SELECT source_name, section, COUNT(*) FROM questions WHERE source_name NOT LIKE 'PTEKing%' GROUP BY source_name, section ORDER BY COUNT(*) DESC"
):
    print(f"  {r[0]} | {r[1]} | {r[2]}")

print("\n=== SUSPICIOUS META-EXAM PHRASES ANYWHERE IN DB ===")
meta_patterns = ("pte", "pearson", "test taker", "test-taker", "exam format", "scoring", "gurully", "e2language", "mock test", "practice test", "ircc", "clb", "microphone", "preparation time")
sus = 0
for r in conn.execute("SELECT id, section, source_name, title, prompt_text FROM questions ORDER BY id"):
    sec, p = r[1], (r[4] or "").lower()
    # Describe image standard instruction legitimately says "microphone"
    hits = [m for m in meta_patterns if m in p and not (sec == "describe_image" and m == "microphone")]
    if hits:
        sus += 1
        print(f"  SUS #{r[0]} [{sec}] ({r[2]}) hits={hits} | {r[3][:45]} | {r[4][:110]!r}")
print(f"Total suspicious rows: {sus}")
