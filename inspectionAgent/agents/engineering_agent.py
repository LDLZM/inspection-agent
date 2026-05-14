"""工程巡检智能体 - Engineering Inspection Agent.

关注: 检查基础设施情况
标注颜色: 绿色方框

对N张图片逐一分析，输出带下标的标注文件。
"""

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext

from ..models import get_vl_model
from ..tools.annotation_tools import draw_bounding_boxes


def _get_engineering_instruction(ctx) -> str:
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
    2. 观察分析，识别所有基础设施问题：
       - 墙面裂缝、外墙脱落、渗水
       - 路面破损、坑洼积水
       - 管道泄漏、排水沟堵塞
       - 路灯不亮、灯杆倾斜
       - 护栏锈蚀变形、座椅损坏
       - 电线杆倾斜、配电箱损坏
       - 花坛破损、树木倾倒隐患
    3. 调用 draw_bounding_boxes 工具标注问题：
       - image_path: "{path}"
       - color_type: "engineering"
       - output_path: "{output_dir}/engineering_annotated_{idx}.jpg"
       - boxes_json: 如果发现问题，传入JSON数组，例如：
         [{{"x1":50,"y1":300,"x2":250,"y2":500,"label":"路面破损"}}]
         如果没有发现问题，传入空数组: []
    4. 记录该图的分析结论

坐标说明：图像宽={w}px，高={h}px，原点(0,0)在左上角。"""
        )
    img_section = "\n\n".join(img_lines) if img_lines else "（无图像）"

    return f"""你是一名专业的社区工程巡检员，专注于检查基础设施情况。

## 你必须完成的任务（按顺序执行）

### 第一步：依次分析 {n} 张图像
依次对第1张到第{n}张图像进行分析，共 {n} 张。

{img_section}

### 第二步：汇总报告
对所有 {n} 张图像的分析结果进行汇总，输出结构化报告：
- 每张图的问题列表（问题描述、严重程度[高/中/低]、维修建议）
- 格式：明确标注是第几张图，例如"图0"、"图1"等
- 如果某张图没有问题，报告"该图未发现基础设施问题"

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


def create_engineering_agent():
    """创建工程巡检Agent实例。"""
    return Agent(
        name="engineering_inspection_agent",
        model=get_vl_model(),
        instruction=_get_engineering_instruction,
        description="工程巡检智能体，检查基础设施状况，绿色方框标注。",
        tools=[draw_bounding_boxes],
        output_key="engineering_reports",
    )
