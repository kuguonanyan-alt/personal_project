"""
智能客服工具模块
===============

将商品搜索、订单查询、工作流调用、RAG检索封装为 LangChain Tool，供 Agent 调用。
"""

from langchain_core.tools import tool


def _search_products_impl(keyword: str, limit: int = 5) -> str:
    """商品搜索的实际实现，返回格式化文本"""
    from intent_handler import search_products, extract_keyword

    if not keyword or not keyword.strip():
        products = search_products("", limit=limit)
    else:
        products = search_products(keyword, limit=limit)

    if not products:
        return f'抱歉，没有找到关于"{keyword}"的商品。您可以尝试其他关键词。'

    parts = [f'为您找到以下与"{keyword}"相关的商品：\n']
    for i, p in enumerate(products, 1):
        name = p.get("name", "未知商品")
        price = p.get("price", 0)
        store = p.get("store", "")
        rating = p.get("rating", 0)
        url = p.get("url", "")

        part = f"{i}. {name}"
        part += f"\n   价格: ¥{price}"
        if store:
            part += f"\n   店铺: {store}"
        if rating:
            part += f"\n   评分: {rating} ★"
        if url:
            part += f"\n   链接: {url}"
        parts.append(part)

    parts.append("\n如果您想了解更多商品详情，请随时告诉我！")
    return "\n\n".join(parts)


def _query_orders_impl(user_id: str, limit: int = 10) -> str:
    """订单查询的实际实现，返回格式化文本"""
    from intent_handler import query_user_orders

    orders = query_user_orders(user_id, limit=limit)

    if not orders:
        return "您暂时还没有购买记录。如果您在商品展示页面点击了商品，购买记录将会保存到这里。"

    parts = [f"您共有 {len(orders)} 条购买记录，以下是最近的购买信息：\n"]
    for i, order in enumerate(orders, 1):
        product_name = order.get("product_name", "未知商品")
        product_price = order.get("product_price", 0)
        product_store = order.get("product_store", "")
        purchase_time = order.get("purchase_time", "")

        part = f"{i}. {product_name}"
        part += f"\n   价格: ¥{product_price}"
        if product_store:
            part += f"\n   店铺: {product_store}"
        if purchase_time:
            if hasattr(purchase_time, 'strftime'):
                part += f"\n   购买时间: {purchase_time.strftime('%Y-%m-%d %H:%M')}"
            else:
                part += f"\n   购买时间: {purchase_time}"
        parts.append(part)

    parts.append("\n如果您需要查询订单详情或办理退换货，请联系客服协助处理。")
    return "\n\n".join(parts)


def _dify_workflow_impl(query: str, user_id: str) -> str:
    """Dify 工作流调用的实际实现"""
    from mcp.dify_tool import get_dify_tool

    dify_tool = get_dify_tool()
    result = dify_tool.run_workflow(query, user_id=user_id)

    if result.get("success"):
        return dify_tool.get_answer_from_result(result)
    else:
        error = result.get("error", "工作流执行失败")
        return f"抱歉，处理您的请求时出现了问题：{error}"


def _rag_search_impl(query: str, top_k: int = 5) -> str:
    """RAG 检索实现：从 Chroma 知识库检索相关内容"""
    try:
        from rag.rag_engine_chroma import get_rag_engine
        engine = get_rag_engine()

        # 获取所有知识库
        kbs = engine.list_knowledge_bases()
        if not kbs:
            return "当前知识库为空，请先在知识库管理中上传文档。"

        # 在所有知识库中检索
        all_results = []
        for kb_name in kbs:
            results = engine.hybrid_search(query, kb_name, top_k=top_k)
            for r in results:
                r["kb_name"] = kb_name
                all_results.append(r)

        if not all_results:
            return "未在知识库中找到与您的问题相关的内容。"

        # 按相关度排序
        all_results.sort(key=lambda x: x.get("score", 0), reverse=True)
        all_results = all_results[:top_k]

        # 格式化输出
        parts = [f"📚 从知识库中检索到以下相关内容：\n"]
        for i, r in enumerate(all_results, 1):
            score = r.get("score", 0)
            content = r.get("content", "")
            kb_name = r.get("kb_name", "")
            source = r.get("source", "")

            part = f"【来源: {kb_name}/{source}】"
            part += f"\n相关度: {score:.2f}"
            part += f"\n{content[:500]}"
            parts.append(part)

        return "\n\n".join(parts)
    except ImportError:
        # 回退到原始引擎
        try:
            from rag.rag_engine import get_rag_engine
            engine = get_rag_engine()
            kbs = engine.list_knowledge_bases()
            if not kbs:
                return "当前知识库为空，请先在知识库管理中上传文档。"

            all_results = []
            for kb_name in kbs:
                results = engine.hybrid_search(query, kb_name, top_k=top_k)
                for r in results:
                    r["kb_name"] = kb_name
                    all_results.append(r)

            if not all_results:
                return "未在知识库中找到与您的问题相关的内容。"

            all_results.sort(key=lambda x: x.get("score", 0), reverse=True)
            all_results = all_results[:top_k]

            parts = [f"📚 从知识库中检索到以下相关内容：\n"]
            for i, r in enumerate(all_results, 1):
                score = r.get("score", 0)
                content = r.get("content", "")
                kb_name = r.get("kb_name", "")
                source = r.get("source", "")

                part = f"【来源: {kb_name}/{source}】"
                part += f"\n相关度: {score:.2f}"
                part += f"\n{content[:500]}"
                parts.append(part)

            return "\n\n".join(parts)
        except Exception as e:
            return f"知识库检索暂时不可用: {str(e)}"
    except Exception as e:
        return f"知识库检索出错: {str(e)}"


def create_service_tools(user_id: str):
    """
    创建绑定了用户ID的工具集

    为当前用户创建四个工具：RAG检索、商品搜索、订单查询、工作流调用。
    RAG检索具有最高优先级，用于检索知识库内容。
    user_id 在闭包中绑定，LLM 无需也无法指定该参数。

    参数:
        user_id: 当前用户ID，绑定到订单查询和工作流工具中

    返回:
        LangChain Tool 列表
    """

    @tool
    def rag_search(query: str) -> str:
        """
        从知识库中检索相关内容。当用户询问商品政策、售后规则、购物流程等
        知识库中存储的内容时使用此工具。这是最高优先级的检索工具。

        参数:
            query: 检索问题，如"如何退货"、"退款政策"、"发货时间"等
        """
        return _rag_search_impl(query, top_k=5)

    @tool
    def search_products(keyword: str) -> str:
        """
        搜索商品数据库，根据关键词查找相关商品。
        当用户想搜索、查找、推荐、浏览商品时使用此工具。

        参数:
            keyword: 搜索关键词，如"手机"、"沙发"、"服装"等商品类型或名称
        """
        return _search_products_impl(keyword, limit=5)

    @tool
    def query_orders() -> str:
        """
        查询当前用户的购买记录/订单历史。
        当用户询问订单、购买记录、消费历史、之前买过什么时使用此工具。
        无需任何参数，自动查询当前用户的所有购买记录。
        """
        return _query_orders_impl(user_id, limit=10)

    @tool
    def dify_workflow(query: str) -> str:
        """
        通过 Dify 工作流处理复杂客服问题，包括：
        - 售后政策咨询
        - 退换货流程
        - 物流信息查询
        - 业务规则说明
        当其他工具不适用时使用此通用工具。

        参数:
            query: 用户的查询问题
        """
        return _dify_workflow_impl(query, user_id)

    return [rag_search, search_products, query_orders, dify_workflow]
