"""スクショ朗読機（ローカル版）。PCで文字起こしし、同じWi-Fiのスマホで聞く。"""
import argparse
import hmac
import html
import io
import json
import secrets
import socket
import sqlite3
import sys
import threading
import traceback
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from textify import to_text

HERE = Path(__file__).resolve().parent
MAX_BODY = 40 * 1024 * 1024


class Engine:
    """NDLOCR-Lite（国立国会図書館, CC BY 4.0）。モデルは初回だけ取得する。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.parts = None

    def load(self):
        import ocr
        from model_download import MODELS, resolve_model_paths
        base = Path(ocr.__file__).resolve().parent
        args = argparse.Namespace(
            **{name: None for name in MODELS}, device="cpu", enable_tcy=True,
            det_classes=str(base / "config" / "ndl.yaml"), rec_classes=str(base / "config" / "NDLmoji.yaml"),
            det_score_threshold=0.2, det_conf_threshold=0.25, det_iou_threshold=0.2, det_overlap_threshold=0.9)
        resolve_model_paths(args, base / "model")
        self.run = ocr._run_ocr_on_image_array
        self.parts = (ocr.get_detector(args), ocr.get_recognizer(args, args.rec_weights30),
                      ocr.get_recognizer(args, args.rec_weights50), ocr.get_recognizer(args, args.rec_weights))

    def read(self, data):
        import numpy as np
        from PIL import Image
        with self.lock:  # 1枚ずつ処理する
            if self.parts is None:
                self.load()
            image = np.array(Image.open(io.BytesIO(data)).convert("RGB"))
            result = self.run(*self.parts, "page.png", image, "")
        return to_text(result["page_xml"])


class Store:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("create table if not exists docs(path text primary key, data text not null)")

    def list(self, parent, book=None):
        with self.lock:
            rows = self.db.execute("select path, data from docs").fetchall()
        docs = [(p.rsplit("/", 1), json.loads(d)) for p, d in rows]
        return [{"id": p[1], "data": d} for p, d in docs if p[0] == parent and (book is None or d.get("book") == book)]

    def apply(self, ops):
        with self.lock, self.db:
            for o in ops:
                path = str(o["path"])
                if o["op"] == "delete":
                    self.db.execute("delete from docs where path=?", (path,))
                    continue
                data = dict(o["data"])
                if o["op"] == "update":
                    row = self.db.execute("select data from docs where path=?", (path,)).fetchone()
                    if not row:
                        continue  # 別の端末で消された本
                    data = {**json.loads(row[0]), **data}
                self.db.execute("insert or replace into docs values(?,?)", (path, json.dumps(data, ensure_ascii=False)))


def addresses():
    """このPCのLAN内アドレス。先頭が、ふだん使う回線のもの。"""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # 送信はしない。使われる回線を調べるだけ
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if not a.startswith("127.")]


def connect_page(port, key):
    import segno
    urls = [f"http://{a}:{port}/?k={key}" for a in addresses()]
    if not urls:
        return "<!DOCTYPE html><meta charset=utf-8><p>Wi-Fiにつながっていません。接続してから開き直してください。"
    qr = segno.make(urls[0]).svg_inline(scale=8, border=4, dark="#1f1a10", light="#fff")
    more = "".join(f"<li>{html.escape(u)}" for u in urls)
    return f"""<!DOCTYPE html><html lang="ja"><meta charset="utf-8"><title>スマホで開く</title>
<style>body{{margin:0;background:#f7c325;color:#1f1a10;font:18px/1.7 "Yu Gothic UI",sans-serif;padding:5vh 5vw}}main{{max-width:760px;margin:auto}}h1{{font-size:36px;margin:0 0 16px}}svg{{max-width:100%;height:auto}}a{{color:inherit;font-weight:700}}li{{overflow-wrap:anywhere}}</style>
<main><h1>スマホで読み取ってください</h1>{qr}
<ol><li>スマホをこのPCと同じWi-Fiにつなぐ。<li>カメラでこのQRコードを読み取り、SafariかChromeで開く。<li>開いたページをブックマークしておくと、次からすぐ開ける。</ol>
<p>聞く本の追加は、このPCでもできます。<a href="/?k={key}">このPCで開く</a></p>
<details><summary>つながらないとき</summary><p>Windowsの確認画面が出たら「プライベート ネットワーク」を許可してください。QRコードでだめなら、次のアドレスを順に試してください。</p><ul>{more}</ul></details>
<p>このアドレスは鍵の代わりです。ほかの人に見せないでください。</p></main></html>"""


class Server(ThreadingHTTPServer):
    # Windowsでは、これが有効だと同じポートで二重に起動できてしまう
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True


def make_handler(engine, store, key, port):
    page = (HERE.parent / "index.html").read_text(encoding="utf-8")
    page = "\n".join(l for l in page.split("\n") if "fonts.googleapis.com" not in l)  # 外部には何も取りに行かない
    page = page.replace("<script>", '<script src="/local.js"></script>\n<script>', 1)
    local_js = (HERE / "local.js").read_text(encoding="utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, body, kind="application/json", status=200, headers=()):
            if not isinstance(body, str):
                body = json.dumps(body, ensure_ascii=False)
            raw = body.encode()
            self.send_response(status)
            for k, v in [("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(raw))),
                         ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                         ("X-Content-Type-Options", "nosniff"), *headers]:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def allowed(self, query):
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get("reader_key")
            given = query.get("k", [cookie.value if cookie else ""])[0]
            return hmac.compare_digest(given.encode(), key.encode())

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if url.path == "/connect" and self.client_address[0] == "127.0.0.1" and host in ("localhost", "127.0.0.1"):
                return self.reply(connect_page(port, key), "text/html")
            if not self.allowed(query):
                return self.reply("PCに表示されたQRコードから開いてください。", "text/plain", 403)
            if url.path == "/":
                return self.reply(page, "text/html", headers=[
                    ("Set-Cookie", f"reader_key={key}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict")])
            if url.path == "/local.js":
                return self.reply(local_js, "text/javascript")
            if url.path == "/api/list":
                return self.reply(store.list(query.get("path", [""])[0], query.get("book", [None])[0]))
            self.reply({"code": "not_found"}, status=404)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not self.allowed({}) or not 0 < size <= MAX_BODY:
                self.close_connection = True
                return self.reply({"code": "forbidden" if size <= MAX_BODY else "image_rejected"}, status=403)
            body = self.rfile.read(size)
            try:
                if self.path == "/api/ops":
                    store.apply(json.loads(body))
                    return self.reply({"ok": True})
                if self.path == "/api/ocr":
                    text = engine.read(body)
                    print(f"文字起こし完了（{len(text)}文字）", flush=True)
                    return self.reply({"text": text})
                self.reply({"code": "not_found"}, status=404)
            except ConnectionError:
                self.close_connection = True  # スマホ側が先に閉じた
            except Exception:
                traceback.print_exc()
                self.reply({"code": "server_error"}, status=500)

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    data = HERE / "data"
    data.mkdir(exist_ok=True)
    key_file = data / "key.txt"
    if not key_file.exists():
        key_file.write_text(secrets.token_urlsafe(16), encoding="ascii")
    key = key_file.read_text(encoding="ascii").strip()
    engine = Engine()
    print("文字起こしの準備をしています。初回はモデル（約157MB）を取得します。", flush=True)
    try:
        with engine.lock:
            engine.load()
    except Exception as e:
        traceback.print_exc()
        sys.exit(f"\n文字起こしの準備に失敗しました: {e}\n初回はインターネット接続が必要です。")
    try:
        server = Server(("0.0.0.0", a.port), make_handler(engine, Store(data / "reader.db"), key, a.port))
    except OSError as e:
        sys.exit(f"起動できませんでした。すでに起動していないか確かめてください: {e}")
    url = f"http://127.0.0.1:{a.port}/connect"
    print(f"準備できました。{url} のQRコードをスマホで読み取ってください。\n終わるときは、この画面を閉じてください。", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
