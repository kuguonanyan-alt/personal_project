"""
意图识别与数据查询模块
====================

职责
----
1. 识别用户意图（搜索商品、查询订单、其他）
2. 根据意图查询相关数据
3. 将数据整合为上下文，供工作流使用
"""

import re
from typing import Dict, Any, Optional, List


# 意图关键词映射
INTENT_KEYWORDS = {
    "search_product": [
        "搜索", "查找", "找", "推荐", "商品", "产品", "买一款", "买个",
        "价格", "多少钱", "报价", "库存", "有没有", "有什么",
        "好看", "热门", "热销", "便宜", "实惠", "性价比"
    ],
    "query_order": [
        "订单", "购买记录", "消费记录", "购买历史", "之前买", "之前的", "上次买",
        "我的订单", "订单号", "查询订单", "物流", "发货", "买过",
        "买了什么", "买了哪些", "购买的", "消费了", "消费记录",
        "我的购买", "我的消费", "历史订单"
    ]
}


def detect_intent(user_text: str) -> str:
    """
    识别用户意图

    参数:
        user_text: 用户输入文本

    返回:
        意图类型: "search_product", "query_order", "general"
    """
    text = user_text.lower()
    
    # 检查订单查询意图（更优先）
    order_keywords = INTENT_KEYWORDS["query_order"]
    order_score = sum(1 for kw in order_keywords if kw in text)
    
    # 检查商品搜索意图
    product_keywords = INTENT_KEYWORDS["search_product"]
    product_score = sum(1 for kw in product_keywords if kw in text)
    
    # 决策逻辑：订单查询优先
    if order_score > 0:
        # 如果同时匹配商品关键词，检查是否有更强的订单信号
        if product_score > 0:
            # 检查是否包含"之前"、"历史"等时间相关关键词
            time_keywords = ["之前", "历史", "上次", "以前", "过去"]
            has_time_signal = any(kw in text for kw in time_keywords)
            if has_time_signal:
                return "query_order"
        return "query_order"
    
    if product_score > 0:
        return "search_product"
    
    return "general"


def extract_keyword(user_text: str, intent: str) -> str:
    """
    从用户输入中提取搜索关键词

    参数:
        user_text: 用户输入文本
        intent: 意图类型

    返回:
        提取的关键词
    """
    # 移除常见的疑问词和指令词
    noise_words = [
        "请", "帮我", "帮", "给我", "我想", "我要", "我想问",
        "搜索", "查找", "找一下", "找", "推荐", "查询",
        "有什么", "有没有", "哪些", "哪个", "一些", "点",
        "的", "吗", "呢", "吧", "啊", "？", "?",
        "可以", "能够", "请问", "告诉", "说",
        "一款", "一个", "一件", "一辆", "一套", "一台", "只", "个", "件"
    ]
    
    keyword = user_text
    for word in noise_words:
        keyword = keyword.replace(word, " ")
    
    # 清理多余空格
    keyword = re.sub(r'\s+', ' ', keyword).strip()
    
    return keyword


def search_products(keyword: str, limit: int = 5) -> List[Dict[str, Any]]:
    """
    搜索商品

    参数:
        keyword: 搜索关键词
        limit: 返回数量限制

    返回:
        商品列表
    """
    try:
        from product_api import get_products_from_mysql
        
        if not keyword:
            keyword = ""
        
        products = get_products_from_mysql(
            keyword=keyword,
            page=1,
            page_size=limit
        )
        
        return products if products else []
    except Exception as e:
        print(f"❌ 搜索商品失败: {e}")
        return []


def query_user_orders(user_id: str = "anonymous", limit: int = 5) -> List[Dict[str, Any]]:
    """
    查询用户购买记录

    参数:
        user_id: 用户ID
        limit: 返回数量限制

    返回:
        购买记录列表
    """
    try:
        from db.mysql_manager import MySQLManager
        
        manager = MySQLManager()
        if not manager.connect():
            return []
        
        sql = """
            SELECT 
                id,
                product_id,
                product_name,
                product_price,
                product_image,
                product_store,
                purchase_time
            FROM purchase_records
            WHERE user_id = %s
            ORDER BY purchase_time DESC
            LIMIT %s
        """
        
        records = manager.query(sql, (user_id, limit))
        manager.disconnect()
        
        return records if records else []
    except Exception as e:
        print(f"❌ 查询订单失败: {e}")
        return []


def build_context_for_workflow(user_text: str, user_id: str = "anonymous") -> Dict[str, Any]:
    """
    构建工作流上下文，根据用户意图添加相关数据

    参数:
        user_text: 用户输入文本
        user_id: 用户ID

    返回:
        包含意图和上下文数据的字典
    """
    intent = detect_intent(user_text)
    context = {
        "intent": intent,
        "user_text": user_text,
        "user_id": user_id
    }
    
    if intent == "search_product":
        keyword = extract_keyword(user_text, intent)
        products = search_products(keyword, limit=5)
        
        context["keyword"] = keyword
        context["products"] = products
        context["products_text"] = _format_products_text(products)
        
    elif intent == "query_order":
        orders = query_user_orders(user_id, limit=5)
        
        context["orders"] = orders
        context["orders_text"] = _format_orders_text(orders)
    
    return context


def build_enhanced_query(user_text: str, context: Dict[str, Any]) -> str:
    """
    构建增强的查询文本，将上下文数据嵌入到查询中

    参数:
        user_text: 原始用户输入
        context: 上下文数据

    返回:
        增强后的查询文本
    """
    intent = context.get("intent", "general")
    
    if intent == "search_product" and context.get("products_text"):
        enhanced = f"""用户问题：{user_text}

以下是从商品数据库中搜索到的相关商品数据，请基于这些数据回答用户的问题：

{context['products_text']}

请根据以上商品信息，为用户推荐合适的商品，并说明推荐理由。"""
        return enhanced
    
    elif intent == "query_order" and context.get("orders_text"):
        enhanced = f"""用户问题：{user_text}

以下是该用户的购买记录数据，请基于这些数据回答用户的问题：

{context['orders_text']}

请根据以上订单信息，回答用户的问题。如果用户询问的是订单状态、物流信息等，请告知用户暂时无法实时查询，建议联系客服协助处理。"""
        return enhanced
    
    else:
        return user_text


def _format_products_text(products: List[Dict[str, Any]]) -> str:
    """
    将商品列表格式化为文本

    参数:
        products: 商品列表

    返回:
        格式化的文本
    """
    if not products:
        return "（未找到相关商品）"
    
    lines = []
    for i, product in enumerate(products, 1):
        name = product.get("name", "未知商品")
        price = product.get("price", 0)
        store = product.get("store", "")
        rating = product.get("rating", 0)
        sales = product.get("sales", "")
        url = product.get("url", "")
        
        line = f"{i}. {name}"
        line += f"\n   价格: ¥{price}"
        if store:
            line += f"\n   店铺: {store}"
        if rating:
            line += f"\n   评分: {rating}"
        if sales:
            line += f"\n   销量: {sales}"
        if url:
            line += f"\n   链接: {url}"
        
        lines.append(line)
    
    return "\n\n".join(lines)


def _format_orders_text(orders: List[Dict[str, Any]]) -> str:
    """
    将订单列表格式化为文本

    参数:
        orders: 订单列表

    返回:
        格式化的文本
    """
    if not orders:
        return "（该用户暂无购买记录）"
    
    lines = []
    for order in orders:
        product_name = order.get("product_name", "未知商品")
        product_price = order.get("product_price", 0)
        product_store = order.get("product_store", "")
        purchase_time = order.get("purchase_time", "")
        
        line = f"商品: {product_name}"
        line += f"\n   价格: ¥{product_price}"
        if product_store:
            line += f"\n   店铺: {product_store}"
        if purchase_time:
            if hasattr(purchase_time, 'strftime'):
                line += f"\n   购买时间: {purchase_time.strftime('%Y-%m-%d %H:%M')}"
            else:
                line += f"\n   购买时间: {purchase_time}"
        
        lines.append(line)
    
    return "\n\n".join(lines)
