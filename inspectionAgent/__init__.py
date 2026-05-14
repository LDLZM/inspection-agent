"""社区巡检多智能体系统 - Community Inspection Multi-Agent System.

基于CASSIA多智能体架构，参考论文 s41467-025-67084-x 设计。
采用Google ADK框架，使用千问(Qwen)系列模型。

架构:
    巡检图像 → [秩序巡检Agent, 工程巡检Agent, 装修巡检Agent] → 审计Agent → 管理巡检Agent → 巡检报告
"""
