"""人事评估智能体 —— 入口程序。"""

import json
import os
import sys

from dotenv import load_dotenv
load_dotenv()

from agent import EvaluationAgent
from reporter import render, save


def load_config():
    """加载配置文件。"""
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def welcome():
    """打印欢迎信息。"""
    print()
    print("=" * 50)
    print("  欢迎使用人事评估智能体")
    print("=" * 50)
    print()
    print("我将通过一系列问题了解您的工作能力与表现。")
    print("请用具体的事例来回答，越详细越好。")
    print("整个评估大约需要 10-15 分钟。")
    print()
    print("-" * 50)
    input("按回车键开始评估...")


def goodbye(report_path):
    """打印结束信息。"""
    print()
    print("评估已全部完成，感谢您的参与！")
    print(f"报告已保存至：{report_path}")


def run():
    """主流程：按维度逐一评估，最后生成报告。"""
    config = load_config()
    dimensions = config["dimensions"]

    welcome()

    agent = EvaluationAgent(
        system_prompt=config["system_prompt"],
        model=config.get("model", "claude-sonnet-4-20250514"),
    )

    for dim in dimensions:
        print()
        print("-" * 50)
        print(f"  【{dim['name']}】维度")
        print(f"  {dim['description']}")
        print("-" * 50)

        # 第一个问题
        question = agent.transition_to_dimension(dim["name"], dim["description"])
        print(f"\n{question}")
        answer = input("\n> ")

        if answer.strip():
            followup = agent.generate_followup(answer)
            if followup:
                print(f"\n{followup}")
                input("\n> ")

        # 后续轮次
        for _ in range(dim.get("rounds", 3) - 1):
            question = agent.ask_next_question()
            print(f"\n{question}")
            answer = input("\n> ")

            if answer.strip():
                followup = agent.generate_followup(answer)
                if followup:
                    print(f"\n{followup}")
                    input("\n> ")

    # 生成并输出报告
    print()
    print("-" * 50)
    print("正在生成评估报告...")
    print("-" * 50)

    try:
        report_text = agent.generate_report(config["report_prompt"])
    except Exception as e:
        print(f"报告生成失败: {e}")
        sys.exit(1)

    render(report_text)
    report_path = save(report_text)
    goodbye(report_path)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("\n\n评估已取消。")
        sys.exit(0)
    except Exception as e:
        print(f"\n运行出错：{e}")
        sys.exit(1)
