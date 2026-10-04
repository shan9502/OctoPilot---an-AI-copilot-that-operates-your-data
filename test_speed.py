"""Benchmark & Speed Test: Groq (qwen/qwen3.8-27b) vs Google Gemini (gemini-3.5-flash-lite)

Measures:
- Time to First Token (TTFT)
- End-to-End Latency (s)
- Output Throughput (Tokens per Second - TPS)
- Prompt & Completion Token Counts
- Hardware / LPU Inference Time (Groq) vs End-to-End Network Latency
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Color terminal formatting
try:
    from colorama import Fore, Style, init as init_colorama
    init_colorama(autoreset=True)
    GREEN = Fore.GREEN
    CYAN = Fore.CYAN
    YELLOW = Fore.YELLOW
    RED = Fore.RED
    MAGENTA = Fore.MAGENTA
    BLUE = Fore.BLUE
    WHITE = Fore.WHITE
    BOLD = Style.BRIGHT
    DIM = Style.DIM
    RESET = Style.RESET_ALL
except ImportError:
    GREEN = CYAN = YELLOW = RED = MAGENTA = BLUE = WHITE = BOLD = DIM = RESET = ""

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ─── Default Credentials & Models ──────────────────────────────────────────

DEFAULT_GROQ_KEY = (
    os.getenv("GROQ_API_KEY")
    or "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"
)
DEFAULT_GROQ_MODEL = os.getenv("GROQ_MODEL") or "qwen/qwen3.8-27b"

DEFAULT_GEMINI_KEY = (
    os.getenv("GEMINI_API_KEY")
    or "AQ.Ab8RN6IMYYYa4HUlmvr1VuZcvGllJ0JSfCjLVjBIZXhhfTjrMw"
)
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"


# ─── Benchmark Workloads ───────────────────────────────────────────────────

BENCHMARK_PROMPTS = [
    {
        "id": "quick_json",
        "name": "1. Quick Ping (JSON Output)",
        "description": "Short prompt, minimal output. Measures connection overhead and TTFT.",
        "prompt": (
            "Return a valid JSON object with keys 'status': 'ok', 'service': 'speed_benchmark', "
            "and 'code': 200. Output ONLY the raw JSON object, no Markdown ticks, no preamble."
        ),
    },
    {
        "id": "sql_gen",
        "name": "2. Agent SQL Generation",
        "description": "Medium prompt, SQL query + brief rationale (realistic agent workload).",
        "prompt": (
            "Given this PostgreSQL database schema:\n"
            "  customers(id INT, name TEXT, email TEXT, region TEXT)\n"
            "  orders(id INT, customer_id INT, order_date DATE, total_amount NUMERIC(10,2), status TEXT)\n"
            "Write a clean PostgreSQL query to find the top 5 customers in region 'North America' "
            "with the highest total completed order spend in 2025. "
            "Include customer name, order count, and total spend formatted to 2 decimals. "
            "Provide the SQL query followed by a 2-sentence explanation of indexes that would speed it up."
        ),
    },
    {
        "id": "deep_reasoning",
        "name": "3. Technical Explanation (Long Output)",
        "description": "Long output generation. Tests sustained token generation throughput (TPS).",
        "prompt": (
            "Write a 3-paragraph technical comparison between B-Tree, Hash, and GIN indexes in PostgreSQL:\n"
            "1. Paragraph 1: How B-Tree indexes operate internally and their optimal use cases.\n"
            "2. Paragraph 2: Hash indexes vs B-Trees, concurrency, and equality lookups.\n"
            "3. Paragraph 3: GIN (Generalized Inverted Index) architecture for JSONB and array full-text search."
        ),
    },
]


# ─── Data Classes ──────────────────────────────────────────────────────────

@dataclass
class SingleRunResult:
    provider: str
    model: str
    workload_id: str
    round_num: int
    success: bool
    ttft_ms: float = 0.0
    total_time_s: float = 0.0
    generation_time_s: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    tps: float = 0.0  # Tokens per second
    error: str | None = None
    preview: str = ""
    extra_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class AggregatedMetrics:
    provider: str
    model: str
    sample_count: int
    avg_ttft_ms: float
    min_ttft_ms: float
    max_ttft_ms: float
    avg_total_s: float
    min_total_s: float
    max_total_s: float
    std_total_s: float
    avg_completion_tokens: float
    avg_tps: float
    success_rate: float


# ─── Model Callers ─────────────────────────────────────────────────────────

def run_groq(
    prompt: str,
    api_key: str,
    model: str,
    stream: bool = True,
    temperature: float = 0.0,
    max_tokens: int = 2048,
) -> SingleRunResult:
    """Execute request via Groq SDK."""
    from groq import Groq

    client = Groq(api_key=api_key)
    res = SingleRunResult(
        provider="Groq",
        model=model,
        workload_id="",
        round_num=0,
        success=False,
    )

    t0 = time.perf_counter()
    first_token_time: float | None = None
    chunks: list[str] = []
    comp_tokens = 0
    prompt_tokens = 0
    total_tokens = 0
    x_groq_meta: dict[str, Any] = {}

    try:
        if stream:
            stream_resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            for chunk in stream_resp:
                if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                    if first_token_time is None:
                        first_token_time = time.perf_counter()
                    chunks.append(chunk.choices[0].delta.content)

                if getattr(chunk, "usage", None):
                    u = chunk.usage
                    comp_tokens = getattr(u, "completion_tokens", 0) or comp_tokens
                    prompt_tokens = getattr(u, "prompt_tokens", 0) or prompt_tokens
                    total_tokens = getattr(u, "total_tokens", 0) or total_tokens

                if getattr(chunk, "x_groq", None):
                    x_usage = getattr(chunk.x_groq, "usage", None)
                    if x_usage:
                        comp_tokens = getattr(x_usage, "completion_tokens", 0) or comp_tokens
                        prompt_tokens = getattr(x_usage, "prompt_tokens", 0) or prompt_tokens
                        total_tokens = getattr(x_usage, "total_tokens", 0) or total_tokens
                        x_groq_meta["queue_time_s"] = getattr(x_usage, "queue_time", 0.0)
                        x_groq_meta["prompt_time_s"] = getattr(x_usage, "prompt_time", 0.0)
                        x_groq_meta["completion_time_s"] = getattr(x_usage, "completion_time", 0.0)

            t1 = time.perf_counter()
            content = "".join(chunks)

        else:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
                stream=False,
            )
            t1 = time.perf_counter()
            first_token_time = t1
            content = resp.choices[0].message.content or ""
            if resp.usage:
                comp_tokens = resp.usage.completion_tokens or 0
                prompt_tokens = resp.usage.prompt_tokens or 0
                total_tokens = resp.usage.total_tokens or 0
            if getattr(resp, "x_groq", None) and getattr(resp.x_groq, "usage", None):
                xu = resp.x_groq.usage
                x_groq_meta["queue_time_s"] = getattr(xu, "queue_time", 0.0)
                x_groq_meta["completion_time_s"] = getattr(xu, "completion_time", 0.0)

        total_time = t1 - t0
        ttft_ms = ((first_token_time - t0) * 1000) if first_token_time else (total_time * 1000)
        gen_time = max(0.001, total_time - (ttft_ms / 1000.0) if stream else total_time)

        # Fallback token estimate if API didn't return usage in stream
        if comp_tokens == 0:
            comp_tokens = max(1, len(content.split()) * 4 // 3)
            prompt_tokens = max(1, len(prompt.split()) * 4 // 3)
            total_tokens = comp_tokens + prompt_tokens

        res.success = True
        res.total_time_s = total_time
        res.ttft_ms = ttft_ms
        res.generation_time_s = gen_time
        res.prompt_tokens = prompt_tokens
        res.completion_tokens = comp_tokens
        res.total_tokens = total_tokens
        res.tps = comp_tokens / total_time if total_time > 0 else 0.0
        res.preview = content.strip().replace("\n", " ")[:90]
        res.extra_meta = x_groq_meta

    except Exception as exc:
        res.success = False
        res.error = str(exc)
        res.total_time_s = time.perf_counter() - t0

    return res


def run_gemini(
    prompt: str,
    api_key: str,
    model: str,
    stream: bool = True,
    temperature: float = 0.0,
    max_tokens: int = 2048,
) -> SingleRunResult:
    """Execute request via Google GenAI SDK."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    res = SingleRunResult(
        provider="Gemini",
        model=model,
        workload_id="",
        round_num=0,
        success=False,
    )

    t0 = time.perf_counter()
    first_token_time: float | None = None
    chunks: list[str] = []
    comp_tokens = 0
    prompt_tokens = 0
    total_tokens = 0

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    try:
        if stream:
            stream_resp = client.models.generate_content_stream(
                model=model,
                contents=prompt,
                config=config,
            )
            for chunk in stream_resp:
                if chunk.text:
                    if first_token_time is None:
                        first_token_time = time.perf_counter()
                    chunks.append(chunk.text)
                if chunk.usage_metadata:
                    comp_tokens = chunk.usage_metadata.candidates_token_count or comp_tokens
                    prompt_tokens = chunk.usage_metadata.prompt_token_count or prompt_tokens
                    total_tokens = chunk.usage_metadata.total_token_count or total_tokens

            t1 = time.perf_counter()
            content = "".join(chunks)

        else:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=config,
            )
            t1 = time.perf_counter()
            first_token_time = t1
            content = resp.text or ""
            if resp.usage_metadata:
                comp_tokens = resp.usage_metadata.candidates_token_count or 0
                prompt_tokens = resp.usage_metadata.prompt_token_count or 0
                total_tokens = resp.usage_metadata.total_token_count or 0

        total_time = t1 - t0
        ttft_ms = ((first_token_time - t0) * 1000) if first_token_time else (total_time * 1000)
        gen_time = max(0.001, total_time - (ttft_ms / 1000.0) if stream else total_time)

        # Fallback token estimate if API didn't return usage
        if comp_tokens == 0:
            comp_tokens = max(1, len(content.split()) * 4 // 3)
            prompt_tokens = max(1, len(prompt.split()) * 4 // 3)
            total_tokens = comp_tokens + prompt_tokens

        res.success = True
        res.total_time_s = total_time
        res.ttft_ms = ttft_ms
        res.generation_time_s = gen_time
        res.prompt_tokens = prompt_tokens
        res.completion_tokens = comp_tokens
        res.total_tokens = total_tokens
        res.tps = comp_tokens / total_time if total_time > 0 else 0.0
        res.preview = content.strip().replace("\n", " ")[:90]

    except Exception as exc:
        res.success = False
        res.error = str(exc)
        res.total_time_s = time.perf_counter() - t0

    return res


# ─── Aggregation & Statistics ──────────────────────────────────────────────

def aggregate_metrics(results: list[SingleRunResult]) -> AggregatedMetrics:
    valid = [r for r in results if r.success]
    total_count = len(results)

    if not valid:
        return AggregatedMetrics(
            provider=results[0].provider if results else "Unknown",
            model=results[0].model if results else "Unknown",
            sample_count=0,
            avg_ttft_ms=0.0,
            min_ttft_ms=0.0,
            max_ttft_ms=0.0,
            avg_total_s=0.0,
            min_total_s=0.0,
            max_total_s=0.0,
            std_total_s=0.0,
            avg_completion_tokens=0.0,
            avg_tps=0.0,
            success_rate=0.0,
        )

    ttfts = [r.ttft_ms for r in valid]
    totals = [r.total_time_s for r in valid]
    comp_tokens = [r.completion_tokens for r in valid]
    tpss = [r.tps for r in valid]

    return AggregatedMetrics(
        provider=valid[0].provider,
        model=valid[0].model,
        sample_count=len(valid),
        avg_ttft_ms=statistics.mean(ttfts),
        min_ttft_ms=min(ttfts),
        max_ttft_ms=max(ttfts),
        avg_total_s=statistics.mean(totals),
        min_total_s=min(totals),
        max_total_s=max(totals),
        std_total_s=statistics.stdev(totals) if len(totals) > 1 else 0.0,
        avg_completion_tokens=statistics.mean(comp_tokens),
        avg_tps=statistics.mean(tpss),
        success_rate=(len(valid) / total_count) * 100.0,
    )


# ─── Pretty Printing & Visual Reporting ────────────────────────────────────

def print_banner(groq_model: str, gemini_model: str, rounds: int, streaming: bool) -> None:
    width = 76
    print()
    print(f"{CYAN}{BOLD}+" + "-" * (width - 2) + f"+{RESET}")
    title = "[*] LLM SPEED SHOWDOWN: GROQ vs GOOGLE GEMINI [*]"
    print(f"{CYAN}{BOLD}|" + title.center(width - 2) + f"|{RESET}")
    print(f"{CYAN}{BOLD}+" + "-" * (width - 2) + f"+{RESET}")
    m1 = f"Model A: Groq   -> {groq_model}"
    m2 = f"Model B: Gemini -> {gemini_model}"
    cfg = f"Config: {rounds} rounds/test | Mode: {'Streaming (measures TTFT & TPS)' if streaming else 'Non-streaming'}"
    print(f"{CYAN}{BOLD}|{RESET}  {m1:<70}  {CYAN}{BOLD}|{RESET}")
    print(f"{CYAN}{BOLD}|{RESET}  {m2:<70}  {CYAN}{BOLD}|{RESET}")
    print(f"{CYAN}{BOLD}|{RESET}  {cfg:<70}  {CYAN}{BOLD}|{RESET}")
    print(f"{CYAN}{BOLD}+" + "-" * (width - 2) + f"+{RESET}")
    print()


def print_round_result(run: SingleRunResult, index_str: str) -> None:
    color = YELLOW if run.provider == "Groq" else BLUE
    if run.success:
        queue_info = ""
        if "queue_time_s" in run.extra_meta and run.extra_meta["queue_time_s"] > 0:
            queue_info = f" {DIM}(queue: {run.extra_meta['queue_time_s']:.2f}s, lpu: {run.extra_meta.get('completion_time_s', 0):.3f}s){RESET}"

        print(
            f"   {color}{BOLD}[{run.provider}]{RESET} {index_str} "
            f"Total: {BOLD}{run.total_time_s:5.2f}s{RESET} | "
            f"TTFT: {CYAN}{run.ttft_ms:6.1f}ms{RESET} | "
            f"Out: {run.completion_tokens:3d} toks | "
            f"Rate: {GREEN}{BOLD}{run.tps:5.1f} tok/s{RESET}"
            f"{queue_info}"
        )
    else:
        print(f"   {color}{BOLD}[{run.provider}]{RESET} {index_str} {RED}{BOLD}FAILED:{RESET} {run.error}")


def render_summary_table(
    workload_summaries: list[dict[str, Any]],
    overall_groq: AggregatedMetrics,
    overall_gemini: AggregatedMetrics,
) -> None:
    print(f"\n{BOLD}" + "=" * 76 + f"{RESET}")
    print(f"{BOLD}[*] DETAILED WORKLOAD BENCHMARK BREAKDOWN{RESET}")
    print("=" * 76)

    for ws in workload_summaries:
        name = ws["workload_name"]
        g: AggregatedMetrics = ws["groq"]
        m: AggregatedMetrics = ws["gemini"]

        print(f"\n{BOLD}{CYAN}>> {name}{RESET}")
        print(f"  {'Provider':<8} {'Model':<22} {'Avg Latency':<12} {'TTFT (ms)':<11} {'Tokens':<9} {'Throughput':<12}")
        print(f"  {'-' * 74}")

        g_win = "[*]" if g.avg_total_s < m.avg_total_s and g.sample_count > 0 else "   "
        m_win = "[*]" if m.avg_total_s <= g.avg_total_s and m.sample_count > 0 else "   "

        print(
            f"  {YELLOW}Groq{RESET}     {g.model[:20]:<22} "
            f"{BOLD}{g.avg_total_s:5.2f}s{RESET} {g_win}    "
            f"{g.avg_ttft_ms:6.1f}ms   "
            f"{g.avg_completion_tokens:5.0f}     "
            f"{GREEN}{g.avg_tps:6.1f} tok/s{RESET}"
        )
        print(
            f"  {BLUE}Gemini{RESET}   {m.model[:20]:<22} "
            f"{BOLD}{m.avg_total_s:5.2f}s{RESET} {m_win}    "
            f"{m.avg_ttft_ms:6.1f}ms   "
            f"{m.avg_completion_tokens:5.0f}     "
            f"{GREEN}{m.avg_tps:6.1f} tok/s{RESET}"
        )

    print(f"\n{BOLD}" + "=" * 76 + f"{RESET}")
    print(f"{BOLD}[*] OVERALL HEAD-TO-HEAD SUMMARY{RESET}")
    print("=" * 76)
    print(
        f"  {'Metric':<27} "
        f"{YELLOW}{BOLD}Groq ({overall_groq.model[:16]}){RESET}  "
        f"{BLUE}{BOLD}Gemini ({overall_gemini.model[:16]}){RESET}  "
        f"{MAGENTA}{BOLD}Speed Difference{RESET}"
    )
    print(f"  {'-' * 74}")

    # Latency comparison
    if overall_groq.avg_total_s > 0 and overall_gemini.avg_total_s > 0:
        if overall_groq.avg_total_s < overall_gemini.avg_total_s:
            lat_diff = f"{GREEN}Groq is {overall_gemini.avg_total_s / overall_groq.avg_total_s:.2f}x faster{RESET}"
        else:
            lat_diff = f"{BLUE}Gemini is {overall_groq.avg_total_s / overall_gemini.avg_total_s:.2f}x faster{RESET}"
    else:
        lat_diff = "N/A"

    print(
        f"  {'Avg End-to-End Latency':<27} "
        f"{overall_groq.avg_total_s:6.2f}s                  "
        f"{overall_gemini.avg_total_s:6.2f}s                  "
        f"{lat_diff}"
    )

    # TTFT comparison
    if overall_groq.avg_ttft_ms > 0 and overall_gemini.avg_ttft_ms > 0:
        if overall_groq.avg_ttft_ms < overall_gemini.avg_ttft_ms:
            ttft_diff = f"{GREEN}Groq is {overall_gemini.avg_ttft_ms / overall_groq.avg_ttft_ms:.2f}x faster{RESET}"
        else:
            ttft_diff = f"{BLUE}Gemini is {overall_groq.avg_ttft_ms / overall_gemini.avg_ttft_ms:.2f}x faster{RESET}"
    else:
        ttft_diff = "N/A"

    print(
        f"  {'Avg Time To First Token':<27} "
        f"{overall_groq.avg_ttft_ms:6.1f}ms                "
        f"{overall_gemini.avg_ttft_ms:6.1f}ms                "
        f"{ttft_diff}"
    )

    # Throughput (TPS) comparison
    if overall_groq.avg_tps > 0 and overall_gemini.avg_tps > 0:
        if overall_groq.avg_tps > overall_gemini.avg_tps:
            tps_diff = f"{GREEN}Groq is {overall_groq.avg_tps / overall_gemini.avg_tps:.2f}x higher{RESET}"
        else:
            tps_diff = f"{BLUE}Gemini is {overall_gemini.avg_tps / overall_groq.avg_tps:.2f}x higher{RESET}"
    else:
        tps_diff = "N/A"

    print(
        f"  {'Avg Output Generation Rate':<27} "
        f"{overall_groq.avg_tps:6.1f} tok/s              "
        f"{overall_gemini.avg_tps:6.1f} tok/s              "
        f"{tps_diff}"
    )

    print(
        f"  {'Min - Max Latency Range':<27} "
        f"{overall_groq.min_total_s:.2f}s - {overall_groq.max_total_s:.2f}s           "
        f"{overall_gemini.min_total_s:.2f}s - {overall_gemini.max_total_s:.2f}s           "
        f"+/-{overall_groq.std_total_s:.2f}s vs +/-{overall_gemini.std_total_s:.2f}s"
    )

    # Verdict Box
    print(f"\n{BOLD}" + "=" * 76 + f"{RESET}")
    print(f"{BOLD}[*] FINAL VERDICT & RECOMMENDATION{RESET}")
    print("=" * 76)

    faster_model = overall_groq if overall_groq.avg_total_s < overall_gemini.avg_total_s else overall_gemini
    slower_model = overall_gemini if faster_model == overall_groq else overall_groq
    speedup = slower_model.avg_total_s / max(0.0001, faster_model.avg_total_s)

    color = YELLOW if faster_model.provider == "Groq" else BLUE
    print(
        f"  {BOLD}Fastest Overall Model:{RESET} {color}{BOLD}{faster_model.provider} ({faster_model.model}){RESET}\n"
        f"  It completed requests {BOLD}{speedup:.2f}x faster{RESET} on average "
        f"({faster_model.avg_total_s:.2f}s vs {slower_model.avg_total_s:.2f}s)."
    )

    if overall_groq.avg_ttft_ms < overall_gemini.avg_ttft_ms:
        ttft_ratio = overall_gemini.avg_ttft_ms / max(1.0, overall_groq.avg_ttft_ms)
        print(f"  {BOLD}Responsiveness (TTFT):{RESET} Groq starts streaming {BOLD}{ttft_ratio:.1f}x faster{RESET} ({overall_groq.avg_ttft_ms:.0f}ms vs {overall_gemini.avg_ttft_ms:.0f}ms).")
    else:
        ttft_ratio = overall_groq.avg_ttft_ms / max(1.0, overall_gemini.avg_ttft_ms)
        print(f"  {BOLD}Responsiveness (TTFT):{RESET} Gemini starts streaming {BOLD}{ttft_ratio:.1f}x faster{RESET} ({overall_gemini.avg_ttft_ms:.0f}ms vs {overall_groq.avg_ttft_ms:.0f}ms).")

    print("=" * 76 + "\n")


# ─── Main Execution Loop ───────────────────────────────────────────────────

def run_benchmark(
    groq_key: str,
    groq_model: str,
    gemini_key: str,
    gemini_model: str,
    rounds: int = 3,
    streaming: bool = True,
    warmup: bool = True,
    save_json_path: str | None = None,
    custom_prompt: str | None = None,
) -> dict[str, Any]:
    print_banner(groq_model, gemini_model, rounds, streaming)

    # Validate keys
    if not groq_key:
        print(f"{RED}ERROR: GROQ_API_KEY is not set.{RESET}")
        sys.exit(1)
    if not gemini_key:
        print(f"{RED}ERROR: GEMINI_API_KEY is not set.{RESET}")
        sys.exit(1)

    workloads = BENCHMARK_PROMPTS
    if custom_prompt:
        workloads = [
            {
                "id": "custom",
                "name": "Custom User Prompt",
                "description": "User supplied prompt",
                "prompt": custom_prompt,
            }
        ]

    # Warmup
    if warmup:
        print(f"{DIM}[*] Running warmup round to establish TLS handshakes...{RESET}")
        _ = run_groq("Hello", groq_key, groq_model, stream=streaming, max_tokens=10)
        _ = run_gemini("Hello", gemini_key, gemini_model, stream=streaming, max_tokens=10)
        print(f"{DIM}[+] Warmup complete.{RESET}\n")

    all_groq_results: list[SingleRunResult] = []
    all_gemini_results: list[SingleRunResult] = []
    workload_summaries: list[dict[str, Any]] = []

    for w_idx, workload in enumerate(workloads, start=1):
        w_id = workload["id"]
        w_name = workload["name"]
        prompt = workload["prompt"]

        print(f"{BOLD}{CYAN}----------------------------------------------------------------------------{RESET}")
        print(f"{BOLD}Test {w_idx}/{len(workloads)}: {w_name}{RESET}")
        print(f"{DIM}{workload['description']}{RESET}")
        print(f"{DIM}Prompt snippet: \"{prompt[:80]}...\"{RESET}\n")

        cur_groq: list[SingleRunResult] = []
        cur_gemini: list[SingleRunResult] = []

        for r in range(1, rounds + 1):
            # Groq run
            g_res = run_groq(prompt, groq_key, groq_model, stream=streaming)
            g_res.workload_id = w_id
            g_res.round_num = r
            cur_groq.append(g_res)
            all_groq_results.append(g_res)
            print_round_result(g_res, f"Round {r}/{rounds}")

            # Small pause between provider calls to ensure clean network isolation
            time.sleep(0.15)

            # Gemini run
            m_res = run_gemini(prompt, gemini_key, gemini_model, stream=streaming)
            m_res.workload_id = w_id
            m_res.round_num = r
            cur_gemini.append(m_res)
            all_gemini_results.append(m_res)
            print_round_result(m_res, f"Round {r}/{rounds}")

            if r < rounds:
                print(f"{DIM}   {'.' * 50}{RESET}")
                time.sleep(0.2)

        workload_summaries.append({
            "workload_id": w_id,
            "workload_name": w_name,
            "groq": aggregate_metrics(cur_groq),
            "gemini": aggregate_metrics(cur_gemini),
        })
        print()

    overall_groq = aggregate_metrics(all_groq_results)
    overall_gemini = aggregate_metrics(all_gemini_results)

    render_summary_table(workload_summaries, overall_groq, overall_gemini)

    benchmark_data = {
        "timestamp": time.time(),
        "config": {
            "rounds": rounds,
            "streaming": streaming,
            "groq_model": groq_model,
            "gemini_model": gemini_model,
        },
        "overall": {
            "groq": asdict(overall_groq),
            "gemini": asdict(overall_gemini),
        },
        "raw_results": [asdict(r) for r in all_groq_results + all_gemini_results],
    }

    if save_json_path:
        out_path = Path(save_json_path)
        out_path.write_text(json.dumps(benchmark_data, indent=2), encoding="utf-8")
        print(f"{GREEN}[+] Benchmark results saved to: {out_path.resolve()}{RESET}\n")

    return benchmark_data


# ─── Entry Point ───────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark and compare latency & throughput between Groq and Google Gemini models."
    )
    parser.add_argument("--rounds", type=int, default=3, help="Number of benchmark rounds per prompt (default: 3)")
    parser.add_argument("--groq-key", type=str, default=DEFAULT_GROQ_KEY, help="Groq API key")
    parser.add_argument("--groq-model", type=str, default=DEFAULT_GROQ_MODEL, help=f"Groq model (default: {DEFAULT_GROQ_MODEL})")
    parser.add_argument("--gemini-key", type=str, default=DEFAULT_GEMINI_KEY, help="Gemini API key")
    parser.add_argument("--gemini-model", type=str, default=DEFAULT_GEMINI_MODEL, help=f"Gemini model (default: {DEFAULT_GEMINI_MODEL})")
    parser.add_argument("--no-streaming", action="store_true", help="Disable streaming (measure blocking request latency)")
    parser.add_argument("--no-warmup", action="store_true", help="Skip initial warmup round")
    parser.add_argument("--save-json", type=str, default=None, help="Save detailed results as JSON to this file path")
    parser.add_argument("--custom-prompt", type=str, default=None, help="Run benchmark against a single custom prompt instead of standard suite")

    args = parser.parse_args()

    run_benchmark(
        groq_key=args.groq_key,
        groq_model=args.groq_model,
        gemini_key=args.gemini_key,
        gemini_model=args.gemini_model,
        rounds=args.rounds,
        streaming=not args.no_streaming,
        warmup=not args.no_warmup,
        save_json_path=args.save_json,
        custom_prompt=args.custom_prompt,
    )


if __name__ == "__main__":
    main()
