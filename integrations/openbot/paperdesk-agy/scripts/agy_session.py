"""Run one prompt in a fresh Antigravity CLI session and verify the local session is removed."""
import json
import os
import re
import subprocess
import time

# The agy model is the user's choice. Set PDAGY_MODEL to any model your agy account offers.
MODEL = os.environ.get("PDAGY_MODEL", "gemini-4-neon-high")
AGY = os.environ.get("PDAGY_AGY", "agy")
UUID_RE = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


class AgyError(RuntimeError):
    pass


def clean_session(conversation_id):
    command = [AGY, "conversations", "clean"]
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        subprocess.run([*command, "--yes", conversation_id], capture_output=True, timeout=20)
        probe = subprocess.run([*command, "--dry-run", conversation_id], capture_output=True, timeout=20)
        message = f'conversation "{conversation_id}" not found'.encode()
        if probe.returncode != 0 and message in probe.stdout + probe.stderr:
            return
    raise AgyError(f"Could not verify removal of local session {conversation_id}.")


def build_settings(allow, extra_deny=()):
    """Session-only settings: nothing outside the workspace runs unless listed in `allow`."""
    deny = ["read_url(*)", "execute_url(*)", "download_url(*)", "unsandboxed(*)", "mcp(*)", *extra_deny]
    return {
        "toolPermission": "request-review",
        "allowNonWorkspaceAccess": False,
        "permissions": {"allow": list(allow), "deny": deny},
    }


def run(prompt, cwd, settings, timeout, env=None, log_path=None):
    """Return (response_text, cleanup_ok). Raises AgyError on failure; cleanup always attempted."""
    message = json.dumps({"event": "user", "message": {"content": prompt}})
    command = [
        AGY, "--model", MODEL, "--mode", "accept-edits", "--disable-slash-commands",
        "--settings", json.dumps(settings), "--input-format", "stream-json", "--output-format", "stream-json",
    ]
    try:
        call = subprocess.run(command, input=(message + "\n").encode(), capture_output=True,
                              cwd=cwd, timeout=timeout, env=env)
        output, errors, exit_code = call.stdout, call.stderr, call.returncode
    except subprocess.TimeoutExpired as error:
        output, errors, exit_code = error.stdout or b"", error.stderr or b"", None

    if log_path:
        with open(log_path, "wb") as handle:
            handle.write(output + b"\n--- stderr ---\n" + errors)

    conversation_id = None
    result = None
    try:
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                continue
            if event.get("event") == "init" and UUID_RE.fullmatch(event.get("conversation_id", "")):
                conversation_id = event["conversation_id"]
            if event.get("event") == "result":
                result = event.get("result")
        if not conversation_id:
            raise AgyError("agy did not report a session ID; local cleanup could not be confirmed.")
        if exit_code is None:
            raise AgyError(f"agy timed out after {timeout}s.")
        if exit_code or not result or result.get("status") != "SUCCESS":
            raise AgyError(f"agy run failed (exit {exit_code}): {errors.decode('utf-8', 'replace')[-600:]}")
        if result.get("conversation_id") != conversation_id:
            raise AgyError("agy result did not match this run's session.")
        return result.get("response", ""), errors.decode("utf-8", "replace")
    finally:
        if conversation_id:
            clean_session(conversation_id)
