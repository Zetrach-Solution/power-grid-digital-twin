#!/usr/bin/env python3
"""No pull request reaches a deploy runner or a Docker host (Zetrach-Solution/power-grid-dt-history#1809, Zetrach-Solution/power-grid-dt-history#1851): the workflows' runner labels, read statically, and the declared label set of each runner.
The deploy labels are the Windows host's (`deploy`, `deploy-staging`) and that of each ESI account's own deploy runner (decision 0073: `pgdt-svc`).

    python governance/runner_labels.py compare < runners.json     # the live labels (gh api .../actions/runners) against .github/runners.yaml; read-only

Three checks, all run by tests/unit/test_runner_labels.py on every pull request:

  workflows   Every job a pull request can start: a job of a workflow with a pull_request, pull_request_target, pull_request_review or
              pull_request_review_comment trigger, a job of a workflow that a workflow_run trigger chains to one of those, and every job of a
              reusable workflow such a job calls (`uses: ./.github/workflows/x.yml`), to any depth. The `if:` of a job is not read: a job
              of a workflow a pull request starts counts as reachable, whatever its condition says. For each such job:
                - no label it can select is a deploy label (DEPLOY_LABELS). `runs-on` is resolved through the job's matrix (values and
                  `include`) and through the inputs a caller gives a reusable workflow, with the input's default as the fallback;
                - a `runs-on` that cannot be resolved (`fromJSON`, `vars`, an input with no value) is a finding, and so is a reusable
                  workflow of another repository, which cannot be read here;
                - on a self-hosted runner, no Docker: no `docker`, `docker-compose`, `podman` or `nerdctl` command in a `run:` script
                  (comment lines are skipped), no `docker://` action and no action of Docker's own (`docker/...`), no `container:` or
                  `services:`, and the same in every local action
                  it uses (`uses: ./.github/actions/x`), to any depth. A GitHub-hosted runner (`ubuntu-latest` and the like, with no
                  `self-hosted` label) is out of scope for this rule: it is a fresh virtual machine per job, with nothing of this host.
              Only the workflow's own text and its local actions are read: a script the job runs (`python x.py`) is not followed.
  runners     .github/runners.yaml, the intended custom labels of each self-hosted runner (GitHub's own labels, self-hosted and the
              operating system and architecture ones, are left out). No runner that
              carries a deploy label can take a job a pull request reaches (its labels hold every custom label of that job's `runs-on`);
              and every label set a workflow selects on a self-hosted runner is held by at least one declared runner, so the file
              cannot fall behind the workflows.
  forks       Every job of every workflow that can run on a self-hosted runner (a label set that is not one GitHub-hosted image, or a
              `runs-on` that cannot be resolved, through the reusable workflows it calls) carries, in its own `if`, the clause of
              SAME_REPOSITORY for `pull_request` and for each other event of the workflow that a fork can start (FORK_EVENTS), joined by
              `&&` after the rest of the condition, which is one parenthesised group, so that no `||` can go around them. A workflow
              that anyone can start without a pull request (PUBLIC_EVENTS: a comment, an issue, a star) runs no job on a self-hosted
              runner at all. A reusable workflow with no trigger but workflow_call is read through its callers. This binds an honest fork only, since a fork's pull_request run reads the fork's copy of the workflow; for
              pull_request_target and workflow_run, GitHub runs the default branch's copy, which a fork cannot change.
              In a workflow with either of those two triggers, every job, on any runner, checks out the default branch only (an
              `actions/checkout` with no `ref`, or `ref: ${{ github.event.repository.default_branch }}`): such a job holds a token of
              this repository, so the pull request's head is read as data, never checked out (GitHub's "pwn request").

CI has no token that reads the live runner labels (the endpoint needs the repository's Administration permission), so the second check is
on the declared file. `compare` reads the live list from standard input, as `gh api --paginate repos/OWNER/REPO/actions/runners` prints it,
and prints one line per runner; it exits 1 when a live runner's custom labels differ from the declared ones or a runner is on one side only.
"""
import argparse
import itertools
import json
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
RUNNERS = ROOT / ".github" / "runners.yaml"

# pgdt-svc: the deploy runner of the ESI account pgdt-svc (decision 0073), which takes promote.yml's deploy job alone.
DEPLOY_LABELS = frozenset({"deploy", "deploy-staging", "pgdt-svc"})
PR_EVENTS = frozenset({"pull_request", "pull_request_target", "pull_request_review", "pull_request_review_comment"})
# The labels GitHub gives every self-hosted runner. They select nothing of their own, so a runner is told apart by its custom labels only.
DEFAULT_LABELS = frozenset({"self-hosted", "windows", "linux", "macos", "x64", "x86", "arm", "arm64"})
HOSTED = re.compile(r"^(ubuntu|windows|macos)-[\w.-]+$")
EXPR = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")
CONTEXT_REF = re.compile(r"^(matrix|inputs)\.([A-Za-z_][\w-]*)$")
# The command word, bare or as the last part of a path (`/usr/bin/docker`, `& "C:\...\docker.exe"`), followed by a space, a quote or the end of the line.
DOCKER = re.compile(r"(?<![\w.-])(docker|docker-compose|podman|nerdctl)(\.exe)?(?=[\s\"'`;|&)]|$)")
MAX_DEPTH = 8
# A self-hosted job runs for an event a fork can start only when the event's head repository is this repository (RUNBOOK, "Runner pool on ESI",
# fork safety). The clauses, in the order a job's `if` carries them; `pull_request` is required of every self-hosted job, whatever its triggers.
_PR_HEAD = "github.event.pull_request.head.repo.full_name == github.repository"
SAME_REPOSITORY = {
    "pull_request": f"(github.event_name != 'pull_request' || {_PR_HEAD})",
    "pull_request_target": f"(github.event_name != 'pull_request_target' || {_PR_HEAD})",
    "pull_request_review": f"(github.event_name != 'pull_request_review' || {_PR_HEAD})",
    "pull_request_review_comment": f"(github.event_name != 'pull_request_review_comment' || {_PR_HEAD})",
    "workflow_run": "(github.event_name != 'workflow_run' || github.event.workflow_run.head_repository.full_name == github.repository)",
}
FORK_EVENTS = frozenset(SAME_REPOSITORY)
# Events whose run reads the default branch's copy of the workflow with a token of this repository: their jobs check out the default branch only.
BASE_COPY_EVENTS = frozenset({"pull_request_target", "workflow_run"})
DEFAULT_BRANCH_REF = "${{ github.event.repository.default_branch }}"
# In a merge group the workflow file comes from the queue's commit, so the base's code is checked out by the group's base_sha, main as the queue started it.
MERGE_GROUP_BASE_REF = "${{ github.event_name == 'merge_group' && github.event.merge_group.base_sha || github.event.repository.default_branch }}"
# Events anyone may start on a public repository without a pull request: no job of such a workflow runs on a self-hosted runner.
PUBLIC_EVENTS = frozenset({"issue_comment", "issues", "discussion", "discussion_comment", "fork", "watch", "gollum"})


class Unresolved(Exception):
    """A value that static reading cannot settle: the check fails closed on it."""


def read_yaml(path):
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8")) or {}


def triggers(doc):
    """The event names of a workflow. PyYAML reads the key `on` as True, so both spellings are looked up."""
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return {str(x) for x in on}
    if isinstance(on, dict):
        return {str(k) for k in on}
    return set()


def load_workflows(root):
    """{path relative to the repository: parsed workflow} for every workflow file GitHub would run (the files directly in .github/workflows, not in a subfolder)."""
    folder = pathlib.Path(root) / ".github" / "workflows"
    out = {}
    for p in sorted(list(folder.glob("*.yml")) + list(folder.glob("*.yaml"))):
        out[p.relative_to(root).as_posix()] = read_yaml(p)
    return out


def pr_reachable(workflows):
    """The workflow files a pull request starts directly or through a chain of workflow_run triggers."""
    names = {wf: str(doc.get("name") or wf) for wf, doc in workflows.items()}
    reach = {wf for wf, doc in workflows.items() if triggers(doc) & PR_EVENTS}
    grew = True
    while grew:
        grew = False
        started = {names[wf] for wf in reach}
        for wf, doc in workflows.items():
            if wf in reach or "workflow_run" not in triggers(doc):
                continue
            on = doc.get("on", doc.get(True))
            upstream = ((on or {}).get("workflow_run") or {}).get("workflows") or [] if isinstance(on, dict) else []
            if isinstance(upstream, str):
                upstream = [upstream]
            if set(map(str, upstream)) & started:
                reach.add(wf)
                grew = True
    return reach


def _matrix_values(job, name):
    strategy = job.get("strategy") or {}
    matrix = strategy.get("matrix")
    if matrix is None:
        raise Unresolved(f"matrix.{name} with no matrix")
    if not isinstance(matrix, dict):
        raise Unresolved(f"the matrix is an expression ({matrix!r})")
    values = []
    if name in matrix:
        v = matrix[name]
        if isinstance(v, str) and EXPR.search(v):
            raise Unresolved(f"matrix.{name} is an expression ({v!r})")
        values.extend(v if isinstance(v, list) else [v])
    for extra in matrix.get("include") or []:
        if isinstance(extra, dict) and name in extra:
            values.append(extra[name])
    if not values:
        raise Unresolved(f"matrix.{name} has no value")
    return values


def _ref_values(ref, job, inputs):
    m = CONTEXT_REF.fullmatch(ref)
    if not m:
        raise Unresolved(f"the expression {ref!r} is not matrix.X or inputs.X")
    kind, name = m.groups()
    if kind == "matrix":
        return _matrix_values(job, name)
    if inputs is None or name not in inputs:
        raise Unresolved(f"inputs.{name} has no value here")
    return list(inputs[name])


def resolve(value, job, inputs=None):
    """Every value `value` can take: a plain value is itself; `${{ matrix.X }}` and `${{ inputs.X }}` expand to what they can be.

    `inputs` maps an input name to the list of values it can take, or is None outside a reusable workflow. Anything else raises Unresolved.
    """
    if not isinstance(value, str) or not EXPR.search(value):
        return [value]
    whole = EXPR.fullmatch(value.strip())
    if whole:
        return _ref_values(whole.group(1), job, inputs)
    parts = EXPR.split(value)                                # text, expression, text, expression, ..., text
    texts, refs = parts[0::2], parts[1::2]
    return [texts[0] + "".join(str(v) + t for v, t in zip(combo, texts[1:], strict=False))
            for combo in itertools.product(*(_ref_values(r, job, inputs) for r in refs))]


def label_sets(job, inputs=None):
    """Every label set the job's `runs-on` can ask for, each a frozenset of strings. A runner group is kept as the label `group:<name>`."""
    ro = job.get("runs-on")
    if ro is None:
        raise Unresolved("no runs-on")
    if isinstance(ro, dict):
        group = [f"group:{g}" for g in resolve(ro["group"], job, inputs)] if "group" in ro else [None]
        labels = label_sets({**job, "runs-on": ro["labels"]}, inputs) if "labels" in ro else [frozenset()]
        return [frozenset(ls | ({g} if g else set())) for g in group for ls in labels]
    out = []
    for value in resolve(ro, job, inputs):
        if isinstance(value, list):
            options = [resolve(x, job, inputs) for x in value]
            for combo in itertools.product(*options):
                flat = set()
                for x in combo:
                    flat.update(map(str, x) if isinstance(x, list) else [str(x)])
                out.append(frozenset(flat))
        else:
            out.append(frozenset([str(value)]))
    return out


def is_hosted(labels):
    """A GitHub-hosted runner: one image label such as ubuntu-latest, and no self-hosted label or runner group."""
    return "self-hosted" not in labels and len(labels) == 1 and all(HOSTED.fullmatch(x) for x in labels)


def custom(labels):
    return frozenset(x for x in labels if x.lower() not in DEFAULT_LABELS)


def _script_lines(text):
    for line in str(text).splitlines():
        if not line.lstrip().startswith("#"):
            yield line


def docker_uses(steps, root, where, depth=0):
    """What in these steps runs Docker: a `run:` line, a `docker://` action, or the same inside a local action, followed to any depth."""
    found = []
    for i, step in enumerate(steps or []):
        tag = f"{where} step {step.get('name') or step.get('id') or i + 1}"
        for line in _script_lines(step.get("run", "")):
            if DOCKER.search(line):
                found.append(f"{tag}: runs `{line.strip()}`")
                break
        uses = str(step.get("uses", ""))
        if uses.startswith("docker://"):
            found.append(f"{tag}: uses the container action {uses}")
        elif uses.lower().startswith("docker/"):
            found.append(f"{tag}: uses Docker's own action {uses}")
        elif uses.startswith("./"):
            found.extend(_local_action_docker(uses, root, tag, depth))
    return found


def _local_action_docker(uses, root, tag, depth):
    if depth >= MAX_DEPTH:
        return [f"{tag}: local actions nest deeper than {MAX_DEPTH}"]
    folder = pathlib.Path(root) / uses[2:]
    path = next((p for p in (folder / "action.yml", folder / "action.yaml") if p.is_file()), None)
    if path is None:
        return [f"{tag}: the local action {uses} has no action.yml"]
    runs = read_yaml(path).get("runs") or {}
    using = str(runs.get("using", ""))
    if using == "docker":
        return [f"{tag}: {uses} is a Docker container action"]
    if using == "composite":
        return docker_uses(runs.get("steps"), root, f"{tag} > {uses}", depth + 1)
    return []


def _called(uses, root, workflows):
    """The parsed reusable workflow a job's `uses:` names, and its path; raises Unresolved for one this repository does not hold."""
    if not uses.startswith("./.github/workflows/"):
        raise Unresolved(f"the reusable workflow {uses} is not in this repository, so it cannot be read")
    rel = uses[2:].split("@", 1)[0]
    if rel in workflows:
        return rel, workflows[rel]
    path = pathlib.Path(root) / rel
    if not path.is_file():
        raise Unresolved(f"the reusable workflow {uses} does not exist")
    return rel, read_yaml(path)


def _call_inputs(job, called_doc, inputs):
    """{input: [values]} that the call gives, each resolved in the caller's context, with the called workflow's default as the fallback."""
    on = called_doc.get("on", called_doc.get(True))
    declared = (((on or {}).get("workflow_call") or {}).get("inputs") or {}) if isinstance(on, dict) else {}
    passed = job.get("with") or {}
    out = {}
    for name in set(declared) | set(passed):
        if name in passed:
            try:
                out[name] = resolve(passed[name], job, inputs)
            except Unresolved:
                continue                                     # left out: a use of this input in the called workflow is unresolved
        elif isinstance(declared.get(name), dict) and "default" in declared[name]:
            out[name] = [declared[name]["default"]]
    return out


def walk_jobs(wf, doc, root, workflows, inputs=None, depth=0, via=""):
    """(where, job, inputs) for every job this workflow runs, the jobs of the reusable workflows it calls included."""
    for name, job in (doc.get("jobs") or {}).items():
        where = f"{via}{wf} job {name}"
        if not isinstance(job, dict):
            continue
        if "uses" in job:
            if depth >= MAX_DEPTH:
                yield where, None, f"reusable workflows nest deeper than {MAX_DEPTH}"
                continue
            try:
                rel, called = _called(str(job["uses"]), root, workflows)
            except Unresolved as e:
                yield where, None, str(e)
                continue
            yield from walk_jobs(rel, called, root, workflows, _call_inputs(job, called, inputs), depth + 1, f"{where} > ")
        else:
            yield where, job, inputs


def reachable_jobs(root, workflows=None):
    """(where, job, inputs) for every job a pull request can start; `job` is None and `inputs` the reason when the job cannot be read."""
    workflows = load_workflows(root) if workflows is None else workflows
    for wf in sorted(pr_reachable(workflows)):
        yield from walk_jobs(wf, workflows[wf], root, workflows)


def workflow_findings(root=ROOT):
    """Every way a pull request reaches a deploy label or Docker on a self-hosted runner, as one line each; empty when there is none."""
    findings = []
    for where, job, inputs in reachable_jobs(root):
        if job is None:
            findings.append(f"{where}: {inputs}")
            continue
        try:
            sets = label_sets(job, inputs)
        except Unresolved as e:
            findings.append(f"{where}: runs-on cannot be resolved ({e})")
            continue
        for labels in sets:
            bad = sorted(labels & DEPLOY_LABELS)
            if bad:
                findings.append(f"{where}: a pull request reaches it and it selects the deploy label {', '.join(bad)} (runs-on {sorted(labels)})")
        if all(is_hosted(ls) for ls in sets):
            continue
        if job.get("container"):
            findings.append(f"{where}: runs in a container (`container:`) on a self-hosted runner")
        if job.get("services"):
            findings.append(f"{where}: starts service containers (`services:`) on a self-hosted runner")
        findings.extend(f"{x} on a self-hosted runner" for x in docker_uses(job.get("steps"), root, where))
    return findings


def condition(job):
    """A job's `if` with its whitespace collapsed and the `${{ }}` around the whole removed; None when it is not one expression."""
    cond = " ".join(str(job.get("if", "") or "").split())
    if cond.startswith("${{"):
        if not cond.endswith("}}") or "${{" in cond[3:]:
            return None
        return cond[3:-2].strip()
    return None if "${{" in cond else cond


def one_group(text):
    """True when `text` is one parenthesised group: the parenthesis its first character opens is closed by its last (quoted strings skipped)."""
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth, quoted = 0, False
    for i, ch in enumerate(text):
        if ch == "'":
            quoted = not quoted                              # GitHub writes a quote inside a string as '', which toggles twice
        elif not quoted and ch in "()":
            depth += 1 if ch == "(" else -1
            if depth == 0 and i != len(text) - 1:
                return False
    return depth == 0 and not quoted


def _may_be_self_hosted(job, inputs):
    """True unless every label set the job can ask for is one GitHub-hosted image; a job that cannot be read counts as self-hosted."""
    if job is None:
        return True
    try:
        return not all(is_hosted(ls) for ls in label_sets(job, inputs))
    except Unresolved:
        return True


def same_repository_guard(events):
    """The clauses a self-hosted job of a workflow with these triggers must end its `if` with, joined by `&&`."""
    return " && ".join(clause for event, clause in SAME_REPOSITORY.items() if event == "pull_request" or event in events)


def _head_checkouts(where, job, events):
    """One line for each `actions/checkout` step of the job that may check out anything but the default branch (a job of a workflow with these events)."""
    out = []
    for step in job.get("steps") or []:
        if not isinstance(step, dict) or not str(step.get("uses", "")).startswith("actions/checkout@"):
            continue
        ref = (step.get("with") or {}).get("ref")
        if ref is not None and " ".join(str(ref).split()) not in (DEFAULT_BRANCH_REF, MERGE_GROUP_BASE_REF):
            out.append(f"{where}: checks out `{ref}` under {', '.join(events)}, which runs with a token of this repository; only the default branch may be checked out")
    return out


def fork_findings(root=ROOT):
    """(one line for each self-hosted job that a fork's event could start without the same-repository guard and for each checkout of a
    non-default ref under pull_request_target or workflow_run, the number of self-hosted jobs read)."""
    workflows = load_workflows(root)
    findings, seen = [], 0
    for wf, doc in sorted(workflows.items()):
        events = triggers(doc)
        if events == {"workflow_call"}:
            continue                                         # a reusable workflow alone: it runs for its caller's event, under the caller job's `if`
        for name, job in (doc.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            if events & BASE_COPY_EVENTS:
                findings += _head_checkouts(f"{wf} job {name}", job, sorted(events & BASE_COPY_EVENTS))
            if not any(_may_be_self_hosted(j, i) for _, j, i in walk_jobs(wf, {"jobs": {name: job}}, root, workflows)):
                continue
            seen += 1
            where = f"{wf} job {name}"
            public = sorted(events & PUBLIC_EVENTS)
            if public:
                findings.append(f"{where}: may run on a self-hosted runner, and anyone can start its workflow ({', '.join(public)})")
            guard = same_repository_guard(events)
            cond = condition(job)
            if cond is None:
                findings.append(f"{where}: its `if` is not one expression")
            elif cond != guard and not (cond.endswith(f" && {guard}") and one_group(cond[: -len(f" && {guard}")])):
                findings.append(f"{where}: may run on a self-hosted runner, and its `if` does not end with `&& {guard}` after one parenthesised condition")
    return findings, seen


def load_runners(path=RUNNERS):
    """{runner name: frozenset of its custom labels} from the declared file."""
    doc = read_yaml(path)
    runners = doc.get("runners")
    if not isinstance(runners, dict) or not runners:
        raise ValueError(f"{path}: no `runners` mapping")
    out = {}
    for name, entry in runners.items():
        labels = (entry or {}).get("labels") if isinstance(entry, dict) else None
        if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
            raise ValueError(f"{path}: runner {name} has no list of labels")
        out[str(name)] = frozenset(labels)
    return out


def selected_label_sets(root=ROOT, reachable_only=False):
    """{custom label set: [where]} of the self-hosted jobs of every workflow, or of the jobs a pull request reaches. Unresolvable sets are left out (the workflow check reports them)."""
    workflows = load_workflows(root)
    jobs = reachable_jobs(root, workflows) if reachable_only else itertools.chain.from_iterable(
        walk_jobs(wf, doc, root, workflows) for wf, doc in sorted(workflows.items()))
    out = {}
    for where, job, inputs in jobs:
        if job is None:
            continue
        try:
            sets = label_sets(job, inputs)
        except Unresolved:
            continue
        for labels in sets:
            if not is_hosted(labels):
                out.setdefault(custom(labels), []).append(where)
    return out


def runner_findings(runners, root=ROOT):
    """Every way the declared runners let a pull request reach a deploy runner, and every selected label set no declared runner holds."""
    findings = []
    for wanted, where in sorted(selected_label_sets(root, reachable_only=True).items(), key=lambda kv: sorted(kv[0])):
        for name, labels in sorted(runners.items()):
            if labels & DEPLOY_LABELS and wanted <= labels:
                more = f" and {len(where) - 1} more" if len(where) > 1 else ""
                findings.append(f"runner {name} carries a deploy label and can take {where[0]}{more} (runs-on {sorted(wanted) or ['self-hosted']}), which a pull request reaches")
    for wanted, where in sorted(selected_label_sets(root).items(), key=lambda kv: sorted(kv[0])):
        if wanted and not any(x.startswith("group:") for x in wanted) and not any(wanted <= labels for labels in runners.values()):
            findings.append(f"no declared runner holds the labels {sorted(wanted)} that {where[0]} selects: declare it in {RUNNERS.relative_to(ROOT).as_posix()}")
    return findings


def live_runners(text):
    """{runner name: frozenset of its custom labels} from the output of `gh api --paginate .../actions/runners` (one JSON document per page)."""
    out, dec, i = {}, json.JSONDecoder(), 0
    text = text.strip()
    while i < len(text):
        page, i = dec.raw_decode(text, i)
        while i < len(text) and text[i].isspace():
            i += 1
        for r in page.get("runners", []):
            out[r["name"]] = frozenset(x["name"] for x in r.get("labels", []) if x.get("type") != "read-only" and x["name"].lower() not in DEFAULT_LABELS)
    return out


def compare(declared, live):
    """One line per runner, and whether every live runner holds exactly its declared custom labels."""
    lines, same = [], True
    for name in sorted(set(declared) | set(live)):
        if name not in live:
            lines.append(f"declared only  {name}: {sorted(declared[name])} (not registered)")
            same = False
        elif name not in declared:
            lines.append(f"live only      {name}: {sorted(live[name])} (not in {RUNNERS.relative_to(ROOT).as_posix()})")
            same = False
        elif declared[name] != live[name]:
            lines.append(f"differs        {name}: declared {sorted(declared[name])}, live {sorted(live[name])}")
            same = False
        else:
            lines.append(f"same           {name}: {sorted(live[name])}")
    return lines, same


PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def host_setting(name):
    """Host setting `name` (conf/deploy/host.env.template) through dt/paths.py, loaded by its file: the environment, then the host env file; None unset."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("pgdt_host_paths", ROOT / "dt" / "paths.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.setting(name, required=False)


def resolve_names(runners, setting=host_setting):
    """The declared runners with each placeholder in a name, ${NAME}, given its host setting's value: a runner whose name a host gives and the
    repository does not write (the runners of the logged-on session). Raises ValueError naming a setting with no value."""
    def one(name):
        def value(m):
            v = setting(m.group(1))
            if not v:
                raise ValueError(f"${{{m.group(1)}}} has no value here: set it in the environment or the host env file (conf/deploy/host.env.template)")
            return v
        return PLACEHOLDER.sub(value, name)
    return {one(n): labels for n, labels in runners.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["compare"], help="compare: the live labels on standard input against the declared file")
    ap.parse_args(argv)
    live = live_runners(sys.stdin.read())
    if not live:
        print("no runner list on standard input: the gh api call before the pipe failed or listed nothing (a 403 means the token lacks Administration read)")
        return 2
    try:
        declared = resolve_names(load_runners())
    except ValueError as e:
        print(f"cannot compare: {e}")
        return 2
    lines, same = compare(declared, live)
    print("\n".join(lines))
    print("the live labels are the declared ones" if same else "the live labels differ from the declared ones")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
