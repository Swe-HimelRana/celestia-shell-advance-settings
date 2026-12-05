from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


CRON_MARK_BEGIN = "# --- himel-settings managed begin ---"
CRON_MARK_END = "# --- himel-settings managed end ---"

# Cron schedule atoms: *, numbers, ranges, steps, lists (no leading '#')
_ATOM = r"(?:\*(?:/\d+)?|\d+(?:-\d+)?(?:/\d+)?(?:,\d+(?:-\d+)?(?:/\d+)?)*)"
_CRON_RE = re.compile(
    rf"^(?P<m>{_ATOM})\s+(?P<h>{_ATOM})\s+(?P<dom>{_ATOM})\s+"
    rf"(?P<mon>{_ATOM})\s+(?P<dow>{_ATOM})\s+(?P<cmd>.+)$"
)

PRESETS: list[tuple[str, str, str, str, str, str]] = [
    # label, minute, hour, dom, mon, dow
    ("Every minute", "*", "*", "*", "*", "*"),
    ("Every 5 minutes", "*/5", "*", "*", "*", "*"),
    ("Every 15 minutes", "*/15", "*", "*", "*", "*"),
    ("Every hour", "0", "*", "*", "*", "*"),
    ("Every day at 09:00", "0", "9", "*", "*", "*"),
    ("Weekdays at 09:00", "0", "9", "*", "*", "1-5"),
    ("Every Sunday at 03:00", "0", "3", "*", "*", "0"),
    ("Custom…", "", "", "", "", ""),
]


@dataclass
class CronJob:
    minute: str
    hour: str
    dom: str
    month: str
    dow: str
    command: str
    enabled: bool = True
    comment: str = ""

    @property
    def schedule(self) -> str:
        return f"{self.minute} {self.hour} {self.dom} {self.month} {self.dow}"

    @property
    def summary(self) -> str:
        human = describe_schedule(self.minute, self.hour, self.dom, self.month, self.dow)
        state = "On" if self.enabled else "Off"
        return f"{human} · {state}"

    def line(self) -> str:
        body = f"{self.schedule} {self.command}".rstrip()
        if self.enabled:
            return body
        return f"# {body}"


def crontab_available() -> bool:
    return shutil.which("crontab") is not None


def cron_daemon_active() -> bool:
    for unit in ("cronie.service", "cron.service", "crond.service"):
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", unit],
                check=False,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            return False
        if proc.stdout.strip() == "active":
            return True
    return False


def install_hint() -> str:
    return "Install cronie: sudo pacman -S cronie && sudo systemctl enable --now cronie"


def _run(cmd: list[str], input_text: str | None = None) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            input=input_text,
        )
    except FileNotFoundError as exc:
        return False, str(exc)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    # crontab -l returns 1 when empty
    if proc.returncode != 0 and "no crontab" in (err + out).lower():
        return True, ""
    if proc.returncode != 0:
        return False, err or out or f"exit {proc.returncode}"
    return True, out


def read_crontab_raw() -> tuple[bool, str]:
    if not crontab_available():
        return False, "crontab not found — install cronie"
    return _run(["crontab", "-l"])


def write_crontab_raw(text: str) -> tuple[bool, str]:
    if not crontab_available():
        return False, "crontab not found — install cronie"
    # Ensure trailing newline (crontab requires it)
    payload = text if text.endswith("\n") else text + "\n"
    if payload.strip() == "":
        ok, msg = _run(["crontab", "-r"])
        # -r fails if no crontab exists
        if not ok and "no crontab" in msg.lower():
            return True, "Cleared"
        return ok, msg or "Cleared"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, suffix=".cron") as fh:
        fh.write(payload)
        path = fh.name
    try:
        ok, msg = _run(["crontab", path])
        return ok, msg or "Saved"
    finally:
        Path(path).unlink(missing_ok=True)


def parse_crontab(text: str) -> tuple[list[str], list[CronJob], list[str]]:
    """Split into (header_lines, jobs, footer_lines).

    Jobs are cron lines (optionally commented). Header/footer keep env vars & comments.
    """
    header: list[str] = []
    footer: list[str] = []
    jobs: list[CronJob] = []
    if not text.strip():
        return header, jobs, footer

    lines = text.splitlines()
    # Collect consecutive job-like lines in the middle; keep leading env/comments as header
    seen_job = False
    pending_comment = ""
    buffer_after: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if seen_job:
                buffer_after.append(line)
            else:
                header.append(line)
            continue

        # Env assignments stay in header/footer
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", stripped) and not stripped.startswith("#"):
            if not seen_job:
                header.append(line)
            else:
                buffer_after.append(line)
            continue

        # Skip our managed markers always
        if CRON_MARK_BEGIN in stripped or CRON_MARK_END in stripped:
            continue

        enabled = True
        candidate = stripped
        if stripped.startswith("#"):
            # Disabled job: "# <schedule> <cmd>" — otherwise a normal comment
            rest = stripped.lstrip("#").strip()
            if _CRON_RE.match(rest):
                enabled = False
                candidate = rest
            else:
                if not seen_job:
                    # Hold as potential job label; don't pollute header.
                    pending_comment = rest
                else:
                    buffer_after.append(line)
                continue

        match = _CRON_RE.match(candidate)
        if match is None:
            if not seen_job:
                header.append(line)
            else:
                buffer_after.append(line)
            continue

        # It's a job (active or disabled with leading #)
        if buffer_after:
            comments = [b.strip().lstrip("#").strip() for b in buffer_after if b.strip().startswith("#")]
            others = [b for b in buffer_after if b.strip() and not b.strip().startswith("#")]
            if others:
                footer.extend(buffer_after)
                pending_comment = ""
            elif comments:
                pending_comment = comments[-1]
            buffer_after = []

        cmd = match.group("cmd").strip()
        jobs.append(
            CronJob(
                minute=match.group("m"),
                hour=match.group("h"),
                dom=match.group("dom"),
                month=match.group("mon"),
                dow=match.group("dow"),
                command=cmd,
                enabled=enabled,
                comment=pending_comment,
            )
        )
        pending_comment = ""
        seen_job = True

    footer.extend(buffer_after)
    return header, jobs, footer


def jobs_to_crontab(header: list[str], jobs: list[CronJob], footer: list[str]) -> str:
    parts: list[str] = []
    # Keep header but drop our old managed markers if present
    for line in header:
        if CRON_MARK_BEGIN in line or CRON_MARK_END in line:
            continue
        parts.append(line)

    if jobs:
        if parts and parts[-1].strip() != "":
            parts.append("")
        parts.append(CRON_MARK_BEGIN)
        for job in jobs:
            if job.comment:
                parts.append(f"# {job.comment}")
            parts.append(job.line())
        parts.append(CRON_MARK_END)

    for line in footer:
        if CRON_MARK_BEGIN in line or CRON_MARK_END in line:
            continue
        parts.append(line)

    text = "\n".join(parts).rstrip() + "\n"
    return text


def list_jobs() -> tuple[bool, list[CronJob], str]:
    ok, raw = read_crontab_raw()
    if not ok:
        return False, [], raw
    _header, jobs, _footer = parse_crontab(raw)
    return True, jobs, ""


def save_jobs(jobs: list[CronJob]) -> tuple[bool, str]:
    ok, raw = read_crontab_raw()
    if not ok and "not found" in raw:
        return False, raw
    header, _old, footer = parse_crontab(raw if ok else "")
    # Keep env assignments / unknown directives; drop orphan comments (job labels live with jobs).
    def _keep_meta(line: str) -> bool:
        s = line.strip()
        if not s:
            return True
        if CRON_MARK_BEGIN in s or CRON_MARK_END in s:
            return False
        if s.startswith("#"):
            return False
        if _CRON_RE.match(s):
            return False
        return True

    header = [l for l in header if _keep_meta(l)]
    footer = [l for l in footer if _keep_meta(l)]
    text = jobs_to_crontab(header, jobs, footer)
    return write_crontab_raw(text)


def describe_schedule(minute: str, hour: str, dom: str, month: str, dow: str) -> str:
    for label, m, h, d, mon, dw in PRESETS:
        if label.startswith("Custom"):
            continue
        if (minute, hour, dom, month, dow) == (m, h, d, mon, dw):
            return label

    if minute.startswith("*/") and hour == "*" and dom == "*" and month == "*" and dow == "*":
        return f"Every {minute[2:]} minutes"
    if minute == "0" and hour == "*" and dom == "*" and month == "*" and dow == "*":
        return "Every hour"
    if dom == "*" and month == "*" and dow == "*" and minute.isdigit() and hour.isdigit():
        return f"Daily at {int(hour):02d}:{int(minute):02d}"
    if dom == "*" and month == "*" and dow == "1-5" and minute.isdigit() and hour.isdigit():
        return f"Weekdays at {int(hour):02d}:{int(minute):02d}"
    return f"{minute} {hour} {dom} {month} {dow}"


def validate_fields(minute: str, hour: str, dom: str, month: str, dow: str, command: str) -> str | None:
    if not command.strip():
        return "Command is required"
    for name, value in (
        ("minute", minute),
        ("hour", hour),
        ("day", dom),
        ("month", month),
        ("weekday", dow),
    ):
        if not value.strip() or any(ch.isspace() for ch in value.strip()):
            return f"Invalid {name} field"
    return None
