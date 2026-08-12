"""
管理员端服务 - 独立运行
========================

提供后台管理功能：知识库管理
运行端口：8156

直接复用原有的 UI 模块，保持功能一致
"""

import os
import sys
import socket
import threading

sys.setrecursionlimit(20000)
try:
    threading.stack_size(4 * 1024 * 1024)
except:
    pass

_demo = None


def _pick_free_port(preferred: int = None) -> int:
    """选择一个可用的端口"""
    candidates = [preferred] if preferred else []
    candidates.append(0)
    for port in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return int(s.getsockname()[1])
            except OSError:
                continue
    raise OSError("No free port available")


def _run_app():
    """运行 Gradio 应用"""
    global _demo
    import gradio as gr

    from ui.kb_tab import create_kb_tab
    from ui.product_update_tab import create_product_update_tab

    def create_app():
        """创建管理员端 Gradio 应用"""
        with gr.Blocks(
            title="智能客服系统 - 管理员端",
            fill_height=True
        ) as demo:
            gr.Markdown("# ⚙️ 智能客服系统 - 管理员端")
            gr.Markdown(
                "> 后台管理平台，用于监控和管理系统数据"
            )

            with gr.Tabs():
                with gr.TabItem("📖 知识库管理", id="kb"):
                    kb_list = create_kb_tab()

                with gr.TabItem("📦 商品更新", id="product_update"):
                    create_product_update_tab()

            # 页面加载时自动刷新知识库列表
            from ui.kb_tab import refresh_kb_list_fn
            demo.load(
                refresh_kb_list_fn,
                outputs=[kb_list]
            )

        return demo

    _demo = create_app()

    env_port = os.getenv("ADMIN_SERVER_PORT") or os.getenv("GRADIO_SERVER_PORT") or os.getenv("APP_PORT")
    preferred_port = int(env_port) if env_port else 8156
    port = _pick_free_port(preferred_port)

    print("[START] 管理员端服务启动中...")
    print("[INFO] 访问地址: http://127.0.0.1:{0}".format(port))
    print("[USER] 客服对话+商品展示: http://127.0.0.1:8158")
    print("[TIP] 按 Ctrl+C 停止服务")

    _demo.launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        theme=gr.themes.Soft(
            primary_hue="blue",
            secondary_hue="indigo"
        )
    )


def main():
    """主函数"""
    _run_app()


if __name__ == "__main__":
    main()
