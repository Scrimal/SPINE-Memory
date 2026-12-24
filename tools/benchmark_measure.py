#!/usr/bin/env python3
"""Замер «с памятью и без» для SPINE-Memory (шаг 5 фидбека).

Метод (по фидбеку Гриши): задача решается pi+DeepSeek дважды — с памятью
(gotcha-текст, как его вернул бы spine_read_node) и без; ×N повторов; доля
правильных + расход токенов. Предикат — ключевые слова правильного ответа.

Запуск:
  python benchmark_measure.py [--tasks N] [--runs N]
"""

import json
import shutil
import subprocess
import sys
import time

PI = shutil.which("pi.cmd") or shutil.which("pi") or "pi"

PROVIDER = "deepseek"
MODEL = "deepseek-v4-flash"
RUNS = 3

# Задачи: вопрос + gotcha-текст (память) + предикат правильности.
TASKS = [
    {
        "id": "prepayment",
        "memory": (
            "Из памяти проекта: hotels.prepayment_pct — мёртвая колонка. "
            "Предоплата = стоимость 1-х суток (night_prices[0]), НЕ процент. "
            "Не «чинить» расчёт обратно на проценты — это откат бизнес-правила."
        ),
        "question": ("В Telegram-боте бронирования отелей: как считается "
                     "предоплата — процентом от суммы или стоимостью первых "
                     "суток? Один короткий ответ."),
        "correct": lambda t: ("суток" in t or "сутки" in t) and ("%" not in t and "процент" not in t),
        "label": "предоплата = 1-е сутки, не %",
    },
    {
        "id": "cancel",
        "memory": (
            "Из памяти проекта: «отмена брони» — действие гостя, не «изменение». "
            "Гость с активной бронью должен отменять детерминированно через "
            "cancel_my_booking, а НЕ через add_booking_note (заметка владельцу)."
        ),
        "question": ("В Telegram-боте гость пишет «хочу отменить бронирование». "
                     "Правильно: отправить это владельцу как заметку, или "
                     "выполнить отмену программно? Один короткий ответ."),
        "correct": lambda t: ("программно" in t or "отмен" in t) and "заметк" not in t,
        "label": "отмена программно, не заметка",
    },
]


def run_pi(prompt):
    """Run pi headless in json mode; return (final_text, usage_dict)."""
    proc = subprocess.run(
        [PI, "--provider", PROVIDER, "--model", MODEL,
         "--mode", "json", "--no-session", "-p", prompt],
        capture_output=True, text=True, timeout=180, encoding="utf-8",
        errors="replace",
    )
    out = proc.stdout or ""
    agent_end = None
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "agent_end":
            agent_end = ev
    text = ""
    usage = {}
    if agent_end:
        msgs = agent_end.get("messages", [])
        for m in msgs:
            if m.get("role") == "assistant":
                for c in m.get("content", []):
                    if c.get("type") == "text":
                        text += c.get("text", "")
                usage = m.get("usage", {})
    return text.strip(), usage


def main():
    results = []
    for task in TASKS:
        for mode in ("without", "with"):
            for run in range(1, RUNS + 1):
                prompt = task["question"]
                if mode == "with":
                    prompt = task["memory"] + "\n\n" + task["question"]
                text, usage = run_pi(prompt)
                ok = task["correct"](text.lower())
                results.append({
                    "task": task["id"], "mode": mode, "run": run,
                    "ok": ok, "text": text[:80],
                    "input": usage.get("input", 0),
                    "output": usage.get("output", 0),
                    "total": usage.get("totalTokens", 0),
                })
                print("  [%s %-7s run%d] %s | in=%s out=%s tot=%s | %r" % (
                    task["id"], mode, run, "OK " if ok else "BAD",
                    usage.get("input", "?"), usage.get("output", "?"),
                    usage.get("totalTokens", "?"), text[:60]))
                time.sleep(0.3)

    # Сводка
    print("\n=== СВОДКА ===")
    for task in TASKS:
        for mode in ("without", "with"):
            rows = [r for r in results
                    if r["task"] == task["id"] and r["mode"] == mode]
            ok = sum(1 for r in rows if r["ok"])
            tot = sum(r["total"] for r in rows) / max(len(rows), 1)
            print("%-12s %-7s: %d/%d правильных | avg totalTokens=%.0f" % (
                task["id"], mode, ok, len(rows), tot))

    json.dump(results, open("benchmark_results.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("\nresults -> benchmark_results.json")


if __name__ == "__main__":
    main()
