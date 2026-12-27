"""仅监听 IPv4 回环，页面和 JSON 接口共用一个随机端口。"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from socketserver import TCPServer

from webui.session import Conflict, WebSession


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    server_bind = TCPServer.server_bind  # 本机地址无需反向 DNS 查询

    def __init__(self, services, read_only=False, port=0):
        # 固定资源只在启动时读取，不把工作目录发布为文件服务器。
        root = Path(__file__).with_name("static")
        self.files = {
            "/": ("text/html", (root / "index.html").read_bytes()),
            "/app.js": ("text/javascript", (root / "app.js").read_bytes()),
            "/markdown.js": ("text/javascript", (root / "markdown.js").read_bytes()),
            "/style.css": ("text/css", (root / "style.css").read_bytes()),
            "/tinycode.png": ("image/png", (root / "tinycode.png").read_bytes()),
        }
        self.token = secrets.token_urlsafe(32)
        self.session = WebSession(services, read_only)
        super().__init__(("127.0.0.1", port), Handler)
        self.server_name, self.server_port = self.server_address
        self.host = self.server_name if self.server_port == 80 else f"{self.server_name}:{self.server_port}"
        self.origin = "http://" + self.host

    def server_close(self):
        self.session.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass  # 不记录路径、令牌或会话

    def respond(self, status, body, mime="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except ConnectionError:
            pass

    def local(self):
        return (self.client_address[0] == "127.0.0.1"
                and self.headers.get_all("Host") == [self.server.host])

    def do_GET(self):
        if not self.local():
            return self.respond(403, {"error": "拒绝访问"})
        resource = self.server.files.get(self.path)
        if not resource:
            return self.respond(404, {"error": "资源不存在"})
        self.respond(200, resource[1], resource[0])

    def do_OPTIONS(self):
        self.respond(403, {"error": "不支持跨域访问"})

    def do_POST(self):
        # Windows 上若请求体尚未读完就关闭连接，客户端可能收不到拒绝响应。
        # 先限长读取，来源和令牌验证通过后才解析内容。
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers:
            return self.respond(415, {"error": "不支持分块请求"})
        if (len(lengths) != 1 or len(lengths[0]) > 6 or not lengths[0].isascii()
                or not lengths[0].isdecimal() or int(lengths[0]) > 262144):
            return self.respond(400, {"error": "请求长度无效"})
        length = int(lengths[0])
        payload = self.rfile.read(length)
        # 令牌来自启动链接的片段，不放入 URL 请求、Cookie 或本地存储。
        tokens = self.headers.get_all("X-TinyCode", [])
        if not (self.local() and self.headers.get_all("Origin") == [self.server.origin]
                and self.headers.get_all("Sec-Fetch-Site", ["same-origin"]) == ["same-origin"]
                and len(tokens) == 1 and tokens[0].isascii()
                and secrets.compare_digest(tokens[0], self.server.token)):
            return self.respond(403, {"error": "请重新打开服务启动时显示的完整链接"})
        if self.headers.get_all("Content-Type") != ["application/json"]:
            return self.respond(415, {"error": "仅接受 JSON"})
        try:
            if len(payload) != length:
                raise ValueError
            data = json.loads(payload.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
            result = self.dispatch(data)
        except (ValueError, RecursionError):
            return self.respond(400, {"error": "请求格式或长度无效"})
        except Conflict as exc:
            return self.respond(409, {"error": str(exc)})
        self.respond(200, result or {"ok": True})

    def dispatch(self, data):
        session = self.server.session
        if self.path == "/api/state":
            return session.snapshot(data.get("version"))
        if self.path == "/api/task":
            text = data.get("text")
            if isinstance(text, str) and text.strip() and len(text) <= 32000:
                text.encode("utf-8")  # 拒绝 JSON 中孤立的代理码位
                return session.start(text.strip(), data.get("approvalMode", "ask"), data.get("conversation"))
        if self.path == "/api/decision":
            return session.decide(data.get("id"), data.get("allow"))
        if self.path == "/api/stop":
            return session.stop(data.get("id"))
        if self.path == "/api/clear":
            return session.clear()
        raise ValueError


def serve(services, read_only=False, port=0):
    with LocalServer(services, read_only, port) as server:
        print("TinyCode 已启动。请在本机浏览器打开以下临时链接，请勿分享。")
        print(f"{server.origin}/#{server.token}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止网页服务。")
