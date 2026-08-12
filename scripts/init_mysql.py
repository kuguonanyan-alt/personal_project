"""
MySQL 数据库初始化脚本
=======================

创建数据库表结构并插入初始商品数据
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.mysql_manager import MySQLManager


def init_tables(manager: MySQLManager):
    """初始化数据库表结构"""
    
    # 商品分类表
    manager.execute("""
        CREATE TABLE IF NOT EXISTS product_categories (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(50) NOT NULL COMMENT '分类名称',
            description TEXT COMMENT '分类描述',
            sort_order INT DEFAULT 0 COMMENT '排序',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uk_name (name)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品分类';
    """)
    
    # 商品表
    manager.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INT AUTO_INCREMENT PRIMARY KEY,
            category_id INT COMMENT '分类ID',
            name VARCHAR(255) NOT NULL COMMENT '商品名称',
            price DECIMAL(10,2) NOT NULL COMMENT '现价',
            original_price DECIMAL(10,2) COMMENT '原价',
            sales INT DEFAULT 0 COMMENT '销量',
            image_url VARCHAR(500) COMMENT '商品图片URL',
            store_name VARCHAR(100) COMMENT '店铺名称',
            location VARCHAR(50) COMMENT '发货地',
            description TEXT COMMENT '商品描述',
            status TINYINT DEFAULT 1 COMMENT '状态：1-上架，0-下架',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_category (category_id),
            INDEX idx_name (name),
            FOREIGN KEY (category_id) REFERENCES product_categories(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品表';
    """)
    
    # 订单表
    manager.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INT AUTO_INCREMENT PRIMARY KEY,
            order_no VARCHAR(50) NOT NULL COMMENT '订单编号',
            user_id VARCHAR(50) COMMENT '用户ID',
            status TINYINT DEFAULT 0 COMMENT '订单状态：0-待付款，1-已付款，2-已发货，3-已完成，4-已取消',
            total_amount DECIMAL(10,2) NOT NULL COMMENT '订单总金额',
            shipping_address TEXT COMMENT '收货地址',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uk_order_no (order_no),
            INDEX idx_user_id (user_id),
            INDEX idx_status (status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单表';
    """)
    
    # 订单明细表
    manager.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INT AUTO_INCREMENT PRIMARY KEY,
            order_id INT NOT NULL COMMENT '订单ID',
            product_id INT COMMENT '商品ID',
            quantity INT DEFAULT 1 COMMENT '数量',
            price DECIMAL(10,2) NOT NULL COMMENT '单价',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_order_id (order_id),
            INDEX idx_product_id (product_id),
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单明细表';
    """)
    
    # 用户表
    manager.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id VARCHAR(50) PRIMARY KEY COMMENT '用户ID',
            username VARCHAR(50) NOT NULL COMMENT '用户名',
            phone VARCHAR(20) COMMENT '手机号',
            email VARCHAR(100) COMMENT '邮箱',
            role TINYINT DEFAULT 0 COMMENT '角色：0-普通用户，1-客服，2-管理员',
            status TINYINT DEFAULT 1 COMMENT '状态：1-活跃，0-禁用',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uk_username (username),
            UNIQUE KEY uk_phone (phone)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户表';
    """)
    
    # 客服对话记录表
    manager.execute("""
        CREATE TABLE IF NOT EXISTS chat_records (
            id INT AUTO_INCREMENT PRIMARY KEY,
            session_id VARCHAR(50) NOT NULL COMMENT '会话ID',
            user_id VARCHAR(50) COMMENT '用户ID',
            message TEXT NOT NULL COMMENT '消息内容',
            role VARCHAR(20) NOT NULL COMMENT '角色：user-用户，bot-机器人，agent-人工客服',
            is_rag TINYINT DEFAULT 0 COMMENT '是否使用RAG：1-是，0-否',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_session_id (session_id),
            INDEX idx_user_id (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='客服对话记录';
    """)
    
    print("✅ 表结构创建完成")


def insert_initial_data(manager: MySQLManager):
    """插入初始数据"""
    
    # 插入分类数据
    categories = [
        {"name": "空调", "description": "家用空调、中央空调", "sort_order": 1},
        {"name": "冰箱", "description": "冷藏冷冻设备", "sort_order": 2},
        {"name": "洗衣机", "description": "滚筒、波轮洗衣机", "sort_order": 3},
        {"name": "电视", "description": "智能电视、大屏电视", "sort_order": 4},
        {"name": "热水器", "description": "电热水器、燃气热水器", "sort_order": 5},
        {"name": "油烟机", "description": "厨房抽油烟机", "sort_order": 6}
    ]
    
    for cat in categories:
        try:
            manager.insert("product_categories", cat)
        except Exception:
            pass
    
    print("✅ 分类数据插入完成")
    
    # 获取空调分类ID
    ac_category = manager.query_one("SELECT id FROM product_categories WHERE name = %s", ("空调",))
    if not ac_category:
        print("❌ 未找到空调分类")
        return
    
    category_id = ac_category["id"]
    
    # 插入空调商品数据
    products = [
        {
            "category_id": category_id,
            "name": "格力空调 云锦II 新一级能效变频冷暖壁挂式卧室挂机",
            "price": 3499.00,
            "original_price": 3999.00,
            "sales": 100000,
            "image_url": "https://aka.doubaocdn.com/s/PuHv1wp2Z6",
            "store_name": "格力官方旗舰店",
            "location": "珠海",
            "description": "格力云锦II系列，新一级能效，变频冷暖，壁挂式卧室挂机"
        },
        {
            "category_id": category_id,
            "name": "美的空调 酷省电 新一级能效变频冷暖家用挂机",
            "price": 2799.00,
            "original_price": 3299.00,
            "sales": 50000,
            "image_url": "https://aka.doubaocdn.com/s/ozIN1wp2Z6",
            "store_name": "美的官方旗舰店",
            "location": "佛山",
            "description": "美的酷省电系列，新一级能效，变频冷暖，家用挂机"
        },
        {
            "category_id": category_id,
            "name": "海尔空调 净畅 新一级能效变频冷暖自清洁挂机",
            "price": 2699.00,
            "original_price": 3099.00,
            "sales": 30000,
            "image_url": "https://aka.doubaocdn.com/s/8urO1wp2Z6",
            "store_name": "海尔官方旗舰店",
            "location": "青岛",
            "description": "海尔净畅系列，新一级能效，变频冷暖，自清洁功能"
        },
        {
            "category_id": category_id,
            "name": "奥克斯空调 极速侠 新一级能效变频冷暖壁挂式",
            "price": 2199.00,
            "original_price": 2599.00,
            "sales": 80000,
            "image_url": "https://aka.doubaocdn.com/s/Vda91wp2Z6",
            "store_name": "奥克斯官方旗舰店",
            "location": "宁波",
            "description": "奥克斯极速侠系列，新一级能效，变频冷暖壁挂式"
        },
        {
            "category_id": category_id,
            "name": "小米空调 巨省电Pro 新一级能效变频冷暖挂机",
            "price": 2299.00,
            "original_price": 2699.00,
            "sales": 60000,
            "image_url": "https://aka.doubaocdn.com/s/YSMd1wp2Z6",
            "store_name": "小米官方旗舰店",
            "location": "北京",
            "description": "小米巨省电Pro，新一级能效，变频冷暖挂机"
        },
        {
            "category_id": category_id,
            "name": "TCL空调 小蓝翼P7 新一级能效变频冷暖新风挂机",
            "price": 2999.00,
            "original_price": 3499.00,
            "sales": 20000,
            "image_url": "https://aka.doubaocdn.com/s/KL9w1wp2Z6",
            "store_name": "TCL官方旗舰店",
            "location": "惠州",
            "description": "TCL小蓝翼P7，新一级能效，变频冷暖新风挂机"
        },
        {
            "category_id": category_id,
            "name": "海信空调 深呼吸 新一级能效变频冷暖除甲醛挂机",
            "price": 3199.00,
            "original_price": 3699.00,
            "sales": 40000,
            "image_url": "https://aka.doubaocdn.com/s/SuER1wp2Z6",
            "store_name": "海信官方旗舰店",
            "location": "青岛",
            "description": "海信深呼吸系列，新一级能效，变频冷暖除甲醛"
        },
        {
            "category_id": category_id,
            "name": "科龙空调 玉叶 新一级能效变频冷暖静音挂机",
            "price": 2599.00,
            "original_price": 2999.00,
            "sales": 50000,
            "image_url": "https://aka.doubaocdn.com/s/fVV61wp2Z6",
            "store_name": "科龙官方旗舰店",
            "location": "佛山",
            "description": "科龙玉叶系列，新一级能效，变频冷暖静音挂机"
        },
        {
            "category_id": category_id,
            "name": "长虹空调 熊猫懒 新一级能效变频冷暖省电挂机",
            "price": 1999.00,
            "original_price": 2399.00,
            "sales": 70000,
            "image_url": "https://aka.doubaocdn.com/s/z87u1wp2Z6",
            "store_name": "长虹官方旗舰店",
            "location": "绵阳",
            "description": "长虹熊猫懒系列，新一级能效，变频冷暖省电"
        },
        {
            "category_id": category_id,
            "name": "华凌空调 新一级能效变频冷暖大出风口挂机",
            "price": 2399.00,
            "original_price": 2799.00,
            "sales": 90000,
            "image_url": "https://aka.doubaocdn.com/s/AwlX1wp2Z6",
            "store_name": "华凌官方旗舰店",
            "location": "佛山",
            "description": "华凌新一级能效，变频冷暖大出风口挂机"
        },
        {
            "category_id": category_id,
            "name": "志高空调 新一级能效变频冷暖静音省电挂机",
            "price": 1899.00,
            "original_price": 2299.00,
            "sales": 30000,
            "image_url": "https://aka.doubaocdn.com/s/KUFK1wp2Z6",
            "store_name": "志高官方旗舰店",
            "location": "肇庆",
            "description": "志高新一级能效，变频冷暖静音省电"
        },
        {
            "category_id": category_id,
            "name": "创维空调 新一级能效变频冷暖除菌挂机",
            "price": 2099.00,
            "original_price": 2499.00,
            "sales": 20000,
            "image_url": "https://aka.doubaocdn.com/s/cYlI1wp2Z6",
            "store_name": "创维官方旗舰店",
            "location": "深圳",
            "description": "创维新一级能效，变频冷暖除菌挂机"
        }
    ]
    
    for product in products:
        try:
            manager.insert("products", product)
        except Exception:
            pass
    
    print("✅ 商品数据插入完成")


def main():
    """主函数"""
    print("🚀 开始初始化 MySQL 数据库...")
    
    manager = MySQLManager()
    
    # 创建数据库（如果不存在）
    print("📦 创建数据库...")
    if not manager.create_database_if_not_exists():
        print("❌ 创建数据库失败")
        return
    
    # 连接数据库
    print("🔗 连接数据库...")
    if not manager.connect():
        print("❌ 连接数据库失败，请检查配置")
        return
    
    # 初始化表结构
    print("📋 创建表结构...")
    init_tables(manager)
    
    # 插入初始数据
    print("📥 插入初始数据...")
    insert_initial_data(manager)
    
    # 断开连接
    manager.disconnect()
    
    print("\n🎉 MySQL 数据库初始化完成！")
    print(f"数据库: {manager.database}")
    print(f"主机: {manager.host}:{manager.port}")


if __name__ == "__main__":
    main()
