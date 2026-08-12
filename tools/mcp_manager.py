"""
MCP 工具管理模块
================

职责
----
管理 Model Context Protocol (MCP) 工具的加载和调用：
  - 读取 mcp_server.json 配置
  - 按需加载 MCP 工具
  - 工具调用封装

功能
----
- MCP 服务配置解析
- 工具动态加载
- 工具调用集成到 LangChain
"""

import os
import json
from typing import Dict, List, Optional, Any
from pathlib import Path
from dotenv import load_dotenv


class MCPManager:
    """MCP 工具管理器"""

    def __init__(self, config_path: str = "./mcp_server.json"):
        self.config_path = Path(config_path)
        self._config = None
        self._tools_cache = {}
        load_dotenv()

    def load_config(self) -> Dict[str, Any]:
        """
        加载 MCP 配置文件

        返回:
            配置字典
        """
        if self._config is not None:
            return self._config

        if not self.config_path.exists():
            self._config = {}
            return self._config

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                raw_config = json.load(f)

            # 过滤启用的服务
            self._config = {}
            for name, service in raw_config.items():
                if service.get("enable", True):
                    self._config[name] = service

            print(f"已加载 {len(self._config)} 个 MCP 服务配置")
            return self._config

        except Exception as e:
            print(f"加载 MCP 配置失败: {e}")
            self._config = {}
            return self._config

    def get_enabled_services(self) -> List[str]:
        """
        获取已启用的服务列表

        返回:
            服务名称列表
        """
        config = self.load_config()
        return list(config.keys())

    async def get_tools(self, service_names: Optional[List[str]] = None) -> List[Any]:
        """
        获取工具列表（异步，需要 langchain-mcp-adapters）

        参数:
            service_names: 服务名称列表，None 表示所有已启用服务

        返回:
            LangChain 工具列表
        """
        tools = []

        try:
            from langchain_mcp_adapters.tools import load_mcp_tools
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:
            print("langchain-mcp-adapters 未安装，MCP 功能不可用")
            return tools

        config = self.load_config()
        if not config:
            return tools

        # 确定要加载的服务
        services_to_load = service_names if service_names else list(config.keys())

        for name in services_to_load:
            if name not in config:
                continue

            # 使用缓存
            if name in self._tools_cache:
                tools.extend(self._tools_cache[name])
                continue

            service = config[name]
            try:
                service_tools = await self._load_service_tools(name, service)
                self._tools_cache[name] = service_tools
                tools.extend(service_tools)
                print(f"已加载 MCP 服务 '{name}' 的 {len(service_tools)} 个工具")
            except Exception as e:
                print(f"加载 MCP 服务 '{name}' 失败: {e}")

        return tools

    async def _load_service_tools(self, name: str, service: Dict[str, Any]) -> List[Any]:
        """加载单个服务的工具"""
        from langchain_mcp_adapters.tools import load_mcp_tools
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        command = service.get("command")
        args = service.get("args", [])
        env = service.get("env", {})

        # 替换环境变量
        processed_env = {}
        for key, value in env.items():
            if isinstance(value, str) and value.startswith("${env:") and value.endswith("}"):
                var_name = value[6:-1]
                processed_env[key] = os.getenv(var_name, "")
            else:
                processed_env[key] = str(value)

        # 合并当前环境变量
        full_env = os.environ.copy()
        full_env.update(processed_env)

        # 启动 MCP 服务并加载工具
        server_params = StdioServerParameters(command=command, args=args, env=full_env)

        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await load_mcp_tools(session)
                return tools

    def clear_cache(self):
        """清空工具缓存"""
        self._tools_cache.clear()


# 全局 MCP 管理器实例
_mcp_manager_instance: Optional[MCPManager] = None


def get_mcp_manager(config_path: str = "./mcp_server.json") -> MCPManager:
    """获取全局 MCP 管理器单例"""
    global _mcp_manager_instance
    if _mcp_manager_instance is None:
        _mcp_manager_instance = MCPManager(config_path)
    return _mcp_manager_instance
