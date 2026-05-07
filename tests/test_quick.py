# -*- coding: utf-8 -*-
# Quick API test with timeout handling
import sys
import io
from openai import OpenAI

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

client = OpenAI(
    api_key="sk-a12d9c48082e49188aaa155b589d1a76", base_url="https://api.deepseek.com"
)

print("Testing with short timeout (10s)...")
try:
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": "Say 'Hello' in one word"}],
        max_tokens=10,
        timeout=10,
    )
    print(f"[SUCCESS] Response: {response.choices[0].message.content}")
    print(f"Tokens: {response.usage.total_tokens if response.usage else 'N/A'}")
except Exception as e:
    print(f"[ERROR] {type(e).__name__}: {e}")
