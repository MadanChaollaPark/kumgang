#!/usr/bin/env python3
"""Kumgang loop driver: Kiro Opus 5.5 orchestrates and Codex Sol 6.2 (high effort) builds and reviews.
Driver owns LOOP_LOG.md, runs tests itself, commits+pushes after every round."""
from pathlib import Path
import subprocess, time, os, re, datetime, zoneinfo, pathlib
KST = zoneinfo.ZoneInfo("Asia/Seoul")
ROOT = "/workspace/kumgang"; R = pathlib.Path(ROOT); LOGS = R/"STATE/logs"; LOGS.mkdir(parents=True, exist_ok=True)
deadline_override = os.environ.get("LOOP_DEADLINE")
DEADLINE = datetime.datetime.fromisoformat(
    deadline_override or "2026-11-24T03:50:17+09:00"
).astimezone(KST)
START = DEADLINE - datetime.timedelta(hours=48)
STOP_NEW = DEADLINE  # check only at top of loop; finish the in-flight round, then exit
PACKAGE_MODE = DEADLINE - datetime.timedelta(minutes=60)
KIRO = ['kiro-cli','chat','--model','claude-opus-5.5','--no-interactive','--trust-workspace','--trust-tools=fs_read,grep,glob,execute_bash']
CODEX = ['codex','exec','-m','gpt-6.2-sol','-c','model_reasoning_effort="high"','-c','features.fast_mode=false','-c','features.ultrafast_mode=false','-s','workspace-write','-C',ROOT,'-']
WORKFLOW_MAP = "/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md"
ansi = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
def now(): return datetime.datetime.now(KST)
def ts(): return now().strftime("%Y-%m-%d %H:%M:%S KST")
def log(msg):
    with open(R/"LOOP_LOG.md","a") as f: f.write(f"- `{ts()}` {msg}\n")
    print(ts(), msg, flush=True)
def sh(cmd, timeout=600):
    p = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr
def run(role, argv, prompt, tag, timeout, stdin=False):
    for a in range(1, 4):
        t0 = time.time(); lp = LOGS/f"{tag}_{role}_try{a}.log"
        log(f"START {tag} {role} try {a}")
        try:
            if stdin: p = subprocess.run(argv, input=prompt, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
            else: p = subprocess.run(argv+[prompt], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
            out = ansi.sub('', p.stdout + "\n---STDERR---\n" + p.stderr); lp.write_text(out)
            log(f"END {tag} {role} rc={p.returncode} {int(time.time()-t0)}s log={lp.relative_to(R)}")
            if p.returncode == 0: return out
            if re.search(r'credit|quota|rate limit|insufficient|usage limit', out, re.I): log(f"WARN possible quota problem for {role}")
        except subprocess.TimeoutExpired as e:
            o = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or ''); lp.write_text(ansi.sub('', o))
            log(f"TIMEOUT {tag} {role} after {timeout}s (work may be partial; reviewer will check)"); return None if role == "reviewer" else o
        time.sleep(30)
    log(f"FAIL {tag} {role} after 3 tries"); return None
def between(s, a, b):
    m = re.findall(re.escape(a)+r"(.*?)"+re.escape(b), s or "", re.S); return m[-1].strip() if m else None
ROUND_TESTS = {
    "unit_api": ["nice", "-n", "5", "bash", "prototype/run_tests.sh"],
    "walkthrough": ["bash", "walkthroughs/run.sh"],
}
PROJECT = Path(ROOT)
REVIEW_FILE = PROJECT / "STATE/REVIEW.md"
DONE_FILE = PROJECT / "STATE/ALL_DONE"
MATRIX_FILE = PROJECT / "PARITY_MATRIX.md"
DONE_HEADER = "Verified by the parity gate"


def round_tests(tag):
    """Run both suites locally and keep their exit status separate from the review."""
    outcomes = []
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    for suite, command in ROUND_TESTS.items():
        path = PROJECT / "STATE/logs" / f"{tag}_{suite}_tests.txt"
        try:
            with path.open("w") as output:
                output.write(f"$ {' '.join(command)}\n")
                output.flush()
                result = subprocess.run(
                    ["timeout", "-k", "5s", "1500s", *command],
                    cwd=PROJECT, env=env, stdin=subprocess.DEVNULL,
                    stdout=output, stderr=subprocess.STDOUT,
                )
                exit_code = result.returncode
                output.write(f"\nEXIT={exit_code}\n")
        except OSError as exc:
            exit_code = 1
            path.write_text(f"{exc}\nEXIT={exit_code}\n")
        outcomes.append((exit_code, f"{suite} exit={exit_code} ({path.relative_to(PROJECT)})"))
    summary = "; ".join(detail for _, detail in outcomes)
    log(f"{tag} driver tests: {summary}")
    return all(code == 0 for code, _ in outcomes), summary


def matrix_blocker():
    map_file = Path(WORKFLOW_MAP)
    if not map_file.is_file() or not map_file.stat().st_size:
        return "workflow map unavailable"
    if not MATRIX_FILE.is_file():
        return "PARITY_MATRIX.md missing"
    rows = re.findall(
        r"^\|[ \t]*(K\d+)\.?[ \t]+[^|\n]*\|([^|\n]+)\|([^|\n]+)\|([^|\n]+)\|",
        MATRIX_FILE.read_text(), re.MULTILINE,
    )
    mapped = set(re.findall(r"^###\s+(K\d+)\.", map_file.read_text(), re.MULTILINE))
    if not mapped or len(rows) != len(mapped) or {row[0] for row in rows} != mapped:
        return "matrix workflow IDs differ from the workflow map"
    for _, status, test, screenshot in rows:
        links = re.findall(r"\]\((walkthroughs/[^()]+\.(?:png|jpe?g|webp))\)", screenshot, re.IGNORECASE)
        if (status.strip() != "VERIFIED" or test.strip().lower() in {"", "-", "pending", "todo"}
                or not links or not all((PROJECT / link).is_file() for link in links)):
            return "matrix has workflows without verified evidence"
    return None


def review_grade(reviewed, before, tests_ok):
    if not tests_ok:
        return "FAIL", "driver's test gate failed"
    if not reviewed or not REVIEW_FILE.is_file() or REVIEW_FILE.stat().st_mtime_ns == before:
        return "FAIL", "no fresh successful review"
    report = REVIEW_FILE.read_text()
    grades = re.findall(r"^## Verdict: (PASS|PARTIAL|FAIL)\s*$", report, re.MULTILINE)
    checks = re.findall(r"^## Tests: (PASS|FAIL)\s*$", report, re.MULTILINE)
    regressions = re.findall(r"^## Regressions: (NONE|FOUND)\s*$", report, re.MULTILINE)
    if checks != ["PASS"]:
        return "FAIL", "review test checks failed or are missing"
    if regressions != ["NONE"]:
        return "FAIL", "review found regressions or omitted the regression check"
    if len(grades) != 1:
        return "FAIL", "missing or ambiguous reviewer verdict"
    verdict = grades[0]
    if verdict == "PASS" and (blocker := matrix_blocker()):
        return "PARTIAL", blocker
    return verdict, "review accepted"


def commit_push(version, message):
    git_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}

    def git(*args, input_data=None):
        return subprocess.run(
            ["git", *args], cwd=ROOT, env=git_env, input=input_data,
            capture_output=True, timeout=300,
        )

    def checked(*args):
        result = git(*args)
        result.check_returncode()
        return result.stdout

    try:
        if checked("symbolic-ref", "--short", "HEAD").strip() != b"main":
            log("Publish stopped: expected to be on main")
            return False
        tag_ref = f"refs/tags/{version}"
        if git("show-ref", "--verify", "--quiet", tag_ref).returncode == 0:
            log(f"Publish stopped: {version} already exists")
            return False
        checked("add", "-A")
        staged = checked("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z")
        if staged:
            ignored = git("check-ignore", "--no-index", "--stdin", "-z", input_data=staged)
            if ignored.returncode == 0:
                log("Publish stopped: the index contains ignored paths")
                return False
            if ignored.returncode != 1:
                ignored.check_returncode()
        checked("commit", "--allow-empty", "-m", message)
        checked("tag", version)
    except subprocess.CalledProcessError as exc:
        log(f"git {exc.cmd[1]} rc={exc.returncode} {exc.stderr.decode(errors='replace').strip()[-400:]}")
        return False
    except subprocess.TimeoutExpired as exc:
        log(f"git {exc.cmd[1]} timed out")
        return False

    for attempt in range(1, 4):
        try:
            result = git("push", "--atomic", "origin", "main", "--tags")
            detail = result.stderr.decode(errors="replace").strip()[-400:]
            log(f"push rc={result.returncode} {version} (try {attempt}) {detail}")
            if result.returncode == 0:
                return True
        except subprocess.TimeoutExpired:
            log(f"push timeout {version} (try {attempt})")
        if attempt < 3:
            time.sleep(30)
    return False

COMMON = ("Read /workspace/kumgang/GOAL.md first (the shared brief) and sources/INDEX.md. You work ONLY in /workspace/kumgang. "
          f"Read {WORKFLOW_MAP} and its sibling PUBLIC_SOURCES_KUMGANG.md when present as a shared, read-only reference. "
          "Leave git commits, tags, and pushes to the driver. No external sign-ins, submissions, or messages. ")
WRITE_NOTE = ("You can only write files via execute_bash (e.g. `cat > STATE/PLAN.md <<'EOF' ... EOF`). ")
REVIEW_PROMPT = (
    "Use the installed t3code review skill if available locally; report its availability. If absent, apply this independent review procedure. "
    "Read the Definition of Done in GOAL.md, the current workflow map, the public source notes, PARITY_MATRIX.md, the plan, and the prior review if present. "
    "Check the diff and surrounding code for regressions, correctness, authorization, data integrity, security and clean-room compliance. "
    "Check every map workflow ID against the matrix. Check all required variants and manual/copy-paste automations. "
    "For each VERIFIED row, confirm the test exercises the real workflow and open its original fictional-data walkthrough screenshot linked under walkthroughs/. "
    "Give a grade per Definition of Done item with evidence, and update the matrix/checklist with verified results or concrete gaps. "
    "Run the relevant tests independently and record commands, exit codes and results. If browser execution is sandbox-blocked, use the fresh driver walkthrough log and state who ran it. "
    "Any regression or failed test found this round forces FAIL, including driver failures, timeouts and skips from the driver. "
    "Keep the worktree under review intact; record fixes for the next plan. "
    "In STATE/REVIEW.md use exactly one line '## Verdict: PASS', '## Verdict: PARTIAL', or '## Verdict: FAIL', and exactly one line each for tests ('## Tests: PASS' or '## Tests: FAIL') and regressions ('## Regressions: NONE' or '## Regressions: FOUND'). "
    "Tests: PASS means every required suite ran successfully with no failed checks. A regression still forces Verdict: FAIL. "
    "PASS requires the entire Definition of Done and all remaining GOAL deliverables to be verified in this round, including the package. "
    "Use PARTIAL for clean test runs with unmet requirements or unavailable workflow evidence. "
    "List findings in severity order with file/line, impact and reproduction or evidence. End the written review with prioritized unmet items, "
    "citing matrix workflow IDs or Definition of Done requirements and naming the tests or evidence needed next. Leave STATE/ALL_DONE to the driver. "
)
PLAN_PARITY = (
    "Read the Definition of Done and reconcile PARITY_MATRIX.md against the current workflow map and local public-source notes. "
    "Start the next plan from the last STATE/REVIEW.md findings, the driver gate verdict and test logs, and the open matrix/production items. "
    "Fix regressions and failing tests first, then select the highest-impact unmet requirements. "
    "Name each selected workflow ID or Definition of Done requirement, its open steps, the exact acceptance commands, and the screenshot/evidence to capture. "
    "Keep remaining items in the checklist with evidence and gaps. Leave STATE/ALL_DONE to the driver. "
)
log(f"DRIVER STARTED pid={os.getpid()}. start={START.strftime('%Y-%m-%d %H:%M:%S')} deadline/STOP_NEW={DEADLINE.strftime('%Y-%m-%d %H:%M:%S')} KST (48h; finish current round then exit; no new round after STOP_NEW). PACKAGE_MODE from {PACKAGE_MODE.strftime('%Y-%m-%d %H:%M:%S')} KST. "
    f"Orchestrator: {' '.join(KIRO)}. Builder+Reviewer: {' '.join(CODEX)} (standard tier; Fast/priority disabled).")
i = int(os.environ.get("START_ITER", "0")); fails = 0
resume_build = os.environ.get("RESUME_BUILD") == "1"
resume_review = os.environ.get("RESUME_REVIEW") == "1"
while (round_start := now()) < STOP_NEW or resume_build or resume_review:
    if i > 0 and not (resume_build or resume_review) and DONE_FILE.is_file() and DONE_FILE.read_text().startswith(DONE_HEADER) and not matrix_blocker():
        log("Definition of Done already verified. Ending loop."); break
    round_note = f"Next-round cutoff is {STOP_NEW:%Y-%m-%d %H:%M:%S} KST. Finish this round even if the cutoff passes. "
    if round_start >= PACKAGE_MODE:
        round_note += "PACKAGE MODE: prioritise completing missing deliverables, verifying, and producing kumgang-deliverables.zip. No new scope. "
    plan_ready = False
    if resume_review:
        tag = f"iter{i:02d}"
        log(f"RESUME: round {i}, starting review from existing build artifacts")
        resume_review = False
    elif resume_build:
        plan_ready = True
        tag = f"iter{i:02d}"
        log(f"RESUME: round {i}, starting build from existing STATE/PLAN.md and workspace changes")
        resume_build = False
    else:
        i += 1; tag = f"iter{i:02d}"; log(f"=== ROUND {i} === {round_note}")
        sh("/workspace/venv/bin/python work/make_index.py")  # refresh sources/INDEX.md (background crawls may still be adding files)
        plan = (COMMON + WRITE_NOTE + f"ROLE: ORCHESTRATOR. {round_note}Round {i}. " + PLAN_PARITY +
            "Inspect the current state (file tree, STATE/CHECKLIST.md, last STATE/REVIEW.md and STATE/BUILD_REPORT.md, tail of LOOP_LOG.md, background jobs: work/media.log, work/archive.log). "
            "Create/update STATE/CHECKLIST.md (every deliverable and sub-requirement from GOAL.md with status TODO / IN-PROGRESS / VERIFIED + evidence). "
            "Then write STATE/PLAN.md: a concrete, ordered work package for the BUILDER (a different model that can run shell, view images, write code) for roughly the next 45-70 minutes, with exact acceptance criteria and commands. "
            "Leave implementation to the builder. Also print the plan between <<<PLAN and PLAN>>>. Keep your final reply short.")
        plan_path = PROJECT / "STATE/PLAN.md"
        prior_plan = plan_path.stat().st_mtime_ns if plan_path.is_file() else None
        o = run("orchestrator", KIRO, plan, tag+"_plan", 2400)
        plan_ready = o is not None and plan_path.is_file() and plan_path.stat().st_mtime_ns != prior_plan
        if not plan_ready and o is not None and (fallback_plan := between(o, "<<<PLAN", "PLAN>>>")):
            plan_path.write_text(fallback_plan)
            log("driver wrote STATE/PLAN.md from orchestrator output")
            plan_ready = True
        if not plan_ready:
            log(f"{tag} no fresh plan; proceeding to review existing artifacts")
            fails += 1
    build = (COMMON + f"ROLE: BUILDER. {round_note}Read STATE/PLAN.md and execute it fully: do the research/coding/testing yourself with real commands, view images when needed, fix failures until acceptance criteria pass. "
        "For each changed workflow, update PARITY_MATRIX.md with the workflow ID, test, screenshot and remaining gaps; keep open items visible and leave verification to the reviewer. "
        "Keep prototype/run_tests.sh working (the driver runs it after you). Never fake results. Use nice -n 10 for heavy jobs; keep servers out of the foreground and clean them up. "
        "When done (or blocked) write STATE/BUILD_REPORT.md: what you did, files changed, exact commands and real outcomes (pass/fail counts), unfinished/uncertain items. Finish with a one-line summary starting 'SUMMARY:'.")
    if plan_ready and run("builder", CODEX, build, tag+"_build", 5400, stdin=True) is None:
        fails += 1
    tests_ok, test_summary = round_tests(tag)
    rev = (COMMON + f"ROLE: REVIEWER. {round_note}Round {i}. Read STATE/BUILD_REPORT.md. " + REVIEW_PROMPT +
           f"Fresh driver test results: {test_summary}. Write the full review to STATE/REVIEW.md and keep your reply short.")
    prior_mtime = REVIEW_FILE.stat().st_mtime_ns if REVIEW_FILE.is_file() else None
    reviewed = run("reviewer", CODEX, rev, tag+"_review", 2400, stdin=True) is not None
    if not reviewed:
        fails += 1
    verdict, reason = review_grade(reviewed, prior_mtime, tests_ok)
    log(f"{tag} parity verdict: {verdict} ({reason})")
    if verdict != "PASS":
        DONE_FILE.unlink(missing_ok=True)
    message = f"Round {i}: {verdict} (built and reviewed by Codex Sol 6.2 high)"
    if not commit_push(f"v{i:02d}-round{i:02d}", message):
        log("Round publication failed. Driver stopping.")
        break
    if verdict == "PASS":
        DONE_FILE.write_text(f"{DONE_HEADER} for {tag}. See STATE/REVIEW.md and PARITY_MATRIX.md.\n")
        break
    if fails >= 4: log("Too many failed model calls (>=4). Driver stopping."); break
log(f"DRIVER ENDED at {ts()}; rounds={i}; failed_calls={fails}")
