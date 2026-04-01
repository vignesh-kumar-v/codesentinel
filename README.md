# CodeSentinel

**Autonomous multi-agent code review and self-healing system built on NVIDIA NeMo Agent Toolkit**

## What It Does

CodeSentinel takes a Python file or GitHub PR URL and autonomously:
1. Analyzes code structure and bugs using Python's AST (zero LLM calls, deterministic)
2. Derives a behavioral contract defining correct edge-case behavior
3. Generates grounded pytest tests consistent with that contract
4. Patches all bugs using a reasoning LLM
5. Executes tests in a sandboxed subprocess
6. Iterates patch → verify until all tests pass or attempt budget exhausted

## Architecture

```
                          ┌─────────────────────────────────────────────┐
                          │          NVIDIA NIM Microservices           │
                          │                                             │
                          │  ┌───────────────┐  ┌───────────────────┐  │
                          │  │ orchestrator   │  │    code_llm       │  │
                          │  │ Llama 3.1 8B   │  │ Qwen-Coder 32B   │  │
                          │  └───────┬───────┘  └────────┬──────────┘  │
                          │          │                   │             │
                          │  ┌───────┴───────────────────┴──────────┐  │
                          │  │          reasoning_llm               │  │
                          │  │    Nemotron Super 49B                │  │
                          │  └───────────────┬─────────────────────┘  │
                          └──────────────────┼─────────────────────────┘
                                             │
                ┌────────────────────────────┼────────────────────────────┐
                │          NAT ReAct Agent   │                            │
                │                            ▼                            │
                │  ┌──────────────────────────────────────────────────┐   │
                │  │              Orchestrator (Llama 8B)             │   │
                │  │         Plans tool calls, routes tasks           │   │
                │  └──┬────────┬────────┬────────┬────────┬──────┬───┘   │
                │     │        │        │        │        │      │       │
                │     ▼        ▼        ▼        ▼        ▼      ▼       │
                │  ┌──────┐┌──────┐┌────────┐┌───────┐┌──────┐┌──────┐  │
                │  │ code ││ test ││ patch  ││sandbox││ self ││github│  │
                │  │senti-││ gen  ││  gen   ││ test  ││ heal ││  PR  │  │
                │  │ nel  ││      ││        ││runner ││patch ││fetch │  │
                │  │(AST) ││      ││        ││       ││      ││      │  │
                │  └──────┘└──────┘└────────┘└───────┘└──┬───┘└──────┘  │
                │                                        │               │
                │              ┌──────────────────────────┘               │
                │              │  Self-Healing Loop                      │
                │              ▼                                         │
                │  ┌─────────────────────────────────────────────┐       │
                │  │  1. Generate behavioral contract (code_llm) │       │
                │  │  2. Generate tests from contract (code_llm) │       │
                │  │  3. Patch code (reasoning_llm)              │       │
                │  │  4. Run tests in sandbox (subprocess)       │       │
                │  │  5. Extract failures                        │       │
                │  │         │                                   │       │
                │  │         ▼                                   │       │
                │  │    All pass? ──yes──▶ Return patched file   │       │
                │  │         │                                   │       │
                │  │         no                                  │       │
                │  │         │                                   │       │
                │  │         ▼                                   │       │
                │  │    Feed failure output ──────▶ back to 3.   │       │
                │  │    (up to N attempts)                       │       │
                │  └─────────────────────────────────────────────┘       │
                └────────────────────────────────────────────────────────┘
```

## Tech Stack

- **NVIDIA NeMo Agent Toolkit (NAT) 1.5.0** — agent orchestration, tool registration, workflow runtime
- **NVIDIA NIM microservices** — Llama 3.1 8B (orchestrator), Qwen 2.5 Coder 32B (code generation), Llama 3.3 Nemotron Super 49B (reasoning/patching)
- **LangChain / LangGraph** — LLM framework wrappers, ReAct agent loop
- **Python 3.12, pytest, httpx, ast** — static analysis, test execution, HTTP clients

## Benchmark Results

Evaluated on 10 deliberately buggy Python files spanning different bug categories.
Each file contains 2-4 functions with realistic bugs. The full pipeline runs:
AST analysis → behavioral contract → test generation → iterative patch+verify.

| File | Category | Tests | Passed | Attempts | Status |
|------|----------|-------|--------|----------|--------|
| type_safety.py | Type Safety | 8 | 8 | 1 | ✅ Complete |
| division.py | Division Safety | 8 | 8 | 1 | ✅ Complete |
| input_validation.py | Input Validation | 8 | 8 | 1 | ✅ Complete |
| complexity.py | Code Complexity | 1 | 1 | 1 | ✅ Complete |
| error_handling.py | Error Handling | 10 | 9 | 5 | ⚠️ Incomplete |
| security.py | Security | 8 | 6 | 5 | ⚠️ Incomplete |
| mixed_bugs.py | Mixed Bugs | 8 | 5 | 5 | ⚠️ Incomplete |
| missing_docs.py | Missing Docs | 4 | 2 | 5 | ⚠️ Incomplete |
| resource_leaks.py | Resource Leaks | 5 | 2 | 5 | ⚠️ Incomplete |
| logic_errors.py | Logic Errors | 8 | 3 | 5 | ⚠️ Incomplete |
| **TOTAL** | | **68** | **52** | | **76.5% pass rate** |

**Key findings:**
- 4/10 bug categories resolved completely on the first attempt with zero iterations
- 6/10 categories triggered the self-healing loop (up to 5 patch-verify iterations)
- Logic errors and resource leaks are the hardest categories — require understanding
  programmer intent, not just syntactic correctness
- Security bugs partially resolved: eval() replaced with ast.literal_eval() but
  behavioral contract ambiguity prevents full convergence
- First-attempt categories share a common trait: unambiguous behavioral contracts
  where correct behavior has only one reasonable interpretation

## Key Design Decisions

**File-path-based architecture instead of passing code as strings.** All tools communicate via file paths on disk (`/tmp/pr_7310_auth.py`) rather than passing source code as string arguments between LLM calls. This avoids serialization issues — Python source code contains quotes, backslashes, f-strings, and triple-quoted docstrings that corrupt or truncate when embedded inside LLM prompt strings or JSON tool arguments. File paths are stable references that any tool in the chain can read independently.

**Contract-first test generation.** Before generating any tests, the system first produces a behavioral contract that defines what each function should do for edge cases (None inputs, wrong types, empty collections, boundary values). Tests are then generated to verify this contract rather than invented ad hoc. This prevents internally contradictory tests — where one test asserts a function raises TypeError for None while another asserts it returns a default value — which would make the self-healing loop unsolvable regardless of how many attempts it gets. The contract also anchors tests to the code's actual behavior rather than idealized behavior the LLM imagines.

**SEARCH/REPLACE patching instead of full file regeneration.** Asking an LLM to reproduce an entire 300+ line file with targeted fixes reliably produces truncated output, especially with models that have limited output token budgets. The SEARCH/REPLACE block format (`<<<SEARCH ... >>>REPLACE ... >>>END`) lets the LLM output only the minimal changed lines, which are then applied to the original file programmatically. This keeps patches small, accurate, and complete regardless of file size. A whitespace-normalized fallback handles minor indentation mismatches between the LLM's output and the original source.

**Separate LLMs for orchestration, code generation, and reasoning.** The orchestrator (Llama 8B) handles tool routing and action planning — a lightweight task that doesn't need a large model. Code generation tasks (behavioral contracts, test writing) use Qwen-Coder 32B, which is specifically tuned for code and produces syntactically valid Python more reliably. The reasoning LLM (Nemotron Super 49B) handles the harder task of reading failing test output, diagnosing root causes, and producing correct SEARCH/REPLACE patches. This separation lets each model operate in its strength zone while keeping inference costs proportional to task complexity.

## Usage

### Analyze a local file

```bash
nat run --config_file configs/config.yml \
  --input "Analyze /path/to/file.py and use self_healing_patch to fix all bugs."
```

### Analyze a GitHub PR

```bash
nat run --config_file configs/config.yml \
  --input "Fetch files from https://github.com/owner/repo/pull/N and self-heal each one."
```

### Run benchmark

```bash
python benchmark/run_benchmark.py
```

## Setup

```bash
uv pip install "nvidia-nat[langchain]"
export NVIDIA_API_KEY=nvapi-...
nat workflow create codesentinel
```

## Results

CodeSentinel achieves a 76.5% test pass rate across 68 tests in 10 bug categories, resolving 4 categories completely on first attempt. The self-healing loop demonstrates measurable improvement over single-pass patching, with categories like error_handling reaching 90% (9/10) after iterative refinement.
