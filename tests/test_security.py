"""
测试安全模块功能
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.security.key_manager import KeyManager
from src.security.input_validator import InputValidator


def test_key_manager():
    """测试密钥管理器"""
    print("=" * 60)
    print("测试 KeyManager")
    print("=" * 60)

    km = KeyManager()

    # 测试保存密钥
    print("\n1. 保存 API Key...")
    success = km.save_api_key("test_provider", "sk-test123456")
    print(f"   结果: {'✓ 成功' if success else '✗ 失败'}")

    # 测试读取密钥
    print("\n2. 读取 API Key...")
    api_key = km.get_api_key("test_provider")
    print(f"   结果: {api_key}")
    print(f"   验证: {'✓ 正确' if api_key == 'sk-test123456' else '✗ 错误'}")

    # 测试删除密钥
    print("\n3. 删除 API Key...")
    success = km.delete_api_key("test_provider")
    print(f"   结果: {'✓ 成功' if success else '✗ 失败'}")

    # 验证删除
    print("\n4. 验证删除...")
    api_key = km.get_api_key("test_provider")
    print(f"   结果: {'✓ 已删除' if not api_key else '✗ 仍存在'}")


def test_input_validator():
    """测试输入验证器"""
    print("\n" + "=" * 60)
    print("测试 InputValidator")
    print("=" * 60)

    # 测试 URL 验证
    print("\n1. URL 验证:")
    test_urls = [
        ("https://www.bilibili.com/video/BV1xx", True),
        ("https://b23.tv/abc123", True),
        ("https://evil.com/video", False),
        ("file:///etc/passwd", False),
    ]

    for url, expected in test_urls:
        result = InputValidator.validate_bilibili_url(url)
        status = "✓" if result == expected else "✗"
        print(f"   {status} {url[:50]}: {result}")

    # 测试文件名清理
    print("\n2. 文件名清理:")
    test_filenames = [
        ("test<>file.txt", "test__file.txt"),
        ("video:name|test.mp4", "video_name_test.mp4"),
        ("normal_file.txt", "normal_file.txt"),
    ]

    for original, expected in test_filenames:
        result = InputValidator.sanitize_filename(original)
        status = "✓" if result == expected else "✗"
        print(f"   {status} '{original}' -> '{result}'")

    # 测试时间戳验证
    print("\n3. 时间戳验证:")
    test_timestamps = [
        ("01:23:45", True),
        ("00:00:00", True),
        ("23:59:59", True),
        ("25:00:00", False),
        ("12:60:00", False),
    ]

    for ts, expected in test_timestamps:
        result = InputValidator.validate_timestamp(ts)
        status = "✓" if result == expected else "✗"
        print(f"   {status} {ts}: {result}")


if __name__ == "__main__":
    print("\n凌一开发 - 安全模块测试\n")

    try:
        test_key_manager()
        test_input_validator()

        print("\n" + "=" * 60)
        print("✓ 所有测试完成")
        print("=" * 60)

    except Exception as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
