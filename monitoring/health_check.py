"""
健康检查模块
============

职责
----
提供系统组件的健康检查功能：
  - Milvus 向量数据库连通性
  - 大模型 API 连通性
  - 业务 API 连通性
  - 磁盘空间检查

功能
----
- 统一的健康检查接口
- 详细的状态报告
- 告警规则配置
"""

import os
import time
import sqlite3
from typing import Dict, Any, List
from datetime import datetime
from dotenv import load_dotenv


class HealthChecker:
    """健康检查器"""

    def __init__(self):
        load_dotenv()
        self._check_history: List[Dict] = []
        self._max_history = 100

    def check_all(self) -> Dict[str, Any]:
        """
        执行所有健康检查

        返回:
            健康状态报告
        """
        report = {
            "timestamp": datetime.now().isoformat(),
            "status": "healthy",
            "checks": {}
        }

        # 检查各个组件
        checks = [
            ("llm", self._check_llm),
            ("database", self._check_database),
            ("disk", self._check_disk),
        ]

        all_healthy = True

        for name, check_func in checks:
            try:
                result = check_func()
                report["checks"][name] = result
                if not result.get("healthy", False):
                    all_healthy = False
            except Exception as e:
                report["checks"][name] = {
                    "healthy": False,
                    "error": str(e)
                }
                all_healthy = False

        report["status"] = "healthy" if all_healthy else "unhealthy"

        # 记录历史
        self._check_history.append(report)
        if len(self._check_history) > self._max_history:
            self._check_history.pop(0)

        return report

    def _check_llm(self) -> Dict[str, Any]:
        """检查大模型连接"""
        try:
            from cores.agent import _create_llm
            llm = _create_llm(max_token=32, temperature=0)

            # 发送一个简单的请求测试
            result = llm.invoke("你好")

            return {
                "healthy": True,
                "model": os.getenv("OPENAI_API_MODEL", "unknown"),
                "api_base": os.getenv("OPENAI_API_BASE", "unknown")
            }
        except Exception as e:
            return {
                "healthy": False,
                "error": str(e),
                "api_base": os.getenv("OPENAI_API_BASE", "unknown")
            }

    def _check_database(self) -> Dict[str, Any]:
        """检查 SQLite 数据库"""
        try:
            db_path = "./data/chat_history.db"

            # 尝试连接
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            # 检查是否有表
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = cursor.fetchall()

            conn.close()

            return {
                "healthy": True,
                "tables": len(tables)
            }
        except Exception as e:
            return {
                "healthy": False,
                "error": str(e)
            }

    def _check_disk(self) -> Dict[str, Any]:
        """检查磁盘空间"""
        try:
            import shutil
            path = "./"

            usage = shutil.disk_usage(path)

            total_gb = usage.total / (1024 ** 3)
            used_gb = usage.used / (1024 ** 3)
            free_gb = usage.free / (1024 ** 3)
            used_percent = (usage.used / usage.total) * 100

            healthy = free_gb >= 1.0  # 至少 1GB 空闲

            return {
                "healthy": healthy,
                "total_gb": round(total_gb, 2),
                "used_gb": round(used_gb, 2),
                "free_gb": round(free_gb, 2),
                "used_percent": round(used_percent, 1)
            }
        except Exception as e:
            return {
                "healthy": False,
                "error": str(e)
            }

    def get_history(self, limit: int = 10) -> List[Dict]:
        """
        获取检查历史

        参数:
            limit: 最多返回的条数

        返回:
            历史检查记录
        """
        return self._check_history[-limit:]


# 全局健康检查器实例
_health_checker_instance: HealthChecker = None


def get_health_checker() -> HealthChecker:
    """获取全局健康检查器单例"""
    global _health_checker_instance
    if _health_checker_instance is None:
        _health_checker_instance = HealthChecker()
    return _health_checker_instance
