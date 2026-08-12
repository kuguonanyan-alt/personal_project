"""
商品 API 模块
============

提供商品查询功能，支持从 MySQL 数据库获取商品数据
支持分页查询，可作为 FastAPI 路由使用
"""

import json
import os
import math
from decimal import Decimal
from typing import Optional, List, Dict, Any


class DecimalEncoder(json.JSONEncoder):
    """处理 Decimal 类型的 JSON 编码器"""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def format_sales(sales: int) -> str:
    """格式化销量显示"""
    if sales >= 100000:
        return f"{sales // 10000}万+"
    elif sales >= 10000:
        return f"{sales // 10000}万+"
    elif sales >= 1000:
        return f"{sales // 1000}千+"
    else:
        return str(sales)


def get_total_count(keyword: str = '') -> int:
    """
    获取商品总数
    
    参数:
        keyword: 搜索关键词
    """
    try:
        from db.mysql_manager import MySQLManager
        
        manager = MySQLManager()
        if not manager.connect():
            return 0
        
        conditions = ["status = 1"]
        params = []
        
        if keyword:
            conditions.append("(title LIKE %s OR brand LIKE %s OR description LIKE %s)")
            keyword_pattern = f"%{keyword}%"
            params.extend([keyword_pattern, keyword_pattern, keyword_pattern])
        
        where_clause = " AND ".join(conditions)
        
        sql = f"SELECT COUNT(*) as total FROM products WHERE {where_clause}"
        result = manager.query(sql, tuple(params))
        manager.disconnect()
        
        return result[0]['total'] if result else 0
    except Exception as e:
        print(f"❌ 获取商品总数失败: {e}")
        return 0


def get_products_from_mysql(keyword: str = '', page: int = 1, page_size: int = 20) -> Optional[List[Dict[str, Any]]]:
    """
    从 MySQL 数据库获取商品数据（支持分页）
    
    参数:
        keyword: 搜索关键词
        page: 页码（从1开始）
        page_size: 每页数量
    """
    try:
        from db.mysql_manager import MySQLManager
        
        manager = MySQLManager()
        if not manager.connect():
            print("❌ MySQL 连接失败")
            return None
        
        conditions = ["status = 1"]
        params = []
        
        if keyword:
            conditions.append("(title LIKE %s OR brand LIKE %s OR description LIKE %s)")
            keyword_pattern = f"%{keyword}%"
            params.extend([keyword_pattern, keyword_pattern, keyword_pattern])
        
        where_clause = " AND ".join(conditions)
        
        offset = (page - 1) * page_size
        
        sql = f"""
            SELECT 
                id,
                title AS name,
                final_price AS price,
                final_price * 1.2 AS original_price,
                reviews_count AS sales,
                image_url AS image,
                seller_name AS store,
                brand AS location,
                rating,
                brand,
                url
            FROM products 
            WHERE {where_clause}
            ORDER BY rating DESC, reviews_count DESC
            LIMIT %s OFFSET %s
        """
        params.extend([page_size, offset])
        
        products = manager.query(sql, tuple(params))
        manager.disconnect()
        
        if not products:
            print("⚠️ MySQL 中没有商品数据")
            return None
        
        for p in products:
            p['price'] = float(p['price']) if p['price'] else 0.0
            p['original_price'] = round(float(p['original_price']), 2) if p['original_price'] else 0.0
            p['sales'] = format_sales(p['sales'])
            p['location'] = p.get('location') or '全球'
        
        print(f"✅ 从 MySQL 获取到 {len(products)} 个商品 (第{page}页)")
        return products
    except ImportError as e:
        print(f"❌ 导入模块失败: {e}")
        return None
    except Exception as e:
        print(f"❌ 从 MySQL 获取商品数据失败: {e}")
        return None


def get_products_response(keyword: str = '', page: int = 1, page_size: int = 20) -> Dict[str, Any]:
    """
    获取商品列表的响应数据（支持分页）
    
    参数:
        keyword: 搜索关键词
        page: 页码（从1开始）
        page_size: 每页数量
    """
    total = get_total_count(keyword=keyword)
    total_pages = max(1, math.ceil(total / page_size))
    
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages
    
    products = get_products_from_mysql(keyword=keyword, page=page, page_size=page_size)
    
    return {
        'success': True,
        'data': products if products else [],
        'keyword': keyword,
        'pagination': {
            'page': page,
            'page_size': page_size,
            'total': total,
            'total_pages': total_pages
        }
    }


def get_products_json(keyword: str = '', page: int = 1, page_size: int = 20) -> str:
    """
    获取商品列表的 JSON 字符串（支持分页）
    
    参数:
        keyword: 搜索关键词
        page: 页码（从1开始）
        page_size: 每页数量
    """
    response = get_products_response(keyword=keyword, page=page, page_size=page_size)
    return json.dumps(response, ensure_ascii=False, cls=DecimalEncoder)


def create_purchase_table():
    """创建购买记录表（如果不存在）"""
    try:
        from db.mysql_manager import MySQLManager
        
        manager = MySQLManager()
        if not manager.connect():
            print("❌ MySQL 连接失败，无法创建购买记录表")
            return False
        
        sql = """
        CREATE TABLE IF NOT EXISTS purchase_records (
            id INT AUTO_INCREMENT PRIMARY KEY,
            product_id INT NOT NULL,
            product_name VARCHAR(500) NOT NULL,
            product_price DECIMAL(10, 2) NOT NULL,
            product_image VARCHAR(500),
            product_store VARCHAR(200),
            product_url VARCHAR(500),
            user_id VARCHAR(100) DEFAULT 'anonymous',
            purchase_time DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_product_id (product_id),
            INDEX idx_user_id (user_id),
            INDEX idx_purchase_time (purchase_time)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
        
        manager.execute(sql)
        manager.disconnect()
        print("✅ 购买记录表创建成功")
        return True
    except Exception as e:
        print(f"❌ 创建购买记录表失败: {e}")
        return False


def save_purchase(product_id: int, product_name: str, product_price: float,
                  product_image: str = '', product_store: str = '',
                  product_url: str = '', user_id: str = 'anonymous') -> bool:
    """
    保存购买记录
    
    参数:
        product_id: 商品ID
        product_name: 商品名称
        product_price: 商品价格
        product_image: 商品图片
        product_store: 店铺名称
        product_url: 商品链接
        user_id: 用户ID
    
    返回:
        是否保存成功
    """
    try:
        from db.mysql_manager import MySQLManager
        
        manager = MySQLManager()
        if not manager.connect():
            print("❌ MySQL 连接失败，无法保存购买记录")
            return False
        
        data = {
            'product_id': product_id,
            'product_name': product_name[:500] if product_name else '',
            'product_price': product_price,
            'product_image': product_image[:500] if product_image else '',
            'product_store': product_store[:200] if product_store else '',
            'product_url': product_url[:500] if product_url else '',
            'user_id': user_id[:100] if user_id else 'anonymous'
        }
        
        record_id = manager.insert('purchase_records', data)
        manager.disconnect()
        print(f"✅ 购买记录保存成功: ID={record_id}, 商品={product_name[:50]}...")
        return True
    except Exception as e:
        print(f"❌ 保存购买记录失败: {e}")
        return False