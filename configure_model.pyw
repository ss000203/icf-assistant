"""Local setup dialog. Credentials stay out of command arguments and browser history."""

import json
import os
import re
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import ttk

import httpx
from dotenv import dotenv_values, set_key

CONFIG = Path(__file__).resolve().with_name(".env")
ENDPOINT = "https://api.deepseek.com/chat/completions"


def verify_and_save(key, path=CONFIG):
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]{12,}", key):
        return "请检查密钥是否完整。"
    settings = dotenv_values(path, encoding="utf-8-sig")
    endpoint = os.getenv("ICF_MODEL_URL") or settings.get("ICF_MODEL_URL") or ENDPOINT
    if endpoint.rstrip("/") != ENDPOINT:
        return "当前项目配置了其他服务地址，请先核对模型配置。"
    model = os.getenv("ICF_MODEL") or settings.get("ICF_MODEL") or "deepseek-flash"
    try:
        response = httpx.post(
            ENDPOINT,
            headers={"Authorization": "Bearer " + key},
            json={
                "model": model,
                "messages": [{"role": "user", "content": 'Return only the JSON object {"ok":true}.'}],
                "response_format": {"type": "json_object"},
                "max_tokens": 256,
                "thinking": {"type": "disabled"},
            },
            timeout=35,
            follow_redirects=False,
        )
        if response.status_code != 200:
            return {
                401: "密钥验证失败，请检查新密钥。",
                402: "账户余额不足，请检查 DeepSeek 账户。",
                429: "请求频率受限，请稍后重试。",
            }.get(response.status_code, f"模型调用失败（HTTP {response.status_code}），请检查模型配置。")
        content = response.json()["choices"][0]["message"]["content"]
        if json.loads(content).get("ok") is not True:
            return "模型未返回预期的测试结果，请重试。"
    except httpx.HTTPError:
        return "连接 DeepSeek 失败，请检查网络后重试。"
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "模型响应格式异常，请重试。"
    try:
        set_key(str(path), "DEEPSEEK_API_KEY", key, quote_mode="always")
    except OSError:
        return "验证成功，但无法写入项目的 .env 文件。请检查文件权限。"
    return ""


def main():
    window = tk.Tk()
    window.title("知情书 · 配置 DeepSeek")
    window.resizable(False, False)
    body = ttk.Frame(window, padding=24)
    body.grid()
    ttk.Label(body, text="连接 DeepSeek", font=("Microsoft YaHei", 16, "bold")).pack(anchor="w")
    ttk.Label(body, text="请在本机粘贴新密钥。验证会向 DeepSeek 发送一条简短的测试消息，\n按账户费率计费。验证成功后，密钥保存在本项目的 .env 文件中。").pack(anchor="w", pady=12)
    entry = ttk.Entry(body, width=52, show="●", exportselection=False)
    entry.pack(fill="x")
    entry.focus_set()
    status = tk.StringVar()
    ttk.Label(body, textvariable=status, wraplength=420).pack(anchor="w", pady=10)
    pool = ThreadPoolExecutor(max_workers=1)

    def poll(job):
        if not job.done():
            window.after(150, poll, job)
            return
        error = "本地配置失败，请检查文件权限。" if job.exception() else job.result()
        button.configure(state="normal")
        entry.configure(state="normal")
        if error:
            status.set(error)
            return
        entry.delete(0, "end")
        status.set("模型验证成功。刷新工作台并新建项目即可使用。")
        button.configure(text="打开工作台", command=lambda: webbrowser.open("http://127.0.0.1:8765/"))
        window.unbind("<Return>")

    def submit():
        if button.instate(["disabled"]):
            return
        key = entry.get().strip()
        entry.configure(state="disabled")
        button.configure(state="disabled")
        status.set("正在验证模型连接…")
        window.after(100, poll, pool.submit(verify_and_save, key))

    button = ttk.Button(body, text="验证并保存", command=submit)
    button.pack(fill="x", ipady=5)
    ttk.Button(body, text="打开 DeepSeek 密钥管理页", command=lambda: webbrowser.open("https://platform.deepseek.com/api_keys")).pack(pady=(10,0))
    window.bind("<Return>", lambda _: submit())
    window.mainloop()
    pool.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
