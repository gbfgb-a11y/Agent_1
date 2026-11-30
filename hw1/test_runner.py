# evaluate.py

import os
import json
import time
import asyncio

from datetime import datetime, timezone, timedelta

from agent import app, logger, loop_d
from langchain_core.messages import HumanMessage


TIMEOUT_SECONDS = 30


# ── Подготовка тестовых данных ────────────────────────────────

def make_task(task_id, name, urgency, status, deadline=None, age_minutes=0):

    created_at = datetime.now(timezone.utc) - timedelta(minutes=age_minutes)

    return {
        "task_id": task_id,
        "task": name,
        "urgency": urgency,
        "status": status,
        "deadline": deadline,
        "created_at": created_at.isoformat()
    }


test_cases = [
    {
        "id": "TC-001",
        "query": 'Додай завдання "Зварити суп".',
        "expected": "Завдання створено.",
        "expected_tools": ["add_task"],
        "setup": [],
        "complexity": "simple"
    },
    {
        "id": "TC-002",
        "query": 'Додай завдання "Помити посуд", а потім "Прибрати кімнату".',
        "expected": "Створено два завдання.",
        "expected_tools": ["add_task", "add_task"],
        "setup": [],
        "complexity": "medium"
    },
    {
        "id": "TC-003",
        "query": (
            "Отримай список моїх завдань і зміни статус завдання "
            "з ID aabbcc01 на «Завершено»."
        ),
        "expected": "Статус завдання змінено на «Завершено».",
        "expected_tools": ["get_all_tasks", "update_task_by_id"],
        "setup": [
            make_task(
                "aabbcc01",
                "Виконати домашнє завдання з машинного навчання",
                "High",
                "Pending"
            )
        ],
        "complexity": "medium"
    },
    {
        "id": "TC-004",
        "query": (
            "Отримай список прострочених завдань, а потім видали "
            "завдання з ID aabbcc02."
        ),
        "expected": "Прострочене завдання знайдено та видалено.",
        "expected_tools": ["get_all_tasks", "delete_task_by_id"],
        "setup": [
            make_task(
                "aabbcc02",
                "Подати навчальну роботу",
                "High",
                "Pending",
                deadline=30,
                age_minutes=120
            )
        ],
        "complexity": "complex"
    },
    {
        "id": "TC-005",
        "query": (
            'Створи завдання "Підготувати проєкт", встанови йому '
            "високий пріоритет, а потім покажи всі мої завдання."
        ),
        "expected": "Завдання створено, пріоритет змінено, список показано.",
        "expected_tools": [
            "add_task",
            "update_task_by_id",
            "get_all_tasks"
        ],
        "setup": [],
        "complexity": "complex"
    }
]


# ── Reset ─────────────────────────────────────────────────────

def reset_agent_state():

    loop_d.recent_calls.clear()


def prepare_database(tasks):

    with open("hw1/tasks.json", "w", encoding="utf-8") as f:
        json.dump(tasks, f, ensure_ascii=False, indent=4)


# ── Extract tool calls ────────────────────────────────────────

def extract_tool_calls():

    calls = []

    for step in logger.steps:
        for call in step.get("tool_calls", []):
            calls.append(call["call_name"])

    return calls


# ── Extract actual response ───────────────────────────────────

def extract_actual(result):

    if result is None:
        return "Execution interrupted."

    structured = result.get("final_response")

    if structured is not None:
        if hasattr(structured, "model_dump"):
            return structured.model_dump()

        return structured

    return result["messages"][-1].content


# ── Test runner ───────────────────────────────────────────────

async def run_tests():

    results = []

    for test in test_cases:

        print(f"Running {test['id']}: {test['query'][:60]}...")

        reset_agent_state()
        prepare_database(test["setup"])

        start = time.monotonic()

        actual = None
        steps = 0
        status = "error"
        timeout_reached = False
        reached_5 = False

        try:

            result = await asyncio.wait_for(
                app.ainvoke({
                    "messages": [
                        HumanMessage(content=test["query"])
                    ],
                    "step_count": 0,
                    "final_response": None
                }),
                timeout=TIMEOUT_SECONDS
            )

            actual = extract_actual(result)
            steps = result["step_count"]

            last_msg = result["messages"][-1]

            reached_5 = (
                steps >= 5
                and bool(getattr(last_msg, "tool_calls", []))
            )

            status = (
                "reached_5"
                if reached_5
                else "success"
            )

        except asyncio.TimeoutError:

            actual = "Execution timeout."
            steps = -1
            timeout_reached = True
            status = "timeout"

        except Exception as e:

            actual = f"Error: {str(e)}"
            status = "error"

        elapsed = (time.monotonic() - start) * 1000

        tool_calls = extract_tool_calls()

        results.append({
            "test_id": test["id"],
            "query": test["query"],
            "expected": test["expected"],
            "actual": actual,
            "status": status,
            "steps": steps,
            "tool_calls": tool_calls,
            "elapsed_ms": int(elapsed),
            "reached_5": reached_5,
            "timeout_reached": timeout_reached,
            "complexity": test["complexity"]
        })

        print(
            f"  Status: {status} | "
            f"Steps: {steps} | "
            f"Time: {int(elapsed)} ms"
        )

    # ── Save results ──────────────────────────────────────────

    with open("hw1/test_results.json", "w", encoding="utf-8") as f:

        json.dump(
            results,
            f,
            ensure_ascii=False,
            indent=4,
            default=str
        )

    print("\nEvaluation completed.")
    print(f"Total tests: {len(results)}")
    print(f"Results saved to test_results.json")

    logger.save(filepath=r"hw1\trakectory.json")

    return results


if __name__ == "__main__":
    asyncio.run(run_tests())