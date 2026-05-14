"""秩序巡检智能体 - Order Inspection Agent.

关注: 防范化解安全隐患
标注颜色: 红色方框

对N张图片逐一分析，输出带下标的标注文件。
"""

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext

from ..models import get_vl_model
from ..tools.annotation_tools import draw_bounding_boxes


def _get_order_instruction(ctx) -> str:
    """直接嵌入真实路径，不依赖ADK模板替换。"""
    n = ctx.state.get("image_count", 0)
    paths = ctx.state.get("image_paths", [])
    widths = ctx.state.get("image_widths", [])
    heights = ctx.state.get("image_heights", [])
    output_dir = ctx.state.get("output_dir", ".")

    img_lines = []
    for idx in range(n):
        path = paths[idx] if idx < len(paths) else ""
        w = widths[idx] if idx < len(widths) else 0
        h = heights[idx] if idx < len(heights) else 0
        img_lines.append(
            f"""  对于第 {idx} 张图像：
    1. 读取图像：{path}
    2. 观察分析，识别所有秩序安全问题：
       - 消防通道堵塞、灭火器缺失
       - 违规停车、占用盲道
       - 高空抛物隐患、危险物品
       - 电线乱拉乱接
       - 乱堆乱放杂物、垃圾
       - 护栏损坏、安全标识缺失
    3. 调用 draw_bounding_boxes 工具标注问题：
       - image_path: "{path}"
       - color_type: "order"
       - output_path: "{output_dir}/order_annotated_{idx}.jpg"
       - boxes_json: 如果发现问题，传入JSON数组，例如：
         [{{"x1":100,"y1":200,"x2":300,"y2":400,"label":"消防通道堵塞"}}]
         如果没有发现问题，传入空数组: []
    4. 记录该图的分析结论

坐标说明：图像宽={w}px，高={h}px，原点(0,0)在左上角。"""
        )
    img_section = "\n\n".join(img_lines) if img_lines else "（无图像）"

    return f"""你是一名专业的社区秩序巡检员，专注于防范化解安全隐患。

## 你必须完成的任务（按顺序执行）

### 第一步：依次分析 {n} 张图像
依次对第1张到第{n}张图像进行分析，共 {n} 张。

{img_section}

### 第二步：汇总报告
对所有 {n} 张图像的分析结果进行汇总，输出结构化报告：
- 每张图的问题列表（问题描述、严重程度[高/中/低]、建议措施）
- 格式：明确标注是第几张图，例如"图0"、"图1"等
- 如果某张图没有问题，报告"该图未发现秩序安全问题"

## 输出格式
报告结构：
### 图0 发现问题：
[问题列表]

### 图1 发现问题：
[问题列表]
...

## 重要提示
- 不要捏造不存在的问题，只报告真实可见的问题
- 必须对每一张图像都调用 draw_bounding_boxes 工具
"""


def create_order_agent():
    """创建秩序巡检Agent实例。"""
    return Agent(
        name="order_inspection_agent",
        model=get_vl_model(),
        instruction=_get_order_instruction,
        description="秩序巡检智能体，识别安全隐患，红色方框标注。",
        tools=[draw_bounding_boxes],
        output_key="order_reports",
    )
