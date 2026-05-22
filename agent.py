"""评估 Agent 核心模块 —— 封装 DeepSeek API 交互。"""

import os
from openai import OpenAI


class EvaluationAgent:
    """人事评估对话 Agent，管理多轮对话和报告生成。"""

    def __init__(self, system_prompt, model="deepseek-chat"):
        self.system_prompt = system_prompt
        self.model = model
        self.conversation_history = []

        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError(
                "请设置环境变量 DEEPSEEK_API_KEY，例如：\n"
                "  export DEEPSEEK_API_KEY=sk-xxx\n"
                "或在 PowerShell 中：\n"
                "  $env:DEEPSEEK_API_KEY=\"sk-xxx\""
            )

        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def _call(self, user_message, max_tokens=1024):
        """发送消息并获取回复，自动维护对话历史。"""
        self.conversation_history.append(
            {"role": "user", "content": user_message}
        )

        messages = [{"role": "system", "content": self.system_prompt}]
        messages += self.conversation_history

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=max_tokens,
                messages=messages,
            )
        except Exception as e:
            raise RuntimeError(f"API 调用失败: {e}") from e

        text = response.choices[0].message.content
        self.conversation_history.append(
            {"role": "assistant", "content": text}
        )
        return text.strip()

    def transition_to_dimension(self, dim_name, description):
        """进入一个新维度，返回第一个问题。"""
        msg = (
            f"现在开始评估【{dim_name}】维度（{description}）。"
            f"请直接向被评估者提出第一个问题，不要加任何前缀。"
        )
        return self._call(msg)

    def ask_next_question(self):
        """请求下一个问题（同一维度内第2、3轮）。"""
        msg = "请针对当前维度提出下一个问题。只输出问题本身。"
        return self._call(msg)

    def generate_followup(self, answer):
        """根据回答生成追问，或返回 None 表示无需追问。"""
        msg = (
            f"被评估者回答：{answer}\n\n"
            "请判断这个回答是否足够详细和有深度。"
            "如果回答已经充分（有具体事例、细节丰富），只回复 [NO_FOLLOWUP]。"
            "如果回答过于简短或笼统，请提出一个追问来获取更多细节。"
            "追问时只输出问题本身，不要加任何前缀。"
        )
        response = self._call(msg)
        if "[NO_FOLLOWUP]" in response:
            return None
        return response

    def generate_report(self, report_prompt):
        """基于完整对话历史生成评估报告。"""
        msg = (
            "以上所有维度的评估问答已经结束。\n\n"
            f"{report_prompt}"
        )
        return self._call(msg, max_tokens=2048)
