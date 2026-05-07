# -*- coding: utf-8 -*-
"""测试 Ctrl+C 和 Ctrl+V 快捷键"""

import customtkinter as ctk
from tkinter import Menu


def bind_text_context_menu(widget):
    """Attach a simple right-click copy/paste/select menu for CustomTkinter widgets."""
    menu = Menu(widget, tearoff=0)

    is_ctk_entry = hasattr(widget, "_entry")
    is_ctk_textbox = hasattr(widget, "_textbox")

    if is_ctk_entry:
        tk_widget = widget._entry
    elif is_ctk_textbox:
        tk_widget = widget._textbox
    else:
        tk_widget = widget

    def do_copy():
        try:
            if is_ctk_textbox:
                try:
                    text = tk_widget.get("sel.first", "sel.last")
                    widget.clipboard_clear()
                    widget.clipboard_append(text)
                    print(f"✓ 复制成功: {text[:20]}...")
                except Exception as e:
                    print(f"✗ 复制失败: {e}")
            elif is_ctk_entry:
                try:
                    text = tk_widget.selection_get()
                    widget.clipboard_clear()
                    widget.clipboard_append(text)
                    print(f"✓ 复制成功: {text[:20]}...")
                except Exception as e:
                    print(f"✗ 复制失败: {e}")
        except Exception as e:
            print(f"✗ 复制错误: {e}")

    def do_paste():
        try:
            text = widget.clipboard_get()
            print(f"✓ 准备粘贴: {text[:20]}...")
            if is_ctk_textbox:
                try:
                    tk_widget.delete("sel.first", "sel.last")
                except Exception:
                    pass
                tk_widget.insert("insert", text)
                print("✓ 粘贴成功 (Textbox)")
            elif is_ctk_entry:
                try:
                    start = tk_widget.index("sel.first")
                    end = tk_widget.index("sel.last")
                    tk_widget.delete(start, end)
                except Exception:
                    pass
                tk_widget.insert("insert", text)
                print("✓ 粘贴成功 (Entry)")
        except Exception as e:
            print(f"✗ 粘贴失败: {e}")

    def do_select_all():
        try:
            if is_ctk_textbox:
                tk_widget.tag_add("sel", "1.0", "end-1c")
                print("✓ 全选成功 (Textbox)")
            elif is_ctk_entry:
                tk_widget.select_range(0, "end")
                tk_widget.icursor("end")
                print("✓ 全选成功 (Entry)")
        except Exception as e:
            print(f"✗ 全选失败: {e}")

    menu.add_command(label="复制 (Copy)", command=do_copy)
    menu.add_command(label="粘贴 (Paste)", command=do_paste)
    menu.add_separator()
    menu.add_command(label="全选 (Select All)", command=do_select_all)

    def popup(event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    widget.bind("<Button-3>", popup)
    # 返回 "break" 阻止事件继续传播
    widget.bind("<Control-c>", lambda e: (do_copy(), "break")[1])
    widget.bind("<Control-v>", lambda e: (do_paste(), "break")[1])


app = ctk.CTk()
app.title("快捷键测试 - Ctrl+C / Ctrl+V")
app.geometry("700x500")

ctk.CTkLabel(app, text="测试说明：", font=("Arial", 14, "bold")).pack(pady=10)
ctk.CTkLabel(app, text="1. 在第一个输入框选中文字，按 Ctrl+C 复制").pack()
ctk.CTkLabel(app, text="2. 在第二个输入框按 Ctrl+V 粘贴").pack()
ctk.CTkLabel(app, text="3. 也可以右键使用菜单").pack()
ctk.CTkLabel(app, text="4. 查看控制台输出确认操作成功").pack(pady=(0, 20))

ctk.CTkLabel(app, text="输入框 1 (复制源):").pack()
entry1 = ctk.CTkEntry(app, width=500)
entry1.pack(pady=5)
entry1.insert(0, "这是测试文本，请选中后按 Ctrl+C 复制")
bind_text_context_menu(entry1)

ctk.CTkLabel(app, text="输入框 2 (粘贴目标):").pack(pady=(20, 0))
entry2 = ctk.CTkEntry(app, width=500)
entry2.pack(pady=5)
entry2.insert(0, "在这里按 Ctrl+V 粘贴")
bind_text_context_menu(entry2)

ctk.CTkLabel(app, text="文本框 (多行):").pack(pady=(20, 0))
textbox = ctk.CTkTextbox(app, width=500, height=100)
textbox.pack(pady=5)
textbox.insert("1.0", "这是多行文本框\n也支持 Ctrl+C 和 Ctrl+V")
bind_text_context_menu(textbox)

app.mainloop()
