"""GitHub Issue helper CLI with AI/human comment classification and label guards."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal, Protocol, cast

ISSUE_MARKER = "<!-- agent-skill:issue-workflow -->"

AuthorType = Literal["ai", "bot", "human"]
AgentTag = Literal["issue-workflow", "none"]
IssueStateFilter = Literal["open", "closed", "all"]
CloseReason = Literal["completed", "not_planned", "duplicate"]

_AGENT_MARKERS = (ISSUE_MARKER,)
_LEGACY_ISSUE_MARKER_RE = re.compile(
    r"<!--\s*[a-z0-9._-]+-agent:issue[a-z0-9._:-]*\s*-->"
)
_BOT_LOGINS: frozenset[str] = frozenset({"github-actions", "github-actions[bot]"})
_AGENT_TAG_MARKERS: dict[str, str | None] = {
    "issue-workflow": ISSUE_MARKER,
    "none": None,
}
_CLOSE_REASON_MAP: dict[str, str] = {
    "completed": "completed",
    "not_planned": "not planned",
    "duplicate": "duplicate",
}
_LIST_FIELDS = "number,title,state,labels,assignees,url,createdAt,updatedAt"
_VIEW_FIELDS = (
    "number,title,state,stateReason,body,labels,assignees,milestone,author,"
    "url,createdAt,updatedAt,comments"
)


class GhCommandError(RuntimeError):
    """Raised when a ``gh`` CLI command or validation fails."""


class CommandRunner(Protocol):
    """Protocol for executing CLI commands with optional stdin input."""

    def run(self, args: list[str], stdin_text: str | None = None) -> str:
        """Execute a command and return its stdout text.

        Parameters
        ----------
        args : list[str]
            Command and arguments.
        stdin_text : str | None, optional
            UTF-8 text sent to standard input.

        Returns
        -------
        str
            Standard output returned by the command.
        """
        ...


class SubprocessCommandRunner:
    """Default ``CommandRunner`` backed by ``subprocess.run``."""

    def __init__(self, cwd: Path | None = None) -> None:
        """Initialize the runner with an optional working directory.

        Parameters
        ----------
        cwd : Path | None, optional
            Working directory passed to subprocess executions.
        """
        self._cwd = cwd

    def run(self, args: list[str], stdin_text: str | None = None) -> str:
        """Run a subprocess without invoking a shell.

        Parameters
        ----------
        args : list[str]
            Command and arguments.
        stdin_text : str | None, optional
            UTF-8 text sent to standard input.

        Returns
        -------
        str
            Captured standard output.

        Raises
        ------
        GhCommandError
            If the executable cannot be launched or exits with non-zero status.
        """
        try:
            completed = subprocess.run(
                args,
                input=stdin_text,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
                cwd=self._cwd,
            )
        except OSError as exc:
            raise GhCommandError(f"Failed to execute {' '.join(args)}: {exc}") from exc

        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            message = f"Command failed ({completed.returncode}): {' '.join(args)}"
            if detail:
                message = f"{message}: {detail}"
            raise GhCommandError(message)
        return completed.stdout


def _append_marker(body: str, marker: str | None) -> str:
    """Append an agent HTML marker idempotently to a comment body."""
    if marker is None:
        return body
    stripped = body.rstrip()
    if not stripped:
        return marker
    if stripped.endswith(marker):
        return stripped
    return f"{stripped}\n\n{marker}"


def _extract_login(node: object) -> str | None:
    """Extract a GitHub login string from an author/assignee object."""
    if isinstance(node, dict):
        login = node.get("login")
        if isinstance(login, str):
            return login
    return None


def _require_dict(value: object, context: str) -> dict[str, Any]:
    """Validate that a decoded JSON value is a dictionary."""
    if not isinstance(value, dict):
        raise GhCommandError(f"Expected JSON object for {context}")
    return cast(dict[str, Any], value)


def _require_list(value: object, context: str) -> list[Any]:
    """Validate that a decoded JSON value is a list."""
    if not isinstance(value, list):
        raise GhCommandError(f"Expected JSON array for {context}")
    return value


def _extract_label_names(raw_labels: object) -> list[str]:
    """Normalize a list of GitHub label objects or strings into label names."""
    labels_list = _require_list(raw_labels if raw_labels is not None else [], "labels")
    return [
        str(item["name"]) if isinstance(item, dict) and "name" in item else str(item)
        for item in labels_list
    ]


def _extract_assignee_logins(raw_assignees: object) -> list[str]:
    """Normalize a list of GitHub assignee objects into login strings."""
    assignees_list = _require_list(
        raw_assignees if raw_assignees is not None else [], "assignees"
    )
    logins: list[str] = []
    for item in assignees_list:
        login = _extract_login(item)
        if login is not None:
            logins.append(login)
    return logins


class GhIssueClient:
    """High-level wrapper over ``gh`` for GitHub Issue workflows."""

    def __init__(
        self,
        runner: CommandRunner | None = None,
        repo_root: Path | None = None,
    ) -> None:
        """Initialize the client.

        Parameters
        ----------
        runner : CommandRunner | None, optional
            Custom command runner for dependency injection in tests.
        repo_root : Path | None, optional
            Repository root used for subprocess execution.
        """
        self._repo_root = (repo_root or Path.cwd()).resolve()
        self._runner: CommandRunner = (
            runner
            if runner is not None
            else SubprocessCommandRunner(cwd=self._repo_root)
        )

    @staticmethod
    def classify_comment(body: str, author: str | None = None) -> AuthorType:
        """Classify a comment as ``"ai"``, ``"bot"``, or ``"human"``.

        Parameters
        ----------
        body : str
            Issue comment body text.
        author : str | None, optional
            GitHub author login name used to identify CI bot accounts.

        Returns
        -------
        Literal["ai", "bot", "human"]
            ``"ai"`` when an agent HTML marker is present, ``"bot"`` for known
            CI bot logins, else ``"human"``.
        """
        if any(marker in body for marker in _AGENT_MARKERS) or (
            _LEGACY_ISSUE_MARKER_RE.search(body) is not None
        ):
            return "ai"
        if author in _BOT_LOGINS:
            return "bot"
        return "human"

    def list_labels(self, limit: int = 200) -> list[dict[str, Any]]:
        """Fetch existing repository labels via ``gh label list``.

        Parameters
        ----------
        limit : int, optional
            Maximum number of labels to return.

        Returns
        -------
        list[dict[str, Any]]
            Normalized list of label dicts with ``name``, ``description``,
            and ``color`` keys.
        """
        if limit < 1:
            raise GhCommandError("limit must be a positive integer")
        raw = _require_list(
            self._run_json(
                [
                    "gh",
                    "label",
                    "list",
                    "--limit",
                    str(limit),
                    "--json",
                    "name,description,color",
                ]
            ),
            "labels",
        )
        labels: list[dict[str, Any]] = []
        for entry in raw:
            item = _require_dict(entry, "label")
            name = item.get("name")
            if not isinstance(name, str) or not name:
                continue
            labels.append(
                {
                    "name": name,
                    "description": str(item.get("description") or ""),
                    "color": str(item.get("color") or ""),
                }
            )
        return labels

    def list_issues(
        self,
        state: IssueStateFilter = "open",
        labels: list[str] | None = None,
        search: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List or search repository issues via ``gh issue list``.

        Parameters
        ----------
        state : Literal["open", "closed", "all"], optional
            Issue state filter.
        labels : list[str] | None, optional
            Optional label filters.
        search : str | None, optional
            Optional GitHub search query string.
        limit : int, optional
            Maximum number of issues to return.

        Returns
        -------
        list[dict[str, Any]]
            Normalized issue summaries.
        """
        if limit < 1:
            raise GhCommandError("limit must be a positive integer")
        args = [
            "gh",
            "issue",
            "list",
            "--state",
            state,
            "--limit",
            str(limit),
            "--json",
            _LIST_FIELDS,
        ]
        for label in labels or []:
            if label.strip():
                args.extend(["--label", label.strip()])
        if search is not None and search.strip():
            args.extend(["--search", search.strip()])

        raw = _require_list(self._run_json(args), "issues")
        issues: list[dict[str, Any]] = []
        for entry in raw:
            item = _require_dict(entry, "issue")
            issues.append(
                {
                    "number": item.get("number"),
                    "title": item.get("title"),
                    "state": item.get("state"),
                    "labels": _extract_label_names(item.get("labels")),
                    "assignees": _extract_assignee_logins(item.get("assignees")),
                    "url": item.get("url"),
                    "createdAt": item.get("createdAt"),
                    "updatedAt": item.get("updatedAt"),
                }
            )
        return issues

    def view_issue(self, issue_number: int) -> dict[str, Any]:
        """Fetch full issue details and normalized comments via ``gh issue view``.

        Parameters
        ----------
        issue_number : int
            GitHub issue number.

        Returns
        -------
        dict[str, Any]
            Normalized issue payload with ``comments[]`` classified by
            ``author_type``.
        """
        raw = _require_dict(
            self._run_json(
                [
                    "gh",
                    "issue",
                    "view",
                    str(issue_number),
                    "--json",
                    _VIEW_FIELDS,
                ]
            ),
            f"Issue #{issue_number}",
        )
        raw_comments = _require_list(
            raw.get("comments") if raw.get("comments") is not None else [],
            f"Issue #{issue_number} comments",
        )
        comments = [
            self._normalize_comment(_require_dict(node, "issue comment"))
            for node in raw_comments
        ]
        milestone_obj = raw.get("milestone")
        milestone_title = (
            str(milestone_obj["title"])
            if isinstance(milestone_obj, dict) and milestone_obj.get("title")
            else None
        )
        return {
            "number": raw.get("number"),
            "title": raw.get("title"),
            "state": raw.get("state"),
            "stateReason": raw.get("stateReason"),
            "author": _extract_login(raw.get("author")),
            "body": raw.get("body") if isinstance(raw.get("body"), str) else "",
            "labels": _extract_label_names(raw.get("labels")),
            "assignees": _extract_assignee_logins(raw.get("assignees")),
            "milestone": milestone_title,
            "url": raw.get("url"),
            "createdAt": raw.get("createdAt"),
            "updatedAt": raw.get("updatedAt"),
            "comments": comments,
        }

    def create_issue(
        self,
        title: str,
        body_file: Path,
        labels: list[str] | None = None,
        assignees: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a new GitHub issue after validating requested labels exist.

        Parameters
        ----------
        title : str
            Issue title.
        body_file : Path
            Path to a UTF-8 Markdown file containing the issue body.
        labels : list[str] | None, optional
            Labels to attach; each must already exist in the repository.
        assignees : list[str] | None, optional
            Optional GitHub logins to assign.

        Returns
        -------
        dict[str, Any]
            Created issue summary including ``url`` and parsed ``number``.
        """
        clean_title = title.strip()
        if not clean_title:
            raise GhCommandError("Issue title must not be empty")
        if not body_file.is_file():
            raise GhCommandError(f"Body file not found: {body_file}")

        clean_labels = [label.strip() for label in (labels or []) if label.strip()]
        if clean_labels:
            existing = {entry["name"] for entry in self.list_labels()}
            missing = [label for label in clean_labels if label not in existing]
            if missing:
                missing_str = ", ".join(missing)
                raise GhCommandError(
                    f"Labels do not exist in repository: {missing_str}"
                )

        args = [
            "gh",
            "issue",
            "create",
            "--title",
            clean_title,
            "--body-file",
            str(body_file),
        ]
        for label in clean_labels:
            args.extend(["--label", label])
        for assignee in assignees or []:
            if assignee.strip():
                args.extend(["--assignee", assignee.strip()])

        output = self._runner.run(args).strip()
        url = output.splitlines()[-1].strip() if output else ""
        number = self._parse_issue_number_from_url(url)
        return {
            "number": number,
            "title": clean_title,
            "labels": clean_labels,
            "url": url,
        }

    def comment_issue(
        self,
        issue_number: int,
        body: str,
        agent_tag: AgentTag = "issue-workflow",
    ) -> dict[str, Any]:
        """Post a comment on an issue via stdin ``--body-file -``.

        Parameters
        ----------
        issue_number : int
            GitHub issue number.
        body : str
            Markdown comment body text.
        agent_tag : Literal["issue-workflow", "none"], optional
            Marker tag appended to the comment body.

        Returns
        -------
        dict[str, Any]
            Result summary including ``issue``, ``agent_tag``, and ``url``.
        """
        marker = self._resolve_agent_marker(agent_tag)
        if not body.strip():
            raise GhCommandError("Comment body must not be empty")
        final_body = _append_marker(body, marker)

        output = self._runner.run(
            ["gh", "issue", "comment", str(issue_number), "--body-file", "-"],
            stdin_text=final_body,
        ).strip()
        url = output.splitlines()[-1].strip() if output else ""
        return {
            "issue": issue_number,
            "agent_tag": agent_tag,
            "url": url,
        }

    def close_issue(
        self,
        issue_number: int,
        reason: CloseReason = "completed",
        duplicate_of: str | None = None,
        comment: str | None = None,
        agent_tag: AgentTag = "issue-workflow",
    ) -> dict[str, Any]:
        """Close an issue idempotently with an optional tagged comment.

        Parameters
        ----------
        issue_number : int
            GitHub issue number.
        reason : Literal["completed", "not_planned", "duplicate"], optional
            GitHub close reason.
        duplicate_of : str | None, optional
            Optional target issue number or URL when closing as a duplicate.
        comment : str | None, optional
            Optional explanatory comment posted before closing.
        agent_tag : Literal["issue-workflow", "none"], optional
            Marker tag appended to ``comment`` when provided.

        Returns
        -------
        dict[str, Any]
            Close result including ``already_closed`` and ``comment_posted``.
        """
        gh_reason = _CLOSE_REASON_MAP.get(reason)
        if gh_reason is None:
            valid = ", ".join(_CLOSE_REASON_MAP)
            raise GhCommandError(
                f"Invalid close reason '{reason}'; expected one of: {valid}"
            )
        clean_duplicate_of = duplicate_of.strip() if duplicate_of is not None else None
        if clean_duplicate_of == "":
            clean_duplicate_of = None
        if clean_duplicate_of is not None and reason != "duplicate":
            raise GhCommandError("--duplicate-of requires --reason duplicate")
        self._resolve_agent_marker(agent_tag)

        issue = self.view_issue(issue_number)
        if str(issue.get("state", "")).upper() == "CLOSED":
            return {
                "issue": issue_number,
                "state": "CLOSED",
                "already_closed": True,
                "reason": reason,
                "duplicate_of": clean_duplicate_of,
                "comment_posted": False,
                "url": issue.get("url"),
            }

        comment_result: dict[str, Any] | None = None
        if comment is not None and comment.strip():
            comment_result = self.comment_issue(
                issue_number=issue_number,
                body=comment,
                agent_tag=agent_tag,
            )

        close_args = ["gh", "issue", "close", str(issue_number), "--reason", gh_reason]
        if clean_duplicate_of is not None:
            close_args.extend(["--duplicate-of", clean_duplicate_of])
        self._runner.run(close_args)
        return {
            "issue": issue_number,
            "state": "CLOSED",
            "already_closed": False,
            "reason": reason,
            "duplicate_of": clean_duplicate_of,
            "comment_posted": comment_result is not None,
            "comment_url": comment_result["url"] if comment_result else None,
            "url": issue.get("url"),
        }

    def reopen_issue(
        self,
        issue_number: int,
        comment: str | None = None,
        agent_tag: AgentTag = "issue-workflow",
    ) -> dict[str, Any]:
        """Reopen a closed issue idempotently with an optional tagged comment.

        Parameters
        ----------
        issue_number : int
            GitHub issue number.
        comment : str | None, optional
            Optional comment posted after reopening.
        agent_tag : Literal["issue-workflow", "none"], optional
            Marker tag appended to ``comment`` when provided.

        Returns
        -------
        dict[str, Any]
            Reopen result including ``already_open`` and ``comment_posted``.
        """
        self._resolve_agent_marker(agent_tag)

        issue = self.view_issue(issue_number)
        if str(issue.get("state", "")).upper() == "OPEN":
            return {
                "issue": issue_number,
                "state": "OPEN",
                "already_open": True,
                "comment_posted": False,
                "url": issue.get("url"),
            }

        self._runner.run(["gh", "issue", "reopen", str(issue_number)])
        comment_result: dict[str, Any] | None = None
        if comment is not None and comment.strip():
            comment_result = self.comment_issue(
                issue_number=issue_number,
                body=comment,
                agent_tag=agent_tag,
            )
        return {
            "issue": issue_number,
            "state": "OPEN",
            "already_open": False,
            "comment_posted": comment_result is not None,
            "comment_url": comment_result["url"] if comment_result else None,
            "url": issue.get("url"),
        }

    def _resolve_agent_marker(self, agent_tag: str) -> str | None:
        """Validate ``agent_tag`` and return its HTML marker string."""
        if agent_tag not in _AGENT_TAG_MARKERS:
            valid = ", ".join(_AGENT_TAG_MARKERS)
            raise GhCommandError(
                f"Invalid agent_tag '{agent_tag}'; expected one of: {valid}"
            )
        return _AGENT_TAG_MARKERS[agent_tag]

    def _run_json(self, args: list[str], stdin_text: str | None = None) -> object:
        """Execute a command and decode its stdout as JSON."""
        output = self._runner.run(args, stdin_text=stdin_text)
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise GhCommandError(
                f"Invalid JSON returned by {' '.join(args)}: {exc}"
            ) from exc

    def _normalize_comment(self, node: dict[str, Any]) -> dict[str, Any]:
        """Normalize an issue comment object and attach ``author_type``."""
        body = node.get("body")
        body_text = body if isinstance(body, str) else ""
        author_login = _extract_login(node.get("author"))
        return {
            "id": node.get("id"),
            "author": author_login,
            "author_type": self.classify_comment(body_text, author=author_login),
            "body": body_text,
            "createdAt": node.get("createdAt"),
            "url": node.get("url"),
        }

    @staticmethod
    def _parse_issue_number_from_url(url: str) -> int | None:
        """Extract the trailing integer issue number from a GitHub issue URL."""
        match = re.search(r"/issues/(\d+)$", url.strip())
        return int(match.group(1)) if match is not None else None


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``gh_issue.py``."""
    parser = argparse.ArgumentParser(
        prog="python3 scripts/gh_issue.py",
        description="GitHub Issue helper CLI for agent Issue workflows.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    labels_parser = subparsers.add_parser(
        "labels",
        help="List existing labels in the repository.",
    )
    labels_parser.add_argument("--limit", type=int, default=200)

    list_parser = subparsers.add_parser(
        "list",
        help="List or search repository issues.",
    )
    list_parser.add_argument(
        "--state",
        choices=("open", "closed", "all"),
        default="open",
    )
    list_parser.add_argument("--label", action="append", default=[])
    list_parser.add_argument("--search", type=str, default=None)
    list_parser.add_argument("--limit", type=int, default=50)

    view_parser = subparsers.add_parser(
        "view",
        help="View issue details and classified comments.",
    )
    view_parser.add_argument("--issue", type=int, required=True)

    create_parser = subparsers.add_parser(
        "create",
        help="Create a new issue after validating requested labels exist.",
    )
    create_parser.add_argument("--title", type=str, required=True)
    create_parser.add_argument("--body-file", type=Path, required=True)
    create_parser.add_argument("--label", action="append", default=[])
    create_parser.add_argument("--assignee", action="append", default=[])

    comment_parser = subparsers.add_parser(
        "comment",
        help="Post a comment on an issue with an agent HTML marker.",
    )
    comment_parser.add_argument("--issue", type=int, required=True)
    comment_body_group = comment_parser.add_mutually_exclusive_group(required=True)
    comment_body_group.add_argument("--body", type=str)
    comment_body_group.add_argument("--body-file", type=Path)
    comment_parser.add_argument(
        "--agent-tag",
        choices=("issue-workflow", "none"),
        default="issue-workflow",
    )

    close_parser = subparsers.add_parser(
        "close",
        help="Close an issue idempotently with an optional tagged comment.",
    )
    close_parser.add_argument("--issue", type=int, required=True)
    close_parser.add_argument(
        "--reason",
        choices=("completed", "not_planned", "duplicate"),
        default="completed",
    )
    close_parser.add_argument("--duplicate-of", type=str, default=None)
    close_parser.add_argument("--comment", type=str, default=None)
    close_parser.add_argument(
        "--agent-tag",
        choices=("issue-workflow", "none"),
        default="issue-workflow",
    )

    reopen_parser = subparsers.add_parser(
        "reopen",
        help="Reopen a closed issue idempotently with an optional tagged comment.",
    )
    reopen_parser.add_argument("--issue", type=int, required=True)
    reopen_parser.add_argument("--comment", type=str, default=None)
    reopen_parser.add_argument(
        "--agent-tag",
        choices=("issue-workflow", "none"),
        default="issue-workflow",
    )

    return parser


def _dispatch(args: argparse.Namespace, client: GhIssueClient) -> object:
    """Dispatch parsed CLI arguments to ``GhIssueClient`` methods."""
    command = str(args.command)
    if command == "labels":
        return client.list_labels(limit=args.limit)
    if command == "list":
        return client.list_issues(
            state=args.state,
            labels=list(args.label),
            search=args.search,
            limit=args.limit,
        )
    if command == "view":
        return client.view_issue(args.issue)
    if command == "create":
        return client.create_issue(
            title=args.title,
            body_file=args.body_file,
            labels=list(args.label),
            assignees=list(args.assignee),
        )
    if command == "comment":
        body = (
            str(args.body)
            if args.body is not None
            else Path(args.body_file).read_text(encoding="utf-8")
        )
        return client.comment_issue(
            issue_number=args.issue,
            body=body,
            agent_tag=args.agent_tag,
        )
    if command == "close":
        return client.close_issue(
            issue_number=args.issue,
            reason=args.reason,
            duplicate_of=args.duplicate_of,
            comment=args.comment,
            agent_tag=args.agent_tag,
        )
    if command == "reopen":
        return client.reopen_issue(
            issue_number=args.issue,
            comment=args.comment,
            agent_tag=args.agent_tag,
        )
    raise GhCommandError(f"Unknown subcommand: {command}")


def main(argv: list[str] | None = None) -> int:
    """Run the ``gh_issue.py`` CLI and return a process exit code.

    Parameters
    ----------
    argv : list[str] | None, optional
        Command-line arguments excluding the program name.

    Returns
    -------
    int
        ``0`` on success, ``1`` on command or validation errors.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    client = GhIssueClient()
    try:
        result = _dispatch(args, client)
    except (GhCommandError, OSError, json.JSONDecodeError, ValueError) as exc:
        error_payload = {"error": str(exc), "code": "GH_COMMAND_ERROR"}
        print(
            json.dumps(error_payload, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
