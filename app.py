"""
智能客服系统 - 统一启动入口
============================

同时启动两个服务（各自独立窗口）：
1. 用户端 - 客服对话+商品展示 (端口8158)
2. 管理员端 - 后台管理 (端口8156)
"""

import os
import sys
import signal
import subprocess

_running = True


def _signal_handler(signum, frame):
    """处理系统信号，优雅退出"""
    global _running
    print("\n⚠️  收到退出信号，正在关闭所有服务...")
    _running = False
    
    subprocess.run(["taskkill", "/f", "/im", "python.exe"], capture_output=True)
    
    print("👋 再见！")
    sys.exit(0)


def _get_python_executable():
    """获取正确的Python解释器路径"""
    if "project_demo" in sys.executable:
        return sys.executable
    
    conda_envs = [
        r"D:\Miniconda3\envs\project_demo\python.exe",
        r"D:\Miniconda3\envs\AI_env\python.exe",
        r"D:\Miniconda3\envs\bitter\python.exe",
        r"D:\Miniconda3\envs\project_a\python.exe"
    ]
    
    for env_path in conda_envs:
        if os.path.exists(env_path):
            return env_path
    
    return sys.executable


def main():
    """主函数"""
    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    python_exec = _get_python_executable()
    print(f"📌 使用 Python: {python_exec}")

    print("🚀 智能客服系统启动中...")
    print("=" * 60)

    scripts = [
        ("管理员端", "admin_app.py"),
        ("客服对话+商品展示", "chat_server.py")
    ]

    project_dir = os.path.dirname(os.path.abspath(__file__))
    
    for name, script in scripts:
        script_path = os.path.join(project_dir, script)
        
        cmd = f'start cmd /k "cd /d "{project_dir}" && "{python_exec}" "{script_path}""'
        
        subprocess.run(cmd, shell=True)
        print(f"📤 启动 {name} 服务: {script}")

    print("\n🎉 所有服务启动完成！")
    print("=" * 60)
    print("💬 客服对话: http://127.0.0.1:8158/gradio")
    print("🛍️ 商品展示页面: http://127.0.0.1:8158/product_page.html")
    print("⚙️ 管理员端: http://127.0.0.1:8156")
    print("💡 按 Ctrl+C 停止所有服务")

    try:
        while _running:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        _signal_handler(signal.SIGINT, None)


if __name__ == "__main__":
    main()