#!/usr/bin/env python3
"""
启动3D照片可视化工具

用法:
    python3 launch.py [--with-adk]

这将：
1. 启动HTTP服务器（含 API 端点）
2. 在浏览器中打开查看器页面
3. 用户在网页上选择 mvs.xml / images / model 路径后加载3D场景
"""

import sys
import os
import json
import socket
import webbrowser
import time
import threading
import http.server
import socketserver
import subprocess
import argparse
import urllib.parse

PHOTO_VIEWER_DIR = "/home/ldl/project/photo_viewer"
PROJECT_ROOT = "/home/ldl/project"
DEFAULT_PORT = 8765


def find_available_port(start_port: int, max_attempts: int = 100) -> int:
    """找到一个可用端口"""
    for port in range(start_port, start_port + max_attempts):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("", port))
            sock.close()
            return port
        except OSError:
            continue
    raise RuntimeError(
        f"Could not find available port in range {start_port}-{start_port + max_attempts}"
    )


def start_adk_server(port: int = 8000, env_name: str = "inspection") -> subprocess.Popen:
    """启动ADK Web Server

    Args:
        port: ADK Web Server端口，默认8000
        env_name: conda环境名称，默认inspection

    Returns:
        adk_proc: ADK子进程
    """
    print(f"\n启动 ADK Web Server (端口 {port})...")

    env_file = "/home/ldl/project/inspectionAgent/.env"
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    os.environ[key] = val
        print(f"已加载环境变量: {env_file}")

    print(f"当前 DASHSCOPE_API_KEY: {os.environ.get('DASHSCOPE_API_KEY', '未设置')}")

    env_path = f"/home/ldl/miniconda3/envs/{env_name}/bin"
    adk_path = f"{env_path}/adk"

    proc = subprocess.Popen(
        [
            adk_path,
            "web",
            "/home/ldl/project",
            "--port",
            str(port),
            "--allow_origins",
            "*",
        ],
        cwd="/home/ldl/project",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={
            **os.environ,
            "PATH": f"{env_path}:{os.environ.get('PATH', '')}",
        },
    )
    time.sleep(5)
    print(f"ADK Web Server 已启动 (http://localhost:{port}/dev-ui/)")

    return proc


class ViewerAPIHandler(http.server.SimpleHTTPRequestHandler):
    """HTTP handler: 静态文件 + API 端点"""

    server_port = DEFAULT_PORT

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/browse":
            self._handle_browse(parsed)
        elif parsed.path == "/api/load_project":
            self._handle_load_project(parsed)
        else:
            super().do_GET()

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_browse(self, parsed):
        """GET /api/browse?path=...&type=file|dir
        返回目录内容列表，用于前端文件浏览器"""
        params = urllib.parse.parse_qs(parsed.query)
        browse_path = params.get("path", ["/"])[0]
        filter_type = params.get("type", ["all"])[0]  # file, dir, all

        if not os.path.isdir(browse_path):
            self._send_json({"error": f"目录不存在: {browse_path}"}, 400)
            return

        entries = []
        try:
            for name in sorted(os.listdir(browse_path)):
                full = os.path.join(browse_path, name)
                if name.startswith("."):
                    continue
                is_dir = os.path.isdir(full)
                if filter_type == "file" and is_dir:
                    entries.append({"name": name, "is_dir": True, "path": full})
                    continue
                if filter_type == "dir" and not is_dir:
                    continue
                entries.append({"name": name, "is_dir": is_dir, "path": full})
        except PermissionError:
            self._send_json({"error": f"无权限访问: {browse_path}"}, 403)
            return

        # 排序：目录在前
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))

        self._send_json({
            "current": browse_path,
            "parent": os.path.dirname(browse_path),
            "entries": entries,
        })

    def _handle_load_project(self, parsed):
        """GET /api/load_project?mvs_xml=...&images_dir=...&model_path=...
        加载项目，返回 cameras 数据 + 配置"""
        params = urllib.parse.parse_qs(parsed.query)
        mvs_xml = params.get("mvs_xml", [None])[0]
        images_dir = params.get("images_dir", [None])[0]
        model_path = params.get("model_path", [None])[0]

        if not mvs_xml or not images_dir or not model_path:
            self._send_json({"error": "缺少参数: mvs_xml, images_dir, model_path"}, 400)
            return

        if not os.path.isfile(mvs_xml):
            self._send_json({"error": f"mvs.xml 不存在: {mvs_xml}"}, 400)
            return
        if not os.path.isdir(images_dir):
            self._send_json({"error": f"images 目录不存在: {images_dir}"}, 400)
            return
        if not os.path.isdir(model_path):
            self._send_json({"error": f"model 目录不存在: {model_path}"}, 400)
            return

        try:
            sys.path.insert(0, PHOTO_VIEWER_DIR)
            from photo_locator import create_locator
            from generate_viewer import ViewerGenerator

            http_base = f"http://localhost:{self.server_port}"

            locator = create_locator(mvs_xml)

            # 目录下所有图片文件
            IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
            all_photos = sorted(
                f for f in os.listdir(images_dir)
                if os.path.splitext(f)[1].lower() in IMAGE_EXTS
            )
            if not all_photos:
                self._send_json(
                    {"error": f"images 目录中没有找到图片文件"},
                    400,
                )
                return

            # 有相机姿态的子集，用于3D场景
            available_photos = set(locator.list_photos())
            matched_photos = [f for f in all_photos if f in available_photos]

            output_path = os.path.join(PHOTO_VIEWER_DIR, "output")
            generator = ViewerGenerator(
                locator=locator,
                config={
                    "images_path": images_dir,
                    "model_path": model_path,
                    "output_path": output_path,
                    "http_base": http_base,
                },
            )

            # 生成 tie_points.json
            tie_points_data = locator.get_tie_points()
            tie_points_path = os.path.join(output_path, "tie_points.json")
            with open(tie_points_path, "w") as f:
                json.dump(tie_points_data, f)

            # 构建 cameras 数据
            cameras_data = []
            for photo_name in matched_photos:
                pose = locator.get_camera_pose(photo_name)
                if pose is None:
                    continue
                extr = locator.get_camera_extrinsics(photo_name)
                photo_url = generator._path_to_http_url(
                    os.path.join(images_dir, photo_name)
                )
                cameras_data.append({
                    "name": photo_name,
                    "position": extr["position"],
                    "look_at": extr["look_at"],
                    "up": extr["up"],
                    "photo_url": photo_url,
                })

            model_url = generator._path_to_http_url(model_path) + "/"
            images_base_url = generator._path_to_http_url(images_dir) + "/"
            tie_points_url = f"{http_base}/photo_viewer/output/tie_points.json"

            self._send_json({
                "cameras": cameras_data,
                "all_photos": all_photos,
                "model_url": model_url,
                "images_base_url": images_base_url,
                "tie_points_url": tie_points_url,
                "cameras_count": len(cameras_data),
                "all_photos_count": len(all_photos),
                "images_dir": images_dir,
            })

        except Exception as e:
            import traceback
            traceback.print_exc()
            self._send_json({"error": str(e)}, 500)


def start_server(port: int, root_dir: str) -> socketserver.TCPServer:
    """启动HTTP服务器（含 API）"""
    os.chdir(root_dir)

    ViewerAPIHandler.server_port = port
    server = socketserver.TCPServer(("", port), ViewerAPIHandler)
    server.allow_reuse_address = True

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    return server


def main():
    parser = argparse.ArgumentParser(
        description="3D Photo Viewer Launcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python3 launch.py                # 启动服务器，在网页上选择项目路径
  python3 launch.py --with-adk     # 同时启动 ADK Agent
        """,
    )
    parser.add_argument(
        "--with-adk", action="store_true", help="同时启动ADK Web Server (端口8000)"
    )
    parser.add_argument(
        "--adk-port", type=int, default=8000, help="ADK Web Server端口 (默认8000)"
    )

    args = parser.parse_args()

    port = DEFAULT_PORT
    try:
        port = find_available_port(port)
    except RuntimeError as e:
        print(f"警告: {e}")
        sys.exit(1)

    if port != DEFAULT_PORT:
        print(f"端口 {DEFAULT_PORT} 被占用，使用端口 {port}")

    adk_proc = None
    if args.with_adk:
        try:
            adk_proc = start_adk_server(port=args.adk_port)
            print(f"  AI助手: http://localhost:{args.adk_port}/dev-ui/")
        except Exception as e:
            print(f"警告: 启动ADK API Server失败: {e}")

    print(f"\n启动HTTP服务器 (端口 {port})...")
    server = start_server(port, PROJECT_ROOT)

    viewer_url = f"http://localhost:{port}/photo_viewer/templates/viewer_template.html"
    print(f"查看器页面: {viewer_url}")

    print("\n在浏览器中打开...")
    time.sleep(0.5)
    webbrowser.open(viewer_url)

    print("\n按 Ctrl+C 停止服务器")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n停止服务器...")
        if adk_proc:
            adk_proc.terminate()
        server.shutdown()


if __name__ == "__main__":
    main()
