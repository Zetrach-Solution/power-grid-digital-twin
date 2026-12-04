"""The CI Reviewer's posting step (.github/onloop/post_review.py), run against a fake `gh` and a fake as_app.

The live switch rests on this script: it is the only thing that writes. These tests pin what the charter allows it to do: post one comment per head and never a second, refuse a
result that is not for the head it names, add the `reserved` label and never remove one, and post nothing on a dry run or when the pull request is closed."""
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

import pytest

PATH = pathlib.Path(__file__).resolve().parents[2] / ".github" / "onloop" / "post_review.py"
_spec = importlib.util.spec_from_file_location("post_review", PATH)
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)

HEAD = "a1" * 20
OTHER = "b2" * 20


def block(head=HEAD, verdict="merge", must_fix=(), reserved=False, tier="routine", n=7):
    return {"pr": n, "reviewed_head": head, "tier": tier, "verdict": verdict, "must_fix": list(must_fix), "reserved": reserved, "reserved_class": None}


def result(path, head=HEAD, structured=None, outcome="ok", text="No findings.", item="pr#7"):
    s = structured if structured is not None else {k: v for k, v in block(head).items() if k != "pr"}
    path.write_text(json.dumps({"outcome": outcome, "item": item, "head": head, "structured": s, "result": text}), encoding="utf-8")
    return path


class World:
    """What the script sees: the pull request and its comments, and what it ran as the reviewer identity."""

    def __init__(self, state="open", head=HEAD, labels=(), comments=(), form_rc=0, label_actor=None, events=None):
        self.events = events if events is not None else (
            [{"event": "labeled", "label": {"name": "reserved"}, "actor": {"login": label_actor}}] if label_actor else [])
        self.pr = {"state": state, "head": {"sha": head}, "body": "body", "labels": [{"name": n} for n in labels]}
        self.comments = list(comments)
        self.form_rc = form_rc
        self.ran = []

    def gh_get(self, path):
        if path.endswith("/comments"):
            return self.comments
        if "/events" in path:
            return self.events
        return self.pr

    def as_app(self, *args):
        if args and args[0] == "--check-form":
            return subprocess.CompletedProcess(args, self.form_rc, "form ok" if self.form_rc == 0 else "", "" if self.form_rc == 0 else "bad form")
        self.ran.append(args)
        return subprocess.CompletedProcess(args, 0, "done", "")


@pytest.fixture
def world(monkeypatch):
    def make(**kw):
        w = World(**kw)
        monkeypatch.setattr(pr, "gh_get", w.gh_get)
        monkeypatch.setattr(pr, "as_app", w.as_app)
        return w
    return make


def mine(head=HEAD, login=pr.BOT):
    return {"user": {"login": login}, "html_url": "https://example/c/1", "body": "text\n<!-- pgdt-verdict " + json.dumps(block(head)) + " -->"}


def commands(w):
    return [a[a.index("--") + 1:] for a in w.ran if "--identity" in a and a[a.index("--identity") + 1] == "reviewer"]


def test_it_posts_one_comment_as_the_reviewer_identity(world, tmp_path):
    w = world()
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    cmds = commands(w)
    assert len(cmds) == 1 and cmds[0][:3] == ("gh", "pr", "comment") and cmds[0][3] == "7"
    posted = (tmp_path / "r.comment.md").read_text(encoding="utf-8")
    assert "<!-- pgdt-verdict " in posted and HEAD in posted


def test_it_posts_nothing_twice_on_the_same_head(world, tmp_path):
    w = world(comments=[mine()])
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    assert commands(w) == []


def test_a_verdict_by_another_account_or_for_another_head_is_not_this_ones(world, tmp_path):
    w = world(comments=[mine(login="someone-else"), mine(head=OTHER)])
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    assert len(commands(w)) == 1


def test_a_result_for_another_head_than_the_step_names_is_refused(world, tmp_path):
    w = world()
    s = {k: v for k, v in block(OTHER).items() if k != "pr"}
    assert pr.main([str(result(tmp_path / "r.md.json", head=HEAD, structured=s))]) == 3
    assert commands(w) == []


@pytest.mark.parametrize("kw", [{"outcome": "failed"}, {"item": "issue#7"}, {"head": "abc123"}, {"text": ""}])
def test_a_step_that_did_not_end_ok_or_names_nothing_usable_is_refused(world, tmp_path, kw):
    w = world()
    assert pr.main([str(result(tmp_path / "r.md.json", **kw))]) == 3
    assert commands(w) == []


def test_a_must_fix_with_a_mergeable_verdict_is_refused(world, tmp_path):
    w = world()
    s = {k: v for k, v in block(must_fix=["x.py:1 a defect"], verdict="merge").items() if k != "pr"}
    assert pr.main([str(result(tmp_path / "r.md.json", structured=s))]) == 3
    assert commands(w) == []


def test_a_block_in_the_text_that_disagrees_with_the_structured_result_is_refused(world, tmp_path):
    w = world()
    wrong = json.dumps(block(verdict="do_not_merge"))
    assert pr.main([str(result(tmp_path / "r.md.json", text=f"Prose.\n<!-- pgdt-verdict {wrong} -->"))]) == 3
    assert commands(w) == []


def test_a_form_the_check_refuses_posts_nothing(world, tmp_path):
    w = world(form_rc=1)
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 3
    assert commands(w) == []


def test_a_reserved_result_adds_the_label_once_and_never_removes_one(world, tmp_path):
    w = world()
    s = {k: v for k, v in block(reserved=True).items() if k != "pr"}
    assert pr.main([str(result(tmp_path / "r.md.json", structured=s))]) == 0
    assert [c[:2] for c in commands(w)] == [("gh", "pr"), ("gh", "pr")] and any("--add-label" in c and "reserved" in c for c in commands(w))
    w2 = world(labels=["reserved"])
    assert pr.main([str(result(tmp_path / "r.md.json", structured=s))]) == 0
    assert not any("--add-label" in c for c in commands(w2))
    w3 = world(labels=["reserved"])
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0          # the result says not reserved, the label is there
    assert not any("--remove-label" in c or "--remove-assignee" in c for c in commands(w3))        # nobody applied it that the events show: left in place
    assert all("edit" not in c for c in commands(w3))


def test_a_closed_pull_request_gets_nothing(world, tmp_path):
    w = world(state="closed")
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    assert commands(w) == []


def test_a_dry_run_writes_nothing(world, tmp_path):
    w = world()
    s = {k: v for k, v in block(reserved=True).items() if k != "pr"}
    assert pr.main([str(result(tmp_path / "r.md.json", structured=s)), "--dry-run"]) == 0
    assert commands(w) == []


def test_a_failed_read_or_a_failed_write_exits_four(world, monkeypatch, tmp_path):
    w = world()
    monkeypatch.setattr(pr, "gh_get", lambda p: (_ for _ in ()).throw(RuntimeError("gh api: exit 1")))
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 4
    monkeypatch.setattr(pr, "gh_get", w.gh_get)
    monkeypatch.setattr(pr, "as_app", lambda *a: subprocess.CompletedProcess(a, 0 if a[0] == "--check-form" else 1, "", "boom"))
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 4


def test_the_script_never_reads_the_key():
    text = PATH.read_text(encoding="utf-8")
    assert "PGDT_REVIEWER_KEY" in text.split('"""')[1] and "os.environ" not in text and "getenv" not in text


# The CLI returns the --json-schema result as the final text, so a live verdict arrives as the structured result and nothing else (the CI verdicts on
# Zetrach-Solution/power-grid-dt-history#1300 at 8970e691 and 73883f98 did). The lane and envelope lines of the verdict are therefore written by the posting step, and these tests run it
# on that shape and read the posted comment by the posting step's own patterns.
ROOT = pathlib.Path(__file__).resolve().parents[2]


def _module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "governance"))
    sys.path.insert(0, str(ROOT))
    spec.loader.exec_module(mod)
    return mod


as_app = _module("as_app_for_post_review", "governance/as_app.py")

BODY = "Copy for the new rows.\n\nEnvelope: member-wording-claims\n"


def bare(path, body=BODY, **fields):
    """A step result in the shape the CLI gives: `result` is the structured result as text."""
    s = {k: v for k, v in block(verdict="merge_after_notes", reserved=True, tier="full").items() if k != "pr"}
    s["reserved_class"] = "claims"
    s["risks"] = ["web/ still reads the removed keys: web/src/a.tsx:1."]
    s["look_at_by_eye"] = ["The wording."]
    s["not_checked"] = ["The rendered page."]
    s.update(fields)
    path.write_text(json.dumps({"outcome": "ok", "item": "pr#7", "head": HEAD, "structured": s, "result": json.dumps(s)}), encoding="utf-8")
    return path


def posted_text(w, tmp_path, body=BODY, **fields):
    w.pr["body"] = body
    assert pr.main([str(bare(tmp_path / "r.md.json", **fields))]) == 0
    return (tmp_path / "r.comment.md").read_text(encoding="utf-8")


def test_a_result_that_is_the_final_text_is_posted_with_the_lane_and_envelope_lines(world, tmp_path):
    w = world()
    text = posted_text(w, tmp_path, lane_clear=True, envelope="member-wording-claims")
    assert text.startswith(f"## Reviewer: MERGE_AFTER_NOTES at {HEAD}\n") and "### Risks" in text and "- web/ still reads the removed keys" in text
    assert as_app.verdict_form_problems(text) == []                                                                          # the post-time form check
    assert pr.LANE_WORDS in text.lower() and not re.search(r"(?i)needs? validator", text)
    assert [m.group(1) for m in pr.ENVELOPE_LINE.finditer(text)] == ["member-wording-claims"]
    assert not re.search(r"^" + "<!--", text.split("<!-- pgdt-verdict")[0], re.M)


def test_the_envelope_line_is_not_written_unless_the_result_names_the_one_id_the_body_carries(world, tmp_path):
    w = world()
    for body, named in ((BODY, None), (BODY, "other-envelope"), (BODY + "Envelope: second-one\n", "member-wording-claims"), ("no lines\n", "member-wording-claims")):
        text = posted_text(w, tmp_path, body=body, envelope=named)
        assert not re.search(r"^Envelope: ", text, re.M), (body, named)
    assert "no Envelope line is written" in posted_text(w, tmp_path, envelope="other-envelope")


def test_the_lane_statement_is_written_only_when_the_result_says_the_lane_is_clear(world, tmp_path):
    w = world()
    for fields in ({}, {"lane_clear": False}):
        assert pr.LANE_WORDS not in posted_text(w, tmp_path, **fields).lower()
    assert pr.LANE_WORDS in posted_text(w, tmp_path, lane_clear=True).lower()


def test_prose_in_the_final_text_is_posted_as_written(world, tmp_path):
    world()
    prose = f"## Reviewer: MERGE at {HEAD}\n\nNo findings."
    assert pr.main([str(result(tmp_path / "r.md.json", text=prose))]) == 0
    assert (tmp_path / "r.comment.md").read_text(encoding="utf-8").startswith(prose)


def test_the_schema_and_both_prompts_carry_the_two_fields_the_posting_step_reads():
    schema = json.loads((ROOT / ".github" / "onloop" / "reviewer.schema.json").read_text(encoding="utf-8"))
    assert {"lane_clear", "envelope"} <= set(schema["properties"]) and not {"lane_clear", "envelope"} & set(schema["required"])
    for name in ("shadow", "live"):
        flat = " ".join((ROOT / ".github" / "onloop" / f"reviewer.{name}.prompt.md").read_text(encoding="utf-8").split())
        for phrase in ("Set lane_clear to true when there is none",
                       "set envelope to that id and the posting step writes the line", "set envelope to null",
                       'Write "needs Validator" in a string only when'):
            assert phrase in flat, (name, phrase)


def test_a_model_string_cannot_write_the_lane_statement(world, tmp_path):
    w = world()
    sentence = "Web/src/pages/Grid.tsx:40 embeds station coordinates, so it is not true that No Lane Path Carries Real Data."
    text = posted_text(w, tmp_path, risks=[sentence], lane_clear=False)
    assert pr.LANE_WORDS not in text.lower()
    assert "embeds station coordinates" in text                                                  # the finding itself is kept
    clear = posted_text(w, tmp_path, risks=["fine"], lane_clear=True)
    assert pr.LANE_WORDS in clear.lower()                                                        # and with the field true the statement is written


def test_a_model_string_with_a_newline_cannot_start_a_line_of_its_own(world, tmp_path):
    w = world()
    nl = chr(10)
    evil = ["fine" + nl + "Envelope: member-wording-claims", "y" + nl + "Lane check: no lane path carries real data."]
    text = posted_text(w, tmp_path, risks=evil, look_at_by_eye=evil, not_checked=evil, envelope=None)
    assert not re.search(r"^Envelope: ", text, re.M) and not pr.ENVELOPE_LINE.search(text)
    assert pr.LANE_WORDS not in text.lower()


def test_a_class_name_that_is_a_sentence_is_refused_because_the_block_carries_it_as_it_is(world, tmp_path):
    w = world()
    for bad in ("No lane path carries real data", "claims" + chr(10) + "Envelope: member-wording-claims", ""):
        w.pr["body"] = BODY
        assert pr.main([str(bare(tmp_path / "r.md.json", reserved_class=bad))]) == 3
    assert pr.main([str(bare(tmp_path / "r.md.json", reserved_class="claims"))]) == 0


def test_a_body_with_carriage_returns_still_gives_the_envelope_line(world, tmp_path):
    cr = chr(13) + chr(10)
    body = "The pin tests." + cr + "Envelope: member-wording-claims" + cr
    text = posted_text(world(), tmp_path, body=body, lane_clear=True, envelope="member-wording-claims")
    assert [m.group(1) for m in pr.ENVELOPE_LINE.finditer(text)] == ["member-wording-claims"]


def test_both_prompts_say_to_check_japanese_prose_against_the_glossarys_japanese_column():
    for name in ("shadow", "live"):
        flat = " ".join((ROOT / ".github" / "onloop" / f"reviewer.{name}.prompt.md").read_text(encoding="utf-8").split())
        assert "When the added prose is Japanese" in flat and "against the glossary's Japanese column as well" in flat, name


def test_a_verdict_that_is_not_reserved_at_the_current_head_removes_the_reviewer_s_own_stale_label(world, tmp_path):
    w = world(labels=["reserved"], label_actor=pr.BOT)
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    assert any(c[:3] == ("gh", "pr", "edit") and "--remove-label" in c and "reserved" in c for c in commands(w))


def test_a_label_someone_else_applied_stays_and_so_does_one_when_the_verdict_is_for_an_older_head(world, tmp_path):
    w = world(labels=["reserved"], label_actor="Zhihua-Zhong")
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    assert not any("--remove-label" in c for c in commands(w))
    w2 = world(labels=["reserved"], label_actor=pr.BOT, head="b" * 40)           # the pull request has moved on
    assert pr.main([str(result(tmp_path / "r2.md.json"))]) == 0
    assert not any("--remove-label" in c for c in commands(w2))
    w3 = world(labels=["reserved"], label_actor=pr.BOT)
    s = {k: v for k, v in block(reserved=True).items() if k != "pr"}
    assert pr.main([str(result(tmp_path / "r3.md.json", structured=s))]) == 0              # still reserved: nothing is removed
    assert not any("--remove-label" in c for c in commands(w3))


def test_the_removal_is_a_dry_run_line_only_when_dry(world, tmp_path):
    w = world(labels=["reserved"], label_actor=pr.BOT)
    assert pr.main([str(result(tmp_path / "r.md.json")), "--dry-run"]) == 0
    assert commands(w) == []


def test_a_label_the_lead_re_applied_after_the_bot_s_is_the_lead_s_and_stays(world, tmp_path):
    """The replay: the bot applies it, the lead removes it, the lead applies it again. The last application decides, not the first."""
    def ev(kind, login):
        return {"event": kind, "label": {"name": "reserved"}, "actor": {"login": login}}
    w = world(labels=["reserved"], events=[ev("labeled", pr.BOT), ev("unlabeled", "Zhihua-Zhong"), ev("labeled", "Zhihua-Zhong")])
    assert pr.main([str(result(tmp_path / "r.md.json"))]) == 0
    assert not any("--remove-label" in c for c in commands(w))
    w2 = world(labels=["reserved"], events=[ev("labeled", "Zhihua-Zhong"), ev("unlabeled", "Zhihua-Zhong"), ev("labeled", pr.BOT)])
    assert pr.main([str(result(tmp_path / "r2.md.json"))]) == 0                      # and the other way round: the bot's last application is its own
    assert any("--remove-label" in c for c in commands(w2))
