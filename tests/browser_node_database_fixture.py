"""Only a disposable business SQLite file and synthetic task receipts are visible to this browser test."""
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import browser_console_fixture as console
from stock_predict_mailer.control import workflow_database as database
from stock_predict_mailer.control.orchestrator import a2a_task
from stock_predict_mailer.control.server import make_server


def seed_tasks(server):
    memory = server.engine.memory
    create = memory.create_owner
    browser, other = create(), create()
    for tid, identity, mode, subject in (
        ("db-own-a", browser, "professional", "DEMO.SZ"),
        ("db-own-b", browser, "professional", "demo.sz"),
        ("db-extra", browser, "professional", "SECOND.SZ"),
        ("db-unarchived", browser, "professional", "DEMO.SZ"),
        ("db-other-mode", browser, "standard", "DEMO.SZ"),
        ("db-foreign", other, "professional", "DEMO.SZ"),
    ):
        analysis = {} if tid == "db-unarchived" else {"forecast_evidence": {"forecast_id": "forecast-" + tid}}
        analysis["omitted"] = "private-task-body"
        task = a2a_task(tid, "completed", mode=mode, brief={"subject": subject, "synthetic": True}, result={"analysis": analysis})
        server.store.task(tid, task)
        memory.bind_child(identity["owner"], "", tid)

    def first_owner():
        memory.create_owner = create
        return browser

    memory.create_owner = first_owner


def fixture(root, port, *args, **kwargs):
    if port != 20437 or not root.name.startswith("console-browser-"):
        raise RuntimeError("Expected the isolated node-database fixture")
    server = make_server(root, port, *args, **kwargs)
    seed_tasks(server)
    folder = root / "node-database-data"
    folder.mkdir()
    path = folder / "synthetic-bounds.sqlite"
    with closing(sqlite3.connect(path)) as con:
        con.execute("CREATE TABLE prices(symbol TEXT, note TEXT)")
        con.executemany("INSERT INTO prices VALUES (?, 'private-business-row')", [
            ("demo.sz",), ("DEMO.SZ",), ("Demo.Sz",), ("SECOND.SZ",)])
        con.commit()
    original = path.read_bytes()
    run = server.serve_forever
    check_path = database._path

    def only_business(store, raw):
        if not isinstance(raw, str) or Path(raw) not in (path, path.with_name("retired.sqlite")):
            raise RuntimeError("Only the disposable business file may be inspected")
        return check_path(store, raw)

    def only_folder(raw):
        if not isinstance(raw, str) or Path(raw) != folder:
            raise RuntimeError("Only the disposable directory may be scanned")
        return folder

    def serve():
        # Filter roots before discovery, including on versions which auto-discover on panel open.
        with patch.multiple(database, _search_roots=lambda store: (folder,), _disk_roots=lambda: (folder,),
                            _scan_directory=only_folder, _path=only_business):
            run()
        if path.read_bytes() != original or list(folder.iterdir()) != [path]:
            raise RuntimeError("Read-only query changed the business database")
        print("SQLite fixture: source bytes unchanged, no sidecars", flush=True)

    server.serve_forever = serve
    return server


if __name__ == "__main__":
    with patch.object(console, "make_server", fixture):
        console.main()
