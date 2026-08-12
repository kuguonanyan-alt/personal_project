"""
智能客服 Agent 模块
==================

封装带工具调用能力的智能客服 Agent：
- 保留 LLM 原生聊天能力（问候、闲聊）
- RAG 检索最高优先级（知识库内容）
- 业务意图自动路由到工具（商品搜索、订单查询、工作流）
- 支持流式输出，兼容 Gradio 的 yield 模式

调用链路（一般模式）：
  用户输入 → SmartAgent.chat_stream(user_text, user_id)
              → 闲聊预判（简单问候直连 LLM）
              → RAG 预检索（有结果直接返回，优先级最高）
              → Agent 模式（LLM + function calling）
                  → 选择工具 → 返回结果 → LLM 组织回答
"""

import os
from typing import Generator, Optional

from dotenv import load_dotenv
load_dotenv()

API_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("OPENAI_API_BASE")
MODEL_NAME = os.getenv("OPENAI_API_MODEL", "deepseek-chat")

has_valid_api = API_KEY and API_KEY.strip() and len(API_KEY.strip()) > 5

# 轻量预判：闲聊关键词（命中则跳过 Agent，直接用 LLM 回复）
CHITCHAT_PATTERNS = [
    "你好", "您好", "hi", "hello", "hey", "嗨",
    "谢谢", "感谢", "多谢", "thanks", "thank you",
    "再见", "拜拜", "bye",
    "在吗", "在不在", "忙吗",
    "你是谁", "介绍一下", "自我介绍",
    "好的", "好", "嗯", "是的", "对",
]

# RAG 触发关键词（命中则优先检索知识库）
# 分为强触发词（必须命中）和一般触发词（需结合上下文）
RAG_STRONG_TRIGGERS = [
    "退货", "退款", "退换",
    "发货", "物流", "配送", "运费", "快递",
    "发票", "开票",
    "优惠", "满减", "优惠券",
    "尺码表", "偏大", "偏小",
    "面料", "材质", "起球",
    "缺货", "补货",
    "客服", "人工客服",
    "售后",
]

RAG_GENERAL_TRIGGERS = [
    "尺码", "大小", "尺寸",
    "政策", "规定", "规则",
    "怎么退", "如何退", "怎么换", "如何换",
    "怎么买", "如何买", "怎么下单",
    "流程", "步骤", "教程",
    "支持", "提供", "能否",
    "多久", "多长", "几天",
    "质量", "品质", "正品",
    "包邮", "包退",
    "联系",
    "优惠", "活动", "折扣",
]

# 负面关键词（命中则排除 RAG）
RAG_NEGATIVE_PATTERNS = [
    "天气", "温度", "下雨", "下雪", "刮风",
    "新闻", "资讯", "头条", "热点",
    "时间", "几点", "日期", "今天", "明天", "现在",
    "股票", "基金", "汇率", "金价",
    "翻译", "英文", "日文", "韩文",
    "笑话", "故事", "诗", "歌",
    "电影", "电视剧", "综艺", "游戏",
    "地址", "位置", "怎么走", "路线",
]

SYSTEM_PROMPT = """你是一个专业的智能客服助手。你的职责是帮助用户解决购物相关的问题。

你可以使用以下工具（按优先级排序）：
1. rag_search: 从知识库检索相关内容（最高优先级）
2. search_products: 搜索商品数据库
3. query_orders: 查询当前用户的购买记录
4. dify_workflow: 处理复杂客服问题（售后、退换、物流等）

回答原则：
1. 优先使用 rag_search 检索知识库内容，获取权威信息
2. 其他工具用于获取实时数据（商品、订单等）
3. 回答简洁友好，使用中文
4. 如果工具返回空结果，如实告知用户
5. 对于闲聊问候，可以直接用自然语言回应，不必调用工具
6. 商品推荐时说明价格和店铺信息
7. 订单查询时列出商品名、价格和购买时间"""


def _is_chitchat(text: str) -> bool:
    """轻量预判：判断是否为简单闲聊（跳过 Agent 以降低延迟）"""
    lower = text.lower().strip()
    for pattern in CHITCHAT_PATTERNS:
        if pattern in lower and len(lower) <= 20:
            return True
    return False


def _is_rag_query(text: str) -> bool:
    """判断是否为知识库相关查询（优先使用 RAG 检索）
    
    策略：
    1. 先检查负面关键词（天气、新闻等非购物话题直接排除）
    2. 强触发词直接命中
    3. 一般触发词需要结合上下文判断
    """
    lower = text.lower()
    
    # 负面关键词优先排除
    for pattern in RAG_NEGATIVE_PATTERNS:
        if pattern in lower:
            return False
    
    # 强触发词：直接命中
    for pattern in RAG_STRONG_TRIGGERS:
        if pattern in lower:
            return True
    
    # 一般触发词：需要额外验证
    for pattern in RAG_GENERAL_TRIGGERS:
        if pattern in lower:
            # 检查是否像购物相关问题（长度、包含疑问词等）
            if len(text) >= 4:
                # 排除明显非购物的查询
                non_shopping_words = ["天气", "新闻", "时间", "几点", "电影", "股票", "游戏"]
                if not any(w in text for w in non_shopping_words):
                    return True
    
    return False


def _create_llm(temperature: float = 0.5):
    """创建 LLM 实例"""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=MODEL_NAME,
        api_key=API_KEY,
        base_url=BASE_URL,
        temperature=temperature,
        max_tokens=4096,
        timeout=60,
        max_retries=2,
    )


def _chat_chitchat(user_text: str) -> str:
    """闲聊模式：直接用 LLM 回复，不调 Agent"""
    try:
        llm = _create_llm(temperature=0.7)
        from langchain_core.messages import SystemMessage, HumanMessage
        messages = [
            SystemMessage(content="你是一个友好的智能客服助手。用简洁自然的中文回复。"),
            HumanMessage(content=user_text),
        ]
        response = llm.invoke(messages)
        return response.content
    except Exception as e:
        print(f"[闲聊模式] LLM 调用失败，使用模拟回复: {e}")
        return _mock_reply(user_text)


def _mock_reply(user_text: str) -> str:
    """无 API 时的模拟回复"""
    text = user_text.lower()
    if any(k in text for k in ["你好", "您好", "hi", "hello"]):
        return "您好！我是智能客服，很高兴为您服务。请问有什么可以帮助您的？"
    elif any(k in text for k in ["谢谢", "感谢"]):
        return "不客气！如果还有其他问题，随时可以问我哦~"
    elif any(k in text for k in ["再见", "bye"]):
        return "再见，期待下次为您服务！"
    else:
        return "我是智能客服助手，可以帮您搜索商品、查询订单、解答售后问题。请问有什么可以帮您？"


def _try_rag_first(user_text: str) -> Optional[str]:
    """
    RAG 优先检索：如果知识库有相关内容，直接基于检索结果回答

    返回:
        - str: 如果找到相关内容，返回基于 RAG 的回答
        - None: 如果未找到相关内容，继续走 Agent 流程
    """
    try:
        from cores.tools import _rag_search_impl

        # 执行 RAG 检索
        rag_result = _rag_search_impl(user_text, top_k=3)

        # 检查是否有实质内容
        empty_indicators = ["知识库为空", "未找到", "暂时不可用", "检索出错"]
        if any(indicator in rag_result for indicator in empty_indicators):
            return None  # 无结果，继续走 Agent

        # 检查相关度阈值
        if "相关度: 0.00" in rag_result:
            return None  # 相关度太低，继续走 Agent

        print(f"[RAG] 检索命中，直接基于知识库回答")

        # 使用 LLM 基于 RAG 结果生成自然语言回答
        try:
            llm = _create_llm(temperature=0.3)
            from langchain_core.messages import SystemMessage, HumanMessage

            prompt = f"""基于以下知识库内容回答用户的问题。要求：
1. 准确引用知识库中的信息
2. 用简洁友好的中文回答
3. 如果知识库内容不足以回答问题，说明情况

用户问题：{user_text}

知识库内容：
{rag_result}"""

            messages = [
                SystemMessage(content="你是一个专业的客服助手。基于提供的知识库内容准确回答问题。"),
                HumanMessage(content=prompt),
            ]
            response = llm.invoke(messages)
            return response.content
        except Exception as e:
            print(f"[RAG] LLM 生成回答失败，返回原始检索结果: {e}")
            # 回退：直接返回检索结果
            return f"根据知识库中的信息：\n\n{rag_result}"

    except Exception as e:
        print(f"[RAG] 检索异常: {e}")
        return None  # RAG 失败，继续走 Agent


def chat_stream(user_text: str, user_id: str = "anonymous") -> Generator[str, None, None]:
    """
    智能客服对话入口（流式输出）

    调用优先级：
    1. 闲聊预判（简单问候 → 直接 LLM）
    2. RAG 检索（知识库内容 → 基于检索结果回答）
    3. Agent 模式（业务意图 → 工具调用）

    参数:
        user_text: 用户输入文本
        user_id: 当前用户ID

    生成:
        逐字符输出的回答文本
    """
    # 1. 无 API 时的回退
    if not has_valid_api:
        answer = _mock_reply(user_text)
        for char in answer:
            yield char
        return

    # 2. 闲聊预判：简单问候直接 LLM 回复
    if _is_chitchat(user_text):
        answer = _chat_chitchat(user_text)
        for char in answer:
            yield char
        return

    # 3. RAG 优先检索（如果是知识库相关问题）
    if _is_rag_query(user_text):
        rag_answer = _try_rag_first(user_text)
        if rag_answer:
            for char in rag_answer:
                yield char
            return
        # RAG 未命中，继续走 Agent 流程

    # 4. 业务意图：进入 Agent 模式
    try:
        answer = _agent_chat(user_text, user_id)
        for char in answer:
            yield char
    except Exception as e:
        print(f"[Agent] 处理异常: {e}")
        fallback = f"抱歉，系统暂时出现了问题，请稍后再试。"
        for char in fallback:
            yield fallback


def _agent_chat(user_text: str, user_id: str) -> str:
    """
    Agent 模式处理业务问题

    使用 LangChain 的 bind_tools 模式：
    1. LLM 根据 system prompt 判断是否需要调用工具
    2. 如需调用，自动选择工具并传递参数（优先 rag_search）
    3. 工具返回结果后，LLM 组织最终回答
    """
    from langchain_core.messages import (
        SystemMessage, HumanMessage, AIMessage, ToolMessage
    )

    from cores.tools import create_service_tools

    llm = _create_llm(temperature=0.3)
    tools = create_service_tools(user_id)
    llm_with_tools = llm.bind_tools(tools)

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=user_text),
    ]

    # 第一轮：LLM 判断是否调用工具
    response = llm_with_tools.invoke(messages)

    # 如果 LLM 直接回复（不调工具），直接返回
    if not hasattr(response, "tool_calls") or not response.tool_calls:
        return response.content

    # LLM 决定调用工具
    messages.append(response)

    # 执行所有工具调用
    tool_map = {t.name: t for t in tools}
    for tool_call in response.tool_calls:
        tool_name = tool_call["name"]
        tool_args = tool_call.get("args", {})

        print(f"[Agent] 调用工具: {tool_name}, 参数: {tool_args}")

        if tool_name in tool_map:
            tool = tool_map[tool_name]
            tool_result = tool.invoke(tool_args)
            messages.append(ToolMessage(
                content=tool_result,
                tool_call_id=tool_call["id"]
            ))
        else:
            messages.append(ToolMessage(
                content=f"未知工具: {tool_name}",
                tool_call_id=tool_call["id"]
            ))

    # 第二轮：LLM 基于工具结果生成最终回答
    final_response = llm.invoke(messages)
    return final_response.content
