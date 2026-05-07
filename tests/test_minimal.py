# -*- coding: utf-8 -*-
# Test with minimal settings
import sys
import io
from openai import OpenAI

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

client = OpenAI(
    api_key="sk-a12d9c48082e49188aaa155b589d1a76", base_url="https://api.deepseek.com"
)

test_text = "这是一段测试字幕。今天学习Python编程基础。"

prompt = f"""请将以下视频字幕总结成学习笔记。

要求：
1. 提取核心知识点
2. 使用Markdown格式

文本内容：
{test_text}
"""

print("Sending request to DeepSeek API...")
print(f"Prompt length: {len(prompt)} chars")
print("-" * 50)

try:
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": "你是一个学习笔记生成助手。"},
            {"role": "user", "content": prompt},
        ],
        max_tokens=500,
        temperature=0.3,
        timeout=30,
    )

    print("[SUCCESS]")
    print(f"Tokens: {response.usage.total_tokens if response.usage else 'N/A'}")
    print("-" * 50)
    print(response.choices[0].message.content)

except Exception as e:
    print(f"[ERROR] {type(e).__name__}: {e}")
