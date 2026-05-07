# -*- coding: utf-8 -*-
# Test DeepSeek API connection
import sys
import io
from openai import OpenAI

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# Test with your API key
client = OpenAI(
    api_key="sk-a12d9c48082e49188aaa155b589d1a76", base_url="https://api.deepseek.com"
)

try:
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": "You are a helpful assistant"},
            {"role": "user", "content": "Hello"},
        ],
        stream=False,
    )

    print("[SUCCESS] API connection successful!")
    print(f"Response: {response.choices[0].message.content}")
    print(f"Tokens used: {response.usage.total_tokens if response.usage else 'N/A'}")

except Exception as e:
    print(f"[ERROR] API call failed: {e}")
