"""
Viewer Generator - 生成交互式3D可视化HTML
"""

import os
import sys
import json
from pathlib import Path
from typing import Optional

try:
    from .photo_locator import PhotoLocator, create_locator
except ImportError:
    from photo_locator import PhotoLocator, create_locator


DEFAULT_CONFIG = {
    "template_path": "/home/ldl/project/photo_viewer/templates/viewer_template.html",
    "http_base": "http://localhost:8765",
}


class ViewerGenerator:
    def __init__(
        self,
        locator: PhotoLocator,
        config: Optional[dict] = None,
    ):
        self.config = {**DEFAULT_CONFIG, **(config or {})}
        self.locator = locator

        os.makedirs(self.config["output_path"], exist_ok=True)

    def _path_to_http_url(self, local_path: str) -> str:
        """将本地路径转换为HTTP URL

        例如: /home/ldl/project/mipmap_project/...
              -> http://localhost:8765/mipmap_project/...
        """
        project_root = "/home/ldl/project"
        if local_path.startswith(project_root):
            normalized = local_path[len(project_root) :]
        else:
            normalized = local_path
        normalized = normalized.replace("\\", "/").lstrip("/").rstrip("/")
        return f"{self.config['http_base']}/{normalized}"

    def generate(
        self,
        photo_name: str,
        output_filename: Optional[str] = None,
        use_http: bool = True,
    ) -> dict:
        """生成可视化HTML文件

        Args:
            photo_name: 照片文件名，如 "P1180141.JPG"
            output_filename: 输出文件名，默认使用照片名
            use_http: 是否使用HTTP URL（需要本地HTTP服务器）

        Returns:
            包含生成结果的字典
        """
        if not output_filename:
            output_filename = photo_name.rsplit(".", 1)[0] + ".html"

        output_path = os.path.join(self.config["output_path"], output_filename)

        pose = self.locator.get_camera_pose(photo_name)
        if pose is None:
            raise ValueError(f"Photo {photo_name} not found in mvs.xml")

        extr = self.locator.get_camera_extrinsics(photo_name)

        template_path = self.config["template_path"]
        with open(template_path, "r") as f:
            template = f.read()

        pos = extr["position"]
        look_at = extr["look_at"]

        html_content = template.replace("{{PHOTO_NAME}}", photo_name)

        if use_http:
            photo_url = self._path_to_http_url(
                os.path.join(self.config["images_path"], photo_name)
            )
            model_path = self._path_to_http_url(self.config["model_path"]) + "/"
        else:
            photo_url = f"file://{os.path.join(self.config['images_path'], photo_name)}"
            model_path = self.config["model_path"].replace("\\", "/") + "/"

        html_content = html_content.replace("{{PHOTO_URL}}", photo_url)
        html_content = html_content.replace("{{MODEL_PATH}}", model_path)

        html_content = html_content.replace("{{CAM_X}}", f"{pos[0]:.4f}")
        html_content = html_content.replace("{{CAM_Y}}", f"{pos[1]:.4f}")
        html_content = html_content.replace("{{CAM_Z}}", f"{pos[2]:.4f}")

        html_content = html_content.replace("{{LOOK_AT_X}}", f"{look_at[0]:.4f}")
        html_content = html_content.replace("{{LOOK_AT_Y}}", f"{look_at[1]:.4f}")
        html_content = html_content.replace("{{LOOK_AT_Z}}", f"{look_at[2]:.4f}")

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        project_root = "/home/ldl/project"
        rel_output_path = os.path.relpath(self.config["output_path"], project_root)
        rel_output_path = rel_output_path.replace("\\", "/")

        html_url = f"{self.config['http_base']}/{rel_output_path}/{output_filename}"

        return {
            "html_path": output_path,
            "html_url": html_url,
            "photo_name": photo_name,
            "camera_position": pos,
            "camera_look_at": look_at,
            "near_depth": extr["near_depth"],
            "far_depth": extr["far_depth"],
            "rotation_matrix": extr["rotation_matrix"],
            "server_command": f"cd /home/ldl/project && python3 -m http.server {self.config['http_base'].split(':')[-1]}",
            "viewer_url": html_url,
        }

    def generate_multiple(
        self,
        photo_names: list,
        output_filename: str = "multi_viewer.html",
        use_http: bool = True,
    ) -> dict:
        """生成多照片可视化HTML文件

        Args:
            photo_names: 照片文件名列表
            output_filename: 输出文件名
            use_http: 是否使用HTTP URL

        Returns:
            包含生成结果的字典
        """
        output_path = os.path.join(self.config["output_path"], output_filename)

        template_path = self.config["template_path"]
        with open(template_path, "r") as f:
            template = f.read()

        tie_points_data = self.locator.get_tie_points()
        tie_points_path = os.path.join(self.config["output_path"], "tie_points.json")
        with open(tie_points_path, "w") as f:
            json.dump(tie_points_data, f)

        cameras_data = []
        for photo_name in photo_names:
            pose = self.locator.get_camera_pose(photo_name)
            if pose is None:
                continue
            extr = self.locator.get_camera_extrinsics(photo_name)
            if use_http:
                photo_url = self._path_to_http_url(
                    os.path.join(self.config["images_path"], photo_name)
                )
            else:
                photo_url = (
                    f"file://{os.path.join(self.config['images_path'], photo_name)}"
                )
            cameras_data.append(
                {
                    "name": photo_name,
                    "position": extr["position"],
                    "look_at": extr["look_at"],
                    "up": extr["up"],
                    "photo_url": photo_url,
                }
            )

        if use_http:
            model_path = self._path_to_http_url(self.config["model_path"]) + "/"
        else:
            model_path = self.config["model_path"].replace("\\", "/") + "/"

        first_cam = cameras_data[0] if cameras_data else None

        html_content = template.replace("{{MODEL_PATH}}", model_path)
        html_content = html_content.replace(
            "{{PHOTO_NAME}}", f"{len(cameras_data)} photos"
        )
        html_content = html_content.replace("{{CAMERAS_COUNT}}", str(len(cameras_data)))

        if first_cam:
            html_content = html_content.replace(
                "{{CAM_X}}", f"{first_cam['position'][0]:.4f}"
            )
            html_content = html_content.replace(
                "{{CAM_Y}}", f"{first_cam['position'][1]:.4f}"
            )
            html_content = html_content.replace(
                "{{CAM_Z}}", f"{first_cam['position'][2]:.4f}"
            )
            html_content = html_content.replace(
                "{{LOOK_AT_X}}", f"{first_cam['look_at'][0]:.4f}"
            )
            html_content = html_content.replace(
                "{{LOOK_AT_Y}}", f"{first_cam['look_at'][1]:.4f}"
            )
            html_content = html_content.replace(
                "{{LOOK_AT_Z}}", f"{first_cam['look_at'][2]:.4f}"
            )
        else:
            html_content = html_content.replace("{{CAM_X}}", "0")
            html_content = html_content.replace("{{CAM_Y}}", "0")
            html_content = html_content.replace("{{CAM_Z}}", "0")
            html_content = html_content.replace("{{LOOK_AT_X}}", "0")
            html_content = html_content.replace("{{LOOK_AT_Y}}", "0")
            html_content = html_content.replace("{{LOOK_AT_Z}}", "0")

        cameras_json = json.dumps(cameras_data)
        html_content = html_content.replace("{{CAMERAS_DATA}}", cameras_json)

        tie_points_url = (
            f"{self.config['http_base']}/photo_viewer/output/tie_points.json"
        )
        html_content = html_content.replace("{{TIE_POINTS_URL}}", tie_points_url)

        images_base_url = self._path_to_http_url(self.config["images_path"])
        html_content = html_content.replace(
            "{{IMAGES_BASE_URL}}", images_base_url + "/"
        )

        project_root = "/home/ldl/project"
        rel_output_path = os.path.relpath(self.config["output_path"], project_root)
        rel_output_path = rel_output_path.replace("\\", "/")
        html_url = f"{self.config['http_base']}/{rel_output_path}/{output_filename}"

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        return {
            "html_path": output_path,
            "html_url": html_url,
            "cameras_count": len(cameras_data),
            "server_command": f"cd /home/ldl/project && python3 -m http.server {self.config['http_base'].split(':')[-1]}",
            "viewer_url": html_url,
        }

    def list_available_photos(self) -> list:
        """列出所有可用的照片"""
        return self.locator.list_photos()


def create_generator(config: Optional[dict] = None) -> ViewerGenerator:
    """创建生成器实例的便捷函数"""
    return ViewerGenerator(config=config)


if __name__ == "__main__":
    generator = create_generator()

    photo_name = "P1180141.JPG"
    result = generator.generate(photo_name)

    print(f"Generated: {result['html_path']}")
    print(f"Photo: {result['photo_name']}")
    print(
        f"Camera position: ({result['camera_position'][0]:.3f}, "
        f"{result['camera_position'][1]:.3f}, {result['camera_position'][2]:.3f})"
    )
    print()
    print("To view:")
    print(f"  1. Start server: {result['server_command']}")
    print(f"  2. Open in browser: {result['viewer_url']}")
