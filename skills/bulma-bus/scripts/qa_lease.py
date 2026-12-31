#!/usr/bin/env python3
"""Coordinate the graph and direct QA executor through the existing JOBS lease."""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4


TEMPLATE = Path(__file__).resolve().parents[1] / "templates/JOBS.md"
JOB_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]*")
TERMINAL = {"done", "done_notes", "escalated", "handed_off", "blocked"}


class LeaseError(RuntimeError):
    pass


class LeaseLost(LeaseError):
    pass


def now():
    return datetime.now(timezone.utc)


def frontmatter(content):
    header, end, body = content.partition("\n---\n")
    if not header.startswith("---\n") or not end:
        raise LeaseError("The Bulma QA registry has invalid frontmatter.")
    return header, end, body


def field(content, name):
    header, _, _ = frontmatter(content)
    match = re.search(rf"(?m)^{name}:[ \t]*([^\n]*)$", header)
    return match[1].strip().strip("\"'") if match else ""


def set_fields(content, fields):
    header, end, body = frontmatter(content)
    for name, value in fields.items():
        line = f'{name}: "{value}"'
        header, count = re.subn(rf"(?m)^{name}:[^\n]*$", lambda _: line, header, count=1)
        if not count:
            header += "\n" + line
    return header + end + body


def atomic(path, text):
    temp = path.with_name(f".{path.name}.{uuid4().hex}")
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def lock(path, *, nonblocking=False):
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        except BlockingIOError:
            yield False
        else:
            yield True


class Slot:
    def __init__(self, root):
        self.bus = root / ".bulma-bus"
        self.jobs = self.bus / "JOBS.md"

    @contextmanager
    def transaction(self):
        self.bus.mkdir(mode=0o700, parents=True, exist_ok=True)
        with lock(self.bus / "qa-lease.lock"):
            yield

    def effect_lock(self):
        return lock(self.bus / "thread-qa.lock", nonblocking=True)

    def request_path(self, job):
        if not JOB_ID.fullmatch(job):
            raise LeaseError("Invalid Bulma QA job id.")
        return self.bus / "jobs" / job / "qa-request.md"

    def expired(self, content):
        try:
            stamp = datetime.fromisoformat(field(content, "qa_claimed_at").replace("Z", "+00:00"))
            minutes = int(field(content, "qa_lease_minutes") or "90")
            return now() - stamp > timedelta(minutes=minutes)
        except (ValueError, TypeError, OverflowError):
            return False

    def reclaim_reason(self, content, active):
        if not JOB_ID.fullmatch(active):
            return ""
        if not self.request_path(active).parent.is_dir():
            return "abandoned"
        # Legacy rows have no attempt id. A terminal row can belong to a
        # previous attempt of a tokenized claim, so it cannot fence that claim.
        if not field(content, "qa_attempt"):
            row = re.search(rf"(?m)^\|\s*{re.escape(active)}\s*\|[^|]*\|[^|]*\|\s*([^|]+)\|", content)
            if row and row[1].strip() in TERMINAL:
                return "abandoned"
        return "expired" if self.expired(content) else ""

    def queue(self, content):
        jobs = [job.strip() for job in field(content, "qa_waiting").split(",") if job.strip()]
        for job in jobs:
            self.request_path(job)
        return list(dict.fromkeys(jobs))

    def save(self, content, job, attempt, waiting):
        atomic(self.jobs, set_fields(content, {
            "qa_active": job, "qa_attempt": attempt,
            "qa_claimed_at": now().isoformat() if job else "",
            "qa_waiting": ", ".join(waiting),
        }))

    def claim(self, content, job, waiting):
        self.request_path(job).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        attempt = uuid4().hex
        self.save(content, job, attempt, waiting)
        return {"status": "claimed", "job_id": job, "attempt": attempt}

    def admit(self, job, request=None):
        """Graph requests join the FIFO. Direct reproductions never jump it."""
        path = self.request_path(job)
        with self.transaction():
            content = self.jobs.read_text() if self.jobs.exists() else TEMPLATE.read_text()
            active = field(content, "qa_active")
            waiting = self.queue(content)
            reason = self.reclaim_reason(content, active)
            with self.effect_lock() as idle:
                free = idle and (not active or bool(reason))
                if request is None:
                    if not free or waiting:
                        return {"status": "busy", "active": active}
                elif active == job and not reason:
                    return {"status": "busy", "active": active}
                else:
                    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    atomic(path, request)
                    if job not in waiting:
                        waiting.append(job)
                    if not free:
                        atomic(self.jobs, set_fields(content, {"qa_waiting": ", ".join(waiting)}))
                        return {"status": "queued", "position": waiting.index(job) + 1}

                next_job = waiting.pop(0) if waiting else job
                result = self.claim(content, next_job, waiting)
                if job in waiting:
                    result["position"] = waiting.index(job) + 1
                if reason:
                    result["reclaimed"] = {
                        "job_id": active, "attempt": field(content, "qa_attempt"), "reason": reason,
                    }
                    self.log_reclaim(active, reason)
                return result

    def log_reclaim(self, active, reason):
        stamp = now()
        detail = f"qa_active={active} reason={reason}"
        with (self.bus / "log.md").open("a") as stream:
            stream.write(f"{stamp.isoformat()} reclaim {detail}\n")
        with (self.bus / "RUN_LOG.tsv").open("a") as stream:
            stream.write(f"{stamp.isoformat()}\t{int(stamp.timestamp())}\tqa\tadmit\treclaim\t\t\t\t{detail}\n")

    def matches(self, content, job, attempt):
        return bool(attempt and field(content, "qa_attempt") == attempt
                    and field(content, "qa_active") == job
                    and self.request_path(job).parent.is_dir())

    def require_owner(self, job, attempt, *, in_flight=False):
        content = self.jobs.read_text() if self.jobs.exists() else TEMPLATE.read_text()
        if not self.matches(content, job, attempt) or (not in_flight and self.expired(content)):
            raise LeaseLost(f"QA stopped because its attempt no longer holds the slot for {job}.")
        return content

    def refresh(self, content):
        atomic(self.jobs, set_fields(content, {"qa_claimed_at": now().isoformat()}))

    def progress(self, job, attempt):
        with self.transaction():
            self.refresh(self.require_owner(job, attempt))

    @contextmanager
    def effect(self, job, attempt, *, progress=False):
        # Keep admission and queue edits responsive while a browser command
        # runs. The effect lock prevents a takeover until that command exits.
        with ExitStack() as effect:
            with self.transaction():
                self.require_owner(job, attempt)
                if not effect.enter_context(self.effect_lock()):
                    raise LeaseError("Another guarded QA command is still running.")
            yield
            if progress:
                with self.transaction():
                    # The in-flight effect prevented takeover, even if its
                    # completion landed after the old timestamp expired.
                    self.refresh(self.require_owner(job, attempt, in_flight=True))

    def release(self, job, attempt, *, dequeue=False):
        with self.transaction():
            if not self.jobs.exists():
                return {"status": "not_owner"}
            content = self.jobs.read_text()
            if not self.matches(content, job, attempt) or self.expired(content):
                return {"status": "not_owner"}
            with self.effect_lock() as idle:
                if not idle:
                    raise LeaseError("Finish the guarded QA command before releasing the slot.")
                waiting = self.queue(content)
                if dequeue and waiting:
                    return self.claim(content, waiting.pop(0), waiting)
                self.save(content, "", "", waiting)
                return {"status": "released"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="the existing BULMA_ROOT")
    commands = parser.add_subparsers(dest="action", required=True)
    admit = commands.add_parser("admit")
    admit.add_argument("job")
    admit.add_argument("--request", type=Path, required=True)
    for action in ("check", "progress", "release", "run"):
        command = commands.add_parser(action)
        if action == "run":
            command.add_argument("--progress", action="store_true")
        if action == "release":
            command.add_argument("--dequeue", action="store_true")
        command.add_argument("job")
        command.add_argument("attempt")
        if action == "run":
            command.add_argument("argv", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    slot = Slot(args.root)
    try:
        if args.action == "admit":
            print(json.dumps(slot.admit(args.job, args.request.read_text())))
        elif args.action == "check":
            with slot.transaction():
                slot.require_owner(args.job, args.attempt)
        elif args.action == "progress":
            slot.progress(args.job, args.attempt)
        elif args.action == "release":
            print(json.dumps(slot.release(args.job, args.attempt, dequeue=args.dequeue)))
        else:
            if not args.argv:
                parser.error("run requires a command after --")
            # Only a successful command can count as a completed milestone.
            with slot.effect(args.job, args.attempt, progress=args.progress):
                subprocess.run(args.argv, check=True)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode >= 0 else 128 - exc.returncode
    except LeaseLost as exc:
        print(exc, file=sys.stderr)
        return 75
    except (LeaseError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
