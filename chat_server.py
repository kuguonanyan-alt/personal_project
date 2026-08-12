"""
客服对话服务 - 集成商品展示
============================

提供智能客服对话功能，集成商品展示页面和API
运行端口：8158

基于 FastAPI + Gradio 集成方式
"""

import os
import sys
import socket
import json
import threading
from typing import Optional

sys.setrecursionlimit(20000)
try:
    threading.stack_size(4 * 1024 * 1024)
except:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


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


def create_gradio_app():
    """创建 Gradio 应用（客服对话界面）"""
    import gradio as gr
    from ui.chat_tab import create_chat_tab

    with gr.Blocks(
        title="智能客服 - 在线咨询",
        fill_height=True
    ) as demo:
        create_chat_tab()

    return demo


def create_app():
    """创建 FastAPI 应用，集成 Gradio 和商品 API"""
    import gradio as gr
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse, HTMLResponse, Response, RedirectResponse
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel
    from product_api import get_products_json, create_purchase_table, save_purchase

    # 启动时创建购买记录表
    create_purchase_table()

    app = FastAPI(title="智能客服系统")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    class PurchaseRequest(BaseModel):
        product_id: int
        product_name: str
        product_price: float
        product_image: str = ''
        product_store: str = ''
        product_url: str = ''
        user_id: str = 'anonymous'

    @app.get("/api/products")
    async def api_products(keyword: str = '', page: int = 1, page_size: int = 20):
        """商品列表 API - 从 MySQL 获取真实商品数据（支持分页）"""
        try:
            json_str = get_products_json(keyword=keyword, page=page, page_size=page_size)
            return Response(
                content=json_str,
                media_type="application/json; charset=utf-8"
            )
        except Exception as e:
            error_response = {'success': False, 'error': str(e), 'data': []}
            return Response(
                content=json.dumps(error_response, ensure_ascii=False),
                status_code=500,
                media_type="application/json; charset=utf-8"
            )

    @app.post("/api/purchase")
    async def api_purchase(request: PurchaseRequest):
        """保存购买记录 API - 用户点击商品时调用"""
        try:
            success = save_purchase(
                product_id=request.product_id,
                product_name=request.product_name,
                product_price=request.product_price,
                product_image=request.product_image,
                product_store=request.product_store,
                product_url=request.product_url,
                user_id=request.user_id
            )
            if success:
                return {"success": True, "message": "购买记录保存成功"}
            else:
                return {"success": False, "message": "购买记录保存失败"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    @app.get("/api/orders")
    async def api_orders(user_id: str = "anonymous", limit: int = 10):
        """查询用户购买记录 API"""
        try:
            from intent_handler import query_user_orders
            orders = query_user_orders(user_id=user_id, limit=limit)
            return {
                "success": True,
                "data": orders,
                "count": len(orders)
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "data": []
            }

    @app.get("/product_page.html", response_class=HTMLResponse)
    async def product_page():
        """商品展示页面"""
        html_path = os.path.join(os.path.dirname(__file__), 'ui', 'product_page.html')
        with open(html_path, 'r', encoding='utf-8') as f:
            return f.read()

    @app.get("/chat_redirect.html", response_class=HTMLResponse)
    async def chat_redirect():
        """客服跳转页面（传递用户ID）"""
        html_path = os.path.join(os.path.dirname(__file__), 'ui', 'chat_redirect.html')
        with open(html_path, 'r', encoding='utf-8') as f:
            return f.read()

    @app.get("/")
    async def root():
        """根路径重定向到 Gradio 聊天界面"""
        return RedirectResponse(url="/gradio")

    @app.get("/health")
    async def health_check():
        """健康检查"""
        return {"status": "ok", "service": "chat_server"}

    gradio_app = create_gradio_app()
    app = gr.mount_gradio_app(app, gradio_app, "/gradio")

    return app


def main():
    """主函数"""
    import uvicorn
    import gradio as gr

    env_port = os.getenv("CHAT_SERVER_PORT")
    preferred_port = int(env_port) if env_port else 8158
    port = _pick_free_port(preferred_port)

    app = create_app()

    print("[START] 客服对话服务启动中...")
    print(f"[INFO] 客服对话界面: http://127.0.0.1:{port}/gradio")
    print(f"[INFO] 商品展示页面: http://127.0.0.1:{port}/product_page.html")
    print(f"[API] 商品API接口: http://127.0.0.1:{port}/api/products")
    print(f"[ADMIN] 管理员端地址: http://127.0.0.1:8156")
    print("[TIP] 按 Ctrl+C 停止服务")

    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
    except KeyboardInterrupt:
        print("\n👋 客服对话服务已停止")


if __name__ == "__main__":
    main()