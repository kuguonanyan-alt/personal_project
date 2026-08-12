# UI 模块
# 包含 Gradio 界面的各个标签页组件

from .chat_tab import create_chat_tab
from .kb_tab import create_kb_tab

__all__ = [
    "create_chat_tab",
    "create_kb_tab"
]
