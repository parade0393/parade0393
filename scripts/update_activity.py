"""Refresh the marked README sections from GitHub's public user event feed."""

import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

USER = "parade0393"
HOME_REPO = f"{USER}/{USER}"
START = "<!-- ACTIVITY:START -->"
END = "<!-- ACTIVITY:END -->"
MAX_ITEMS = 5
ROOT = Path(__file__).resolve().parents[1]

LABELS = {
    ("PushEvent", ""): ("Pushed commits to", "推送提交至"),
    ("PullRequestEvent", "opened"): ("Opened pull request", "开启拉取请求"),
    ("PullRequestEvent", "merged"): ("Merged pull request", "合并拉取请求"),
    ("PullRequestEvent", "closed"): ("Closed pull request", "关闭拉取请求"),
    ("IssuesEvent", "opened"): ("Opened issue", "创建议题"),
    ("IssuesEvent", "closed"): ("Closed issue", "关闭议题"),
    ("IssueCommentEvent", "created"): ("Commented on", "评论了"),
    ("ReleaseEvent", "published"): ("Published a release in", "发布了新版本于"),
}


def fetch_events():
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-profile-activity",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token := os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    events = []
    for page in (1, 2, 3):
        url = f"https://api.github.com/users/{USER}/events/public?per_page=30&page={page}"
        with urlopen(Request(url, headers=headers), timeout=20) as response:
            batch = json.load(response)
            has_next = 'rel="next"' in response.headers.get("Link", "")
        if not isinstance(batch, list):
            raise ValueError("GitHub returned an unexpected event response")
        events.extend(batch)
        if not has_next or len(activity_rows(events)) >= MAX_ITEMS:
            break
    return events


def activity_rows(events):
    rows = []
    seen = set()
    for event in sorted(events, key=lambda item: item["created_at"], reverse=True):
        name = event.get("repo", {}).get("name", "")
        if (
            event.get("public") is not True
            or event.get("actor", {}).get("login", "").casefold() != USER
            or name.casefold() == HOME_REPO
            or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name)
            or name.rsplit("/", 1)[1] in (".", "..")
        ):
            continue

        kind = event.get("type")
        payload = event.get("payload") or {}
        action = payload.get("action", "") if kind != "PushEvent" else ""
        pr = payload.get("pull_request") or {}
        if kind == "PullRequestEvent" and action == "closed" and pr.get("merged"):
            action = "merged"
        labels = LABELS.get((kind, action))
        if not labels:
            continue

        url = f"https://github.com/{name}"
        label = name
        issue = payload.get("issue") or {}
        if kind in ("PullRequestEvent", "IssuesEvent", "IssueCommentEvent"):
            number = pr.get("number") or payload.get("number") or issue.get("number")
            if type(number) is int and number > 0:
                section = "pull" if kind == "PullRequestEvent" or issue.get("pull_request") else "issues"
                url += f"/{section}/{number}"
                label += f"#{number}"
                comment_id = (payload.get("comment") or {}).get("id")
                if kind == "IssueCommentEvent" and type(comment_id) is int and comment_id > 0:
                    url += f"#issuecomment-{comment_id}"
        elif kind == "ReleaseEvent":
            url += "/releases"
        elif kind == "PushEvent":
            head = payload.get("head", "")
            if re.fullmatch(r"[0-9a-f]{40}", head) and head != "0" * 40:
                url += f"/commit/{head}"

        date = datetime.fromisoformat(event["created_at"]).date().isoformat()
        key = (labels, label, date)
        if key in seen:
            continue
        seen.add(key)
        rows.append((date, labels, label, url))
        if len(rows) == MAX_ITEMS:
            break
    return rows


def updated_text(text, lines):
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("Expected one ordered pair of activity markers")
    before, remaining = text.split(START)
    _, after = remaining.split(END)
    return f"{before}{START}\n{lines}\n{END}{after}"


def main():
    rows = activity_rows(fetch_events())
    pending = []
    for index, (filename, empty) in enumerate((
        ("README.md", "No matching public events in the recent GitHub feed."),
        ("README.zh-CN.md", "近期 GitHub 公开活动中暂无符合条件的事件。"),
    )):
        path = ROOT / filename
        current = path.read_text(encoding="utf-8")
        lines = "\n".join(
            f"- {date} · {labels[index]} [{label}]({url})"
            for date, labels, label, url in rows
        ) or empty
        result = updated_text(current, lines)
        if result != current:
            pending.append((path, result))

    for path, result in pending:
        path.write_text(result, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
