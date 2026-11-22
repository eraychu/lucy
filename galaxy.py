import json
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from memory.embeddings import sync_missing_embeddings
from memory.knowledge import (
    archive_entity,
    connect,
    delete_entity_by_name,
    initialize_knowledge,
    upsert_entity,
)
from memory.retrieval import retrieve_memory


BASE_DIR = Path(__file__).resolve().parent
HTML_PATH = BASE_DIR / "ui" / "galaxy.html"
AVATAR_CANDIDATES = [
    ("jarvis_avatar.png", "image/png"),
    ("jarvis_avatar.jpg", "image/jpeg"),
    ("jarvis_avatar.jpeg", "image/jpeg"),
    ("jarvis_avatar.webp", "image/webp"),
]


def _parse_meta(raw_meta):
    if not raw_meta:
        return {}
    try:
        data = json.loads(raw_meta)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def fetch_graph_version():
    initialize_knowledge()
    with connect() as db:
        e_row = db.execute("SELECT COUNT(*) AS c, COALESCE(MAX(updated_at), '') AS m FROM entities").fetchone()
        r_row = db.execute("SELECT COUNT(*) AS c FROM relations").fetchone()
    return f"{e_row['c']}:{r_row['c']}:{e_row['m']}"


def fetch_graph_payload():
    initialize_knowledge()
    with connect() as db:
        rows = db.execute("""
            SELECT id, name, entity_type, description, metadata_json, updated_at
            FROM entities
            ORDER BY id
        """).fetchall()

        src_rows = db.execute("""
            SELECT es.entity_id, s.source_type, s.title, es.excerpt, s.created_at
            FROM entity_sources es
            JOIN sources s ON s.id = es.source_id
            ORDER BY s.id DESC
        """).fetchall()

        sources_by_id = {}
        for sr in src_rows:
            eid = sr["entity_id"]
            lst = sources_by_id.setdefault(eid, [])
            if len(lst) < 4:
                lst.append({
                    "source_type": sr["source_type"],
                    "title": sr["title"],
                    "excerpt": sr["excerpt"],
                    "created_at": sr["created_at"],
                })

        nodes = []
        for row in rows:
            item = dict(row)
            meta = _parse_meta(item.pop("metadata_json", None))
            item["status"] = meta.get("status", "active")
            item["history"] = meta.get("history") or []
            item["archive_reason"] = meta.get("archive_reason", "")
            item["archived_at"] = meta.get("archived_at", "")
            item["sources"] = sources_by_id.get(item["id"], [])
            nodes.append(item)

        node_ids = {node["id"] for node in nodes}
        degree = {node["id"]: 0 for node in nodes}

        links = []
        rel_rows = db.execute("""
            SELECT source_entity_id AS source,
                   target_entity_id AS target,
                   relation_type,
                   weight
            FROM relations
            ORDER BY id
        """).fetchall()

        for row in rel_rows:
            link = dict(row)
            if link["source"] in node_ids and link["target"] in node_ids:
                links.append(link)
                degree[link["source"]] += 1
                degree[link["target"]] += 1

        for node in nodes:
            node["degree"] = degree[node["id"]]

    return {"nodes": nodes, "links": links, "version": fetch_graph_version()}


class GalaxyHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, code, content_type, body_bytes):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body_bytes)

    def _send_json(self, code, data):
        self._send(code, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            if not HTML_PATH.is_file():
                self._send(404, "text/plain; charset=utf-8", b"ui/galaxy.html bulunamadi.")
                return
            self._send(200, "text/html; charset=utf-8", HTML_PATH.read_bytes())
            return

        if path == "/avatar":
            for filename, mime in AVATAR_CANDIDATES:
                avatar_path = BASE_DIR / "ui" / filename
                if avatar_path.is_file():
                    self._send(200, mime, avatar_path.read_bytes())
                    return
            self._send(404, "text/plain; charset=utf-8", b"Avatar bulunamadi.")
            return

        if path == "/api/version":
            try:
                self._send_json(200, {"version": fetch_graph_version()})
            except Exception as error:
                self._send_json(500, {"error": str(error)})
            return

        if path == "/api/graph":
            try:
                self._send_json(200, fetch_graph_payload())
            except Exception as error:
                self._send_json(500, {"error": str(error)})
            return

        if path == "/api/search":
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            if not q:
                self._send_json(200, {"matches": []})
                return
            try:
                res = retrieve_memory(q, max_entities=10, max_neighbors=4)
                matches = [
                    {
                        "id": e["id"],
                        "name": e["name"],
                        "score": e.get("score", 0),
                        "sem_sim": e.get("sem_sim", 0),
                        "is_neighbor": bool(e.get("is_neighbor")),
                    }
                    for e in res.get("entities", [])
                ]
                self._send_json(200, {"matches": matches})
            except Exception as error:
                self._send_json(500, {"error": str(error)})
            return

        self._send(404, "text/plain; charset=utf-8", b"Bulunamadi.")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json(400, {"error": f"Gecersiz JSON: {exc}"})
            return

        if path == "/api/entity":
            name = str(body.get("name", "")).strip()
            etype = str(body.get("entity_type", "other")).strip() or "other"
            desc = str(body.get("description", "")).strip()
            if not name or not desc:
                self._send_json(400, {"error": "Ad ve aciklama gerekli."})
                return
            eid = upsert_entity(name, etype, desc)
            threading.Thread(target=sync_missing_embeddings, daemon=True).start()
            self._send_json(200, {"ok": True, "id": eid})
            return

        if path == "/api/archive":
            name = str(body.get("name", "")).strip()
            reason = str(body.get("reason", "3D arayuzden arsivlendi")).strip()
            ok = archive_entity(name, reason=reason)
            self._send_json(200 if ok else 400, {"ok": ok})
            return

        if path == "/api/delete":
            name = str(body.get("name", "")).strip()
            deleted = delete_entity_by_name(name)
            self._send_json(200 if deleted else 400, {"ok": bool(deleted), "deleted": deleted})
            return

        self._send_json(404, {"error": "Bulunamadi."})


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 8765), GalaxyHandler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), GalaxyHandler)

    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    print(f"JARVIS 3D Second Brain hazir: {url}")
    print("Kapatmak icin bu pencerede Ctrl+C yapabilirsin.")

    threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n3D sunucu kapatildi.")
    finally:
        server.server_close()


if __name__ == "__main__":
    from memory import db as _memdb
    _memdb.opt_in_real_db()   # Eray's second-brain viewer edits the real DB; DB only, before the first connect
    main()
