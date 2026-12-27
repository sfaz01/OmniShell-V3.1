import sqlite3
import threading

import pytest

from omnishell.store import Store, fill_snippet, snippet_fields

V3_TABLE = """CREATE TABLE history (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL,
 query TEXT NOT NULL, command TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'unknown', output TEXT DEFAULT '',
 mode TEXT DEFAULT 'pro', provider TEXT DEFAULT 'groq')"""


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "history.db")


def test_v3_history_survives_the_upgrade(tmp_path):
    path = tmp_path / "history.db"
    db = sqlite3.connect(path)
    db.execute(V3_TABLE)
    db.execute(
        "INSERT INTO history (timestamp, query, command, status) VALUES ('2025-01-01T10:00:00', 'q', 'ls', 'success')"
    )
    db.commit()
    db.close()
    for _ in range(2):  # opening again must not migrate twice
        store = Store(path)
    assert store.history()[0]["command"] == "ls"
    store.add_history("q2", "pwd", "failed", exit_code=1)
    assert [h["command"] for h in store.history()] == ["pwd", "ls"]


def test_paging_search_and_stats(store):
    for i in range(10):
        store.add_history(f"q{i}", f"cmd{i}", "success" if i % 2 else "failed")
    first = store.history(limit=4)
    second = store.history(limit=4, before=first[-1]["id"])
    assert [h["command"] for h in first + second] == [f"cmd{i}" for i in range(9, 1, -1)]
    assert len(store.history(search="cmd3")) == 1
    assert store.history(search="%") == []
    assert len(store.history(status="failed")) == 5
    assert store.stats() == {"total": 10, "success": 5, "failed": 5, "success_rate": 50.0}
    store.delete_history(first[0]["id"])
    assert store.stats()["total"] == 9
    store.delete_history()
    assert store.stats()["success_rate"] is None


def test_secrets_are_not_stored(store):
    entry = store.add_history(
        "q", "curl -H 'Authorization: Bearer abcdefghijklmnop'", "success", output="API_KEY=supersecret1"
    )
    saved = store.history_entry(entry)
    assert "abcdefghijklmnop" not in saved["command"]
    assert "supersecret1" not in saved["output"]


def test_concurrent_writers(tmp_path):
    def write():
        store = Store(tmp_path / "history.db")
        for _ in range(20):
            store.add_history("q", "c", "success")

    threads = [threading.Thread(target=write) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert Store(tmp_path / "history.db").stats()["total"] == 100


def test_snippets(store):
    store.save_snippet("Big", "du -sh {{dir=.}} | head -{{count}}", "Largest")
    store.save_snippet("big", "du {{dir=.}}")
    assert len(store.snippets()) == 1
    assert store.snippet("BIG")["fields"] == [{"name": "dir", "default": "."}]
    with pytest.raises(ValueError):
        store.save_snippet("../x", "ls")
    assert store.delete_snippet("big") and not store.delete_snippet("big")


@pytest.mark.parametrize(
    "template,value,family,expected",
    [
        ("ls {{d}}", "a b", "posix", "ls 'a b'"),
        ("ls {{d}}", "x; rm -rf /", "posix", "ls 'x; rm -rf /'"),
        ("ls {{d}}", "it's", "posix", "ls 'it'\"'\"'s'"),
        ('ls "{{d}}"', '$(rm x)"', "posix", 'ls "\\$(rm x)\\""'),
        ("ls '{{d}}'", "a'; rm x", "posix", "ls 'a'\\''; rm x'"),
        ("ls {{d}}", "a/b.txt", "posix", "ls a/b.txt"),
        ("ls {{d}}", r"C:\My Files", "powershell", r"ls 'C:\My Files'"),
        ("ls {{d}}", "a'; rm x", "powershell", "ls 'a''; rm x'"),
        ('ls "{{d}}"', '$(rm x)"', "powershell", 'ls "`$(rm x)`""'),
        ("ls {{d=.}}", "", "posix", "ls ."),
    ],
)
def test_values_are_data_not_code(template, value, family, expected):
    assert fill_snippet(template, {"d": value}, family) == expected


def test_missing_value():
    with pytest.raises(ValueError, match="who"):
        fill_snippet("echo {{who}}", {}, "posix")
    assert snippet_fields("a {{x}} {{x=1}} {{y}}") == [{"name": "x", "default": "1"}, {"name": "y", "default": None}]
