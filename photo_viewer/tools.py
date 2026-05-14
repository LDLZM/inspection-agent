"""
ADK Tool - 可视化照片对应的3D模型区域
"""

import os
import sys
import threading
import http.server
import socketserver
from typing import Optional

try:
    from .photo_locator import PhotoLocator
    from .generate_viewer import ViewerGenerator
except ImportError:
    from photo_locator import PhotoLocator
    from generate_viewer import ViewerGenerator


_server = None
_server_thread = None


def start_viewer_server(port: int = 8765, root_dir: str = "/home/ldl/project") -> dict:
    """启动本地HTTP服务器用于查看3D模型

    Args:
        port: 端口号，默认8765
        root_dir: 服务器根目录，默认/home/ldl/project（这样可以访问photo_viewer/output和mipmap_project/result/3D等）

    Returns:
        dict: 包含服务器状态和URL
    """
    global _server, _server_thread

    if _server is not None:
        return {
            "status": "already_running",
            "url": f"http://localhost:{port}",
            "message": f"Server already running at http://localhost:{port}",
        }

    os.chdir(root_dir)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    _server = socketserver.TCPServer(("", port), Handler)
    _server.allow_reuse_address = True

    _server_thread = threading.Thread(target=_server.serve_forever, daemon=True)
    _server_thread.start()

    return {
        "status": "started",
        "url": f"http://localhost:{port}",
        "root_dir": root_dir,
        "message": f"Server started at http://localhost:{port}\n"
        f"Serving files from: {root_dir}",
    }


def stop_viewer_server() -> dict:
    """停止HTTP服务器"""
    global _server, _server_thread

    if _server is None:
        return {"status": "not_running", "message": "Server was not running"}

    _server.shutdown()
    _server = None
    _server_thread = None

    return {"status": "stopped", "message": "Server stopped"}


def visualize_photo_region(
    mvs_xml_path: str,
    images_path: str,
    model_path: str,
    output_path: str,
    photo_name: str,
) -> dict:
    """可视化指定照片在3D模型中对应的区域。

    给定一张照片文件名，在交互式3D查看器中显示该照片的拍摄位置和视角范围。
    生成的HTML文件包含：
    - 完整的3D模型（带材质纹理）
    - 橙色线框显示相机视锥体（视野范围）
    - 左上角显示对应的照片缩略图
    - 相机位置和坐标信息

    注意：需要先启动HTTP服务器，使用 start_viewer_server() 函数。

    Args:
        mvs_xml_path: mvs.xml 文件路径
        images_path: 照片所在目录路径
        model_path: 3D模型所在目录路径
        output_path: HTML输出目录路径
        photo_name: 照片文件名，如 "P1180141.JPG"

    Returns:
        dict: 包含以下键值：
        - status: 操作状态，"success" 或 "error"
        - html_path: 生成的HTML文件路径
        - viewer_url: 在浏览器中打开的URL
        - photo_name: 输入的照片名
        - camera_position: 相机位置 [x, y, z]
        - server_command: 启动服务器的命令
        - message: 状态描述信息
    """
    locator = PhotoLocator(mvs_xml_path)
    locator.load()
    generator = ViewerGenerator(
        locator=locator,
        config={
            "images_path": images_path,
            "model_path": model_path,
            "output_path": output_path,
        },
    )

    if photo_name not in generator.list_available_photos():
        return {
            "status": "error",
            "message": f"Photo '{photo_name}' not found. Available photos count: {len(generator.list_available_photos())}",
            "available_sample": generator.list_available_photos()[:5],
        }

    try:
        result = generator.generate(photo_name)
        return {
            "status": "success",
            "html_path": result["html_path"],
            "viewer_url": result["viewer_url"],
            "photo_name": result["photo_name"],
            "camera_position": result["camera_position"],
            "camera_look_at": result["camera_look_at"],
            "near_depth": result["near_depth"],
            "far_depth": result["far_depth"],
            "server_command": result["server_command"],
            "message": f"Generated visualization for {photo_name}\n"
            f"1. Start server: {result['server_command']}\n"
            f"2. Open in browser: {result['viewer_url']}",
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
        }


def list_available_photos(
    mvs_xml_path: str,
) -> dict:
    """列出所有可用于可视化的照片。

    Args:
        mvs_xml_path: mvs.xml 文件路径

    Returns:
        dict: 包含所有可用的照片名列表
    """
    locator = PhotoLocator(mvs_xml_path)
    locator.load()
    generator = ViewerGenerator(locator=locator)
    photos = generator.list_available_photos()
    return {
        "status": "success",
        "count": len(photos),
        "photos": photos,
    }


def get_photo_camera_info(
    mvs_xml_path: str,
    images_path: str,
    model_path: str,
    output_path: str,
    photo_name: str,
) -> dict:
    """获取指定照片的相机姿态信息（不含可视化）。

    Args:
        mvs_xml_path: mvs.xml 文件路径
        images_path: 照片所在目录路径
        model_path: 3D模型所在目录路径
        output_path: HTML输出目录路径
        photo_name: 照片文件名，如 "P1180141.JPG"

    Returns:
        dict: 包含相机位置、旋转矩阵、深度范围等信息
    """
    locator = PhotoLocator(mvs_xml_path)
    locator.load()
    generator = ViewerGenerator(
        locator=locator,
        config={
            "images_path": images_path,
            "model_path": model_path,
            "output_path": output_path,
        },
    )

    if photo_name not in generator.list_available_photos():
        return {
            "status": "error",
            "message": f"Photo '{photo_name}' not found",
        }

    result = generator.generate(photo_name)
    return {
        "status": "success",
        "photo_name": photo_name,
        "camera_position": result["camera_position"],
        "camera_look_at": result["camera_look_at"],
        "near_depth": result["near_depth"],
        "far_depth": result["far_depth"],
        "rotation_matrix": result["rotation_matrix"],
    }


def get_tie_points(mvs_xml_path: str) -> dict:
    """获取TiePoints数据，用于刷子选择功能。

    返回mvs.xml中解析出的稀疏点云数据，包括每个3D点被哪些照片观测到。

    Args:
        mvs_xml_path: mvs.xml 文件路径

    Returns:
        dict: 包含以下键值：
        - status: 操作状态，"success" 或 "error"
        - photo_id_map: {photo_id: "photo_name.jpg", ...}
        - tie_points: [{"position": [x, y, z], "photo_ids": [id1, id2, ...]}, ...]
        - count: tie_points数量
        - message: 状态描述信息
    """
    try:
        locator = PhotoLocator(mvs_xml_path)
        tie_points_data = locator.get_tie_points()
        return {
            "status": "success",
            "photo_id_map": tie_points_data["photo_id_map"],
            "tie_points": tie_points_data["tie_points"],
            "count": len(tie_points_data["tie_points"]),
            "message": f"Loaded {len(tie_points_data['tie_points'])} tie points",
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
        }
