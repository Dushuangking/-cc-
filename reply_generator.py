"""回复生成模块 —— LLM 驱动的消息分析与回复生成。
支持加载个人资料 profile，模仿用户真实风格回复。
"""

import json
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


# ---------- 内置预设风格（无 profile 时的兜底） ----------

PERSONAS = {
    "default": "你是一个普通的微信用户，回复风格亲切自然，不过分正式也不过分随意。",
    "formal": "你是一个职场人士，回复风格专业、礼貌、言简意赅，使用敬语。",
    "casual": "你是一个随性的人，回复轻松幽默，喜欢用简短句，偶尔带点梗。",
    "brief": "你回复极其简短，能一个字解决绝不用两个字，但不会显得冷漠。",
}


# ---------- 核心类 ----------

class ReplyGenerator:
    """基于 LLM 的消息分析与自动回复生成器。

    用法:
        rg = ReplyGenerator(profile_path="my_profile.json")
        result = rg.generate("明天有空吗？", sender_name="老王")
    """

    def __init__(self, persona="default", profile_path=None, custom_prompt=None, model="deepseek-chat"):
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError("未找到 DEEPSEEK_API_KEY，请检查 .env 文件")

        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.profile = None

        if profile_path:
            self.profile = self._load_profile(profile_path)
            self.system_prompt = self._build_profile_prompt()
        else:
            persona_text = custom_prompt or PERSONAS.get(persona, PERSONAS["default"])
            self.system_prompt = self._build_default_prompt(persona_text)

    # ---- 资料加载与 prompt 构建 ----

    def _load_profile(self, path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _build_default_prompt(self, persona_text):
        return (
            f"{persona_text}\n\n"
            "你的任务是根据收到的消息，判断是否需要回复，以及回复什么内容。\n"
            "输出格式（JSON）：\n"
            '{"should_reply": true/false, "urgency": "low/medium/high", '
            '"reply": "回复内容", "reason": "简短理由"}\n'
            "如果不需要回复，reply 为空字符串。只输出 JSON，不要加任何其他内容。"
        )

    def _build_profile_prompt(self):
        p = self.profile
        style = p.get("speaking_style", {})
        habits = p.get("reply_habits", {})
        identity = p.get("identity", {})

        parts = []

        # 身份
        parts.append("## 你的身份")
        parts.append(f"你是 {p.get('name', '用户')}，{identity.get('age_group', '')}，"
                      f"住在{identity.get('city', '')}，职业是{identity.get('occupation', '')}。")
        if identity.get("interests"):
            parts.append(f"兴趣爱好：{'、'.join(identity['interests'])}。")

        # 说话风格
        parts.append("\n## 你的说话风格")
        parts.append(f"语气：{style.get('tone', '自然')}。")
        parts.append(f"回复长度：{style.get('typical_length', '正常')}。")
        if style.get("use_emoji"):
            parts.append("适当使用表情符号。")
        if style.get("common_phrases"):
            parts.append(f"口头禅：{'、'.join(style['common_phrases'])}。")
        if style.get("signature_words"):
            parts.append(f"高频用词：{'、'.join(style['signature_words'])}。")
        if style.get("example"):
            parts.append(f"风格示例：「{style['example']}」")

        # 回复习惯
        parts.append("\n## 你的回复习惯")
        parts.append(f"回复速度：{habits.get('response_speed', '正常')}（仅作参考，不影响实际回复内容）。")

        # 示例对话（few-shot）
        examples = p.get("example_conversations", [])
        if examples:
            parts.append("\n## 你的真实回复示例（请模仿以下风格）")
            for i, ex in enumerate(examples, 1):
                parts.append(f"{i}. 对方：「{ex['received']}」  →  你：「{ex['replied']}」")

        # 输出格式
        parts.append(
            "\n\n## 任务\n"
            "你现在就是上面描述的这个人。请根据收到的消息，以你的身份和风格判断是否需要回复，以及回复什么。\n"
            "输出格式（JSON）：\n"
            '{"should_reply": true/false, "urgency": "low/medium/high", '
            '"reply": "回复内容", "reason": "简短理由"}\n'
            "reply 必须用你的说话风格来写。只输出 JSON，不要加任何其他内容。"
        )

        return "\n".join(parts)

    # ---- 核心方法 ----

    def generate(self, message, sender_name="", context=""):
        """分析消息并生成回复。

        返回:
            dict: {should_reply, urgency, reply, reason}
        """
        user_msg = f"发送者：{sender_name}\n" if sender_name else ""
        user_msg += f"消息内容：{message}\n"
        if context:
            user_msg += f"上下文：{context}"

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=512,
                messages=[
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": user_msg},
                ],
            )
        except Exception as e:
            raise RuntimeError(f"API 调用失败: {e}") from e

        return self._parse_response(response.choices[0].message.content.strip())

    def generate_reply_only(self, message, sender_name="", context=""):
        """只返回回复文本，不返回分析结果。"""
        result = self.generate(message, sender_name, context)
        return result.get("reply", "")

    # ---- 内部 ----

    def _parse_response(self, raw):
        """解析 LLM 的 JSON 输出，做了足够的容错处理。"""
        raw = raw.replace("{{", "{").replace("}}", "}")
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1]
            if raw.endswith("```"):
                raw = raw[:-3]

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {
                "should_reply": True,
                "urgency": "low",
                "reply": raw,
                "reason": "解析失败，使用原始输出",
            }


# ---------- 自测 ----------

if __name__ == "__main__":
    import sys

    # 如果有 profile 就用 profile 模式测试
    profile = "profile.json" if os.path.exists("profile.json") else None

    if profile:
        print("【Profile 模式】加载个人资料 profile.json\n")
        rg = ReplyGenerator(profile_path=profile)
    else:
        print("【预设风格模式】使用 casual 风格（无 profile）\n")
        rg = ReplyGenerator(persona="casual")
        print("提示：将你的个人资料填入 profile_template.json，"
              "改名为 profile.json 即可切换到个人风格模式。\n")

    test_msg = "明天中午一起吃饭吗？"
    result = rg.generate(test_msg, sender_name="老王")

    print(f"消息: {test_msg}")
    print(f"是否回复: {result['should_reply']}")
    print(f"紧急度: {result['urgency']}")
    print(f"回复: {result['reply']}")
    print(f"理由: {result['reason']}")
