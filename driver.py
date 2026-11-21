#!/usr/bin/env python3
"""Kumgang loop driver: Kiro Opus 5.5 orchestrates and Codex Sol 6.2 (high effort) builds and reviews.
Driver owns LOOP_LOG.md, runs tests itself, commits+pushes after every round."""
import subprocess, time, os, re, datetime, zoneinfo, pathlib
KST = zoneinfo.ZoneInfo("Asia/Seoul")
ROOT = "/workspace/kumgang"; R = pathlib.Path(ROOT); LOGS = R/"STATE/logs"; LOGS.mkdir(parents=True, exist_ok=True)
START = datetime.datetime.now(KST)
DEADLINE = START + datetime.timedelta(hours=48)
deadline_override = os.environ.get("LOOP_DEADLINE")
if deadline_override:
    DEADLINE = datetime.datetime.fromisoformat(deadline_override).astimezone(KST)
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
            log(f"TIMEOUT {tag} {role} after {timeout}s (work may be partial; reviewer will check)"); return o
        time.sleep(30)
    log(f"FAIL {tag} {role} after 3 tries"); return None
def between(s, a, b):
    m = re.findall(re.escape(a)+r"(.*?)"+re.escape(b), s or "", re.S); return m[-1].strip() if m else None
def tests():
    if not (R/"prototype/run_tests.sh").exists(): return None, "prototype/run_tests.sh missing"
    try: rc, o = sh("nice -n 5 bash prototype/run_tests.sh", timeout=1500)
    except subprocess.TimeoutExpired: return False, "TIMEOUT"
    return rc == 0, o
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
          f"Read {WORKFLOW_MAP} when present as a shared, read-only reference. "
          "Leave git commits, tags, and pushes to the driver. Never send/post anything or log in anywhere. ")
WRITE_NOTE = ("You can only write files via execute_bash (e.g. `cat > STATE/PLAN.md <<'EOF' ... EOF`). ")
REVIEW_PROMPT = (
    "Use this independent code-review procedure. Inspect the working diff, surrounding code, tests, and artifacts against STATE/PLAN.md and GOAL.md. "
    "Check correctness, regressions, edge cases, data integrity, and security (auth/authorization, input handling, sensitive data, and unsafe I/O). "
    "Run relevant tests and walkthroughs yourself and record exact commands, results, and gaps. Spot-check evidence against source pages and video timestamps or frames. "
    f"Check {WORKFLOW_MAP} against implementation and tests workflow by workflow, including evidence that every step flagged as copy-paste is automated. "
    "Record coverage and gaps in STATE/REVIEW.md, with a clean-room check for original code, visuals, and layouts. "
    "Report actionable findings in severity order with file:line, impact, and reproduction or evidence. "
    "If the map is pending, mark coverage as unverified and check again before issuing a completion verdict. "
)
log(f"DRIVER STARTED pid={os.getpid()}. start={START.strftime('%Y-%m-%d %H:%M:%S')} deadline/STOP_NEW={DEADLINE.strftime('%Y-%m-%d %H:%M:%S')} KST (48h; finish current round then exit; no new round after STOP_NEW). PACKAGE_MODE from {PACKAGE_MODE.strftime('%Y-%m-%d %H:%M:%S')} KST. "
    f"Orchestrator: {' '.join(KIRO)}. Builder+Reviewer: {' '.join(CODEX)} (standard tier; Fast/priority disabled).")
i = int(os.environ.get("START_ITER", "0")); fails = 0; last_tests = "not run yet"
resume_build = os.environ.get("RESUME_BUILD") == "1"
while (round_start := now()) < STOP_NEW:
    if (R/"STATE/ALL_DONE").exists() and i > 0: log("ALL_DONE marker present (set by reviewer after verification). Ending loop."); break
    round_note = f"Next-round cutoff is {STOP_NEW:%Y-%m-%d %H:%M:%S} KST. Finish this round even if the cutoff passes. "
    if round_start >= PACKAGE_MODE:
        round_note += "PACKAGE MODE: prioritise completing missing deliverables, verifying, and producing kumgang-deliverables.zip. No new scope. "
    if resume_build:
        tag = f"iter{i:02d}"
        log(f"RESUME: round {i}, starting build from existing STATE/PLAN.md and workspace changes")
        resume_build = False
    else:
        i += 1; tag = f"iter{i:02d}"; log(f"=== ROUND {i} === {round_note}")
        sh("/workspace/venv/bin/python work/make_index.py")  # refresh sources/INDEX.md (background crawls may still be adding files)
        plan = (COMMON + WRITE_NOTE + f"ROLE: ORCHESTRATOR. {round_note}Round {i}. "
            "Inspect the current state (file tree, STATE/CHECKLIST.md, last STATE/REVIEW.md and STATE/BUILD_REPORT.md, tail of LOOP_LOG.md, background jobs: work/media.log, work/archive.log). "
            f"Driver's last test result: {last_tests[:1500]}\n"
            "Create/update STATE/CHECKLIST.md (every deliverable and sub-requirement from GOAL.md with status TODO / IN-PROGRESS / VERIFIED + evidence). "
            "Then write STATE/PLAN.md: a concrete, ordered work package for the BUILDER (a different model that can run shell, view images, write code) for roughly the next 45-70 minutes, with exact acceptance criteria and commands. "
            "Round 1-2 should focus on evidence (view frames of all 12 videos, OCR key frames, read site/board/archive pages, write sources/INDEX.md gaps + docs/EVIDENCE_INDEX.md + WORKFLOW_GUIDE draft); then prototype core modules + prototype/run_tests.sh; then walkthroughs; then migration note/questions/zip. "
            "Do not build yourself except tiny fixes. Do not create STATE/ALL_DONE. Also print the plan between <<<PLAN and PLAN>>>. Keep your final reply short.")
        o = run("orchestrator", KIRO, plan, tag+"_plan", 2400)
        if o is None: fails += 1
        elif between(o, "<<<PLAN", "PLAN>>>") and (not (R/"STATE/PLAN.md").exists() or (R/"STATE/PLAN.md").stat().st_mtime < time.time()-2400):
            (R/"STATE/PLAN.md").write_text(between(o, "<<<PLAN", "PLAN>>>")); log("driver wrote STATE/PLAN.md from orchestrator output")
    build = (COMMON + f"ROLE: BUILDER. {round_note}Read STATE/PLAN.md and execute it fully: do the research/coding/testing yourself with real commands, view images when needed, fix failures until acceptance criteria pass. "
        "Keep prototype/run_tests.sh working (the driver runs it after you). Never fake results. Use nice -n 10 for heavy jobs; keep servers out of the foreground and clean them up. "
        "When done (or blocked) write STATE/BUILD_REPORT.md: what you did, files changed, exact commands and real outcomes (pass/fail counts), unfinished/uncertain items. Finish with a one-line summary starting 'SUMMARY:'.")
    b = run("builder", CODEX, build, tag+"_build", 5400, stdin=True)
    if b is None: fails += 1
    ok, to = tests(); last_tests = f"{'PASS' if ok else ('FAIL' if ok is False else 'N/A')}: {to[-1200:]}"
    (LOGS/f"{tag}_tests.txt").write_text(to); log(f"driver tests: {'PASS' if ok else ('FAIL' if ok is False else 'N/A')}")
    rev = (COMMON + f"ROLE: REVIEWER. {round_note}Read STATE/BUILD_REPORT.md for round {i}. " + REVIEW_PROMPT +
        f"Driver's test run after the build: {last_tests[:1500]}\n"
        "Write STATE/REVIEW.md: verdict PASS / PARTIAL / FAIL, concrete issues with file paths, accuracy problems, next priorities; update STATE/CHECKLIST.md. Fix only trivial issues yourself. "
        "ONLY if every deliverable 1-7 and current workflow coverage in GOAL.md are complete AND verified by commands you ran (tests green, walkthroughs re-run, zip exists and listed) create STATE/ALL_DONE with a summary. "
        "End your reply with one line 'SUMMARY: <=15 words describing this round>'.")
    r = run("reviewer", CODEX, rev, tag+"_review", 2400, stdin=True)
    if r is None: fails += 1
    def cl(t): return [x.strip().strip('*`') for x in re.findall(r"SUMMARY:\s*(.+)", t or "") if len(x.strip()) > 8 and "describing" not in x and "<=15" not in x]
    cands = cl(r) or cl(b)
    summ = cands[-1] if cands else f"round {i} progress"
    message = f"Round {i}: {summ[:120]} (built and reviewed by Codex Sol 6.2 high)"
    if not commit_push(f"v{i:02d}-round{i:02d}", message):
        log("Round publication failed. Driver stopping.")
        break
    if fails >= 4: log("Too many failed model calls (>=4). Driver stopping."); break
log(f"DRIVER ENDED at {ts()}; rounds={i}; failed_calls={fails}")
