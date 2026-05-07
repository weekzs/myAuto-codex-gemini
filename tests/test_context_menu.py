# -*- coding: utf-8 -*-
"""测试右键菜单功能"""

import sys
import customtkinter as ctk
from tkinter import Menu


def bind_text_context_menu(widget):
    """Attach a simple right-click copy/paste/select menu for CustomTkinter widgets."""
    menu = Menu(widget, tearoff=0)

    # Detect if it's a CTkEntry or CTkTextbox
    is_ctk_entry = hasattr(widget, "_entry")
    is_ctk_textbox = hasattr(widget, "_textbox")

    # Get the underlying Tkinter widget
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
                    print(f"已复制: {text}")
                except Exception as e:
                    print(f"复制失败: {e}")
            elif is_ctk_entry:
                try:
                    text = tk_widget.selection_get()
                    widget.clipboard_clear()
                    widget.clipboard_append(text)
                    print(f"已复制: {text}")
                except Exception as e:
                    print(f"复制失败: {e}")
        except Exception as e:
            print(f"复制错误: {e}")

    def do_paste():
        try:
            text = widget.clipboard_get()
            print(f"准备粘贴: {text}")
            if is_ctk_textbox:
                try:
                    tk_widget.delete("sel.first", "sel.last")
                except Exception:
                    pass
                tk_widget.insert("insert", text)
                print("粘贴成功 (Textbox)")
            elif is_ctk_entry:
                try:
                    start = tk_widget.index("sel.first")
                    end = tk_widget.index("sel.last")
                    tk_widget.delete(start, end)
                except Exception:
                    pass
                tk_widget.insert("insert", text)
                print("粘贴成功 (Entry)")
        except Exception as e:
            print(f"粘贴失败: {e}")

    def do_select_all():
        try:
            if is_ctk_textbox:
                tk_widget.tag_add("sel", "1.0", "end-1c")
                print("全选成功 (Textbox)")
            elif is_ctk_entry:
                tk_widget.select_range(0, "end")
                tk_widget.icursor("end")
                print("全选成功 (Entry)")
        except Exception as e:
            print(f"全选失败: {e}")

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
    widget.bind("<Control-c>", lambda _e: do_copy())
    widget.bind("<Control-v>", lambda _e: do_paste())


# 创建测试窗口
app = ctk.CTk()
app.title("右键菜单测试")
app.geometry("600x400")

ctk.CTkLabel(app, text="测试 CTkEntry (单行输入框):").pack(pady=10)
entry = ctk.CTkEntry(app, width=400)
entry.pack(pady=5)
entry.insert(0, "这是测试文本，请选中后右键复制")
bind_text_context_menu(entry)

ctk.CTkLabel(app, text="测试 CTkTextbox (多行文本框):").pack(pady=10)
textbox = ctk.CTkTextbox(app, width=400, height=150)
textbox.pack(pady=5)
textbox.insert("1.0", "这是多行文本框\n请选中文字后右键复制\n然后在下方粘贴测试")
bind_text_context_menu(textbox)

ctk.CTkLabel(
    app, text="说明: 右键点击可以复制/粘贴/全选，也可以用 Ctrl+C / Ctrl+V"
).pack(pady=10)

app.mainloop()
