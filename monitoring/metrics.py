"""
指标收集模块
============

职责
----
收集系统运行指标：
  - 对话数量统计
  - 知识库使用统计
  - API 调用统计
  - 性能指标

功能
----
- 指标记录和查询
- 时间序列统计
- 报告生成
"""

import os
import json
import sqlite3
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv


class MetricsCollector:
    """指标收集器"""

    def __init__(self, db_path: str = "./data/metrics.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """初始化数据库表"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric_type TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                value REAL NOT NULL,
                metadata TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                user_id TEXT,
                message_count INTEGER DEFAULT 0,
                start_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                end_time DATETIME,
                rag_used BOOLEAN DEFAULT 0,
                actions_count INTEGER DEFAULT 0,
                transferred_to_agent BOOLEAN DEFAULT 0
            )
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_metrics_type ON metrics(metric_type)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_metrics_time ON metrics(timestamp)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_conv_session ON conversations(session_id)
        """)

        conn.commit()
        conn.close()

    def record_metric(
        self,
        metric_type: str,
        metric_name: str,
        value: float,
        metadata: Optional[Dict] = None
    ):
        """
        记录指标

        参数:
            metric_type: 指标类型（如 "llm", "rag", "api"）
            metric_name: 指标名称
            value: 指标值
            metadata: 元数据
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        metadata_str = json.dumps(metadata or {}, ensure_ascii=False)

        cursor.execute("""
            INSERT INTO metrics (metric_type, metric_name, value, metadata)
            VALUES (?, ?, ?, ?)
        """, (metric_type, metric_name, value, metadata_str))

        conn.commit()
        conn.close()

    def record_conversation_start(self, session_id: str, user_id: Optional[str] = None):
        """
        记录会话开始

        参数:
            session_id: 会话 ID
            user_id: 用户 ID
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO conversations (session_id, user_id, start_time)
            VALUES (?, ?, CURRENT_TIMESTAMP)
        """, (session_id, user_id or ""))

        conn.commit()
        conn.close()

    def record_conversation_end(self, session_id: str):
        """
        记录会话结束

        参数:
            session_id: 会话 ID
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE conversations
            SET end_time = CURRENT_TIMESTAMP
            WHERE session_id = ?
        """, (session_id,))

        conn.commit()
        conn.close()

    def record_message(self, session_id: str):
        """
        记录消息

        参数:
            session_id: 会话 ID
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE conversations
            SET message_count = message_count + 1
            WHERE session_id = ?
        """, (session_id,))

        conn.commit()
        conn.close()

    def record_rag_use(self, session_id: str):
        """记录 RAG 使用"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE conversations
            SET rag_used = 1
            WHERE session_id = ?
        """, (session_id,))

        conn.commit()
        conn.close()

    def record_action_execution(self, session_id: str, action_type: str):
        """记录业务动作执行"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE conversations
            SET actions_count = actions_count + 1
            WHERE session_id = ?
        """, (session_id,))

        conn.commit()
        conn.close()

        # 同时记录指标
        self.record_metric("action", action_type, 1.0)

    def record_transfer_to_agent(self, session_id: str):
        """记录转人工"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE conversations
            SET transferred_to_agent = 1
            WHERE session_id = ?
        """, (session_id,))

        conn.commit()
        conn.close()

        # 记录指标
        self.record_metric("conversation", "transfer_to_agent", 1.0)

    def get_dashboard_data(self, days: int = 7) -> Dict[str, Any]:
        """
        获取仪表板数据

        参数:
            days: 统计天数

        返回:
            仪表板数据字典
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 时间范围
        since = (datetime.now() - timedelta(days=days)).isoformat()

        # 1. 会话统计
        cursor.execute("""
            SELECT COUNT(*),
                   SUM(message_count),
                   SUM(rag_used),
                   SUM(actions_count),
                   SUM(transferred_to_agent)
            FROM conversations
            WHERE start_time >= ?
        """, (since,))
        conv_stats = cursor.fetchone()

        # 2. 每日趋势
        cursor.execute("""
            SELECT DATE(start_time) as day,
                   COUNT(*) as count
            FROM conversations
            WHERE start_time >= ?
            GROUP BY DATE(start_time)
            ORDER BY day
        """, (since,))
        daily_trend = cursor.fetchall()

        # 3. 指标统计
        cursor.execute("""
            SELECT metric_type, metric_name, COUNT(*), AVG(value), SUM(value)
            FROM metrics
            WHERE timestamp >= ?
            GROUP BY metric_type, metric_name
        """, (since,))
        metric_stats = cursor.fetchall()

        conn.close()

        # 构建返回结果
        total_conversations = conv_stats[0] or 0
        total_messages = conv_stats[1] or 0
        rag_used_count = conv_stats[2] or 0
        actions_count = conv_stats[3] or 0
        transfer_count = conv_stats[4] or 0

        # 计算比率
        resolution_rate = 0.0
        if total_conversations > 0:
            resolution_rate = ((total_conversations - transfer_count) / total_conversations) * 100

        rag_rate = 0.0
        if total_conversations > 0:
            rag_rate = (rag_used_count / total_conversations) * 100

        return {
            "period_days": days,
            "summary": {
                "total_conversations": total_conversations,
                "total_messages": total_messages,
                "rag_used_count": rag_used_count,
                "rag_rate": round(rag_rate, 1),
                "actions_count": actions_count,
                "transfer_count": transfer_count,
                "transfer_rate": round((transfer_count / max(total_conversations, 1)) * 100, 1),
                "resolution_rate": round(resolution_rate, 1)
            },
            "daily_trend": [
                {"date": day, "count": count}
                for day, count in daily_trend
            ],
            "metrics": [
                {
                    "type": m_type,
                    "name": m_name,
                    "count": cnt,
                    "avg_value": round(avg, 2),
                    "sum_value": round(sum_val, 2)
                }
                for m_type, m_name, cnt, avg, sum_val in metric_stats
            ]
        }


# 全局指标收集器实例
_metrics_collector_instance: Optional[MetricsCollector] = None


def get_metrics_collector() -> MetricsCollector:
    """获取全局指标收集器单例"""
    global _metrics_collector_instance
    if _metrics_collector_instance is None:
        _metrics_collector_instance = MetricsCollector()
    return _metrics_collector_instance
