"""微信消息监听 + 自动回复模块。

工作原理：
  1. 定时截取微信 PC 客户端聊天区域
  2. OCR 识别最新消息
  3. 交给 ReplyGenerator 生成回复
  4. 模拟键盘输入发送

依赖: pip install pyautogui pytesseract pillow
      还需安装 Tesseract-OCR: https://github.com/UB-Mannheim/tesseract/wiki

使用前准备：
  1. 打开微信 PC 版，进入你想监控的聊天窗口
  2. 运行: python wechat_bot.py
  3. 程序会在后台监控，有新消息时自动回复
"""

import os
import sys
import time
import json
import hashlib
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

from reply_generator import ReplyGenerator

# ---- 可选依赖 ----
try:
    import pyautogui
    HAS_PYAUTOGUI = True
except ImportError:
    HAS_PYAUTOGUI = False

try:
    import pytesseract
    from PIL import Image
    HAS_OCR = True
except ImportError:
    HAS_OCR = False

try:
    import pygetwindow as gw
    HAS_GW = True
except ImportError:
    HAS_GW = False


# ============================================================
#  配置 —— 根据你的屏幕和微信窗口位置调整
# ============================================================

CONFIG = {
    # 微信聊天区域在屏幕上的位置（像素）。用 capture_region.py 辅助定位。
    "chat_region": (200, 150, 600, 500),   # (left, top, width, height)
    # 消息输入框的点击位置
    "input_click": (500, 750),
    # 轮询间隔（秒）
    "poll_interval": 3,
    # 最近 N 条消息的指纹，用于去重
    "fingerprint_window": 30,
    # 自动发送模式: "auto" 直接发 / "confirm" 每次确认
    "send_mode": "auto",
    # Tesseract 安装路径（默认安装位置）
    "tesseract_cmd": r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    # 中文语言包: 下载 chi_sim.traineddata 放到 tessdata 目录
    "ocr_lang": "chi_sim+eng",
}


# ============================================================
#  消息捕获模块
# ============================================================

class MessageCapture:
    """通过截图 + OCR 捕获微信消息。"""

    def __init__(self, config=None):
        self.config = config or CONFIG
        self._seen = set()  # 已处理的消息指纹

        if HAS_OCR and os.path.exists(self.config["tesseract_cmd"]):
            pytesseract.pytesseract.tesseract_cmd = self.config["tesseract_cmd"]

    def check_dependencies(self):
        """检查依赖是否就绪。"""
        missing = []
        if not HAS_PYAUTOGUI:
            missing.append("pyautogui  →  pip install pyautogui")
        if not HAS_OCR:
            missing.append("pytesseract + Pillow  →  pip install pytesseract pillow")
        if missing:
            print("【缺少依赖】请先安装：")
            for m in missing:
                print(f"  {m}")
            print("  Tesseract-OCR 下载: https://github.com/UB-Mannheim/tesseract/wiki")
            return False
        if not os.path.exists(self.config["tesseract_cmd"]):
            print(f"【Tesseract 未安装】请安装到: {self.config['tesseract_cmd']}")
            print("  下载: https://github.com/UB-Mannheim/tesseract/wiki")
            return False
        return True

    def capture(self):
        """截取聊天区域并返回 OCR 识别文本。

        返回:
            list[str]: 每行是一条消息（按 WeChat 的气泡分行）
        """
        if not self.check_dependencies():
            return []

        region = tuple(self.config["chat_region"])

        try:
            img = pyautogui.screenshot(region=region)
        except Exception as e:
            print(f"[截图失败] {e}")
            return []

        text = pytesseract.image_to_string(img, lang=self.config["ocr_lang"])
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        return lines

    def find_new_messages(self):
        """捕获并筛选出新消息（去重）。

        返回:
            list[str]: 新的消息文本
        """
        all_lines = self.capture()
        new_msgs = []

        for line in all_lines:
            if len(line) < 2:
                continue
            fp = self._fingerprint(line)
            if fp not in self._seen:
                self._seen.add(fp)
                new_msgs.append(line)

        # 控制内存
        if len(self._seen) > self.config["fingerprint_window"] * 5:
            keep = list(self._seen)[-self.config["fingerprint_window"]:]
            self._seen = set(keep)

        return new_msgs

    def _fingerprint(self, text):
        """为消息生成短指纹用于去重。"""
        h = hashlib.md5(text.encode()).hexdigest()[:8]
        return h


# ============================================================
#  自动发送模块
# ============================================================

class AutoSender:
    """通过模拟键盘将回复发送到微信。"""

    def __init__(self, config=None):
        self.config = config or CONFIG
        self.stats = {"sent": 0, "skipped": 0}

    def send(self, text):
        """模拟键盘输入并发送消息。"""
        if not HAS_PYAUTOGUI:
            print("[发送失败] 需要 pyautogui")
            return False

        # 点击输入框
        x, y = self.config["input_click"]
        pyautogui.click(x, y)
        time.sleep(0.2)

        # 清空已有内容
        pyautogui.hotkey("ctrl", "a")
        pyautogui.press("backspace")
        time.sleep(0.1)

        # 输入（用剪贴板方式，支持中文）
        import pyperclip
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.2)

        # 发送
        pyautogui.press("enter")
        self.stats["sent"] += 1
        print(f"  [已发送] {text[:50]}{'...' if len(text) > 50 else ''}")
        return True


# ============================================================
#  主循环 — 微信机器人
# ============================================================

class WeChatBot:
    """微信自动回复机器人主控。"""

    def __init__(self, profile_path=None, config=None):
        self.config = config or CONFIG
        self.capture = MessageCapture(self.config)
        self.sender = AutoSender(self.config)

        # 初始化回复生成器
        if profile_path and os.path.exists(profile_path):
            self.reply_gen = ReplyGenerator(profile_path=profile_path)
            print(f"[Profile] 已加载: {profile_path}")
        else:
            self.reply_gen = ReplyGenerator(persona="casual")
            print("[Profile] 未加载，使用 casual 风格")

    def run(self, once=False):
        """启动机器人。

        参数:
            once: True 表示只处理一轮就退出
        """
        print()
        print("=" * 50)
        print("  微信自动回复机器人已启动")
        print(f"  模式: {self.config['send_mode']}")
        print(f"  轮询间隔: {self.config['poll_interval']}s")
        print("  按 Ctrl+C 停止")
        print("=" * 50)
        print()

        if not self.capture.check_dependencies():
            sys.exit(1)

        try:
            while True:
                new_msgs = self.capture.find_new_messages()

                if new_msgs:
                    for msg in new_msgs:
                        print(f"\n[{datetime.now().strftime('%H:%M:%S')}] 新消息: {msg}")
                        self._handle(msg)

                if once:
                    break

                time.sleep(self.config["poll_interval"])

        except KeyboardInterrupt:
            print(f"\n\n已停止。共发送 {self.sender.stats['sent']} 条回复。")

    def _handle(self, message):
        """处理一条新消息。"""
        result = self.reply_gen.generate(message)

        if not result.get("should_reply"):
            self.sender.stats["skipped"] += 1
            print(f"  [跳过] {result.get('reason', '')}")
            return

        reply = result.get("reply", "")
        if not reply:
            return

        print(f"  [回复] {reply}")
        print(f"  [理由] {result.get('reason', '')}")

        if self.config["send_mode"] == "confirm":
            confirm = input("  发送？(y/n): ").strip().lower()
            if confirm != "y":
                self.sender.stats["skipped"] += 1
                print("  已取消")
                return

        self.sender.send(reply)


# ============================================================
#  辅助工具: 区域定位器
# ============================================================

def capture_region_tool():
    """辅助工具：帮助用户找到微信聊天区域的屏幕坐标。"""
    if not HAS_PYAUTOGUI:
        print("请先安装 pyautogui: pip install pyautogui")
        return

    print("=" * 50)
    print("  微信区域定位工具")
    print("=" * 50)
    print()
    print("接下来请按提示操作，帮助你定位微信窗口的坐标。")
    print()
    input("1. 打开微信，进入你想监控的聊天窗口，然后按回车...")

    # 全屏截图让用户标记
    print("2. 3 秒后鼠标会自动移动到屏幕左上角，请留意坐标...")
    time.sleep(3)

    x, y = pyautogui.position()
    print(f"\n   当前鼠标位置: ({x}, {y})")

    print()
    print("3. 请将鼠标移到微信聊天区域的【左上角】，然后按回车...")
    input()
    left, top = pyautogui.position()
    print(f"   左上角: ({left}, {top})")

    print()
    print("4. 请将鼠标移到微信聊天区域的【右下角】，然后按回车...")
    input()
    right, bottom = pyautogui.position()
    print(f"   右下角: ({right}, {bottom})")

    w, h = right - left, bottom - top
    print()
    print(f"   → 聊天区域: left={left}, top={top}, width={w}, height={h}")
    print(f"   → 输入框位置建议: ({left + w//2}, {bottom + 60})")
    print()
    print("将以上坐标填入 CONFIG 字典即可。")


# ============================================================
#  入口
# ============================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="微信自动回复机器人")
    parser.add_argument("--profile", default="profile.json",
                        help="个人资料文件路径 (默认 profile.json)")
    parser.add_argument("--once", action="store_true",
                        help="只处理一轮，用于测试")
    parser.add_argument("--locate", action="store_true",
                        help="运行区域定位工具")
    parser.add_argument("--mode", choices=["auto", "confirm"],
                        default="auto", help="发送模式 (默认 auto)")
    args = parser.parse_args()

    if args.locate:
        capture_region_tool()
        sys.exit(0)

    # 更新配置
    CONFIG["send_mode"] = args.mode

    bot = WeChatBot(profile_path=args.profile, config=CONFIG)
    bot.run(once=args.once)
