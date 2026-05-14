"""
Photo Locator - 解析mvs.xml获取照片对应的相机姿态
"""

import os
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional


def extract_filename_from_path(path: str) -> str:
    """从Windows或Unix路径中提取文件名"""
    if isinstance(path, str):
        match = re.search(r"[^\\/]+$", path)
        if match:
            return match.group(0)
    return os.path.basename(path)


class PhotoLocator:
    def __init__(self, mvs_xml_path: str, cache_dir: Optional[str] = None):
        self.mvs_xml_path = mvs_xml_path
        self.cache_dir = cache_dir or os.path.dirname(mvs_xml_path)
        self._cache_path = os.path.join(self.cache_dir, "mvs_cache.json")
        self._data = None

    def _parse_mvs_xml(self) -> dict:
        """解析mvs.xml文件，提取相机姿态数据"""
        tree = ET.parse(self.mvs_xml_path)
        root = tree.getroot()

        photos = {}
        for photo_elem in root.iter("Photo"):
            image_path = photo_elem.find("ImagePath").text
            photo_name = extract_filename_from_path(image_path)

            pose_elem = photo_elem.find("Pose")
            if pose_elem is None:
                continue

            rot_elem = pose_elem.find("Rotation")
            center_elem = pose_elem.find("Center")

            rotation = {}
            if rot_elem is not None:
                for child in rot_elem:
                    rotation[child.tag] = float(child.text)

            center = {}
            if center_elem is not None:
                for child in center_elem:
                    center[child.tag] = float(child.text)

            near_depth = float(photo_elem.find("NearDepth").text)
            median_depth = float(photo_elem.find("MedianDepth").text)
            far_depth = float(photo_elem.find("FarDepth").text)

            photos[photo_name] = {
                "image_path": image_path,
                "rotation": rotation,
                "center": center,
                "near_depth": near_depth,
                "median_depth": median_depth,
                "far_depth": far_depth,
            }

        return photos

    def _get_camera_intrinsics(self) -> dict:
        """提取相机内参"""
        tree = ET.parse(self.mvs_xml_path)
        root = tree.getroot()

        photo_group = root.find(".//Photogroup")
        if photo_group is None:
            return {}

        return {
            "focal_length_pixels": float(photo_group.find("FocalLengthPixels").text),
            "principal_point": {
                "x": float(photo_group.find("PrincipalPoint/x").text),
                "y": float(photo_group.find("PrincipalPoint/y").text),
            },
            "image_width": int(photo_group.find("ImageDimensions/Width").text),
            "image_height": int(photo_group.find("ImageDimensions/Height").text),
        }

    def load(self, use_cache: bool = True) -> "PhotoLocator":
        """加载数据，使用缓存加速"""
        if use_cache and os.path.exists(self._cache_path):
            with open(self._cache_path, "r") as f:
                cache_data = json.load(f)
            self._data = cache_data
        else:
            self._data = {
                "photos": self._parse_mvs_xml(),
                "camera": self._get_camera_intrinsics(),
            }
            if use_cache:
                with open(self._cache_path, "w") as f:
                    json.dump(self._data, f, indent=2)

        return self

    def get_camera_pose(self, photo_name: str) -> Optional[dict]:
        """获取指定照片的相机姿态

        Args:
            photo_name: 照片文件名，如 "P1180141.JPG"

        Returns:
            包含相机位置和旋转的字典，如果未找到返回None
        """
        if self._data is None:
            self.load()

        if photo_name not in self._data["photos"]:
            return None

        return self._data["photos"][photo_name]

    def get_camera_extrinsics(self, photo_name: str) -> Optional[dict]:
        """获取相机的外参矩阵（4x4变换矩阵）

        Returns:
            外参矩阵字典，包含position和rotation，以及用于three.js的矩阵元素
        """
        pose = self.get_camera_pose(photo_name)
        if pose is None:
            return None

        center = pose["center"]
        rotation = pose["rotation"]

        position = [center["x"], center["y"], center["z"]]

        rot_matrix = [
            rotation["M_00"],
            rotation["M_01"],
            rotation["M_02"],
            rotation["M_10"],
            rotation["M_11"],
            rotation["M_12"],
            rotation["M_20"],
            rotation["M_21"],
            rotation["M_22"],
        ]

        look_at = self._compute_look_at(position, rot_matrix)
        up = self._compute_up_vector(rot_matrix)

        return {
            "position": position,
            "look_at": look_at,
            "up": up,
            "rotation_matrix": rot_matrix,
            "near_depth": pose["near_depth"],
            "median_depth": pose["median_depth"],
            "far_depth": pose["far_depth"],
        }

    def _compute_look_at(self, position: list, rot_matrix: list) -> list:
        """从旋转矩阵计算相机观察方向（相机看向-Z）"""
        forward = [-rot_matrix[2], -rot_matrix[5], -rot_matrix[8]]
        return [
            position[0] + forward[0],
            position[1] + forward[1],
            position[2] + forward[2],
        ]

    def _compute_up_vector(self, rot_matrix: list) -> list:
        """从旋转矩阵计算相机上向量"""
        return [rot_matrix[1], rot_matrix[4], rot_matrix[7]]

    def list_photos(self) -> list:
        """列出所有可用的照片名"""
        if self._data is None:
            self.load()
        return list(self._data["photos"].keys())

    def get_camera_info(self) -> dict:
        """获取相机内参信息"""
        if self._data is None:
            self.load()
        return self._data["camera"]

    def get_tie_points(self) -> dict:
        """解析TiePoints数据，返回照片映射表和3D点列表

        Returns:
            {
                "photo_id_map": {photo_id: "photo_name.jpg", ...},
                "tie_points": [
                    {"position": [x, y, z], "photo_ids": [id1, id2, ...]},
                    ...
                ]
            }
        """
        tree = ET.parse(self.mvs_xml_path)
        root = tree.getroot()

        photo_id_map = {}
        for photo_elem in root.iter("Photo"):
            photo_id = photo_elem.find("Id").text
            image_path = photo_elem.find("ImagePath").text
            photo_name = extract_filename_from_path(image_path)
            photo_id_map[photo_id] = photo_name

        tie_points = []
        for tie_point_elem in root.iter("TiePoint"):
            pos_elem = tie_point_elem.find("Position")
            position = [
                float(pos_elem.find("x").text),
                float(pos_elem.find("y").text),
                float(pos_elem.find("z").text),
            ]

            photo_ids = []
            for meas_elem in tie_point_elem.iter("Measurement"):
                photo_id = meas_elem.find("PhotoId").text
                photo_ids.append(int(photo_id))

            tie_points.append(
                {
                    "position": position,
                    "photo_ids": photo_ids,
                }
            )

        return {
            "photo_id_map": photo_id_map,
            "tie_points": tie_points,
        }


def create_locator(mvs_xml_path: str) -> PhotoLocator:
    """创建PhotoLocator实例的便捷函数"""
    locator = PhotoLocator(mvs_xml_path)
    locator.load()
    return locator


if __name__ == "__main__":
    locator = create_locator()

    photo_name = "P1180141.JPG"
    pose = locator.get_camera_pose(photo_name)

    if pose:
        print(f"Found pose for {photo_name}:")
        print(
            f"  Position: ({pose['center']['x']:.3f}, {pose['center']['y']:.3f}, {pose['center']['z']:.3f})"
        )
        print(f"  Near/Far Depth: {pose['near_depth']:.2f} / {pose['far_depth']:.2f}")
    else:
        print(f"Photo {photo_name} not found")
        print(f"Available photos: {locator.list_photos()[:5]}...")
