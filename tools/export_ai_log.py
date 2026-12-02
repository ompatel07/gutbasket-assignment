"""Exports Claude Code sessions for this project to ai-logs/ as readable, redacted Markdown.

    python tools/export_ai_log.py

Kept: every user message, every assistant message, every tool call and its output.
Removed: emails, API keys and tokens, the Windows user name, attached PDFs (not ours to publish),
hidden model reasoning and harness metadata. Long tool outputs are cut, and say so.
"""
import getpass
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SESSIONS = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT)).replace("E--", "e--", 1)
LIMIT = 6000

REDACTIONS = [
    (re.compile(r"\b(gsk|gh[opsu]|sk|AIza|vck|sm_live)[_-][A-Za-z0-9_\-*]{16,}"), "[redacted key]"),
    (re.compile(r"(?i)(api_key\s*[=:]\s*[\"']?)[A-Za-z0-9._\-]{20,}"), r"\1[redacted key]"),
    (re.compile(r"[\w.+-]+@(?!users\.noreply\.github\.com|anthropic\.com|pytest)[\w-]+\.[A-Za-z]{2,}"), "[redacted email]"),
    (re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+" + re.escape(getpass.getuser()), re.I), "~"),
    (re.compile(re.escape(getpass.getuser()), re.I), "user"),
    (re.compile(r"<system-reminder.*?</system-reminder[^>]*>", re.S), ""),
    (re.compile(r"[^\s/\\]*(resume|cv)[^\s/\\]*\.(pdf|docx?)", re.I), "[personal file]"),
    (re.compile(r"(key\.label\s*[=:]\s*)\S+"), r"\1[redacted]"),  # provider account names in usage output
]


def env_values():
    """The exact values in .env, so a key in a format we do not know is removed too."""
    path = ROOT / ".env"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    values = [line.partition("=")[2].strip() for line in lines if line.strip() and not line.startswith("#")]
    return [v for v in values if len(v) >= 16]


def private_words():
    """Extra words to remove, one per line in .redact (git-ignored, so the words never reach the repo)."""
    path = ROOT / ".redact"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [w.strip() for w in lines if len(w.strip()) >= 4 and not w.startswith("#")]


def clean(text):
    for value in env_values():
        text = text.replace(value, "[redacted key]")
    for word in private_words():
        text = re.sub(re.escape(word), "[redacted]", text, flags=re.I)
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text.strip()


def cut(text):
    return text if len(text) <= LIMIT else text[:LIMIT] + f"\n... [cut, {len(text) - LIMIT} more characters]"


def fence(text):
    return f"````\n{cut(clean(text))}\n````"


def as_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", f"[{b.get('type')}]") for b in content or [] if isinstance(b, dict))


def export(path):
    out, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("type") not in ("user", "assistant") or event.get("uuid") in seen:
            continue
        seen.add(event.get("uuid"))
        content = event["message"]["content"]
        for block in [{"type": "text", "text": content}] if isinstance(content, str) else content:
            kind = block["type"]
            if kind == "text" and clean(block["text"]):
                out.append(f"## {'User' if event['type'] == 'user' else 'Claude'}\n\n{clean(block['text'])}")
            elif kind == "document":
                out.append("_[attached PDF, not published]_")
            elif kind == "tool_use":
                out.append(f"**Tool call: {block['name']}**\n\n" + fence(json.dumps(block["input"], indent=1, ensure_ascii=False).replace("\\n", "\n")))
            elif kind == "tool_result":
                out.append("**Tool output**\n\n" + fence(as_text(block.get("content"))))
    return "\n\n".join(out)


def main():
    (ROOT / "ai-logs").mkdir(exist_ok=True)
    sessions = sorted(SESSIONS.glob("*.jsonl"))
    if not sessions:
        raise SystemExit(f"no sessions found in {SESSIONS}")
    for path in sessions:
        target = ROOT / "ai-logs" / f"claude-code-{path.stem[:8]}.md"
        target.write_text(f"# Claude Code session {path.stem[:8]} (redacted export)\n\n{export(path)}\n", encoding="utf-8", newline="\n")
        print(target.relative_to(ROOT), f"{target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
