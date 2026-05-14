"""模型配置 - 集中管理所有Agent使用的LLM模型。

视觉模型通过 DashScope OpenAI兼容端点调用。
文本模型直接通过 dashscope/ 前缀调用。
"""

from google.adk.models.lite_llm import LiteLlm

# DashScope OpenAI兼容端点 (中国大陆)
DASHSCOPE_API_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def get_vl_model() -> LiteLlm:
    """获取视觉语言模型 (qwen-vl-max-latest)。

    inspection agents 使用，通过 DashScope OpenAI兼容接口调用，
    确保 function calling / tool use 能正常工作。
    """
    return LiteLlm(
        model="dashscope/qwen-vl-max-latest",
        api_base=DASHSCOPE_API_BASE,
    )


def get_text_model() -> LiteLlm:
    """获取纯文本模型 (qwen-max)。

    dashscope/ 前缀的文本模型原生支持 function calling。
    """
    return LiteLlm(model="dashscope/qwen-max")


def get_audit_model() -> str:
    """获取审计评审多模态模型 (gemini-2.5-flash)。

    用于 audit_review_agent 做严格评审，需具备视觉能力直接验证图像。
    """
    return "gemini-2.5-flash"
