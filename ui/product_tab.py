"""
商品展示标签页
==============

淘宝风格的商品展示界面，显示空调类商品和价格
"""

import gradio as gr
import os


def create_product_tab():
    """创建商品展示标签页"""
    html_path = os.path.join(os.path.dirname(__file__), 'product_page.html')
    with open(html_path, 'r', encoding='utf-8') as f:
        html_content = f.read()
    
    with gr.Blocks() as product_block:
        gr.HTML(html_content)
    
    return product_block, None
