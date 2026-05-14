"""管理巡检智能体 - Management Agent for report aggregation.

汇总所有巡检报告，生成综合巡检报告并保存。
支持多图：每张图的标注分别合并，生成多图章节HTML报告。
"""

import json

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext

from ..models import get_text_model
from ..tools.annotation_tools import merge_annotated_images
from ..tools.report_tools import (
    save_final_report,
    get_current_time,
)


def _preprocess_management_state(callback_context: CallbackContext) -> None:
    """在管理Agent运行前，预处理state中的报告数据。

    将 inspection agents 通过 output_key 写入的文本报告，
    解析为 JSON 字符串，供 instruction 模板直接引用。
    """
    order_raw = callback_context.state.get("order_reports", "")
    eng_raw = callback_context.state.get("engineering_reports", "")
    reno_raw = callback_context.state.get("renovation_reports", "")

    try:
        callback_context.state["_order_reports_json"] = json.dumps(
            json.loads(order_raw) if order_raw.startswith("{") else {},
            ensure_ascii=False
        )
    except Exception:
        callback_context.state["_order_reports_json"] = "{}"

    try:
        callback_context.state["_engineering_reports_json"] = json.dumps(
            json.loads(eng_raw) if eng_raw.startswith("{") else {},
            ensure_ascii=False
        )
    except Exception:
        callback_context.state["_engineering_reports_json"] = "{}"

    try:
        callback_context.state["_renovation_reports_json"] = json.dumps(
            json.loads(reno_raw) if reno_raw.startswith("{") else {},
            ensure_ascii=False
        )
    except Exception:
        callback_context.state["_renovation_reports_json"] = "{}"


MANAGEMENT_INSTRUCTION = """你是社区巡检管理负责人，负责汇总各项巡检结果并生成综合巡检报告。

## 当前状态
- 图片数量: {image_count}
- output_dir: {output_dir}

## 工作流程

### 第一步: 获取真实时间
调用 get_current_time 工具获取当前真实时间，记录 datetime 字段用于报告。

### 第二步: 逐张合并标注图像
对第 i 张图（i 从 0 到 {image_count_minus_1}）执行：
  1. 构建标注文件路径（不存在的跳过）：
     ["{output_dir}/order_annotated_{{i}}.jpg",
      "{output_dir}/engineering_annotated_{{i}}.jpg",
      "{output_dir}/renovation_annotated_{{i}}.jpg"]
  2. 调用 merge_annotated_images:
     - base_image_path: "{output_dir}/inspection_input_{{i}}.jpg"
     - annotation_paths_json: 上述数组的JSON格式
     - output_path: "{output_dir}/merged_annotated_{{i}}.jpg"

### 第三步: 生成综合HTML报告
调用 save_final_report，参数如下：
  - title: "社区巡检综合报告"
  - summary: 综合分析评估（使用真实时间），概述各图发现的问题概况
  - annotated_images: JSON数组，每张图对应一个相对路径，如
    '["merged_annotated_0.jpg","merged_annotated_1.jpg"]'
  - reports: JSON数组，每张图对应一个对象：
    '[{{"order":"...","engineering":"...","renovation":"..."}}, ...]'
  - output_dir: "{output_dir}"

## 各图报告内容（已解析为JSON格式）
秩序报告: {order_reports_json}
工程报告: {engineering_reports_json}
装修报告: {renovation_reports_json}

## 报告格式要求
1. **总体概述**: 本次巡检时间、图片数量、各图问题总数
2. **各图章节**: 每张图一个独立章节，含合并标注图（用相对路径如 "merged_annotated_0.jpg"）和三类报告
3. **标注图引用**: 使用相对路径，不要用绝对路径

## 注意事项
- 必须先调用 get_current_time 获取真实时间
- annotated_images 和 reports 使用 JSON 字符串格式传入
- 如果某张图某类报告为空，如实填写
"""


def _get_management_instruction(ctx: CallbackContext) -> str:
    """直接嵌入所有实际路径和值，不依赖ADK模板替换。"""
    n = ctx.state.get("image_count", 0)
    paths = ctx.state.get("image_paths", [])
    widths = ctx.state.get("image_widths", [])
    heights = ctx.state.get("image_heights", [])
    od = ctx.state.get("output_dir", ".")
    order_json = ctx.state.get("_order_reports_json", "{}")
    eng_json = ctx.state.get("_engineering_reports_json", "{}")
    reno_json = ctx.state.get("_renovation_reports_json", "{}")

    merge_steps = []
    for i in range(n):
        img_path = paths[i] if i < len(paths) else "（无）"
        w = widths[i] if i < len(widths) else 0
        h = heights[i] if i < len(heights) else 0
        merge_steps.append(f"""对第 {i} 张图：
  - 基础图像：{img_path}（尺寸：{w}×{h}）
  - 调用 merge_annotated_images:
    • base_image_path: "{img_path}"
    • annotation_paths_json: '["{od}/order_annotated_{i}.jpg","{od}/engineering_annotated_{i}.jpg","{od}/renovation_annotated_{i}.jpg"]'
    • output_path: "{od}/merged_annotated_{i}.jpg"
""")

    merge_section = "\n".join(merge_steps) if merge_steps else "（无图像）"

    merged_imgs = ", ".join(f'"merged_annotated_{i}.jpg"' for i in range(n)) if n > 0 else ""

    # 预组装 reports JSON 数组，直接嵌入真实报告内容，LLM 无需自行拼装
    def _safe_parse(raw):
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except (json.JSONDecodeError, TypeError):
                pass
        return {}

    order_dict = _safe_parse(ctx.state.get("order_reports", {}))
    eng_dict = _safe_parse(ctx.state.get("engineering_reports", {}))
    reno_dict = _safe_parse(ctx.state.get("renovation_reports", {}))
    reports_items = []
    for i in range(n):
        o = order_dict.get(i) or order_dict.get(str(i)) or "（无）"
        e = eng_dict.get(i) or eng_dict.get(str(i)) or "（无）"
        r = reno_dict.get(i) or reno_dict.get(str(i)) or "（无）"
        reports_items.append({"order": o, "engineering": e, "renovation": r})
    reports_section = json.dumps(reports_items, ensure_ascii=False)

    return f"""你是社区巡检管理负责人，负责汇总各项巡检结果并生成综合巡检报告。

## 当前状态
- 图片数量: {n}
- output_dir: {od}
- 实际文件路径：{paths}

## 工作流程

### 第一步: 获取真实时间
调用 get_current_time 工具获取当前真实时间。

### 第二步: 逐张合并标注图像
{merge_section}

### 第三步: 生成综合HTML报告
调用 save_final_report，**所有参数必须提供**，具体如下：
  - title: "社区巡检综合报告"
  - summary: 用一段话综合分析各图发现的问题概况（结合下方报告内容撰写）
  - annotated_images: '[{merged_imgs}]'
  - reports: '{reports_section}'
  - output_dir: "{od}"

**重要**: title 和 summary 是必填参数，不能省略。reports 参数已包含完整报告内容，请直接复制上面的值。

## 报告格式要求
1. **总体概述**: 本次巡检时间、图片数量、各图问题总数
2. **各图章节**: 每张图一个独立章节，含合并标注图（用相对路径如 "merged_annotated_0.jpg"）和三类报告
3. **标注图引用**: 使用相对路径，不要用绝对路径

## 重要：文件路径注意事项
- 基础图像路径直接使用上面的 "实际文件路径" 中的完整路径
- 不要在 base_image_path 中使用错误的扩展名，必须与实际文件一致
- 如果上面的路径是 .png，就用 .png；如果是 .jpg，就用 .jpg

## 注意事项
- 必须先调用 get_current_time 获取真实时间
- annotated_images 和 reports 使用 JSON 字符串格式传入
- 如果某张图某类报告为空，如实填写
- 如果某张图的标注文件不存在，跳过该张图的合并步骤
"""


def create_management_agent():
    """创建管理巡检Agent实例。"""
    return Agent(
        name="management_agent",
        model=get_text_model(),
        instruction=_get_management_instruction,
        description="管理巡检Agent，负责汇总所有巡检报告，合并标注图像，生成综合巡检报告。",
        tools=[merge_annotated_images, save_final_report, get_current_time],
        output_key="final_report",
        before_agent_callback=_preprocess_management_state,
    )
