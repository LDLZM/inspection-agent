"""图像处理工具 - Image loading, saving, and encoding tools."""

import base64
import os

from PIL import Image


def save_uploaded_image(image_base64: str, mime_type: str, output_dir: str) -> dict:
    """将上传的base64编码图像保存到本地磁盘。

    Args:
        image_base64: base64编码的图像数据。
        mime_type: 图像MIME类型，如 image/jpeg, image/png。
        output_dir: 保存目录路径。

    Returns:
        包含保存路径和图像信息的字典。
    """
    try:
        os.makedirs(output_dir, exist_ok=True)

        ext_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/bmp": ".bmp",
            "image/webp": ".webp",
        }
        ext = ext_map.get(mime_type, ".jpg")
        output_path = os.path.join(output_dir, f"inspection_input{ext}")

        image_data = base64.b64decode(image_base64)
        with open(output_path, "wb") as f:
            f.write(image_data)

        with Image.open(output_path) as img:
            width, height = img.size

        return {
            "status": "success",
            "image_path": output_path,
            "width": width,
            "height": height,
            "message": f"图像已保存: {output_path} ({width}x{height})",
        }
    except Exception as e:
        return {"status": "error", "message": f"保存图像失败: {str(e)}"}


def get_image_dimensions(image_path: str) -> dict:
    """获取图像的宽度和高度。

    Args:
        image_path: 图像文件路径。

    Returns:
        包含图像宽高的字典。
    """
    if not os.path.exists(image_path):
        return {"status": "error", "message": f"图像不存在: {image_path}"}
    try:
        with Image.open(image_path) as img:
            width, height = img.size
        return {"status": "success", "width": width, "height": height}
    except Exception as e:
        return {"status": "error", "message": str(e)}
