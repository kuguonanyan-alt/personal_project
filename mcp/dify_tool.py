"""
Dify 工作流工具模块
====================

职责
----
封装 Dify 工作流 API 调用，使工作流可以被大模型作为工具调用：
  - 运行工作流（阻塞模式）
  - 流式运行工作流
  - 作为 LangChain 工具注册

依赖环境变量
-----------
  DIFY_API_URL   — Dify API 地址（如 http://127.0.0.1）
  DIFY_API_KEY   — Dify App Token（如 app-xxx）
"""

import os
import json
import requests
from typing import Dict, Any, Optional, Generator


class DifyWorkflowTool:
    """Dify 工作流工具类"""

    def __init__(self):
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        
        self.api_url = os.getenv("DIFY_API_URL", "http://127.0.0.1")
        self.api_key = os.getenv("DIFY_API_KEY", "")
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

    def run_workflow(self, query: str, user_id: str = "default_user", response_mode: str = "blocking") -> Dict[str, Any]:
        """
        运行 Dify 工作流

        参数:
            query: 用户查询内容
            user_id: 用户标识（用于会话追踪）
            response_mode: 响应模式，"blocking" 或 "streaming"

        返回:
            工作流执行结果字典
        """
        if not self.api_key:
            return {
                "success": False,
                "error": "Dify API Key 未配置"
            }

        payload = {
            "inputs": {
                "query": query
            },
            "response_mode": response_mode,
            "user": user_id
        }

        try:
            url = f"{self.api_url}/v1/workflows/run"
            response = requests.post(url, headers=self.headers, json=payload, timeout=60)

            if response.status_code == 200:
                data = response.json()
                outputs = data.get("outputs", {})
                
                if not outputs:
                    outputs = data.get("data", {}).get("outputs", data)
                
                return {
                    "success": True,
                    "data": outputs,
                    "latency": data.get("latency", 0)
                }
            else:
                return {
                    "success": False,
                    "error": f"工作流执行失败: {response.text[:200]}"
                }
        except requests.exceptions.RequestException as e:
            return {
                "success": False,
                "error": f"网络请求失败: {str(e)}"
            }

    def run_workflow_stream(self, query: str, user_id: str = "default_user") -> Generator[str, None, None]:
        """
        流式运行 Dify 工作流

        参数:
            query: 用户查询内容
            user_id: 用户标识

        返回:
            流式响应生成器，每次返回一个事件数据
        """
        if not self.api_key:
            yield json.dumps({"event": "error", "message": "Dify API Key 未配置"})
            return

        payload = {
            "inputs": {
                "query": query
            },
            "response_mode": "streaming",
            "user": user_id
        }

        try:
            url = f"{self.api_url}/v1/workflows/run"
            response = requests.post(url, headers=self.headers, json=payload, stream=True, timeout=60)

            if response.status_code == 200:
                for line in response.iter_lines():
                    if line:
                        try:
                            yield line.decode('utf-8')
                        except Exception:
                            pass
            else:
                yield json.dumps({"event": "error", "message": f"HTTP {response.status_code}: {response.text[:200]}"})
        except requests.exceptions.RequestException as e:
            yield json.dumps({"event": "error", "message": f"网络请求失败: {str(e)}"})

    def get_answer_from_result(self, result: Dict[str, Any]) -> str:
        """
        从工作流执行结果中提取回答内容

        参数:
            result: 工作流执行结果

        返回:
            回答文本
        """
        if not result.get("success"):
            return result.get("error", "工作流执行失败")

        data = result.get("data", {})
        answer = ""
        
        if isinstance(data, dict):
            answer = data.get("answer", "")
            
            if not answer:
                for key, value in data.items():
                    if isinstance(value, str) and len(value) > 0:
                        answer = value
                        break
                    elif isinstance(value, dict):
                        nested_answer = value.get("answer", "")
                        if nested_answer:
                            answer = nested_answer
                            break
        
        if answer:
            answer = self._clean_answer(answer)
        
        if not answer:
            answer = json.dumps(data, ensure_ascii=False)
        
        return answer

    def _clean_answer(self, answer: str) -> str:
        """
        清理回答内容，移除 think 标签

        参数:
            answer: 原始回答

        返回:
            清理后的回答
        """
        if "<think>" in answer and "</think>" in answer:
            start = answer.find("</think>") + len("</think>")
            answer = answer[start:].strip()
        
        return answer.strip()


def get_dify_tool() -> DifyWorkflowTool:
    """获取 Dify 工作流工具实例"""
    return DifyWorkflowTool()