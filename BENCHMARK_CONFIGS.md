# Benchmark Configs

## Judge

Default harness behavior is per testcase file.

```bash
./testbench.py run --timeout 4
```

- `--timeout 4` means 4 seconds per testcase file.
- `--aggregate` is an explicit alternate mode and is not the default.

## Gemini 3.1 Pro Preview

Stable run config found on 2026-05-19:

```bash
./testbench.py run \
  --models /tmp/gemini31_high_40k.txt \
  --repeats 5 \
  --timeout 4 \
  --api-timeout 900 \
  --max-output-tokens 40000 \
  --gemini-thinking-level high
```

Model list:

```text
gemini:gemini-3.1-pro-preview
```

Result from `runs/20260519_083531`: 3 accepts out of 5.

Earlier `--max-output-tokens 20000` high-thinking runs produced truncated code in several attempts. Raising to `40000` fixed the truncation observed in that batch.

## OpenAI GPT-5.5 Pro

The harness uses OpenAI's Responses API. For this endpoint, the output cap parameter is `max_output_tokens`, not Chat Completions' `max_completion_tokens`.

Candidate config to test:

```bash
./testbench.py run \
  --models /tmp/gpt55pro.txt \
  --repeats 1 \
  --timeout 4 \
  --api-timeout 900 \
  --max-output-tokens 40000 \
  --reasoning-effort xhigh
```

Model list:

```text
openai:gpt-5.5-pro
```

Result from `runs/20260519_090013`: harness error. The synchronous Responses API request hit the 900 second read timeout before returning output text.

Working config found on 2026-05-19:

```bash
./testbench.py run \
  --models /tmp/gpt55pro.txt \
  --repeats 1 \
  --timeout 4 \
  --api-timeout 900 \
  --max-output-tokens 40000 \
  --reasoning-effort high
```

Result from `runs/20260519_092205`: accepted, 22/22.
