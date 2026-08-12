"""
客服对话标签页
==============

职责
----
提供智能客服对话界面，包含：
  - 多轮对话
  - 上下文管理
  - 商品搜索和订单查询
  - 历史会话管理（创建、加载、删除）
  - 模式切换（一般模式 / 专业提问）
"""

import os
import uuid
import gradio as gr
from typing import Dict, Any, Optional, Tuple, List
from datetime import datetime

from cores.session_manager import get_session_manager
from monitoring.metrics import get_metrics_collector
from cores.smart_agent import chat_stream as agent_chat_stream
from cores.workflow_agent import workflow_chat_stream


def create_chat_tab():
    """创建客服对话界面"""
    _create_chat_interface()


def _create_chat_interface():
    """创建客服对话界面"""
    with gr.Column():
        gr.Markdown("# 🤖 智能客服")
        gr.Markdown("为您提供7x24小时的智能服务")

        # JavaScript：页面加载后将 localStorage 中的 userId 同步到 Cookie
        gr.HTML("""
        <script>
        window.addEventListener('load', function() {
            setTimeout(function() {
                var userId = localStorage.getItem('userId');
                if (userId) {
                    document.cookie = 'user_id=' + encodeURIComponent(userId) + ';path=/;SameSite=Lax';
                }
            }, 500);
        });
        </script>
        """)

        with gr.Row():
            with gr.Column(scale=1):
                gr.Markdown("### 📝 会话管理")

                new_session_btn = gr.Button("➕ 新建会话", variant="primary")

                # 历史会话下拉框
                session_select = gr.Dropdown(
                    label="历史对话",
                    choices=_get_session_choices(),
                    interactive=True,
                    allow_custom_value=False
                )

                # 删除会话按钮
                delete_session_btn = gr.Button(
                    "🗑️ 删除选中会话",
                    variant="stop"
                )

                gr.Markdown("---")
                
                # 模式切换区域
                gr.Markdown("### 🎯 对话模式")
                
                mode_toggle_btn = gr.Button(
                    "🎓 专业提问",
                    variant="secondary"
                )
                
                mode_indicator = gr.Markdown(
                    "当前模式: **一般模式** - 智能识别您的问题，自动选择合适的工具处理",
                    elem_id="mode-indicator"
                )

                gr.Markdown("### ⚡ 快捷操作")
                quick_questions = gr.Dropdown(
                    label="常见问题",
                    choices=[
                        "搜索商品",
                        "查询订单",
                        "联系人工客服"
                    ],
                    interactive=True
                )

            with gr.Column(scale=5):
                chatbot = gr.Chatbot(
                    label="智能客服",
                    avatar_images=(None, None),
                    height=600
                )

                with gr.Row():
                    msg_input = gr.Textbox(
                        label="请输入您的问题",
                        placeholder="请输入您的问题...",
                        show_label=False,
                        scale=4
                    )
                    send_btn = gr.Button("发送", variant="primary", scale=1)

        session_state = gr.State({"session_id": None})
        mode_state = gr.State({"mode": "normal"})  # normal 或 professional

        # 绑定事件
        msg_input.submit(
            chat_fn,
            inputs=[msg_input, chatbot, session_state, mode_state],
            outputs=[chatbot, msg_input, session_state]
        )
        send_btn.click(
            chat_fn,
            inputs=[msg_input, chatbot, session_state, mode_state],
            outputs=[chatbot, msg_input, session_state]
        )
        quick_questions.change(
            use_quick_question,
            inputs=[quick_questions],
            outputs=[msg_input]
        )

        # 新建会话
        new_session_btn.click(
            new_session,
            inputs=[],
            outputs=[chatbot, session_state, session_select]
        )

        # 选择会话
        session_select.change(
            load_session,
            inputs=[session_select],
            outputs=[chatbot, session_state]
        )

        # 删除选中的会话
        delete_session_btn.click(
            delete_selected_session,
            inputs=[session_select, session_state],
            outputs=[chatbot, session_state, session_select]
        )

        # 模式切换
        mode_toggle_btn.click(
            toggle_mode,
            inputs=[mode_state],
            outputs=[mode_state, mode_toggle_btn, mode_indicator]
        )


def initialize_chat_tab() -> List:
    """
    初始化聊天标签页

    返回:
        会话选项列表
    """
    return _get_session_choices()


def _get_session_choices() -> List[Tuple[str, str]]:
    """获取会话选项列表"""
    session_manager = get_session_manager()
    sessions = session_manager.list_sessions()

    choices = [("— 选择历史会话 —", "")]
    for s in sessions:
        title = s.get('title', '新对话')
        updated_at = s.get('updated_at', '')
        try:
            if updated_at:
                dt = datetime.fromisoformat(updated_at)
                time_str = dt.strftime('%Y-%m-%d %H:%M')
                display = f"{title} ({time_str})"
            else:
                display = title
        except:
            display = title
        choices.append((display, s['id']))

    return choices


def new_session() -> Tuple[List, Dict, gr.update]:
    """
    创建新会话

    返回:
        chat_history: 初始聊天历史
        session_state: 会话状态
        session_update: 更新后的会话下拉框
    """
    session_manager = get_session_manager()
    # 使用 "年-月-日-xx时xx分" 格式命名
    title = datetime.now().strftime('%Y-%m-%d-%H时%M分')
    session_id = session_manager.create_session(title=title)

    metrics = get_metrics_collector()
    metrics.record_conversation_start(session_id)

    welcome_message = {"role": "assistant", "content": "您好！我是智能客服，有什么可以帮助您的吗？"}
    chat_history = [welcome_message]

    # 刷新会话选项 - 使用 gr.update() 更新组件
    choices = _get_session_choices()
    session_update = gr.update(choices=choices, value=None)

    return chat_history, {"session_id": session_id}, session_update


def load_session(session_id: str) -> Tuple[List, Dict]:
    """
    加载指定会话

    参数:
        session_id: 会话ID

    返回:
        chat_history: 聊天历史
        session_state: 会话状态
    """
    if not session_id or session_id == "":
        # 当 dropdown 被清空时，不做任何改变（防止级联事件）
        return gr.skip(), gr.skip()

    session_manager = get_session_manager()
    session = session_manager.get_session(session_id)

    if not session:
        return gr.skip(), gr.skip()

    messages = session.get("messages", [])
    # 转换消息格式为 Chatbot 支持的 messages 格式
    formatted_history = []
    for msg in messages:
        role = msg.get("role", "")
        content = msg.get("content", "")
        if role in ("user", "assistant"):
            formatted_history.append({"role": role, "content": content})

    return formatted_history, {"session_id": session_id}


def delete_selected_session(session_id: str, session_state: Dict) -> Tuple[List, Dict, gr.update]:
    """
    删除选中的会话

    参数:
        session_id: 要删除的会话ID
        session_state: 当前会话状态

    返回:
        chat_history: 更新后的聊天历史
        session_state: 更新后的会话状态
        session_update: 更新后的会话下拉框
    """
    if not session_id or session_id == "":
        choices = _get_session_choices()
        session_update = gr.update(choices=choices, value=None)
        return gr.skip(), session_state, session_update

    session_manager = get_session_manager()

    # 检查是否删除的是当前会话
    current_session_id = session_state.get("session_id")
    is_current_session = (session_id == current_session_id)

    # 删除会话
    session_manager.delete_session(session_id)

    # 刷新会话选项
    choices = _get_session_choices()

    if is_current_session:
        # 删除当前会话：清空聊天历史和状态
        chat_history = []
        new_state = {"session_id": None}
    else:
        # 删除非当前会话：保留当前聊天历史和状态
        chat_history = gr.skip()
        new_state = session_state

    # 总是清空 dropdown value 并更新 choices，确保前端刷新
    session_update = gr.update(choices=choices, value=None)

    return chat_history, new_state, session_update


def use_quick_question(question: str) -> str:
    return question or ""


def toggle_mode(mode_state: Dict) -> Tuple[Dict, gr.update, gr.update]:
    """
    切换对话模式

    参数:
        mode_state: 当前模式状态

    返回:
        new_mode_state: 更新后的模式状态
        btn_update: 按钮文本更新
        indicator_update: 指示器文本更新
    """
    current_mode = mode_state.get("mode", "normal")
    
    if current_mode == "normal":
        # 切换到专业模式
        new_mode = "professional"
        new_btn_text = "💬 一般模式"
        new_indicator = "当前模式: **专业提问** - 所有问题直接通过 Dify 工作流处理，获得更专业的回答"
    else:
        # 切换到一般模式
        new_mode = "normal"
        new_btn_text = "🎓 专业提问"
        new_indicator = "当前模式: **一般模式** - 智能识别您的问题，自动选择合适的工具处理"

    new_mode_state = {"mode": new_mode}
    btn_update = gr.update(value=new_btn_text)
    indicator_update = gr.update(value=new_indicator)

    print(f"[模式切换] 切换到: {new_mode}")
    return new_mode_state, btn_update, indicator_update


def chat_fn(message, history: List, session_state: Dict, mode_state: Dict, request: gr.Request = None):
    if isinstance(message, dict):
        user_text = message.get("text", "")
        files = message.get("files", [])
    else:
        user_text = message if isinstance(message, str) else str(message)
        files = []

    session_id = session_state.get("session_id")
    current_mode = mode_state.get("mode", "normal")

    if not user_text.strip() and not files:
        yield history, message, session_state
        return

    if not session_id:
        session_manager = get_session_manager()
        session_id = session_manager.create_session()
        session_state["session_id"] = session_id
        metrics = get_metrics_collector()
        metrics.record_conversation_start(session_id)

    if files:
        file_info = "\n".join([f"[文件: {f}]" for f in files])
        display_text = f"{user_text}\n{file_info}" if user_text else file_info
    else:
        display_text = user_text

    # 从 Cookie 中读取用户ID
    user_id = "anonymous"
    if request is not None:
        try:
            cookies = request.cookies
            cookie_uid = cookies.get("user_id", "")
            if cookie_uid:
                from urllib.parse import unquote
                user_id = unquote(cookie_uid)
        except Exception:
            pass

    if user_id == "anonymous" and session_id:
        user_id = session_id

    try:
        session_manager = get_session_manager()
        metrics = get_metrics_collector()

        new_history = history.copy()
        new_history.append({"role": "user", "content": user_text})
        new_history.append({"role": "assistant", "content": ""})
        
        full_response = ""
        
        # 根据模式选择不同的处理方式
        if current_mode == "professional":
            # 专业模式：直接调用工作流
            print(f"[专业模式] 用户提问: {user_text[:50]}")
            for chunk in workflow_chat_stream(user_text, user_id=user_id):
                full_response += chunk
                new_history[-1]["content"] = full_response
                yield new_history, "", session_state
        else:
            # 一般模式：通过智能 Agent 路由
            print(f"[一般模式] 用户提问: {user_text[:50]}")
            for chunk in agent_chat_stream(user_text, user_id=user_id):
                full_response += chunk
                new_history[-1]["content"] = full_response
                yield new_history, "", session_state
        
        session_manager.add_message(session_id, "user", user_text)
        session_manager.add_message(session_id, "assistant", full_response)
        metrics.record_message(session_id)

    except Exception as e:
        error_msg = f"抱歉，处理您的请求时出现了问题，请稍后再试。"
        new_history = history.copy()
        new_history.append({"role": "user", "content": user_text})
        new_history.append({"role": "assistant", "content": error_msg})
        yield new_history, "", session_state
