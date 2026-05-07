# -*- coding: utf-8 -*-
# Test AI summarizer with real content
import sys
import io
from src.config.settings import Settings
from src.summarizer.ai_summarizer import AISummarizer

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# Initialize
settings = Settings()
summarizer = AISummarizer(settings)

# Test text
test_text = """
这是一段测试字幕内容。
今天我们来学习 Python 编程的基础知识。
首先，Python 是一种高级编程语言，语法简洁易读。
它广泛应用于数据分析、人工智能、Web开发等领域。
"""

print("Testing AI summarizer...")
print(f"API Key: {settings.api_key[:20]}...")
print(f"Base URL: {settings.api_base_url}")
print(f"Model: {settings.model}")
print("-" * 50)

result = summarizer.summarize(test_text, title="Python基础教程")

if result["success"]:
    print("[SUCCESS] Summary generated!")
    print(f"Tokens used: {result['tokens_used']}")
    print(f"Processing time: {result['processing_time']:.2f}s")
    print(f"Cached: {result['cached']}")
    print("-" * 50)
    print("Summary:")
    print(result["summary"])
else:
    print(f"[ERROR] {result['error']}")
