#!/usr/bin/env python3
"""kumgang loop driver: Opus 5.5 (kiro-cli) orchestrates+reviews, Sol 6.2 (codex, high effort, standard tier) builds.
Driver owns LOOP_LOG.md, runs tests itself, commits+pushes after every round."""
import subprocess, time, os, re, datetime, zoneinfo, pathlib
KST = zoneinfo.ZoneInfo("Asia/Seoul")
ROOT = "/workspace/kumgang"; R = pathlib.Path(ROOT); LOGS = R/"STATE/logs"; LOGS.mkdir(parents=True, exist_ok=True)
START = datetime.datetime.now(KST)
DEADLINE = START + datetime.timedelta(hours=5)
STOP_NEW = DEADLINE - datetime.timedelta(minutes=25)
PACKAGE_MODE = DEADLINE - datetime.timedelta(minutes=60)
KIRO = ['kiro-cli','chat','--model','claude-opus-5.5','--no-interactive','--trust-workspace','--trust-tools=fs_read,grep,glob,execute_bash']
CODEX = ['codex','exec','-m','gpt-6.2-sol','-c','model_reasoning_effort="high"','-c','features.fast_mode=false','-c','features.ultrafast_mode=false','-s','workspace-write','-C',ROOT,'-']
ansi = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
def now(): return datetime.datetime.now(KST)
def ts(): return now().strftime("%Y-%m-%d %H:%M:%S KST")
def log(msg):
    with open(R/"LOOP_LOG.md","a") as f: f.write(f"- `{ts()}` {msg}\n")
    print(ts(), msg, flush=True)
def sh(cmd, timeout=600):
    p = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr
def remaining():
    return f"Current time {ts()}. Hard stop {DEADLINE.strftime('%H:%M')} KST ({int((DEADLINE-now()).total_seconds()/60)} minutes left)."
def mode_note():
    return ("PACKAGE MODE: little time left. Prioritise completing missing deliverables, verifying, and producing kumgang-deliverables.zip. No new scope. " if now() >= PACKAGE_MODE else "")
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
def commit_push(n, summary):
    sh("git add -A")
    rc, _ = sh("git diff --cached --quiet")
    if rc == 0: log(f"round {n}: nothing to commit"); return
    msg = f"Round {n}: {summary[:120]} (built by Sol 6.2 high, reviewed by Opus 5.5)"
    (LOGS/"commitmsg").write_text(msg)
    rc, o = sh(f"git commit -q -F {LOGS}/commitmsg"); log(f"commit rc={rc} {o.strip()[-200:]}")
    rc, o = sh("git push -q origin main", timeout=300); log(f"push rc={rc} {o.strip()[-300:]}")
COMMON = ("Read /workspace/kumgang/GOAL.md first (the shared brief) and sources/INDEX.md. You work ONLY in /workspace/kumgang. "
          "Never run git commit/push (the driver does). Never send/post anything or log in anywhere. ")
WRITE_NOTE = ("You can only write files via execute_bash (e.g. `cat > STATE/PLAN.md <<'EOF' ... EOF`). ")
log(f"DRIVER STARTED pid={os.getpid()}. start={START.strftime('%H:%M')} deadline={DEADLINE.strftime('%Y-%m-%d %H:%M')} KST. "
    f"Orchestrator/reviewer: {' '.join(KIRO)}. Builder: {' '.join(CODEX)} (standard tier; Fast/priority disabled).")
i = 0; fails = 0; last_tests = "not run yet"
while now() < STOP_NEW:
    if (R/"STATE/ALL_DONE").exists() and i > 0: log("ALL_DONE marker present (set by reviewer after verification). Ending loop."); break
    i += 1; tag = f"iter{i:02d}"; log(f"=== ROUND {i} === {remaining()}")
    plan = (COMMON + WRITE_NOTE + f"ROLE: ORCHESTRATOR. {remaining()} {mode_note()}Round {i}. "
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
    build = (COMMON + f"ROLE: BUILDER. {remaining()} {mode_note()}Read STATE/PLAN.md and execute it fully: do the research/coding/testing yourself with real commands, view images when needed, fix failures until acceptance criteria pass. "
        "Keep prototype/run_tests.sh working (the driver runs it after you). Never fake results. Use nice -n 10 for heavy jobs; keep servers out of the foreground and clean them up. "
        "When done (or blocked) write STATE/BUILD_REPORT.md: what you did, files changed, exact commands and real outcomes (pass/fail counts), unfinished/uncertain items. Finish with a one-line summary starting 'SUMMARY:'.")
    b = run("builder", CODEX, build, tag+"_build", 5400, stdin=True)
    if b is None: fails += 1
    ok, to = tests(); last_tests = f"{'PASS' if ok else ('FAIL' if ok is False else 'N/A')}: {to[-1200:]}"
    (LOGS/f"{tag}_tests.txt").write_text(to); log(f"driver tests: {'PASS' if ok else ('FAIL' if ok is False else 'N/A')}")
    rev = (COMMON + WRITE_NOTE + f"ROLE: REVIEWER. {remaining()} {mode_note()}Independently review the builder's round-{i} work against STATE/PLAN.md and GOAL.md: read STATE/BUILD_REPORT.md, ACTUALLY inspect artifacts and re-run commands yourself; spot-check evidence claims (frames/timestamps/URLs). "
        f"Driver's test run after the build: {last_tests[:1500]}\n"
        "Write STATE/REVIEW.md: verdict PASS / PARTIAL / FAIL, concrete issues with file paths, accuracy problems, next priorities; update STATE/CHECKLIST.md. Fix only trivial issues yourself. "
        "ONLY if every deliverable 1-7 in GOAL.md is complete AND verified by commands you ran (tests green, walkthroughs re-run, zip exists and listed) create STATE/ALL_DONE with a summary. "
        "End your reply with one line 'SUMMARY: <=15 words describing this round>'.")
    r = run("reviewer", KIRO, rev, tag+"_review", 2400)
    if r is None: fails += 1
    def cl(t): return [x.strip().strip('*`') for x in re.findall(r"SUMMARY:\s*(.+)", t or "") if len(x.strip()) > 8 and "describing" not in x and "<=15" not in x]
    cands = cl(r) or cl(b)
    summ = cands[-1] if cands else f"round {i} progress"
    commit_push(i, summ)
    if fails >= 4: log("Too many failed model calls (>=4). Driver stopping."); break
log(f"DRIVER ENDED at {ts()}; rounds={i}; failed_calls={fails}"); commit_push(i, "final state at driver end")
