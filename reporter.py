"""报告生成模块 —— 终端渲染和文件保存。"""

import os
from datetime import datetime


def render(report_text):
    """在终端中格式化显示评估报告。"""
    print("\n" + "=" * 60)
    print("  人 事 评 估 报 告")
    print("=" * 60)
    print(f"  评估时间：{datetime.now().strftime('%Y年%m月%d日 %H:%M')}")
    print("=" * 60)
    print()
    print(report_text)
    print()
    print("=" * 60)


def save(report_text, reports_dir="reports"):
    """将报告保存到文件。"""
    os.makedirs(reports_dir, exist_ok=True)
    filename = f"evaluation_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    filepath = os.path.join(reports_dir, filename)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("人事评估报告\n")
        f.write("=" * 60 + "\n")
        f.write(f"评估时间：{datetime.now().strftime('%Y年%m月%d日 %H:%M')}\n")
        f.write("=" * 60 + "\n\n")
        f.write(report_text)
        f.write("\n")

    return filepath
