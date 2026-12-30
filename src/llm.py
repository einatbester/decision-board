"""One small door to the model: the local Claude Code program (`claude -p`), used under your own login.

The answer must fit a Pydantic model (structured output). A call that hangs or returns broken JSON is asked again,
a wrong but valid answer never is: otherwise the test results would look better than they are.
"""
import json
import shutil
import subprocess
import tempfile

TIMEOUT = 60  # seconds; a normal call takes about 10
TRIES = 3
JSON_ONLY = """
Return ONLY valid JSON that matches this JSON Schema. No markdown fences, no text before or after the JSON.
JSON SCHEMA:
{schema}
"""


def claude_caller(model: str, output_model):
    """Return call(prompt) -> validated answer. Runs in an empty folder with all tools switched off."""
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("`claude` not found. Install Claude Code and log in, or use --recheck (no AI needed).")
    cmd = [exe, "-p", "--model", model, "--tools", "", "--disable-slash-commands", "--no-session-persistence",
           "--system-prompt", "You are a JSON-only API. You output a single valid JSON object and nothing else."]
    schema = json.dumps(output_model.model_json_schema(), indent=1)

    def once(prompt: str):
        with tempfile.TemporaryDirectory() as empty:
            res = subprocess.run(cmd, input=prompt + JSON_ONLY.format(schema=schema), capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=TIMEOUT, cwd=empty)
        out = (res.stdout or "").strip()
        if res.returncode:
            raise RuntimeError(f"claude exit {res.returncode}: {(res.stderr or out)[-300:]}")
        return output_model.model_validate_json(out[out.find("{"): out.rfind("}") + 1])

    def call(prompt: str):
        for n in range(1, TRIES + 1):
            try:
                return once(prompt)
            except (subprocess.TimeoutExpired, ValueError) as e:  # pydantic's ValidationError is a ValueError
                print(f"    try {n} failed: {type(e).__name__}", flush=True)
                if n == TRIES:
                    raise
    return call
