"""
工作流 Agent 模块
==================

直接调用 Dify 工作流的专用 Agent：
- 不经过 LLM 意图识别
- 用户输入直接发送到工作流
- 支持流式输出
- 适用于专业提问场景
"""

import os
import json
from typing import Generator

from dotenv import load_dotenv
load_dotenv()

HAS_DIFY_API = bool(os.getenv("DIFY_API_KEY", "").strip())


def workflow_chat_stream(user_text: str, user_id: str = "anonymous") -> Generator[str, None, None]:
    """
    工作流对话入口（流式输出）

    参数:
        user_text: 用户输入文本
        user_id: 当前用户ID

    生成:
        逐字符输出的回答文本
    """
    if not HAS_DIFY_API:
        answer = "抱歉，专业提问模式暂未配置。请切换到一般模式或联系管理员。"
        for char in answer:
            yield char
        return

    try:
        answer = _call_workflow(user_text, user_id)
        for char in answer:
            yield char
    except Exception as e:
        print(f"[WorkflowAgent] 处理异常: {e}")
        fallback = "抱歉，工作流暂时出现了问题，请稍后再试或切换到一般模式。"
        for char in fallback:
            yield char


def _call_workflow(user_text: str, user_id: str) -> str:
    """
    调用 Dify 工作流

    参数:
        user_text: 用户输入
        user_id: 用户ID

    返回:
        工作流回答文本
    """
    from mcp.dify_tool import get_dify_tool

    dify_tool = get_dify_tool()
    
    # 使用阻塞模式调用（更稳定）
    result = dify_tool.run_workflow(user_text, user_id=user_id)
    
    if result.get("success"):
        return dify_tool.get_answer_from_result(result)
    else:
        error = result.get("error", "工作流执行失败")
        return f"抱歉，处理您的问题时出现了问题：{error}"
