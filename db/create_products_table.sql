-- 创建商品表
CREATE TABLE IF NOT EXISTS products (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
    title VARCHAR(500) NOT NULL COMMENT '商品标题',
    brand VARCHAR(200) DEFAULT NULL COMMENT '品牌',
    description TEXT COMMENT '商品描述',
    final_price DECIMAL(10, 2) DEFAULT 0.00 COMMENT '最终价格',
    currency VARCHAR(10) DEFAULT 'USD' COMMENT '币种',
    availability VARCHAR(200) DEFAULT 'In Stock' COMMENT '库存状态',
    reviews_count INT DEFAULT 0 COMMENT '评价数量',
    rating DECIMAL(3, 2) DEFAULT 0.00 COMMENT '评分',
    image_url VARCHAR(1000) DEFAULT NULL COMMENT '商品图片URL',
    url VARCHAR(1000) DEFAULT NULL COMMENT '商品详情URL',
    seller_name VARCHAR(200) DEFAULT NULL COMMENT '卖家名称',
    categories JSON COMMENT '商品分类',
    asin VARCHAR(50) DEFAULT NULL COMMENT 'ASIN标识',
    status TINYINT DEFAULT 1 COMMENT '状态：1-上架，0-下架',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    INDEX idx_brand (brand),
    INDEX idx_rating (rating),
    INDEX idx_reviews (reviews_count),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='亚马逊商品表';
