"""
HTTP Server - 启动本地HTTP服务器用于3D模型查看
"""

import os
import threading
import http.server
import socketserver
from typing import Optional


class QuietHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, directory: Optional[str] = None, **kwargs):
        self.directory = directory
        super().__init__(*args, **kwargs)

    def directory(self):
        return self.directory

    def log_message(self, format, *args):
        pass


def start_server(directory: str, port: int = 8765) -> tuple:
    """启动HTTP服务器

    Args:
        directory: 要服务的目录
        port: 端口号

    Returns:
        (server, thread, port) 元组
    """
    os.chdir(directory)

    handler = lambda *args, **kwargs: QuietHTTPRequestHandler(
        *args, directory=directory, **kwargs
    )

    server = socketserver.TCPServer(("", port), handler)
    server.allow_reuse_address = True

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    return server, thread, port


def get_server_url(port: int = 8765) -> str:
    """获取服务器URL"""
    return f"http://localhost:{port}"


if __name__ == "__main__":
    import sys

    directory = sys.argv[1] if len(sys.argv) > 1 else "."
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765

    server, thread, actual_port = start_server(directory, port)
    print(f"Serving {directory} at http://localhost:{actual_port}")
    print("Press Ctrl+C to stop")

    try:
        thread.join()
    except KeyboardInterrupt:
        server.shutdown()
