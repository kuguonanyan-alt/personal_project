"""
大模型调用核心模块
==================

职责边界
--------
本模块是项目与 LLM API 的唯一通信层，所有模型调用都经过这里的 _create_llm()。

调用链路：
  前端 (Gradio) → chat_tab.py → cores.agent.create_chat_agent / create_tool_agent
                                     → ChatOpenAI (兼容 DeepSeek / 智谱 / OpenAI 等 API)
                                     → 或回退到模拟回复（无 API 时）

设计说明
--------
- 通过 .env 文件配置 LLM，与代码逻辑分离，切换模型供应商无需改代码
- 提供两种模式：
  1. create_chat_agent — 纯聊天链（无工具调用），使用 LCEL (prompt | llm)
  2. create_tool_agent  — 工具调用 Agent，基于 langgraph AgentExecutor
- 温度控制：聊天模式 0.5（适度创意），工具模式 ≤0.2（确定性优先）

依赖环境变量
-----------
  OPENAI_API_KEY    — API Key（兼容 OpenAI 格式的任意供应商）
  OPENAI_API_BASE   — API 地址，如 https://api.deepseek.com/v1
  OPENAI_API_MODEL  — 模型名，如 deepseek-chat 或 deepseek-v4-flash
"""

import os
from typing import List, Optional, Any

from dotenv import load_dotenv

# 加载 .env 环境变量
load_dotenv()

# 从 .env 中读取 LLM 配置
API_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("OPENAI_API_BASE")
MODEL_NAME = os.getenv("OPENAI_API_MODEL", "deepseek-chat")   # 默认使用 DeepSeek

# 启动时打印当前配置，方便用户确认使用的模型
print("Agent配置:")
print(f"  模型: {MODEL_NAME}")
print(f"  API地址: {BASE_URL}")

# 检查是否有可用 API
has_valid_api = API_KEY and API_KEY.strip() and len(API_KEY.strip()) > 5

if not has_valid_api:
    print("⚠️  未检测到有效的 API Key，将使用模拟回复模式")


def _create_llm(max_token: int = 4096, temperature: float = 0.5):
    """
    创建 LLM 实例（内部调用，不对外暴露）
    如果没有 API Key，返回一个模拟对象
    """
    if not has_valid_api:
        # 返回模拟对象
        class MockLLM:
            def __init__(self):
                self.temperature = temperature

            def invoke(self, inputs):
                # 简单模拟回复
                if hasattr(inputs, 'messages'):
                    user_msg = str(inputs.messages[-1].content) if inputs.messages else "你好"
                else:
                    user_msg = str(inputs)

                return MockResponse(_simulate_reply(user_msg))

            async def ainvoke(self, inputs):
                return self.invoke(inputs)

        class MockResponse:
            def __init__(self, content):
                self.content = content

            def __str__(self):
                return self.content

        return MockLLM()

    # 真实 API
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=MODEL_NAME,
        api_key=API_KEY,
        base_url=BASE_URL,
        temperature=temperature,
        max_tokens=max_token,
        timeout=60,
        max_retries=2,
        streaming=True,
    )


def _simulate_reply(user_query: str) -> str:
    """模拟 LLM 回复，用于没有 API 的情况"""
    query = user_query.lower()

    if any(k in query for k in ["订单", "物流", "快递"]):
        return "好的，请提供您的订单号（如：ORD123456），我来帮您查询订单状态和物流信息。"
    elif any(k in query for k in ["退货", "退款", "换货"]):
        return "好的，请提供您的订单号和退换货原因，我来帮您处理申请。"
    elif any(k in query for k in ["人工", "客服", "转人工"]):
        return "好的，我现在为您转接人工客服，请稍候...（模拟人工已接通）"
    elif any(k in query for k in ["你好", "您好", "hi", "hello"]):
        return "您好！我是智能客服，很高兴为您服务。请问有什么可以帮助您的？"
    elif any(k in query for k in ["谢谢", "感谢"]):
        return "不客气！如果还有其他问题，随时可以问我哦~"
    else:
        return "您好，我理解您的问题了。虽然我现在使用的是模拟模式，但真实版本中我可以通过知识库、业务系统等为您提供更专业的服务。\n\n您可以试试问我：\n- 订单查询\n- 物流信息\n- 退换货申请\n- 或其他业务问题"


def create_chat_agent(
        system_prompt: str,
        max_token: int = 4096,
        temperature: float = 0.5,
        tools: Optional[List] = None
):
    """
    创建聊天 Chain（支持真实 API 和模拟模式）
    """
    if not has_valid_api:
        class MockChain:
            def invoke(self, inputs):
                from langchain_core.messages import AIMessage
                if hasattr(inputs, 'get'):
                    messages = inputs.get('messages', [])
                    if messages:
                        user_text = str(messages[-1].content)
                        return AIMessage(content=_simulate_reply(user_text))
                return AIMessage(content="您好！请问有什么可以帮助您的？")

            async def ainvoke(self, inputs):
                return self.invoke(inputs)

            def stream(self, inputs):
                from langchain_core.messages import AIMessage
                if hasattr(inputs, 'get'):
                    messages = inputs.get('messages', [])
                    if messages:
                        user_text = str(messages[-1].content)
                        reply = _simulate_reply(user_text)
                    else:
                        reply = "您好！请问有什么可以帮助您的？"
                else:
                    reply = "您好！请问有什么可以帮助您的？"
                
                for char in reply:
                    yield char

        return MockChain()

    # 真实模式
    from langchain.tools import BaseTool
    from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
    escaped_system_prompt = system_prompt.replace("{", "{{").replace("}", "}}")
    llm = _create_llm(max_token, temperature)

    prompt = ChatPromptTemplate.from_messages([
        ("system", escaped_system_prompt),
        MessagesPlaceholder(variable_name="messages"),
    ])
    chain = prompt | llm
    return chain


def _create_dify_tool() -> Optional[Any]:
    """创建 Dify 工作流 LangChain 工具"""
    try:
        from langchain.tools import Tool
        from mcp.dify_tool import get_dify_tool

        dify_tool = get_dify_tool()

        def run_dify_workflow(query: str) -> str:
            result = dify_tool.run_workflow(query)
            return dify_tool.get_answer_from_result(result)

        return Tool(
            name="dify_workflow",
            func=run_dify_workflow,
            description="""
            使用 Dify 工作流处理用户查询。适用于：
            - 查询订单状态和物流信息
            - 获取售后常见问题解答
            - 处理退换货相关问题
            - 获取知识库中的业务信息
            
            参数:
                query: 用户的查询问题或需求
            """
        )
    except ImportError:
        print("LangChain Tool 未安装或 Dify 工具加载失败")
        return None


def create_tool_agent(
        system_prompt: str,
        tools: List,
        max_token: int = 4096,
        temperature: float = 0.2,
):
    """
    创建工具调用 Agent（或模拟模式）
    """
    if not has_valid_api:
        class MockAgent:
            def invoke(self, inputs):
                from langchain_core.messages import AIMessage
                return AIMessage(content="工具调用功能需要配置真实 API Key。在当前模拟模式下，我可以为您提供基本的对话服务。")

            async def ainvoke(self, inputs):
                return self.invoke(inputs)

        return MockAgent()

    from langchain.agents import create_agent
    from langchain.tools import BaseTool

    dify_tool = _create_dify_tool()
    if dify_tool:
        tools = tools or []
        tools.append(dify_tool)

    if not tools:
        raise ValueError("未提供可用工具")

    llm = _create_llm(max_token, temperature)
    return create_agent(model=llm, tools=tools, system_prompt=system_prompt)
