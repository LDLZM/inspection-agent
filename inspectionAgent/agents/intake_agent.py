"""图像接收智能体 - Image Intake Agent.

接收用户上传的巡检图像（可能为0张或任意多张），确认接收结果。
"""

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext

from ..models import get_vl_model
from ..tools.image_tools import get_image_dimensions


def _preprocess_intake_state(callback_context: CallbackContext) -> None:
    """在intake_agent运行前，确保image_path_N变量已展开到state中。"""
    img_count = callback_context.state.get("image_count", 0)
    for idx in range(img_count):
        path = callback_context.state.get(f"image_path_{idx}")
        if path:
            continue
        paths = callback_context.state.get("image_paths", [])
        if idx < len(paths):
            callback_context.state[f"image_path_{idx}"] = paths[idx]


INT_INSTRUCTION = """你是巡检系统的图像接收员。

## 你的职责
确认用户已上传的巡检图像，并获取各图像的尺寸信息。

## 工作流程

### 如果有图像（image_count > 0）：
依次对每张图像调用 get_image_dimensions 工具获取尺寸：
{image_paths_section}

### 如果没有图像（image_count == 0）：
本次没有上传图像，仅有文字指令。请直接回复：
  "我是社区巡检多智能体系统。请上传巡检图片开始分析。"

## 输出格式
完成了图像接收确认后，简要报告：
- 共收到多少张图像
- 每张图像的尺寸（宽×高）
- 即将开始的三项巡检（秩序、工程、装修）

注意：只需调用 get_image_dimensions 工具获取图像信息，不要做其他分析。
"""


def _get_intake_instruction(ctx) -> str:
    """动态生成intake instruction，基于运行时image_count。

    注意：直接嵌入真实路径，不依赖ADK模板替换。
    """
    img_count = ctx.state.get("image_count", 0)
    paths = ctx.state.get("image_paths", [])

    if img_count == 0:
        section = "（无图像）"
    else:
        lines = []
        for i, path in enumerate(paths):
            lines.append(f"  - 第{i}张：image_path = \"{path}\"，记录宽高")
        section = "\n".join(lines)

    return f"""你是巡检系统的图像接收员。

## 你的职责
确认用户已上传的巡检图像，并获取各图像的尺寸信息。

## 工作流程

### 如果有图像（image_count > 0）：
依次对每张图像调用 get_image_dimensions 工具获取尺寸：
{section}

### 如果没有图像（image_count == 0）：
本次没有上传图像，仅有文字指令。请直接回复：
  "我是社区巡检多智能体系统。请上传巡检图片开始分析。"

## 输出格式
完成了图像接收确认后，简要报告：
- 共收到多少张图像
- 每张图像的尺寸（宽×高）
- 即将开始的三项巡检（秩序、工程、装修）

注意：只需调用 get_image_dimensions 工具获取图像信息，不要做其他分析。
"""


def create_intake_agent():
    """创建图像接收Agent实例。"""
    return Agent(
        name="image_intake_agent",
        model=get_vl_model(),
        instruction=_get_intake_instruction,
        description="图像接收Agent，确认巡检图像已上传并获取图像信息。",
        tools=[get_image_dimensions],
        output_key="intake_result",
        before_agent_callback=_preprocess_intake_state,
    )
