# Triplet Prime Sums

This repository benchmarks frontier language models on **Triplet Prime Sums**, a competitive programming problem I created for an internal contest at the University of Peradeniya in 2018.

The problem is deceptively simple to comprehend but awkward to solve efficiently: count unordered representations of many query values as the sum of three primes under $Q, q_i \le 10^5$. Naive enumeration is tempting, passes tiny cases, and then collapses on the larger tests. Efficient solutions usually need a careful combinatorial reduction plus fast convolution or a Python-specific big integer trick.

I have been measuring frontier models against this problem for a few years. **Claude Opus 4.7, GPT-5.5 Pro, and Gemini 3.1 Pro Preview are the first class of frontier models that can solve it with meaningful reliability** in one shot.

## Try It Live

The problem is available as a HackerRank contest here: [Triplet Prime Sums](https://www.hackerrank.com/triplet-prime-sums-1).

## Leaderboard

Each generated solution is evaluated with a **4 second timeout per testcase file**.

| Rank | Model | Config Used | Evaluated Runs | Accepted | Acceptance Rate | Avg Passed | Avg Accepted Eval Time |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | Claude Opus 4.7 | `max_tokens=40000`, `thinking.type=adaptive`, `output_config.effort=high` | 20 | 14 | 70.0% | 18.20/22 | 37.23s |
| 2 | GPT-5.5 Pro | `max_output_tokens=40000`, `reasoning.effort=high` | 20 | 12 | 60.0% | 19.10/22 | 13.63s |
| 3 | Gemini 3.1 Pro Preview | `maxOutputTokens=40000`, `thinkingLevel=high` | 20 | 9 | 45.0% | 15.60/22 | 32.55s |

Note that `Avg Accepted Eval Time` is total wall time for evaluating accepted generated solutions across testcase files, not model API latency (a solution is accepted only if all testcases pass).

### Observations

GPT-5.5 Pro was much slower to produce answers with the chosen configuration, but when it did return a passing solution, the generated Python tended to be fast. Its accepted submissions averaged `13.63s` of evaluation time across the testcase suite, substantially faster than Gemini 3.1 Pro Preview and Claude Opus 4.7 in this run set.

The models also showed different solution preferences:

- **Claude Opus 4.7** most often found the Python big-integer generating function trick, encoding polynomial coefficients into machine-word-sized lanes and using Python's optimized integer multiplication.
- **GPT-5.5 Pro** varied more, alternating between the big-integer trick and hand-written NTT/convolution implementations.
- **Gemini 3.1 Pro Preview** also varied, but leaned more often toward explicit NTT/FFT-style convolution code.

These configurations are not guaranteed to be perfectly comparable or optimal. They are the best stable configurations found during this benchmark pass, and each provider exposes different controls for reasoning, output budgets, and generation behavior.

## Running The Benchmark

Create a model list file with one model tag per line:

```text
openai:gpt-5.5-pro
anthropic:claude-opus-4-7
gemini:gemini-3.1-pro-preview
```

Add API keys to `.env`:

```bash
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
GEMINI_API_KEY=...
```

Run a benchmark:

```bash
./testbench.py run \
  --models models.txt \
  --repeats 5 \
  --timeout 4 \
  --api-timeout 900 \
  --max-output-tokens 40000
```

Provider-specific knobs:

```bash
# OpenAI
./testbench.py run \
  --models /tmp/gpt55pro.txt \
  --repeats 5 \
  --timeout 4 \
  --api-timeout 900 \
  --max-output-tokens 40000 \
  --reasoning-effort high

# Gemini
./testbench.py run \
  --models /tmp/gemini31.txt \
  --repeats 5 \
  --timeout 4 \
  --api-timeout 900 \
  --max-output-tokens 40000 \
  --gemini-thinking-level high
```

Each run writes a new timestamped directory under `runs/` containing:

```text
leaderboard.md
models.txt
PROBLEM.md
<model-tag>/run_01.py
<model-tag>/run_01/raw_response.txt
<model-tag>/run_01/results.json
<model-tag>/run_01/stdout/
<model-tag>/run_01/stderr/
```

You can also evaluate an existing solution:

```bash
./testbench.py evaluate sample_success_sol_1.py --timeout 4
```

By default, the evaluator runs each testcase file independently. `--timeout 4` means four seconds per testcase file. Use `--aggregate` only if you explicitly want all testcase files concatenated into one judge input.

## Problem

You are given $Q$ questions. The $i$-th question consists of $q_i$ and asks you to find the number of ways to write $q_i$ as the sum of three primes.

Order does not matter. For example, $2 + 3 + 5$ and $5 + 2 + 3$ count as the same way.

### Input Format

The first line contains $Q$.

Then follow $Q$ lines. The $i$th of these lines contains $q_i$.

### Constraints

- $1 \le Q \le 10^5$
- $0 \le q_i \le 10^5$

### Output Format

Output $Q$ lines. The $i$th line should contain the answer to the $i$th question.

### Sample Input 0

```text
3
5
10
15
```

### Sample Output 0

```text
0
1
3
```

### Explanation 0

1. $5$ is less than three times the smallest prime, $2$, so it cannot be written as the sum of three primes.
2. $10 = 2 + 3 + 5$. This is the only way to write $10$ as the sum of three primes.
3. $15$ can be written as the sum of three primes in the following three ways:
   - $15 = 2 + 2 + 11$
   - $15 = 3 + 5 + 7$
   - $15 = 5 + 5 + 5$
