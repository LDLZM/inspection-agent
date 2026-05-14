"""审计智能体 - Audit Agent with iterative feedback loop.

参考CASSIA的Validator Agent设计:
- 对每张图片的每类报告独立评分(0-100)，<75分打回对应原始Agent重跑
- 最多迭代3轮
- revision_targets: [{image_index, agent_type, score, feedback}, ...]

state 关键变量:
  image_count: 图片数量
  image_paths: [path0, path1, ...]
  order_reports: {0: "图0报告", 1: "图1报告", ...}
  engineering_reports: {...}
  renovation_reports: {...}
  revision_targets: JSON字符串，未达标项列表
  audit_iteration: 当前迭代轮次
"""

import json
import re

from google.adk.agents import Agent, BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types as genai_types
from typing import AsyncGenerator

from ..models import get_vl_model, get_audit_model
from ..tools.annotation_tools import draw_bounding_boxes


AUDIT_REVIEW_INSTRUCTION = """你是一名严格的社区巡检审计员。你的任务是审核巡检Agent提交的报告，检查报告内容与巡检图像的契合程度。

## 审计对象
共 {image_count} 张图片，每张图片有3类报告：秩序、工程、装修。
报告内容如下：
- order_reports（秩序巡检报告）:
{order_reports}
- engineering_reports（工程巡检报告）:
{engineering_reports}
- renovation_reports（装修巡检报告）:
{renovation_reports}

## 审计标准 (每类报告单独评分，0-100分)

1. **准确性** (40分): 报告中描述的问题是否在图像中确实存在？有无捏造或遗漏？
2. **位置精确性** (25分): 标注框坐标是否准确框住问题区域？
3. **分析深度** (20分): 问题描述是否准确、具体？
4. **报告完整性** (15分): 报告结构是否完整，建议是否可行？

## 工作流程
对第0张到第{image_count_minus_1}张图片逐一审核：
1. 读取对应图片（state中 image_paths[i]）
2. 逐一审核该图的秩序、工程、装修三份报告
3. 给出每类报告的评分(0-100)和简要评审意见

## 输出格式
对每张图输出：
```
图0:
  秩序: 评分XX - 评审意见
  工程: 评分XX - 评审意见
  装修: 评分XX - 评审意见
图1:
  秩序: 评分XX - 评审意见
  ...
```

评分标准：>=75分通过，<75分不通过。
"""


def create_audit_review_agent():
    """创建审计评审Agent。"""
    return Agent(
        name="audit_review_agent",
        model=get_audit_model(),
        instruction=AUDIT_REVIEW_INSTRUCTION,
        description="审计评审Agent，审核每张图片每类巡检报告，给出评分和修改意见。",
        tools=[],
        output_key="audit_review_result",
    )


AUDIT_ESCALATION_INSTRUCTION = """检查审计结果，决定是否需要打回重做。

当前 state 中的 revision_targets（JSON列表）：
{revision_targets_display}

如果 revision_targets 为空或 "[]"，说明所有报告已通过或已达最大迭代次数，输出"无需重做"。

否则，输出所有需要重做的任务，格式：
```
需要重做的任务（共N项）：
图0秩序: 评分XX，反馈：...
图1工程: 评分XX，反馈：...
```
"""


def create_audit_escalation_agent():
    """创建审计决策Agent，决定是否打回重做。"""
    return Agent(
        name="audit_escalation_checker",
        model=get_vl_model(),
        instruction=AUDIT_ESCALATION_INSTRUCTION,
        description="审计决策Agent，决定哪些报告需要打回重做。",
        tools=[],
        output_key="audit_escalation_result",
    )


class AuditLoopOrchestrator(BaseAgent):
    """自定义编排Agent：控制审计循环流程。

    流程：
    1. 运行 audit_review_agent（对所有图片所有报告评分）
    2. 解析评分结果，收集 <75 分的未达标项
    3. 如果没有未达标项，escalate 结束
    4. 否则打回对应原始检查 Agent（order/engineering/renovation）重新执行
    5. 重复（最多3轮）
    """

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        max_iterations = 3
        iteration = ctx.session.state.get("audit_iteration", 0)

        def _parse_report(val):
            if isinstance(val, dict):
                return val
            if isinstance(val, str):
                try:
                    return json.loads(val)
                except Exception:
                    return {}
            return {}

        def fmt_reports(d) -> str:
            d = _parse_report(d)
            if not d:
                return "（无）"
            # 去重：int/str 混合 key 统一为 str，避免 sorted 比较异常
            unified = {}
            for k, v in d.items():
                unified[str(k)] = v
            lines = []
            for k, v in sorted(unified.items(), key=lambda item: int(item[0]) if item[0].isdigit() else item[0]):
                lines.append(f"  图{k}: {v}")
            return "\n".join(lines)

        # ========== 核心：while 循环，最多 max_iterations 轮 ==========
        while iteration < max_iterations:
            iteration += 1
            ctx.session.state["audit_iteration"] = iteration

            # 每轮重新读取 state（原始检查 Agent 可能已更新 reports）
            img_count = ctx.session.state.get("image_count", 0)
            img_count_minus_1 = max(0, img_count - 1)
            output_dir = ctx.session.state.get("output_dir", ".")

            order_reports_raw = ctx.session.state.get("order_reports", {})
            eng_reports_raw = ctx.session.state.get("engineering_reports", {})
            reno_reports_raw = ctx.session.state.get("renovation_reports", {})

            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part.from_text(
                        text=f"[审计第{iteration}轮开始（最多{max_iterations}轮）]"
                    )]
                ),
            )

            # ---------- 1. 运行审计评审 Agent ----------
            review_instruction = AUDIT_REVIEW_INSTRUCTION.format(
                image_count=img_count,
                image_count_minus_1=img_count_minus_1,
                order_reports=fmt_reports(order_reports_raw),
                engineering_reports=fmt_reports(eng_reports_raw),
                renovation_reports=fmt_reports(reno_reports_raw),
            )

            review_agent_instance = Agent(
                name="audit_review_agent",
                model=get_audit_model(),
                instruction=review_instruction,
                tools=[],
                output_key="audit_review_result",
            )

            review_result_text = ""
            async for event in review_agent_instance.run_async(ctx):
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text:
                            review_result_text += part.text
                yield event

            ctx.session.state["audit_review_result"] = review_result_text

            # ---------- 2. 解析评分，收集未达标项 ----------
            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part.from_text(
                        text=f"[审计评分完成，开始解析...]"
                    )]
                ),
            )

            reports_map = {
                "order": _parse_report(order_reports_raw),
                "engineering": _parse_report(eng_reports_raw),
                "renovation": _parse_report(reno_reports_raw),
            }
            targets = self._parse_review_and_collect_targets(review_result_text, img_count, reports_map)
            ctx.session.state["revision_targets"] = json.dumps(targets, ensure_ascii=False)

            # ---------- 3. 判断：全部通过 → 退出循环 ----------
            if not targets:
                yield Event(
                    author=self.name,
                    content=genai_types.Content(
                        role="model",
                        parts=[genai_types.Part.from_text(
                            text=f"[审计通过！所有报告评分>=75，共迭代{iteration}轮。]"
                        )]
                    ),
                    actions=EventActions(escalate=True),
                )
                return

            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part.from_text(
                        text=f"[发现{len(targets)}项未达标（<75分），启动修正...]"
                    )]
                ),
            )

            # ---------- 4. 如果是最后一轮，不再修正，直接退出 ----------
            if iteration >= max_iterations:
                yield Event(
                    author=self.name,
                    content=genai_types.Content(
                        role="model",
                        parts=[genai_types.Part.from_text(
                            text=f"[已达最大迭代次数{max_iterations}轮，仍有{len(targets)}项未达标，审计结束。]"
                        )]
                    ),
                    actions=EventActions(escalate=True),
                )
                return

            # ---------- 5. 打回原始检查 Agent 重新执行 ----------
            # 按 Agent 类型分组，每类只打回一次
            from collections import defaultdict
            targets_by_type = defaultdict(list)
            for t in targets:
                targets_by_type[t["agent_type"]].append(t)

            agent_type_info = {
                "order": ("秩序", "order_inspection_agent"),
                "engineering": ("工程", "engineering_inspection_agent"),
                "renovation": ("装修", "renovation_inspection_agent"),
            }
            report_key_map = {
                "order": "order_reports",
                "engineering": "engineering_reports",
                "renovation": "renovation_reports",
            }
            problem_hints = {
                "order": "消防通道堵塞、违规停车、乱堆乱放、高空抛物、护栏损坏、电线乱拉等秩序安全问题",
                "engineering": "墙面裂缝、路面破损、管道泄漏、路灯不亮、护栏锈蚀、花坛破损等基础设施问题",
                "renovation": "楼顶加盖、违规封闭阳台、私改外墙、圈占绿地、违规广告等违章装修问题",
            }

            for atype, failing in targets_by_type.items():
                cn_name, agent_name = agent_type_info[atype]
                output_dir = ctx.session.state.get("output_dir", ".")

                # 分离需要重跑的图和保持不变的图
                failing_idxs = [t["image_index"] for t in failing]
                preserve_idxs = [
                    i for i in range(img_count)
                    if i not in failing_idxs
                ]

                # 收集保持不变的图的原报告
                preserve_detail = []
                agent_reports = reports_map.get(atype, {})
                for i in preserve_idxs:
                    prev = agent_reports.get(i) or agent_reports.get(str(i)) or "（无）"
                    preserve_detail.append(f"  图{i}：\n    {prev[:300]}...")

                # 构建 Targeted Instruction：只重跑有问题的图，其他图直接复用原报告
                targeted_instruction = f"""你是一名专业的社区{cn_name}巡检员，专注于{problem_hints[atype]}。

## 本次任务：仅修正以下图片，不重新分析其他图片

### 需要重新分析的图（采纳审计反馈，修正报告）
{'。'.join([f"图{t['image_index']}（评分{t['score']}）：{t['feedback']}" for t in failing])}

对于上述图片：
1. 重新读取图像，注意采纳审计反馈中的意见
2. 如果之前存在捏造、遗漏或分类错误的问题，予以修正
3. **必须调用 draw_bounding_boxes**（即使没有发现问题也要调用，传空数组）：
   - image_path: 从 state 的 image_paths 获取，例如 "xxx/inspection_input_0.jpg"
   - color_type: "{atype}"
   - output_path: "{output_dir}/{atype}_annotated_图号.jpg"（图号填入具体数字，如 0, 1）
   - boxes_json: 如果没有发现问题，传入空数组 []；如果发现问题，传入正确坐标的标注数组
4. 输出修正后的报告

### 保持不变的图（直接复制以下原报告，不要重新分析、不要调用 draw_bounding_boxes）
"""
                for detail in preserve_detail:
                    targeted_instruction += detail + "\n"

                targeted_instruction += f"""
对于保持不变的图，直接使用上述原报告内容，**不要重新分析图像、不要调用 draw_bounding_boxes**。

## 最终输出格式
对所有 {img_count} 张图（重新分析的 + 保持不变的）输出完整报告：
### 图0 发现问题：
[报告内容]
### 图1 发现问题：
[报告内容]
...

**重要**：
- 只对需要修正的图重新调用 draw_bounding_boxes
- 保持不变的图直接复制上述原报告，不要改变
- 报告格式：每张图单独一个段落，标注"图0"、"图1"等
"""

                inspeq_agent = Agent(
                    name=agent_name,
                    model=get_vl_model(),
                    instruction=targeted_instruction,
                    tools=[draw_bounding_boxes],
                    output_key=report_key_map[atype],
                )

                async for event in inspeq_agent.run_async(ctx):
                    yield event

            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part.from_text(
                        text=f"[第{iteration}轮修正完成，进入下一轮审计...]"
                    )]
                ),
            )
            # while 循环自动进入下一轮

        # 理论上不会走到这里（max_iterations 检查在循环内部 return 了），但作为保险
        yield Event(
            author=self.name,
            content=genai_types.Content(
                role="model",
                parts=[genai_types.Part.from_text(
                    text=f"[审计循环结束，共{iteration}轮。]"
                )]
            ),
            actions=EventActions(escalate=True),
        )

    def _parse_review_and_collect_targets(
        self, text: str, img_count: int, reports_map: dict,
    ) -> list:
        """从审计评审文本中解析所有未达标项。

        使用正则按"图N"标记切分文本，再在每段中搜索各类评分，
        兼容 LLM 输出的多种格式（单行/多行、有无冒号、代码块包裹等）。
        reports_map: {agent_type: {image_index: report_content}}，用于获取原报告内容。
        """
        targets = []
        agent_type_map = {
            "秩序": "order",
            "工程": "engineering",
            "装修": "renovation",
        }

        cleaned = re.sub(r"```\w*", "", text)
        parts = re.split(r"(?=图\d+)", cleaned)

        for part in parts:
            part = part.strip()
            if not part:
                continue

            img_match = re.match(r"图(\d+)", part)
            if not img_match:
                continue
            current_img = int(img_match.group(1))

            for cn_name, en_name in agent_type_map.items():
                score_pattern = re.compile(
                    cn_name + r"[：:\s]*评分\s*(\d+)\s*[-–—]?\s*(.*?)(?=(?:秩序|工程|装修|图\d+|\Z))",
                    re.DOTALL,
                )
                score_match = score_pattern.search(part)
                if score_match:
                    score = int(score_match.group(1))
                    if score < 75:
                        feedback = score_match.group(2).strip().rstrip("，。、；\n ")
                        # 获取原报告内容，供 Targeted Instruction 使用
                        agent_reports = reports_map.get(en_name, {})
                        prev = agent_reports.get(current_img) or agent_reports.get(str(current_img)) or ""
                        targets.append({
                            "image_index": current_img,
                            "agent_type": en_name,
                            "score": score,
                            "feedback": feedback,
                            "prev_report": prev,
                        })

        return targets


def create_audit_escalation_checker():
    """创建审计决策Agent（辅助）。"""
    return Agent(
        name="audit_escalation_checker",
        model=get_vl_model(),
        instruction=AUDIT_ESCALATION_INSTRUCTION.format(
            revision_targets_display="{revision_targets}",
        ),
        tools=[],
        output_key="audit_escalation_result",
    )


def create_audit_loop_agent():
    """创建审计循环Agent。"""
    return AuditLoopOrchestrator(
        name="audit_loop",
        description="审计循环Agent：对N张图片的每类报告评分，未达标项打回重做，最多3轮。",
    )
