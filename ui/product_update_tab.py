"""
商品更新标签页
==============

职责
----
提供商品数据管理界面，支持：
  - 新增商品（自动填充缺失ID）
  - 修改商品信息
  - 删除商品
"""

import gradio as gr
from typing import Dict, List, Tuple, Optional


def create_product_update_tab():
    """创建商品更新标签页"""
    _create_product_update_interface()


def _create_product_update_interface():
    """创建商品更新界面"""
    with gr.Column():
        gr.Markdown("# 📦 商品更新")
        gr.Markdown("管理员可通过此页面新增、修改或删除商品信息")

        with gr.Row():
            # 左侧：操作区
            with gr.Column(scale=1):
                gr.Markdown("### 商品操作")

                operation_mode = gr.Radio(
                    label="操作模式",
                    choices=["新增商品", "修改商品", "删除商品"],
                    value="新增商品"
                )

                # 商品ID输入（修改/删除模式使用）
                product_id_input = gr.Number(
                    label="商品ID",
                    value=None,
                    visible=False,
                    precision=0
                )

                # 加载按钮（修改模式使用）
                load_btn = gr.Button(
                    "加载商品信息",
                    variant="secondary",
                    visible=False
                )

                gr.Markdown("---")

                # 商品信息表单
                with gr.Column(visible=True) as form_section:
                    gr.Markdown("### 商品信息")

                    title_input = gr.Textbox(
                        label="商品名称 *",
                        placeholder="请输入商品名称",
                        max_lines=1
                    )

                    description_input = gr.Textbox(
                        label="商品描述",
                        placeholder="请输入商品描述",
                        lines=4
                    )

                    with gr.Row():
                        price_input = gr.Number(
                            label="现价 *",
                            value=0.0,
                            minimum=0
                        )
                        currency_input = gr.Textbox(
                            label="货币",
                            value="USD",
                            max_lines=1
                        )

                    image_url_input = gr.Textbox(
                        label="商品图片URL",
                        placeholder="https://...",
                        max_lines=1
                    )

                    gr.Markdown("""
                    <div style="background:#fffbe6;border:1px solid #ffe58f;border-radius:4px;padding:10px 12px;font-size:12px;color:#8c6900;line-height:1.6;">
                    ⚠️ <strong>图片链接提示</strong>：请勿使用 699pic.com、百度图片、CSDN 等有防盗链的链接<br>
                    ✅ 可复制以下示例作为图片URL：<br>
                    <strong>Unsplash</strong>（高质量免费图）：<br>
                    <code>https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=300</code><br>
                    <strong>Picsum</strong>（随机占位图）：<br>
                    <code>https://picsum.photos/300/300</code><br>
                    <strong>Placehold</strong>（纯色占位图）：<br>
                    <code>https://placehold.co/300x300</code>
                    </div>
                    """)

                    url_input = gr.Textbox(
                        label="商品链接",
                        placeholder="https://...",
                        max_lines=1
                    )

                    seller_name_input = gr.Textbox(
                        label="卖家名称",
                        placeholder="请输入卖家名称",
                        max_lines=1
                    )

                    availability_input = gr.Textbox(
                        label="库存状态",
                        value="In Stock",
                        max_lines=1
                    )

                    status_input = gr.Radio(
                        label="上架状态",
                        choices=["上架", "下架"],
                        value="上架"
                    )

                submit_btn = gr.Button(
                    "提交",
                    variant="primary"
                )

                result_msg = gr.Markdown("")

        # 事件绑定
        operation_mode.change(
            _on_mode_change,
            inputs=[operation_mode],
            outputs=[product_id_input, load_btn, form_section, submit_btn]
        )

        load_btn.click(
            _load_product,
            inputs=[product_id_input],
            outputs=[
                title_input, description_input,
                price_input, currency_input,
                image_url_input, url_input,
                seller_name_input, availability_input,
                status_input, result_msg
            ]
        )

        submit_btn.click(
            _submit_product,
            inputs=[
                operation_mode, product_id_input,
                title_input, description_input,
                price_input, currency_input,
                image_url_input, url_input,
                seller_name_input, availability_input,
                status_input
            ],
            outputs=[result_msg]
        )


def _on_mode_change(mode: str) -> Tuple:
    """操作模式切换"""
    if mode == "新增商品":
        return (
            gr.update(visible=False, value=None),  # product_id_input
            gr.update(visible=False),               # load_btn
            gr.update(visible=True),                # form_section
            gr.update(value="提交", visible=True)   # submit_btn
        )
    elif mode == "修改商品":
        return (
            gr.update(visible=True, label="商品ID（输入要修改的ID）"),
            gr.update(visible=True),
            gr.update(visible=True),
            gr.update(value="提交修改", visible=True)
        )
    elif mode == "删除商品":
        return (
            gr.update(visible=True, label="商品ID（输入要删除的ID）"),
            gr.update(visible=False),
            gr.update(visible=False),
            gr.update(value="🗑️ 删除商品", visible=True, variant="stop")
        )
    else:
        return (
            gr.update(visible=False),
            gr.update(visible=False),
            gr.update(visible=True),
            gr.update(visible=True)
        )


def _get_next_available_id() -> int:
    """获取下一个可用的ID（优先填充缺失的ID）"""
    try:
        from db.mysql_manager import get_mysql_manager
        manager = get_mysql_manager()

        # 查找所有已存在的ID
        result = manager.query("SELECT id FROM products ORDER BY id")
        existing_ids = set(row['id'] for row in result)

        # 从1开始找第一个缺失的ID
        next_id = 1
        while next_id in existing_ids:
            next_id += 1

        return next_id
    except Exception:
        # 如果出错，使用 AUTO_INCREMENT
        return None


def _load_product(product_id: int) -> Tuple:
    """加载商品信息到表单"""
    empty_returns = ("", "", 0.0, "USD", "", "", "", "In Stock", "上架", "")

    if not product_id:
        return empty_returns + ("请输入商品ID",)

    try:
        from db.mysql_manager import get_mysql_manager
        manager = get_mysql_manager()

        sql = "SELECT * FROM products WHERE id = %s"
        result = manager.query(sql, (int(product_id),))

        if not result:
            return empty_returns + (f"未找到ID为 {product_id} 的商品",)

        p = result[0]

        title = p.get("title", "")
        description = p.get("description", "") or ""
        final_price = float(p.get("final_price", 0) or 0)
        currency = p.get("currency", "USD") or "USD"
        image_url = p.get("image_url", "") or ""
        url = p.get("url", "") or ""
        seller_name = p.get("seller_name", "") or ""
        availability = p.get("availability", "In Stock") or "In Stock"

        # 修复：使用正确的默认值避免 0 被转换为 1
        db_status = p.get("status", 1)
        if db_status is None:
            db_status = 1
        status = "上架" if int(db_status) == 1 else "下架"

        return (title, description, final_price, currency,
                image_url, url, seller_name, availability,
                status, f"已加载商品: {title[:30]}...")

    except Exception as e:
        return empty_returns + (f"加载失败: {str(e)}",)


def _submit_product(mode: str, product_id: Optional[int],
                    title: str, description: str,
                    price: float, currency: str,
                    image_url: str, url: str,
                    seller_name: str, availability: str,
                    status: str) -> str:
    """提交商品（新增、修改或删除）"""

    try:
        from db.mysql_manager import get_mysql_manager
        manager = get_mysql_manager()

        if mode == "新增商品":
            if not title or not title.strip():
                return "商品名称不能为空"

            if price is None or price < 0:
                return "现价必须大于等于0"

            # 获取下一个可用ID（填充缺失的ID）
            next_id = _get_next_available_id()

            data = {
                "title": title.strip()[:500],
                "description": (description or "").strip() or None,
                "final_price": round(float(price), 2),
                "currency": (currency or "USD").strip()[:10],
                "availability": (availability or "In Stock").strip()[:200],
                "image_url": (image_url or "").strip()[:1000] or None,
                "url": (url or "").strip()[:1000] or None,
                "seller_name": (seller_name or "").strip()[:200] or None,
                "status": 1 if status == "上架" else 0,
            }

            if next_id:
                # 使用指定的ID填充
                data["id"] = next_id
                sql = """
                    INSERT INTO products 
                    (id, title, description, final_price, currency, 
                     availability, image_url, url, 
                     seller_name, status)
                    VALUES (%(id)s, %(title)s, %(description)s, %(final_price)s, 
                            %(currency)s, %(availability)s, %(image_url)s, %(url)s, 
                            %(seller_name)s, %(status)s)
                """
                manager.execute(sql, data)
                msg = f"✅ 商品新增成功！商品ID: **{next_id}** - {title[:30]}..."
                print(f"[商品更新] 新增商品 ID={next_id}: {title[:50]}")
            else:
                # 使用 AUTO_INCREMENT
                sql = """
                    INSERT INTO products 
                    (title, description, final_price, currency, 
                     availability, image_url, url, 
                     seller_name, status)
                    VALUES (%(title)s, %(description)s, %(final_price)s, %(currency)s, 
                            %(availability)s, %(image_url)s, %(url)s, 
                            %(seller_name)s, %(status)s)
                """
                manager.execute(sql, data)
                last_id_result = manager.query("SELECT LAST_INSERT_ID() as id")
                new_id = last_id_result[0]["id"] if last_id_result else None
                msg = f"✅ 商品新增成功！商品ID: **{new_id}** - {title[:30]}..."
                print(f"[商品更新] 新增商品 ID={new_id}: {title[:50]}")

            return msg

        elif mode == "修改商品":
            if not product_id:
                return "❌ 修改模式下必须填写商品ID"

            # 检查商品是否存在
            check = manager.query("SELECT id FROM products WHERE id = %s", (int(product_id),))
            if not check:
                return f"❌ 未找到ID为 {product_id} 的商品"

            data = {
                "title": title.strip()[:500],
                "description": (description or "").strip() or None,
                "final_price": round(float(price), 2),
                "currency": (currency or "USD").strip()[:10],
                "availability": (availability or "In Stock").strip()[:200],
                "image_url": (image_url or "").strip()[:1000] or None,
                "url": (url or "").strip()[:1000] or None,
                "seller_name": (seller_name or "").strip()[:200] or None,
                "status": 1 if status == "上架" else 0,
            }

            set_clause = ", ".join([f"{k} = %({k})s" for k in data.keys()])
            sql = f"UPDATE products SET {set_clause} WHERE id = %(id)s"

            params = dict(data)
            params["id"] = int(product_id)

            manager.execute(sql, params)
            msg = f"✅ 商品修改成功: {title[:30]}... (ID={int(product_id)})"
            print(f"[商品更新] 修改商品 ID={product_id}: {title[:50]}")
            return msg

        elif mode == "删除商品":
            if not product_id:
                return "❌ 请输入要删除的商品ID"

            # 检查商品是否存在
            check = manager.query("SELECT id, title FROM products WHERE id = %s", (int(product_id),))
            if not check:
                return f"❌ 未找到ID为 {product_id} 的商品"

            product_title = check[0]['title'][:30]

            # 检查是否有购买记录（从 purchase_records 表）
            order_check = manager.query("SELECT COUNT(*) as cnt FROM purchase_records WHERE product_id = %s", (int(product_id),))
            if order_check and order_check[0]['cnt'] > 0:
                order_count = order_check[0]['cnt']
                return f"⚠️ 该商品有 {order_count} 条购买记录，无法删除。建议使用'下架'功能。"

            # 删除商品
            manager.execute("DELETE FROM products WHERE id = %s", (int(product_id),))
            msg = f"✅ 商品删除成功！已删除 ID={int(product_id)}: {product_title}..."
            print(f"[商品更新] 删除商品 ID={product_id}: {product_title}")
            return msg

    except Exception as e:
        error_msg = f"❌ 操作失败: {str(e)}"
        print(f"[商品更新] 错误: {e}")
        return error_msg
