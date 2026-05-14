"""社区巡检多智能体系统 - Root Agent Orchestration.

参考CASSIA多智能体架构 (s41467-025-67084-x):
  用户输入 -> [Annotator(s)] -> Validator (循环) -> Reporter -> 输出

本系统架构（多图版）:
  用户上传N张巡检图像 -> 图像接收Agent
    -> [秩序Agent, 工程Agent, 装修Agent] (并行，对每张图调用)
    -> 审计Agent (循环验证，每张图每类报告独立评分，未达标打回重跑)
    -> 管理Agent -> 多图综合巡检报告

使用方式:
  在ADK Web UI中直接上传图像即可开始巡检，支持一次上传多张图片。
"""

import base64
import json
import os
import re
import sys

from datetime import datetime
from dotenv import load_dotenv
from google.adk.agents import ParallelAgent, SequentialAgent
from google.adk.agents.callback_context import CallbackContext
from PIL import Image

from .agents.audit_agent import create_audit_loop_agent
from .agents.engineering_agent import create_engineering_agent
from .agents.intake_agent import create_intake_agent
from .agents.management_agent import create_management_agent
from .agents.order_agent import create_order_agent
from .agents.renovation_agent import create_renovation_agent


# ============================================================
# Monkey-patch: 修复 qwen 模型生成畸形 JSON tool call arguments
# ADK 的 lite_llm.py:1695 使用 json.loads() 解析 LLM 返回的
# function.arguments，但 qwen 模型有时会生成不合法的 JSON
# （缺少逗号、引号未闭合等），导致整个流程崩溃。
# 这里在 json.loads 失败时尝试修复后重试。
# ============================================================
def _robust_json_loads(s):
    """容错 JSON 解析，处理 LLM 生成的畸形 JSON。"""
    if not s or not isinstance(s, str):
        return {}
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass

    # 策略1: 修复缺少逗号  "value1" "key2" → "value1","key2"
    fixed = re.sub(r'"\s+"', '","', s)
    if fixed != s:
        try:
            return json.loads(fixed)
        except json.JSONDecodeError:
            pass

    # 策略2: 修复 }{ → },{ （相邻对象缺少逗号）
    fixed = re.sub(r'\}\s*\{', '},{', s)
    if fixed != s:
        try:
            return json.loads(fixed)
        except json.JSONDecodeError:
            pass

    # 策略3: 尾部截断修复（补全闭合符号）
    for suffix in ['}', '"}', '"}]', '"]}', ']', '"]']:
        try:
            return json.loads(s + suffix)
        except json.JSONDecodeError:
            pass

    # 策略4: 组合修复（先修缺逗号，再补尾）
    fixed = re.sub(r'"\s+"', '","', s)
    fixed = re.sub(r'\}\s*\{', '},{', fixed)
    for suffix in ['', '}', '"}', '"}]', '"]}', ']']:
        try:
            return json.loads(fixed + suffix)
        except json.JSONDecodeError:
            pass

    # 最后回退：返回空字典，让流程继续而不是崩溃
    print(f"[WARN] _robust_json_loads: 无法修复 JSON (len={len(s)}), 返回空字典", flush=True)
    return {}


def _patch_lite_llm():
    """Monkey-patch ADK lite_llm 的 tool call arguments 解析。"""
    try:
        import google.adk.models.lite_llm as _lite_llm
    except ImportError:
        return

    _orig_fn = _lite_llm._message_to_generate_content_response

    def _patched_fn(message, **kwargs):
        """在调用原函数前，预修复所有 tool_call 的 arguments。"""
        if hasattr(message, 'tool_calls') and message.tool_calls:
            for tc in message.tool_calls:
                if tc.type == "function" and tc.function and tc.function.arguments:
                    raw = tc.function.arguments
                    try:
                        json.loads(raw)
                    except (json.JSONDecodeError, TypeError):
                        fixed = _robust_json_loads(raw)
                        tc.function.arguments = json.dumps(fixed, ensure_ascii=False)
                        print(f"[WARN] 修复了 {tc.function.name} 的畸形 JSON arguments", flush=True)
        return _orig_fn(message, **kwargs)

    _lite_llm._message_to_generate_content_response = _patched_fn
    print("[INFO] 已 patch ADK lite_llm: tool call JSON 容错已启用", flush=True)


_patch_lite_llm()


# 加载环境变量
_env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(_env_path):
    load_dotenv(_env_path)

# 项目输出基础目录
_output_base_dir = os.path.join(os.path.dirname(__file__), "output")
os.makedirs(_output_base_dir, exist_ok=True)


async def _init_state_and_extract_image(callback_context: CallbackContext) -> None:
    """初始化state默认值，并从用户上传的消息中提取所有图像保存到本地。

    ADK Web UI上传的图像会作为Content中的Part(inline_data)传入。
    我们在这里把所有图像都提取出来保存到磁盘，以便标注工具使用。

    支持0张图（纯文字prompt）的场景。
    """
    # 如果已经有 image_count，说明已经处理过，不要重复处理
    if "image_count" in callback_context.state and callback_context.state["image_count"] > 0:
        return

    # 每次对话根据时间创建独立的输出目录
    session_id = callback_context._invocation_context.session.id
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_output_dir = os.path.join(_output_base_dir, f"{timestamp}_{session_id[:8]}")
    os.makedirs(session_output_dir, exist_ok=True)

    defaults = {
        "output_dir": session_output_dir,
        "image_paths": [],
        "image_widths": [],
        "image_heights": [],
        "image_count": 0,
        "order_reports": {},
        "engineering_reports": {},
        "renovation_reports": {},
        "audit_results": {},
        "audit_status": "未开始",
        "audit_iteration": 0,
        "audit_feedback": "",
        "revision_targets": [],
        "intake_result": "",
        "final_report": "",
    }
    for key, value in defaults.items():
        if key not in callback_context.state:
            callback_context.state[key] = value

    # 从session的events中查找所有用户上传的图像
    events = callback_context._invocation_context.session.events
    img_index = 0

    for event in reversed(events):
        if event.content and event.content.role == "user":
            for part in event.content.parts:
                if part.inline_data and part.inline_data.mime_type and \
                   part.inline_data.mime_type.startswith("image/"):
                    try:
                        mime = part.inline_data.mime_type
                        ext = ".jpg" if "jpeg" in mime or "jpg" in mime else ".png"
                        save_path = os.path.join(session_output_dir, f"inspection_input_{img_index}{ext}")

                        img_data = part.inline_data.data
                        if isinstance(img_data, str):
                            img_data = base64.b64decode(img_data)

                        with open(save_path, "wb") as f:
                            f.write(img_data)

                        with Image.open(save_path) as img:
                            w, h = img.size

                        callback_context.state["image_paths"].append(save_path)
                        callback_context.state["image_widths"].append(w)
                        callback_context.state["image_heights"].append(h)
                        img_index += 1
                    except Exception as e:
                        pass

    callback_context.state["image_count"] = img_index

    print(f"[DEBUG] _init_state_and_extract_image: img_count={img_index}, paths={callback_context.state.get('image_paths', [])}", flush=True)

    for idx, path in enumerate(callback_context.state.get("image_paths", [])):
        callback_context.state[f"image_path_{idx}"] = path
        if idx < len(callback_context.state.get("image_widths", [])):
            callback_context.state[f"image_width_{idx}"] = callback_context.state["image_widths"][idx]
        if idx < len(callback_context.state.get("image_heights", [])):
            callback_context.state[f"image_height_{idx}"] = callback_context.state["image_heights"][idx]

    img_count = callback_context.state.get("image_count", 0)
    callback_context.state["image_count_minus_1"] = max(0, img_count - 1)


# ============================================================
# Root Agent - 完整编排
# ============================================================
root_agent = SequentialAgent(
    name="community_inspection_system",
    description="社区巡检多智能体系统。支持一次上传多张巡检图像，生成综合巡检报告。",
    sub_agents=[
        create_intake_agent(),
        ParallelAgent(
            name="parallel_inspection",
            sub_agents=[
                create_order_agent(),
                create_engineering_agent(),
                create_renovation_agent(),
            ],
        ),
        create_audit_loop_agent(),
        create_management_agent(),
    ],
    before_agent_callback=_init_state_and_extract_image,
)
