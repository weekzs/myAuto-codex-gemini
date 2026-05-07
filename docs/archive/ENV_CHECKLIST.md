# 🐍 虚拟环境检查清单

## 为什么需要虚拟环境？

myAuto 项目使用 **conda 虚拟环境 `myAuto`** 来隔离依赖，避免：
- ❌ 依赖冲突（不同项目需要不同版本的库）
- ❌ 系统污染（全局安装的包影响其他项目）
- ❌ 版本不一致（开发环境和生产环境不匹配）

## 快速检查

### 1️⃣ 环境是否激活？

```bash
# 检查当前环境
conda info --envs

# 应该看到 myAuto 前面有 * 号
# * myAuto                  C:\Users\xxx\anaconda3\envs\myAuto
```

如果没有激活：
```bash
conda activate myAuto
```

### 2️⃣ Python 版本正确？

```bash
python --version
# 应该输出: Python 3.10.x
```

### 3️⃣ 核心依赖已安装？

```bash
python -c "import customtkinter, anthropic, openai; print('✅ Core dependencies OK')"
```

如果报错：
```bash
pip install -r requirements.txt
```

### 4️⃣ 测试依赖已安装？（仅测试时需要）

```bash
python -c "import pytest; print('✅ Test dependencies OK')"
```

如果报错：
```bash
pip install pytest pytest-cov
```

## 各阶段环境检查

### Phase 1: 安全加固与基础重构

```bash
# 1. 激活环境
conda activate myAuto

# 2. 验证核心依赖
python -c "import customtkinter; print('✅ CustomTkinter OK')"

# 3. 运行现有测试
pytest tests/ -v
```

### Phase 2: 笔记管理系统

```bash
# 1. 激活环境
conda activate myAuto

# 2. 验证数据库依赖
python -c "import sqlite3; print('✅ SQLite OK')"

# 3. 运行数据库测试
pytest tests/test_database.py -v
```

### Phase 3: 高级功能

```bash
# 1. 激活环境
conda activate myAuto

# 2. 安装高级依赖
pip install networkx matplotlib weasyprint python-docx

# 3. 验证高级依赖
python -c "import networkx, matplotlib, weasyprint, docx; print('✅ Advanced dependencies OK')"
```

## 常见问题

### ❓ 忘记激活环境就运行了代码

**症状**:
- 提示找不到模块（ModuleNotFoundError）
- 使用了错误的 Python 版本

**解决**:
```bash
# 1. 停止当前操作
# 2. 激活环境
conda activate myAuto
# 3. 重新运行
```

### ❓ 环境中缺少某个包

**症状**:
- ImportError: No module named 'xxx'

**解决**:
```bash
# 激活环境后安装
conda activate myAuto
pip install xxx
```

### ❓ 不确定当前在哪个环境

**检查方法**:
```bash
# 方法1: 查看命令行提示符
# 应该显示: (myAuto) D:\...\myAuto>

# 方法2: 检查 Python 路径
python -c "import sys; print(sys.executable)"
# 应该包含: \envs\myAuto\

# 方法3: 检查 conda 环境
conda info --envs
# myAuto 前面应该有 * 号
```

### ❓ 需要在多个终端工作

**每个新终端都需要激活环境**:
```bash
# 终端1
conda activate myAuto
python main.py

# 终端2（新开的）
conda activate myAuto  # ⚠️ 必须重新激活
pytest tests/

# 终端3（新开的）
conda activate myAuto  # ⚠️ 必须重新激活
python diagnose.py
```

## 自动化脚本

### Windows 批处理（推荐）

创建 `activate_env.bat`:
```batch
@echo off
call conda activate myAuto
echo ✅ myAuto environment activated
cmd /k
```

双击运行即可自动激活环境并打开命令行。

### PowerShell 脚本

创建 `activate_env.ps1`:
```powershell
conda activate myAuto
Write-Host "✅ myAuto environment activated" -ForegroundColor Green
```

运行：
```powershell
.\activate_env.ps1
```

## 最佳实践

### ✅ 推荐做法

1. **每次开始工作前先激活环境**
   ```bash
   conda activate myAuto
   ```

2. **在 IDE 中配置虚拟环境**
   - VS Code: 选择 `myAuto` 作为 Python 解释器
   - PyCharm: 设置项目解释器为 `myAuto` 环境

3. **使用批处理脚本自动激活**
   ```batch
   @echo off
   call conda activate myAuto
   python main.py
   ```

4. **定期更新依赖**
   ```bash
   conda activate myAuto
   pip install -r requirements.txt --upgrade
   ```

### ❌ 避免做法

1. **不要在全局环境安装项目依赖**
   ```bash
   # ❌ 错误
   pip install customtkinter

   # ✅ 正确
   conda activate myAuto
   pip install customtkinter
   ```

2. **不要混用多个环境**
   ```bash
   # ❌ 错误
   conda activate base
   python main.py  # 会找不到依赖

   # ✅ 正确
   conda activate myAuto
   python main.py
   ```

3. **不要跳过环境检查**
   ```bash
   # ❌ 错误
   python main.py  # 直接运行

   # ✅ 正确
   conda activate myAuto  # 先激活
   python main.py         # 再运行
   ```

## 快速参考

| 操作 | 命令 |
|------|------|
| 激活环境 | `conda activate myAuto` |
| 退出环境 | `conda deactivate` |
| 查看环境列表 | `conda info --envs` |
| 查看已安装包 | `pip list` |
| 安装依赖 | `pip install -r requirements.txt` |
| 运行测试 | `pytest tests/ -v` |
| 检查 Python 路径 | `python -c "import sys; print(sys.executable)"` |

## 记住这一条规则

> **在 myAuto 项目中执行任何 Python 相关操作前，必须先运行：**
> ```bash
> conda activate myAuto
> ```

这是最重要的一步，99% 的环境问题都是因为忘记激活环境！
