#!/usr/bin/env python3
"""
CodeSentinel Benchmark Suite

Creates 10 buggy Python files covering different bug categories,
runs the full CodeSentinel self-healing pipeline on each, and
reports results in a formatted table.

Usage (from the codesentinel project root):
    python benchmark/run_benchmark.py
"""

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
NAT_BIN = Path(sys.executable).parent / "nat"

BENCHMARK_DIR = "/tmp/benchmark"
CONFIG_FILE = "configs/config.yml"
TIMEOUT_SECONDS = 600

# ─────────────────────────────────────────────
# Buggy benchmark files
# ─────────────────────────────────────────────

BENCHMARK_FILES = {
    "security.py": {
        "category": "Security",
        "code": '''\
import os

def run_user_code(user_input):
    result = eval(user_input)
    return result

def execute_command(cmd):
    exec(cmd)
    return "done"

def get_db_connection():
    password = "admin123"
    host = "prod-db.internal.company.com"
    return {"host": host, "password": password}
''',
    },
    "error_handling.py": {
        "category": "Error Handling",
        "code": '''\
def parse_config(data):
    try:
        return data["key"]
    except:
        pass

def read_file(path):
    try:
        with open(path) as f:
            return f.read()
    except:
        return None

def divide_numbers(a, b):
    try:
        return a / b
    except:
        return 0
''',
    },
    "type_safety.py": {
        "category": "Type Safety",
        "code": '''\
def add_values(a, b):
    return a + b

def get_first(items):
    return items[0]

def process_data(data):
    total = 0
    for item in data:
        total += item["value"]
    return total
''',
    },
    "logic_errors.py": {
        "category": "Logic Errors",
        "code": '''\
def find_max(numbers):
    max_val = 0
    for n in numbers:
        if n > max_val:
            max_val = n
    return max_val

def is_palindrome(s):
    for i in range(len(s)):
        if s[i] != s[len(s) - i]:
            return False
    return True

def binary_search(arr, target):
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = (lo + hi) / 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            lo = mid
        else:
            hi = mid
    return -1
''',
    },
    "resource_leaks.py": {
        "category": "Resource Leaks",
        "code": '''\
def read_lines(path):
    f = open(path)
    lines = f.readlines()
    return lines

def write_data(path, data):
    f = open(path, "w")
    f.write(data)

def copy_file(src, dst):
    source = open(src, "r")
    dest = open(dst, "w")
    dest.write(source.read())
''',
    },
    "division.py": {
        "category": "Division",
        "code": '''\
def average(numbers):
    return sum(numbers) / len(numbers)

def percentage(part, whole):
    return (part / whole) * 100

def normalize(values):
    min_val = min(values)
    max_val = max(values)
    return [(v - min_val) / (max_val - min_val) for v in values]
''',
    },
    "input_validation.py": {
        "category": "Input Validation",
        "code": '''\
def set_age(age):
    return {"age": age}

def send_email(address):
    return f"Sent to {address}"

def create_user(name, role):
    return {"name": name, "role": role, "active": True}
''',
    },
    "complexity.py": {
        "category": "Complexity",
        "code": '''\
def process(data):
    results = []
    for item in data:
        if item.get("type") == "A":
            if item.get("status") == "active":
                if item.get("priority") > 5:
                    if item.get("owner"):
                        if item["owner"].get("team") == "alpha":
                            if item.get("tags"):
                                for tag in item["tags"]:
                                    if tag.startswith("urgent"):
                                        results.append(item)
    return results

def calculate(a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r, s, t, u):
    x = a + b
    y = c - d
    z = e * f
    w = g / h
    v = i % j
    t1 = k ** l
    t2 = m + n
    t3 = o - p
    t4 = q * r
    t5 = s + t
    t6 = u + x
    t7 = y + z
    t8 = w + v
    t9 = t1 + t2
    t10 = t3 + t4
    t11 = t5 + t6
    t12 = t7 + t8
    t13 = t9 + t10
    t14 = t11 + t12
    result = t13 + t14
    return result
''',
    },
    "missing_docs.py": {
        "category": "Missing Docs",
        "code": '''\
def merge_dicts(a, b):
    result = a.copy()
    result.update(b)
    return result

def flatten(nested):
    flat = []
    for item in nested:
        if isinstance(item, list):
            flat.extend(flatten(item))
        else:
            flat.append(item)
    return flat

def chunk_list(lst, size):
    return [lst[i:i + size] for i in range(0, len(lst), size)]

def unique(items):
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
''',
    },
    "mixed_bugs.py": {
        "category": "Mixed Bugs",
        "code": '''\
import os

def load_config(path):
    f = open(path)
    data = eval(f.read())
    return data

def safe_divide(a, b):
    try:
        return a / b
    except:
        pass

def get_element(lst, index):
    return lst[index]

def count_words(text):
    words = text.split(" ")
    counts = {}
    for w in words:
        counts[w] = counts[w] + 1
    return counts
''',
    },
}


def create_benchmark_files():
    """Create all buggy benchmark files in /tmp/benchmark/."""
    os.makedirs(BENCHMARK_DIR, exist_ok=True)
    paths = {}
    for filename, info in BENCHMARK_FILES.items():
        path = os.path.join(BENCHMARK_DIR, filename)
        with open(path, "w") as f:
            f.write(info["code"])
        paths[filename] = {"path": path, "category": info["category"]}
    return paths


def run_pipeline(file_path):
    """Run the CodeSentinel NAT pipeline on a single file."""
    prompt = (
        f"Analyze {file_path} and then use self_healing_patch "
        f"to fix all bugs and verify with tests."
    )
    cmd = [
        str(NAT_BIN), "run",
        "--config_file", CONFIG_FILE,
        "--input", prompt,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            cwd=PROJECT_ROOT,
            env=os.environ.copy(),
        )
        combined = proc.stdout + proc.stderr
        return combined, proc
    except subprocess.TimeoutExpired:
        return "ERROR: Pipeline timed out after 300 seconds.", None
    except FileNotFoundError:
        return f"ERROR: 'nat' command not found at {NAT_BIN}. Is NAT installed?", None


def parse_output(output, proc=None):
    """Parse pipeline output to extract results."""
    combined_output = output
    if proc is not None:
        combined_output = proc.stdout + proc.stderr

    result = {
        "status": "incomplete",
        "tests_passed": 0,
        "tests_total": 0,
        "attempts": 0,
        "errors": [],
    }

    if proc is not None and proc.returncode != 0:
        result["errors"] = [proc.stderr[:500]]

    # Detect status from combined output
    is_complete = "SELF-HEALING COMPLETE" in combined_output
    is_incomplete = "SELF-HEALING INCOMPLETE" in combined_output

    if is_complete:
        result["status"] = "complete"
    elif is_incomplete:
        result["status"] = "incomplete"

    # Extract attempts: "after N attempt(s)"
    m_attempts = re.search(r"after (\d+) attempt", combined_output)
    if m_attempts:
        result["attempts"] = int(m_attempts.group(1))

    # Extract test counts: "All N tests passing after M attempt(s)"
    m_all = re.search(r"All (\d+) tests passing after (\d+) attempt", combined_output)
    if m_all:
        result["tests_passed"] = int(m_all.group(1))
        result["tests_total"] = int(m_all.group(1))
        result["attempts"] = int(m_all.group(2))
    else:
        # Try "✅ N/M passed" pattern
        m_ratio = re.search(r"✅ (\d+)/(\d+) passed", combined_output)
        if m_ratio:
            result["tests_passed"] = int(m_ratio.group(1))
            result["tests_total"] = int(m_ratio.group(2))
        else:
            # Try "✅ Passed: N" pattern
            m_passed = re.search(r"✅ Passed: (\d+)", combined_output)
            if m_passed:
                result["tests_passed"] = int(m_passed.group(1))

        # Parse attempt lines for best attempt count
        attempt_matches = re.findall(
            r"Attempt (\d+):.*?(\d+)/(\d+) passed.*?(\d+) failed.*?(\d+) error",
            combined_output,
        )
        if attempt_matches:
            last = attempt_matches[-1]
            result["attempts"] = int(last[0])
            result["tests_passed"] = int(last[1])
            result["tests_total"] = int(last[2])

    # Only mark as "error" if neither COMPLETE nor INCOMPLETE was found AND no tests passed
    if not is_complete and not is_incomplete and result["tests_passed"] == 0:
        result["status"] = "error"

    # Collect ERROR lines
    for line in combined_output.splitlines():
        if line.strip().startswith("ERROR:"):
            result["errors"].append(line.strip())

    return result


def print_table(results):
    """Print a formatted results table."""
    header = f"{'File':<22} {'Category':<18} {'Passed':>8} {'Total':>8} {'Attempts':>10} {'Status':<12}"
    sep = "-" * len(header)
    print("\n" + sep)
    print(header)
    print(sep)

    total_passed = 0
    total_tests = 0

    for filename, info in results.items():
        r = info["result"]
        total_passed += r["tests_passed"]
        total_tests += r["tests_total"]
        print(
            f"{filename:<22} {info['category']:<18} "
            f"{r['tests_passed']:>8} {r['tests_total']:>8} "
            f"{r['attempts']:>10} {r['status']:<12}"
        )

    print(sep)
    pass_rate = (total_passed / total_tests * 100) if total_tests > 0 else 0
    print(
        f"{'TOTAL':<22} {'':<18} "
        f"{total_passed:>8} {total_tests:>8} "
        f"{'':>10} {pass_rate:.1f}% pass"
    )
    print(sep + "\n")


def save_results(results):
    """Save results to benchmark/results.json."""
    output = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "files": {},
    }
    for filename, info in results.items():
        output["files"][filename] = {
            "category": info["category"],
            "result": info["result"],
        }

    results_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "results.json"
    )
    with open(results_path, "w") as f:
        json.dump(output, f, indent=2)
    print(f"Results saved to {results_path}")


def main():
    print("=" * 60)
    print("  CodeSentinel Benchmark Suite")
    print("=" * 60)

    print("\n[1/3] Creating benchmark files...")
    file_map = create_benchmark_files()
    print(f"  Created {len(file_map)} files in {BENCHMARK_DIR}/")

    print("\n[2/3] Running CodeSentinel pipeline on each file...\n")
    results = {}
    for i, (filename, info) in enumerate(file_map.items(), 1):
        print(f"  [{i:>2}/{len(file_map)}] Processing {filename} ({info['category']})...")
        start = time.time()
        output, proc = run_pipeline(info["path"])
        elapsed = time.time() - start
        parsed = parse_output(output, proc)
        results[filename] = {
            "category": info["category"],
            "result": parsed,
            "elapsed_seconds": round(elapsed, 1),
        }
        status = parsed["status"]
        tests = f"{parsed['tests_passed']}/{parsed['tests_total']}"
        print(f"         -> {status} ({tests} tests) in {elapsed:.1f}s")

    print("\n[3/3] Results:\n")
    print_table(results)
    save_results(results)


if __name__ == "__main__":
    main()
