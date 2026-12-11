#!/usr/bin/env python3
"""Exports Jira Cloud tickets as data/project.json for the project map (index.html).

Access via environment variables:
  JIRA_URL     e.g. https://company.atlassian.net
  JIRA_EMAIL   email address of the Jira account
  JIRA_TOKEN   API token from https://id.atlassian.com/manage-profile/security/api-tokens

Example:
  python3 jira_export.py --jql "project = KP AND fixVersion = '2.0'" --name "Customer Portal 2.0"
  (JQL in double quotes, values in single quotes: works in bash, PowerShell and cmd.
   On Windows set the variables with  $env:JIRA_URL = "..."  (PowerShell) or  set JIRA_URL=...  (cmd).)

Effort   = story points (field is detected automatically, otherwise --sp-field).
Status   = from the status category: done, doing (in progress) or todo.
Sprints  = from the sprint field (detected automatically, otherwise --sprint-field). A task
           carried over several sprints belongs to all of them; it counts as done in the last one.
Tasks without an epic go into the group "Tasks without epic". Standard library only.
"""
import argparse
import base64
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SP_FIELD_NAMES = ("story points", "story point estimate")
SPRINT_FIELD_TYPE = "com.pyxis.greenhopper.jira:gh-sprint"
STATUS_CATEGORY = {"done": "done", "indeterminate": "doing"}   # everything else: todo
NO_EPIC = ("no-epic", "Tasks without epic")
EPIC_LEVEL = 1                                                 # hierarchy level of epics in Jira Cloud
PAGE_SIZE = 100


class Jira:
    """Minimal read-only client for the Jira Cloud REST API v3."""

    def __init__(self, base, email, token):
        self.base = base.rstrip("/")
        self.auth = "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()

    def get(self, path, params=None):
        url = self.base + path + (f"?{urllib.parse.urlencode(params)}" if params else "")
        req = urllib.request.Request(url, headers={"Accept": "application/json", "Authorization": self.auth})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            sys.exit(f"Jira request failed ({e.code} {e.reason}) for {path}\n{detail}")
        except urllib.error.URLError as e:
            sys.exit(f"Cannot reach {self.base}: {e.reason}")

    def fields(self):
        return self.get("/rest/api/3/field")

    def search(self, jql, fields):
        """All issues matching the JQL, following nextPageToken paging."""
        params = {"jql": jql, "fields": ",".join(fields), "maxResults": PAGE_SIZE}
        while True:
            page = self.get("/rest/api/3/search/jql", params)
            yield from page.get("issues", [])
            token = page.get("nextPageToken")
            if not token or page.get("isLast", True):
                return
            params["nextPageToken"] = token


def find_fields(jira, sp_field, sprint_field):
    """Story point field IDs and the sprint field ID: given ones, else detected by name/type."""
    all_fields = jira.fields() if not (sp_field and sprint_field) else []
    sp = sp_field or [f["id"] for f in all_fields if f.get("name", "").lower() in SP_FIELD_NAMES]
    if not sp:
        sys.exit("No story point field found, please pass --sp-field.")
    spr = sprint_field or next((f["id"] for f in all_fields
                                if (f.get("schema") or {}).get("custom") == SPRINT_FIELD_TYPE), None)
    if not spr:
        print("Note: no sprint field found, sprints stay empty.", file=sys.stderr)
    return sp, spr


def is_task(fields):
    """Leave out sub-tasks and epics (and anything above)."""
    t = fields.get("issuetype") or {}
    return not t.get("subtask") and t.get("hierarchyLevel", 0) < EPIC_LEVEL


def epic_of(fields):
    p = fields.get("parent")
    if p and p.get("fields", {}).get("issuetype", {}).get("hierarchyLevel") == EPIC_LEVEL:
        return p["key"], p["fields"].get("summary", p["key"])
    return NO_EPIC


def to_sprint(s):
    return {"id": s["id"], "name": s["name"], "state": s.get("state", "future"),
            "start": (s.get("startDate") or "")[:10], "end": (s.get("endDate") or "")[:10]}


def to_task(issue, sp_fields, sprint_ids, default_estimate):
    f = issue["fields"]
    epic, epic_name = epic_of(f)
    est = next((f[k] for k in sp_fields if f.get(k) is not None), None)
    return {"key": issue["key"], "summary": f.get("summary", ""), "epic": epic, "epicName": epic_name,
            "status": f["status"]["name"],
            "cat": STATUS_CATEGORY.get(f["status"]["statusCategory"]["key"], "todo"),
            "assignee": (f.get("assignee") or {}).get("displayName", ""),
            "estimate": float(est) if est is not None else default_estimate,
            "estimated": est is not None,
            "sprints": sprint_ids}


def export(jira, jql, sp_fields, sprint_field, default_estimate):
    """Tasks and sprints (sorted by start date); each task's sprints in the same order."""
    fields = ["summary", "status", "assignee", "parent", "issuetype", *sp_fields]
    if sprint_field:
        fields.append(sprint_field)
    tasks, sprints = [], {}
    for issue in jira.search(jql, fields):
        if not is_task(issue["fields"]):
            continue
        own = (issue["fields"].get(sprint_field) or []) if sprint_field else []
        for s in own:
            sprints[s["id"]] = to_sprint(s)
        tasks.append(to_task(issue, sp_fields, [s["id"] for s in own], default_estimate))

    order = sorted(sprints.values(), key=lambda s: (s["start"] or "9999", s["id"]))
    rank = {s["id"]: n for n, s in enumerate(order)}
    for t in tasks:
        t["sprints"].sort(key=rank.get)
    return tasks, order


def positive(v):
    n = int(v)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def parse_args():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--jql", required=True, help="which tickets; epics are left out automatically")
    a.add_argument("--name", default="Project", help="project name for the heading")
    a.add_argument("--sp-field", action="append", help="field ID of the story points (repeatable); default: automatic")
    a.add_argument("--sprint-field", help="field ID of the sprint field; default: automatic")
    a.add_argument("--default-estimate", type=float, default=3,
                   help="assumed value for tasks without story points (shown hatched)")
    a.add_argument("--velocity-sprints", type=positive, default=3,
                   help="closed sprints averaged for the velocity (default: %(default)s)")
    a.add_argument("--range-sprints", type=positive,
                   help="closed sprints the forecast range picks the best/worst from (default: max(8, 2 x velocity sprints))")
    a.add_argument("--out", default="data/project.json", help="output file (default: %(default)s)")
    return a.parse_args()


def main():
    args = parse_args()
    base, email, token = (os.environ.get(k) for k in ("JIRA_URL", "JIRA_EMAIL", "JIRA_TOKEN"))
    if not (base and email and token):
        sys.exit("Set JIRA_URL, JIRA_EMAIL and JIRA_TOKEN.")
    jira = Jira(base, email, token)

    sp_fields, sprint_field = find_fields(jira, args.sp_field, args.sprint_field)
    tasks, sprints = export(jira, args.jql, sp_fields, sprint_field, args.default_estimate)

    data = {"project": args.name, "unit": "SP", "jiraUrl": jira.base,
            "generated": dt.datetime.now().strftime("%d %b %Y %H:%M"),
            "forecast": {"velocitySprints": args.velocity_sprints,
                         **({"rangeSprints": args.range_sprints} if args.range_sprints else {})},
            "sprints": sprints, "issues": tasks}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"{len(tasks)} tasks, {len(sprints)} sprints -> {out}")


if __name__ == "__main__":
    main()
