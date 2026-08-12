"""
MySQL 数据库管理模块
=====================

提供 MySQL 数据库连接和基础操作封装
"""

import os
import pymysql
from pymysql.cursors import DictCursor
from typing import Optional, Dict, List, Any
from dotenv import load_dotenv

load_dotenv()


class MySQLManager:
    """MySQL 数据库管理器"""

    def __init__(self):
        self.host = os.getenv("MYSQL_HOST", "127.0.0.1")
        self.port = int(os.getenv("MYSQL_PORT", "3306"))
        self.user = os.getenv("MYSQL_USER", "root")
        self.password = os.getenv("MYSQL_PASSWORD", "")
        self.database = os.getenv("MYSQL_DATABASE", "smart_customer_service")
        self.charset = os.getenv("MYSQL_CHARSET", "utf8mb4")
        self._connection = None

    def connect(self) -> bool:
        """
        建立数据库连接

        返回:
            是否连接成功
        """
        try:
            self._connection = pymysql.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
                database=self.database,
                charset=self.charset,
                cursorclass=DictCursor,
                autocommit=False,
                connect_timeout=3
            )
            return True
        except Exception as e:
            print(f"MySQL 连接失败: {e}")
            return False

    def disconnect(self):
        """断开数据库连接"""
        if self._connection:
            try:
                self._connection.close()
            except:
                pass
            self._connection = None

    def get_connection(self):
        """获取数据库连接，如果连接断开则重新连接"""
        if not self._connection or not self._connection.open:
            if not self.connect():
                raise Exception("无法连接到 MySQL 数据库")
        return self._connection

    def execute(self, sql: str, params: Optional[tuple] = None) -> int:
        """
        执行 SQL 语句（增删改）

        参数:
            sql: SQL 语句
            params: 参数元组

        返回:
            受影响的行数
        """
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            conn.rollback()
            raise e

    def query(self, sql: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
        """
        执行查询语句

        参数:
            sql: SQL 语句
            params: 参数元组

        返回:
            查询结果列表
        """
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()
        except Exception as e:
            raise e

    def query_one(self, sql: str, params: Optional[tuple] = None) -> Optional[Dict[str, Any]]:
        """
        执行查询语句，返回单行结果

        参数:
            sql: SQL 语句
            params: 参数元组

        返回:
            查询结果（单行）
        """
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchone()
        except Exception as e:
            raise e

    def insert(self, table: str, data: Dict[str, Any]) -> int:
        """
        插入数据

        参数:
            table: 表名
            data: 数据字典

        返回:
            插入的主键 ID
        """
        conn = self.get_connection()
        try:
            columns = ", ".join(data.keys())
            placeholders = ", ".join(["%s"] * len(data))
            sql = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
            
            with conn.cursor() as cursor:
                cursor.execute(sql, tuple(data.values()))
                conn.commit()
                return cursor.lastrowid
        except Exception as e:
            conn.rollback()
            raise e

    def update(self, table: str, data: Dict[str, Any], condition: str, params: Optional[tuple] = None) -> int:
        """
        更新数据

        参数:
            table: 表名
            data: 更新数据字典
            condition: WHERE 条件
            params: 条件参数

        返回:
            受影响的行数
        """
        conn = self.get_connection()
        try:
            set_clause = ", ".join([f"{k} = %s" for k in data.keys()])
            sql = f"UPDATE {table} SET {set_clause} WHERE {condition}"
            
            all_params = tuple(data.values())
            if params:
                all_params += params
            
            with conn.cursor() as cursor:
                cursor.execute(sql, all_params)
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            conn.rollback()
            raise e

    def delete(self, table: str, condition: str, params: Optional[tuple] = None) -> int:
        """
        删除数据

        参数:
            table: 表名
            condition: WHERE 条件
            params: 条件参数

        返回:
            受影响的行数
        """
        conn = self.get_connection()
        try:
            sql = f"DELETE FROM {table} WHERE {condition}"
            
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                conn.commit()
                return cursor.rowcount
        except Exception as e:
            conn.rollback()
            raise e

    def create_database_if_not_exists(self) -> bool:
        """
        如果数据库不存在则创建

        返回:
            是否成功
        """
        try:
            conn = pymysql.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
                charset=self.charset
            )
            
            with conn.cursor() as cursor:
                cursor.execute(f"CREATE DATABASE IF NOT EXISTS {self.database}")
            
            conn.close()
            return True
        except Exception as e:
            print(f"创建数据库失败: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """
        健康检查

        返回:
            检查结果
        """
        try:
            if not self._connection or not self._connection.open:
                if not self.connect():
                    return {"healthy": False, "error": "无法连接到数据库"}
            
            with self._connection.cursor() as cursor:
                cursor.execute("SELECT 1 as test")
                result = cursor.fetchone()
            
            self.disconnect()
            
            return {
                "healthy": True,
                "host": self.host,
                "database": self.database
            }
        except Exception as e:
            return {"healthy": False, "error": str(e)}


mysql_manager = MySQLManager()


def get_mysql_manager() -> MySQLManager:
    """获取 MySQL 管理器实例"""
    return mysql_manager
