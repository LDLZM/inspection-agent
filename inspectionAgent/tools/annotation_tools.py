"""标注工具 - Bounding box annotation tools for inspection images.

颜色规范:
    - 秩序巡检: 红色 (255, 0, 0)
    - 工程巡检: 绿色 (0, 255, 0)
    - 装修巡检: 蓝色 (0, 0, 255)

每张标注图输出两个文件:
    - xxx_annotated.jpg  完整预览图（原图 + 标注）
    - xxx_annotated_layer.png  透明标注图层（仅框线和标签，背景透明）
合并时使用透明图层叠加，避免后面的标注覆盖前面的。
"""

import ast
import json
import os
import re

from PIL import Image, ImageDraw, ImageFont


def _parse_json_robust(text):
    """鲁棒解析JSON/类JSON数组字符串，支持截断输入。"""
    if isinstance(text, list):
        return text
    if not isinstance(text, str):
        return []
    text = text.strip()
    if not text:
        return []

    # 尝试标准JSON解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 尝试ast.literal_eval（Python列表字面量）
    try:
        return ast.literal_eval(text)
    except Exception:
        pass

    # 尝试从可能截断的字符串中提取JSON数组
    # 方法：用正则找到 [...] 部分，然后尝试补全
    m = re.search(r'\[.*\]', text, re.DOTALL)
    if m:
        candidate = m.group(0)
        # 尝试补全截断的数组
        for suffix in ['', ']', '"]', '"])', '}']:
            try:
                return json.loads(candidate + suffix)
            except Exception:
                pass

    return []


# 颜色映射
COLOR_MAP = {
    "order": (255, 0, 0),        # 秩序巡检 - 红色
    "engineering": (0, 255, 0),  # 工程巡检 - 绿色
    "renovation": (0, 0, 255),   # 装修巡检 - 蓝色
}

# 中文标签
LABEL_PREFIX = {
    "order": "[秩序]",
    "engineering": "[工程]",
    "renovation": "[装修]",
}


def _load_font(img_size):
    """加载字体，返回 (font, font_size)。"""
    font_size = max(16, min(img_size[0], img_size[1]) // 40)
    font_paths = [
        os.path.expanduser("~/.fonts/NotoSansSC.ttf"),
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in font_paths:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, font_size), font_size
            except Exception:
                continue
    return ImageFont.load_default(), font_size


def _draw_boxes_on(draw, boxes, color, prefix, font, img_width, img_height):
    """在给定的 ImageDraw 对象上绘制标注框和标签。返回绘制数量。"""
    line_width = max(2, min(img_width, img_height) // 200)
    drawn_count = 0

    for box in boxes:
        try:
            if isinstance(box, dict):
                x1 = int(box.get("x1", box.get("left", 0)))
                y1 = int(box.get("y1", box.get("top", 0)))
                x2 = int(box.get("x2", box.get("right", 0)))
                y2 = int(box.get("y2", box.get("bottom", 0)))
                label = str(box.get("label", box.get("description", "问题")))
            elif isinstance(box, (list, tuple)) and len(box) >= 4:
                x1, y1, x2, y2 = int(box[0]), int(box[1]), int(box[2]), int(box[3])
                label = str(box[4]) if len(box) > 4 else "问题"
            else:
                continue

            x1 = max(0, min(x1, img_width))
            y1 = max(0, min(y1, img_height))
            x2 = max(0, min(x2, img_width))
            y2 = max(0, min(y2, img_height))

            if x1 >= x2 or y1 >= y2:
                continue

            # 矩形框
            draw.rectangle([x1, y1, x2, y2], outline=color, width=line_width)

            # 标签背景 + 文字
            label_text = f"{prefix} {label}"
            bbox = font.getbbox(label_text)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            label_y = y1 - text_h - 4
            if label_y < 0:
                label_y = y1 + 2

            draw.rectangle(
                [x1, label_y, x1 + text_w + 6, label_y + text_h + 4],
                fill=color,
            )
            draw.text(
                (x1 + 3, label_y + 2),
                label_text,
                fill=(255, 255, 255),
                font=font,
            )
            drawn_count += 1
        except (ValueError, TypeError):
            continue

    return drawn_count


def draw_bounding_boxes(image_path: str, boxes_json: str, color_type: str, output_path: str) -> dict:
    """在巡检图像上绘制带颜色的方框标注发现的问题。

    同时输出:
    - output_path: 完整预览图（原图 + 标注，JPG）
    - output_path 同目录下 xxx_layer.png: 透明标注图层（仅框线和标签）

    Args:
        image_path: 原始巡检图像路径。
        boxes_json: JSON格式的标注框数组，每个元素包含x1,y1,x2,y2,label字段。
            示例: [{"x1":100,"y1":200,"x2":300,"y2":400,"label":"消防通道堵塞"}]
        color_type: 标注颜色类型，可选值: order(红色/秩序), engineering(绿色/工程), renovation(蓝色/装修)。
        output_path: 标注后图像的保存路径。

    Returns:
        包含标注结果信息的字典。
    """
    if not os.path.exists(image_path):
        return {"status": "error", "message": f"图像文件不存在: {image_path}"}

    color_alias = {
        "red": "order", "秩序": "order",
        "green": "engineering", "工程": "engineering",
        "blue": "renovation", "装修": "renovation",
    }
    color_type = color_alias.get(color_type, color_type)

    if color_type not in COLOR_MAP:
        return {
            "status": "error",
            "message": f"无效的颜色类型: {color_type}，可选: order, engineering, renovation",
        }

    if isinstance(boxes_json, list):
        boxes = boxes_json
    elif isinstance(boxes_json, str):
        boxes_json = boxes_json.strip()
        if not boxes_json:
            return {"status": "error", "message": "boxes_json 为空"}
        try:
            boxes = _parse_json_robust(boxes_json)
        except Exception:
            return {"status": "error", "message": f"boxes_json 解析失败: {boxes_json[:100]}"}
        if not isinstance(boxes, list):
            return {"status": "error", "message": f"boxes_json 应为数组类型"}
    else:
        return {"status": "error", "message": f"boxes_json类型错误: {type(boxes_json)}"}

    if not boxes:
        return {
            "status": "success",
            "message": "未发现问题，无需标注",
            "output_path": image_path,
            "box_count": 0,
        }

    try:
        base_img = Image.open(image_path).convert("RGB")
        w, h = base_img.size
        color = COLOR_MAP[color_type]
        prefix = LABEL_PREFIX[color_type]
        font, _ = _load_font(base_img.size)

        # 1) 完整预览图（原图 + 标注）
        preview_img = base_img.copy()
        draw_preview = ImageDraw.Draw(preview_img)
        drawn_count = _draw_boxes_on(draw_preview, boxes, color, prefix, font, w, h)

        os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
        preview_img.save(output_path, quality=95)

        # 2) 透明标注图层（仅框线和标签，背景全透明）
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw_layer = ImageDraw.Draw(layer)
        # 在透明图层上绘制同样的标注，颜色带完全不透明的 alpha
        _draw_boxes_on(draw_layer, boxes, color + (255,), prefix, font, w, h)

        base_name = os.path.splitext(output_path)[0]
        layer_path = f"{base_name}_layer.png"
        layer.save(layer_path)

        return {
            "status": "success",
            "output_path": output_path,
            "layer_path": layer_path,
            "box_count": drawn_count,
            "color_type": color_type,
            "message": f"已在图像上标注 {drawn_count} 个{LABEL_PREFIX[color_type]}问题",
        }
    except Exception as e:
        return {"status": "error", "message": f"标注失败: {str(e)}"}


def merge_annotated_images(
    base_image_path: str,
    annotation_paths_json: str,
    output_path: str,
) -> dict:
    """将多个标注图层合并到一张图像上，生成综合标注图。

    优先使用透明标注图层 (xxx_layer.png)，如果不存在则
    回退到像素差异检测方式。

    Args:
        base_image_path: 原始基础图像路径。
        annotation_paths_json: JSON格式的标注图像路径数组。
            示例: ["output/order_annotated.jpg","output/eng_annotated.jpg","output/reno_annotated.jpg"]
        output_path: 合并后图像的保存路径。

    Returns:
        包含合并结果信息的字典。
    """
    if not os.path.exists(base_image_path):
        return {"status": "error", "message": f"基础图像不存在: {base_image_path}"}

    if isinstance(annotation_paths_json, list):
        paths = annotation_paths_json
    elif isinstance(annotation_paths_json, str):
        annotation_paths_json = annotation_paths_json.strip()
        if not annotation_paths_json:
            return {"status": "error", "message": "annotation_paths_json 为空"}
        try:
            paths = _parse_json_robust(annotation_paths_json)
        except Exception:
            return {"status": "error", "message": f"无法解析 annotation_paths_json: {annotation_paths_json[:100]}"}
        if not isinstance(paths, list):
            return {"status": "error", "message": f"annotation_paths_json 应为数组类型"}
    else:
        return {"status": "error", "message": f"参数类型错误: {type(annotation_paths_json)}"}

    try:
        base_img = Image.open(base_image_path).convert("RGBA")
        result = base_img.copy()

        merged_count = 0
        for ann_path in paths:
            if not os.path.exists(ann_path):
                continue

            # 优先查找对应的透明图层文件
            base_name = os.path.splitext(ann_path)[0]
            layer_path = f"{base_name}_layer.png"

            if os.path.exists(layer_path):
                # 使用透明图层直接叠加
                layer = Image.open(layer_path).convert("RGBA")
                if layer.size != base_img.size:
                    layer = layer.resize(base_img.size, Image.LANCZOS)
                result = Image.alpha_composite(result, layer)
                merged_count += 1
            else:
                # 回退：像素差异检测（带阈值容忍 JPEG 压缩噪声）
                ann_img = Image.open(ann_path).convert("RGB")
                if ann_img.size != base_img.size:
                    ann_img = ann_img.resize(base_img.size, Image.LANCZOS)

                base_rgb = base_img.convert("RGB")
                base_pixels = base_rgb.load()
                ann_pixels = ann_img.load()
                result_pixels = result.load()

                threshold = 30  # 容忍 JPEG 压缩引起的微小差异
                for x in range(base_img.width):
                    for y in range(base_img.height):
                        bp = base_pixels[x, y]
                        ap = ann_pixels[x, y]
                        diff = abs(bp[0] - ap[0]) + abs(bp[1] - ap[1]) + abs(bp[2] - ap[2])
                        if diff > threshold:
                            result_pixels[x, y] = (ap[0], ap[1], ap[2], 255)
                merged_count += 1

        os.makedirs(
            os.path.dirname(output_path) if os.path.dirname(output_path) else ".",
            exist_ok=True,
        )
        result.convert("RGB").save(output_path, quality=95)

        return {
            "status": "success",
            "output_path": output_path,
            "merged_count": merged_count,
            "message": f"已合并 {merged_count} 个标注图层",
        }
    except Exception as e:
        return {"status": "error", "message": f"合并失败: {str(e)}"}
