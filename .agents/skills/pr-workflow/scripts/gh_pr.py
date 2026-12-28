"""GitHub PR and GraphQL helper CLI with AI/human thread classification."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal, Protocol, cast
from urllib.parse import quote

REVIEW_MARKER = "<!-- agent-skill:pr-review -->"
COMMENTS_MARKER = "<!-- agent-skill:pr-comments -->"

AuthorType = Literal["ai", "bot", "human"]
AgentTag = Literal["pr-comments", "pr-review", "none"]

_AGENT_MARKERS = (REVIEW_MARKER, COMMENTS_MARKER)
_LEGACY_AGENT_MARKER_RE = re.compile(
    r"<!--\s*[a-z0-9._-]+-agent:(?:pr-review|pr-comments)\s*-->"
)
_BOT_LOGINS: frozenset[str] = frozenset({"github-actions", "github-actions[bot]"})
_AGENT_TAG_MARKERS: dict[str, str | None] = {
    "pr-review": REVIEW_MARKER,
    "pr-comments": COMMENTS_MARKER,
    "none": None,
}
_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_OUT_OF_DIFF_HEADING = "### 差分外箇所への指摘"
_CHECKS_BASE_FIELDS = (
    "number,title,state,headRefName,headRefOid,baseRefName,labels,mergeable,url"
)
_CHECKS_FIELDS = f"{_CHECKS_BASE_FIELDS},statusCheckRollup"

_REVIEW_THREADS_QUERY = """
query($owner: String!, $repo: String!, $pr: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $pr) {
      reviewThreads(first: 100, after: $cursor) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          isResolved
          isOutdated
          path
          line
          originalLine
          comments(first: 100) {
            pageInfo {
              hasNextPage
              endCursor
            }
            nodes {
              id
              databaseId
              body
              author {
                login
              }
              createdAt
              updatedAt
              url
            }
          }
        }
      }
    }
  }
}
"""

_THREAD_COMMENTS_QUERY = """
query($threadId: ID!, $cursor: String) {
  node(id: $threadId) {
    ... on PullRequestReviewThread {
      comments(first: 100, after: $cursor) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          databaseId
          body
          author {
            login
          }
          createdAt
          updatedAt
          url
        }
      }
    }
  }
}
"""

_THREAD_DETAIL_QUERY = """
query($threadId: ID!, $cursor: String) {
  node(id: $threadId) {
    ... on PullRequestReviewThread {
      id
      isResolved
      comments(first: 100, after: $cursor) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          databaseId
          body
          author {
            login
          }
          createdAt
          updatedAt
          url
        }
      }
    }
  }
}
"""

_ISSUE_COMMENTS_QUERY = """
query($owner: String!, $repo: String!, $pr: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $pr) {
      comments(first: 100, after: $cursor) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          databaseId
          body
          author {
            login
          }
          createdAt
          updatedAt
          url
        }
      }
    }
  }
}
"""

_REVIEWS_QUERY = """
query($owner: String!, $repo: String!, $pr: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $pr) {
      reviews(first: 100, after: $cursor) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          databaseId
          state
          body
          author {
            login
          }
          submittedAt
          url
        }
      }
    }
  }
}
"""

_REPLY_THREAD_MUTATION = """
mutation($threadId: ID!, $body: String!) {
  addPullRequestReviewThreadReply(
    input: { pullRequestReviewThreadId: $threadId, body: $body }
  ) {
    comment {
      id
      databaseId
      url
      body
      createdAt
      author {
        login
      }
    }
  }
}
"""

_RESOLVE_THREAD_MUTATION = """
mutation($threadId: ID!) {
  resolveReviewThread(input: { threadId: $threadId }) {
    thread {
      id
      isResolved
    }
  }
}
"""


class GhCommandError(RuntimeError):
    """Raised when a ``gh``/``git`` CLI command or validation fails."""


class HumanThreadGuardError(RuntimeError):
    """Raised when resolving a human-involved thread without ``force_human``."""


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


class DiffLineParser:
    """Parser for extracting valid RIGHT-side line numbers from unified diffs."""

    @staticmethod
    def parse_right_side_lines(patch: str | None) -> set[int]:
        """Extract all commentable RIGHT-side line numbers from a file patch.

        Parameters
        ----------
        patch : str | None
            Unified diff patch text returned by GitHub's PR files endpoint,
            or ``None`` for binary or patchless files.

        Returns
        -------
        set[int]
            Set of 1-indexed line numbers valid for RIGHT-side inline comments.
        """
        if not patch:
            return set()

        valid_lines: set[int] = set()
        right_line: int | None = None
        for raw_line in patch.splitlines():
            match = _HUNK_HEADER_RE.match(raw_line)
            if match is not None:
                right_line = int(match.group(1))
                continue
            if right_line is None:
                continue
            if raw_line.startswith(("\\", "-")):
                continue
            if raw_line.startswith(("+", " ")):
                valid_lines.add(right_line)
                right_line += 1
        return valid_lines


def _append_marker(body: str, marker: str | None) -> str:
    """Append an agent HTML marker idempotently to a comment body.

    Parameters
    ----------
    body : str
        Original comment or review body.
    marker : str | None
        HTML marker to append, or ``None`` to leave the body unchanged.

    Returns
    -------
    str
        Body ending with ``marker`` at most once.
    """
    if marker is None:
        return body
    stripped = body.rstrip()
    if not stripped:
        return marker
    if stripped.endswith(marker):
        return stripped
    return f"{stripped}\n\n{marker}"


def _strip_trailing_marker(body: str, marker: str) -> str:
    """Remove a trailing agent marker before appending extra markdown sections.

    Parameters
    ----------
    body : str
        Text that may end with ``marker``.
    marker : str
        Marker string to remove from the end.

    Returns
    -------
    str
        Text without the trailing marker.
    """
    stripped = body.rstrip()
    if stripped.endswith(marker):
        return stripped[: -len(marker)].rstrip()
    return stripped


def _extract_author_login(author: object) -> str | None:
    """Extract the login name from a GraphQL author object."""
    if isinstance(author, dict):
        login = author.get("login")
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


def _extract_page_info(
    connection: dict[str, Any],
    context: str,
) -> tuple[bool, str | None]:
    """Extract ``(hasNextPage, endCursor)`` from a GraphQL connection."""
    page_info = _require_dict(connection.get("pageInfo"), f"{context}.pageInfo")
    has_next = bool(page_info.get("hasNextPage"))
    raw_cursor = page_info.get("endCursor")
    end_cursor = raw_cursor if isinstance(raw_cursor, str) else None
    return has_next, end_cursor


def _advance_cursor(
    has_next: bool,
    end_cursor: str | None,
    seen_cursors: set[str],
    context: str,
) -> str | None:
    """Validate pagination progress and return the next cursor or ``None``."""
    if not has_next:
        return None
    if not end_cursor or end_cursor in seen_cursors:
        raise GhCommandError(f"Invalid pagination cursor while reading {context}")
    seen_cursors.add(end_cursor)
    return end_cursor


def _is_empty_wrapper_review(node: dict[str, Any]) -> bool:
    """Return True for empty ``COMMENTED`` wrapper reviews created by replies."""
    state: object = node.get("state")
    body: object = node.get("body")
    body_text = body if isinstance(body, str) else ""
    return isinstance(state, str) and state == "COMMENTED" and body_text.strip() == ""


def _is_permission_error(message: str) -> bool:
    """Return True when a GitHub API error message indicates missing permissions."""
    return (
        "Resource not accessible" in message
        or "HTTP 403" in message
        or "403 Forbidden" in message
    )


def _compute_thread_flags(comments: list[dict[str, Any]]) -> tuple[AuthorType, bool]:
    """Compute ``(origin, has_human_comment)`` from normalized thread comments."""
    if not comments:
        return "human", False
    first_type = comments[0].get("author_type")
    origin: AuthorType
    if first_type == "ai":
        origin = "ai"
    elif first_type == "bot":
        origin = "bot"
    else:
        origin = "human"
    has_human_comment = any(item.get("author_type") == "human" for item in comments)
    return origin, has_human_comment


def _format_out_of_diff_section(items: list[dict[str, Any]]) -> str:
    """Format out-of-diff inline review comments as a Markdown section."""
    lines = [_OUT_OF_DIFF_HEADING, ""]
    for item in items:
        path = str(item["path"])
        line = int(item["line"])
        start_line = item.get("start_line")
        location = (
            f"{path}:{int(start_line)}-{line}"
            if isinstance(start_line, int) and not isinstance(start_line, bool)
            else f"{path}:{line}"
        )
        clean_body = _strip_trailing_marker(str(item["body"]), REVIEW_MARKER)
        body_lines = clean_body.splitlines()
        if not body_lines:
            lines.append(f"- `{location}`:")
        else:
            lines.append(f"- `{location}`: {body_lines[0]}")
            lines.extend(f"  {extra}" for extra in body_lines[1:])
    return "\n".join(lines)


class GhPrClient:
    """High-level wrapper over ``gh`` and ``git`` for PR workflows."""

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
            Repository root used for subprocess execution and path validation.
        """
        self._repo_root = (repo_root or Path.cwd()).resolve()
        self._runner: CommandRunner = (
            runner
            if runner is not None
            else SubprocessCommandRunner(cwd=self._repo_root)
        )
        self._repo_name_with_owner: str | None = None

    @staticmethod
    def classify_comment(body: str, author: str | None = None) -> AuthorType:
        """Classify a comment as ``"ai"``, ``"bot"``, or ``"human"``.

        Parameters
        ----------
        body : str
            Comment or review body text.
        author : str | None, optional
            GitHub author login name used to identify CI bot accounts such as
            ``github-actions`` / ``github-actions[bot]``.

        Returns
        -------
        Literal["ai", "bot", "human"]
            ``"ai"`` when an agent HTML marker is present, ``"bot"`` for known
            CI bot logins, else ``"human"``.
        """
        if any(marker in body for marker in _AGENT_MARKERS) or (
            _LEGACY_AGENT_MARKER_RE.search(body) is not None
        ):
            return "ai"
        if author in _BOT_LOGINS:
            return "bot"
        return "human"

    def list_threads(
        self,
        pr_number: int,
        unresolved_only: bool = False,
    ) -> dict[str, Any]:
        """Fetch review threads, issue comments, and filtered reviews for a PR.

        Parameters
        ----------
        pr_number : int
            Pull request number.
        unresolved_only : bool, optional
            When True, exclude threads where ``isResolved`` is True.

        Returns
        -------
        dict[str, Any]
            Normalized JSON payload containing ``reviewThreads``, ``comments``,
            and ``reviews``.
        """
        owner, repo = self._get_repo_owner_and_name()
        threads = self._fetch_review_threads(owner, repo, pr_number)
        if unresolved_only:
            threads = [thread for thread in threads if not thread["isResolved"]]
        issue_comments = self._fetch_issue_comments(owner, repo, pr_number)
        reviews = self._fetch_reviews(owner, repo, pr_number)
        return {
            "pr": pr_number,
            "reviewThreads": threads,
            "comments": issue_comments,
            "reviews": reviews,
        }

    def get_checks(self, pr_number: int) -> dict[str, Any]:
        """Fetch PR metadata and CI check rollup via ``gh pr view``.

        When GraphQL ``statusCheckRollup`` is blocked by token permissions,
        falls back to the REST Actions runs/jobs API. If that also returns a
        permission error (HTTP 403), PR metadata is still returned with
        ``statusCheckRollup: []`` and ``statusCheckRollupError``.

        Parameters
        ----------
        pr_number : int
            Pull request number.

        Returns
        -------
        dict[str, Any]
            Normalized PR metadata and ``statusCheckRollup`` list (plus
            ``statusCheckRollupError`` when neither API is permitted).
        """
        use_actions_fallback = False
        try:
            raw = _require_dict(
                self._run_json(
                    ["gh", "pr", "view", str(pr_number), "--json", _CHECKS_FIELDS]
                ),
                f"PR #{pr_number} checks",
            )
        except GhCommandError as exc:
            message = str(exc)
            if "statusCheckRollup" not in message and not _is_permission_error(message):
                raise
            raw = _require_dict(
                self._run_json(
                    [
                        "gh",
                        "pr",
                        "view",
                        str(pr_number),
                        "--json",
                        _CHECKS_BASE_FIELDS,
                    ]
                ),
                f"PR #{pr_number} checks",
            )
            use_actions_fallback = True
        raw_labels = raw.get("labels")
        labels_list = _require_list(
            raw_labels if raw_labels is not None else [], "labels"
        )
        labels = [
            str(item["name"])
            if isinstance(item, dict) and "name" in item
            else str(item)
            for item in labels_list
        ]
        head_ref_oid = raw.get("headRefOid")
        rollup_error: str | None = None
        if use_actions_fallback:
            if isinstance(head_ref_oid, str) and head_ref_oid.strip():
                try:
                    rollup = self._fetch_actions_check_runs(head_ref_oid)
                except GhCommandError as fallback_exc:
                    if not _is_permission_error(str(fallback_exc)):
                        raise
                    rollup = []
                    rollup_error = (
                        "CI ステータスを取得できませんでした"
                        "（Checks: Read または Actions: Read 権限が必要です）: "
                        f"{fallback_exc}"
                    )
            else:
                rollup = []
        else:
            raw_rollup = raw.get("statusCheckRollup")
            rollup = _require_list(
                raw_rollup if raw_rollup is not None else [],
                "statusCheckRollup",
            )
        result: dict[str, Any] = {
            "number": raw.get("number"),
            "title": raw.get("title"),
            "state": raw.get("state"),
            "headRefName": raw.get("headRefName"),
            "headRefOid": head_ref_oid,
            "baseRefName": raw.get("baseRefName"),
            "labels": labels,
            "mergeable": raw.get("mergeable"),
            "url": raw.get("url"),
            "statusCheckRollup": rollup,
        }
        if rollup_error is not None:
            result["statusCheckRollupError"] = rollup_error
        return result

    def submit_review(
        self,
        pr_number: int,
        body: str,
        comments: list[dict[str, Any]] | None = None,
        strict: bool = False,
    ) -> dict[str, Any]:
        """Submit a single ``COMMENT`` review with optional inline comments.

        Comments pointing outside the PR's valid RIGHT-side diff lines are
        moved into the review body under ``### 差分外箇所への指摘`` unless
        ``strict`` is True.

        Parameters
        ----------
        pr_number : int
            Pull request number.
        body : str
            Review summary markdown body.
        comments : list[dict[str, Any]] | None, optional
            Inline comment objects containing ``path``, ``line``, and ``body``.
        strict : bool, optional
            When True, raise ``GhCommandError`` instead of moving out-of-diff
            comments into the review body.

        Returns
        -------
        dict[str, Any]
            Result summary including API response and comment counts.

        Raises
        ------
        GhCommandError
            If validation fails or ``strict`` rejects an out-of-diff comment.
        """
        owner, repo = self._get_repo_owner_and_name()
        head_sha = self._fetch_head_sha(pr_number)
        valid_comments: list[dict[str, Any]] = []
        out_of_diff_comments: list[dict[str, Any]] = []

        if comments:
            valid_lines_by_path = self._fetch_valid_diff_lines(owner, repo, pr_number)
            valid_comments, out_of_diff_comments = self._partition_review_comments(
                comments,
                valid_lines_by_path,
            )

        if out_of_diff_comments and strict:
            locations = ", ".join(
                f"{item['path']}:{item['line']}" for item in out_of_diff_comments
            )
            raise GhCommandError(
                f"Inline review comments are outside PR diff lines: {locations}"
            )

        review_body = _strip_trailing_marker(body, REVIEW_MARKER)
        if out_of_diff_comments:
            fallback_section = _format_out_of_diff_section(out_of_diff_comments)
            review_body = (
                f"{review_body}\n\n{fallback_section}"
                if review_body
                else fallback_section
            )
        final_body = _append_marker(review_body, REVIEW_MARKER)

        payload: dict[str, Any] = {
            "commit_id": head_sha,
            "event": "COMMENT",
            "body": final_body,
        }
        if valid_comments:
            payload["comments"] = valid_comments

        response = _require_dict(
            self._run_json(
                [
                    "gh",
                    "api",
                    "--method",
                    "POST",
                    f"repos/{owner}/{repo}/pulls/{pr_number}/reviews",
                    "--input",
                    "-",
                ],
                stdin_text=json.dumps(payload, ensure_ascii=False),
            ),
            f"POST reviews for PR #{pr_number}",
        )
        return {
            "pr": pr_number,
            "commit_id": head_sha,
            "event": "COMMENT",
            "review": response,
            "inline_comment_count": len(valid_comments),
            "moved_to_body_count": len(out_of_diff_comments),
            "moved_to_body": [
                {"path": item["path"], "line": item["line"]}
                for item in out_of_diff_comments
            ],
        }

    def reply_thread(
        self,
        pr_number: int,
        thread_id: str,
        body: str,
        agent_tag: AgentTag = "pr-comments",
    ) -> dict[str, Any]:
        """Reply to a pull request review thread via GraphQL.

        Parameters
        ----------
        pr_number : int
            Pull request number associated with the thread.
        thread_id : str
            GraphQL node ID of the ``PullRequestReviewThread``.
        body : str
            Reply body text.
        agent_tag : Literal["pr-comments", "pr-review", "none"], optional
            Marker tag appended to the reply body.

        Returns
        -------
        dict[str, Any]
            Normalized reply result including ``pr`` and created ``comment``.
        """
        marker = self._resolve_agent_marker(agent_tag)
        if not body.strip():
            raise GhCommandError("Reply body must not be empty")
        final_body = _append_marker(body, marker)

        data = self._run_graphql(
            _REPLY_THREAD_MUTATION,
            {"threadId": thread_id, "body": final_body},
        )
        reply_payload = _require_dict(
            data.get("addPullRequestReviewThreadReply"),
            "addPullRequestReviewThreadReply",
        )
        comment_node = _require_dict(
            reply_payload.get("comment"),
            "addPullRequestReviewThreadReply.comment",
        )
        return {
            "pr": pr_number,
            "thread_id": thread_id,
            "agent_tag": agent_tag,
            "comment": self._normalize_comment(comment_node),
        }

    def resolve_thread(
        self,
        pr_number: int,
        thread_id: str,
        comment: str | None = None,
        agent_tag: AgentTag = "pr-review",
        force_human: bool = False,
    ) -> dict[str, Any]:
        """Resolve a review thread after checking for human participation.

        Parameters
        ----------
        pr_number : int
            Pull request number associated with the thread.
        thread_id : str
            GraphQL node ID of the ``PullRequestReviewThread``.
        comment : str | None, optional
            Optional reply comment posted immediately before resolving.
        agent_tag : Literal["pr-review", "pr-comments", "none"], optional
            Marker tag appended to ``comment`` when provided.
        force_human : bool, optional
            Allow resolving a thread containing human comments when True.

        Returns
        -------
        dict[str, Any]
            Normalized resolve result including ``already_resolved`` and
            ``has_human_comment``.

        Raises
        ------
        HumanThreadGuardError
            If the thread contains any human comment and ``force_human`` is False.
        """
        self._resolve_agent_marker(agent_tag)
        is_resolved, thread_comments = self._fetch_thread_detail(thread_id)
        origin, has_human_comment = _compute_thread_flags(thread_comments)

        if is_resolved:
            return {
                "pr": pr_number,
                "thread_id": thread_id,
                "isResolved": True,
                "already_resolved": True,
                "origin": origin,
                "has_human_comment": has_human_comment,
                "comment_posted": False,
            }

        if has_human_comment and not force_human:
            raise HumanThreadGuardError(
                f"Thread {thread_id} on PR #{pr_number} contains a human comment; "
                "pass --force-human only with explicit user approval."
            )

        reply_result: dict[str, Any] | None = None
        if comment is not None and comment.strip():
            reply_result = self.reply_thread(
                pr_number=pr_number,
                thread_id=thread_id,
                body=comment,
                agent_tag=agent_tag,
            )

        data = self._run_graphql(_RESOLVE_THREAD_MUTATION, {"threadId": thread_id})
        resolve_payload = _require_dict(
            data.get("resolveReviewThread"),
            "resolveReviewThread",
        )
        thread_node = _require_dict(
            resolve_payload.get("thread"),
            "resolveReviewThread.thread",
        )
        return {
            "pr": pr_number,
            "thread_id": thread_id,
            "isResolved": bool(thread_node.get("isResolved")),
            "already_resolved": False,
            "origin": origin,
            "has_human_comment": has_human_comment,
            "comment_posted": reply_result is not None,
            "reply": reply_result["comment"] if reply_result is not None else None,
        }

    def build_image_urls(
        self,
        paths: list[str],
        sha: str | None = None,
    ) -> list[dict[str, str]]:
        """Build GitHub blob ``?raw=true`` URLs for pushed image files.

        Parameters
        ----------
        paths : list[str]
            Repository-relative or absolute paths to image files inside the repo.
        sha : str | None, optional
            Commit ref to embed in the URLs; defaults to ``HEAD``.

        Returns
        -------
        list[dict[str, str]]
            List of dictionaries with ``path``, ``sha``, ``url``, ``alt``, and
            ``markdown`` keys.

        Raises
        ------
        GhCommandError
            If ``paths`` is empty, the commit is not pushed to ``origin``, or a
            path escapes the repository root or does not exist.
        """
        if not paths:
            raise GhCommandError("At least one image path is required")

        target_ref = sha if sha is not None else "HEAD"
        resolved_sha = self._runner.run(["git", "rev-parse", target_ref]).strip()
        if not resolved_sha:
            raise GhCommandError(f"Could not resolve commit ref: {target_ref}")

        branches_output = self._runner.run(
            ["git", "branch", "-r", "--contains", resolved_sha]
        )
        has_origin = any(
            line.strip().startswith("origin/") for line in branches_output.splitlines()
        )
        if not has_origin:
            raise GhCommandError(
                f"Commit {resolved_sha} is not pushed to origin; "
                "push it before generating image URLs."
            )

        validated: list[tuple[Path, str]] = []
        for raw_path in paths:
            candidate = Path(raw_path)
            resolved_path = (
                candidate.resolve()
                if candidate.is_absolute()
                else (self._repo_root / candidate).resolve()
            )
            try:
                rel_path = resolved_path.relative_to(self._repo_root)
            except ValueError as exc:
                raise GhCommandError(
                    f"Path escapes repository root: {raw_path}"
                ) from exc
            if not resolved_path.is_file():
                raise GhCommandError(f"Image file not found: {raw_path}")
            validated.append((resolved_path, rel_path.as_posix()))

        owner, repo = self._get_repo_owner_and_name()
        results: list[dict[str, str]] = []
        for resolved_path, rel_posix in validated:
            encoded_path = quote(rel_posix, safe="/")
            url = (
                f"https://github.com/{owner}/{repo}/blob/"
                f"{resolved_sha}/{encoded_path}?raw=true"
            )
            alt = resolved_path.stem
            results.append(
                {
                    "path": rel_posix,
                    "sha": resolved_sha,
                    "url": url,
                    "alt": alt,
                    "markdown": f"![{alt}]({url})",
                }
            )
        return results

    def _resolve_agent_marker(self, agent_tag: str) -> str | None:
        """Validate ``agent_tag`` and return its HTML marker string."""
        if agent_tag not in _AGENT_TAG_MARKERS:
            valid = ", ".join(_AGENT_TAG_MARKERS)
            raise GhCommandError(
                f"Invalid agent_tag '{agent_tag}'; expected one of: {valid}"
            )
        return _AGENT_TAG_MARKERS[agent_tag]

    def _get_repo_owner_and_name(self) -> tuple[str, str]:
        """Resolve and cache ``(owner, repo)`` from ``gh repo view``."""
        if self._repo_name_with_owner is None:
            raw = self._runner.run(
                [
                    "gh",
                    "repo",
                    "view",
                    "--json",
                    "nameWithOwner",
                    "--jq",
                    ".nameWithOwner",
                ]
            ).strip()
            parts = raw.split("/")
            if len(parts) != 2 or not all(parts):
                raise GhCommandError(f"Unexpected repository identifier: {raw!r}")
            self._repo_name_with_owner = raw
        owner, repo = self._repo_name_with_owner.split("/", 1)
        return owner, repo

    def _run_json(self, args: list[str], stdin_text: str | None = None) -> object:
        """Execute a command and decode its stdout as JSON."""
        output = self._runner.run(args, stdin_text=stdin_text)
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise GhCommandError(
                f"Invalid JSON returned by {' '.join(args)}: {exc}"
            ) from exc

    def _run_graphql(
        self,
        query: str,
        variables: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute a GraphQL operation using JSON over ``--input -``."""
        payload = {"query": query, "variables": variables or {}}
        raw = _require_dict(
            self._run_json(
                ["gh", "api", "graphql", "--input", "-"],
                stdin_text=json.dumps(payload, ensure_ascii=False),
            ),
            "GraphQL response",
        )
        errors = raw.get("errors")
        if errors:
            raise GhCommandError(f"GraphQL error: {errors}")
        return _require_dict(raw.get("data"), "GraphQL data")

    def _normalize_comment(self, node: dict[str, Any]) -> dict[str, Any]:
        """Normalize a GraphQL comment node and attach ``author_type``."""
        body = node.get("body")
        body_text = body if isinstance(body, str) else ""
        author_login = _extract_author_login(node.get("author"))
        return {
            "id": node.get("id"),
            "databaseId": node.get("databaseId"),
            "author": author_login,
            "author_type": self.classify_comment(body_text, author=author_login),
            "body": body_text,
            "createdAt": node.get("createdAt"),
            "updatedAt": node.get("updatedAt"),
            "url": node.get("url"),
        }

    def _extract_pr_connection(
        self,
        data: dict[str, Any],
        field_name: str,
    ) -> dict[str, Any]:
        """Extract a connection object from ``repository.pullRequest``."""
        repository = _require_dict(data.get("repository"), "repository")
        pull_request = _require_dict(repository.get("pullRequest"), "pullRequest")
        return _require_dict(pull_request.get(field_name), field_name)

    def _fetch_review_threads(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """Fetch all review threads and their paginated comments."""
        threads: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            data = self._run_graphql(
                _REVIEW_THREADS_QUERY,
                {"owner": owner, "repo": repo, "pr": pr_number, "cursor": cursor},
            )
            connection = self._extract_pr_connection(data, "reviewThreads")
            nodes = _require_list(connection.get("nodes"), "reviewThreads.nodes")
            for raw_thread in nodes:
                thread_node = _require_dict(raw_thread, "reviewThread")
                threads.append(self._normalize_thread(thread_node))
            has_next, end_cursor = _extract_page_info(connection, "reviewThreads")
            cursor = _advance_cursor(
                has_next, end_cursor, seen_cursors, "reviewThreads"
            )
            if cursor is None:
                break
        return threads

    def _normalize_thread(self, thread_node: dict[str, Any]) -> dict[str, Any]:
        """Normalize a review thread node including nested comment pagination."""
        thread_id = thread_node.get("id")
        if not isinstance(thread_id, str) or not thread_id:
            raise GhCommandError("Review thread node is missing string id")
        comments_conn = _require_dict(
            thread_node.get("comments"),
            f"reviewThread({thread_id}).comments",
        )
        raw_comments = _require_list(
            comments_conn.get("nodes"),
            f"reviewThread({thread_id}).comments.nodes",
        )
        comments = [
            self._normalize_comment(_require_dict(item, "thread comment"))
            for item in raw_comments
        ]
        has_next, end_cursor = _extract_page_info(
            comments_conn,
            f"reviewThread({thread_id}).comments",
        )
        if has_next:
            comments.extend(
                self._fetch_remaining_thread_comments(thread_id, end_cursor)
            )
        origin, has_human_comment = _compute_thread_flags(comments)
        return {
            "id": thread_id,
            "isResolved": bool(thread_node.get("isResolved")),
            "isOutdated": bool(thread_node.get("isOutdated")),
            "path": thread_node.get("path"),
            "line": thread_node.get("line"),
            "originalLine": thread_node.get("originalLine"),
            "origin": origin,
            "has_human_comment": has_human_comment,
            "comments": comments,
        }

    def _fetch_remaining_thread_comments(
        self,
        thread_id: str,
        start_cursor: str | None,
    ) -> list[dict[str, Any]]:
        """Fetch remaining comment pages for a review thread."""
        extra_comments: list[dict[str, Any]] = []
        seen_cursors: set[str] = set()
        cursor = _advance_cursor(
            True,
            start_cursor,
            seen_cursors,
            f"reviewThread({thread_id}).comments",
        )
        while cursor is not None:
            data = self._run_graphql(
                _THREAD_COMMENTS_QUERY,
                {"threadId": thread_id, "cursor": cursor},
            )
            node = _require_dict(data.get("node"), f"node({thread_id})")
            comments_conn = _require_dict(
                node.get("comments"),
                f"node({thread_id}).comments",
            )
            raw_nodes = _require_list(
                comments_conn.get("nodes"),
                f"node({thread_id}).comments.nodes",
            )
            extra_comments.extend(
                self._normalize_comment(_require_dict(item, "thread comment"))
                for item in raw_nodes
            )
            has_next, end_cursor = _extract_page_info(
                comments_conn,
                f"node({thread_id}).comments",
            )
            cursor = _advance_cursor(
                has_next,
                end_cursor,
                seen_cursors,
                f"reviewThread({thread_id}).comments",
            )
        return extra_comments

    def _fetch_thread_detail(
        self,
        thread_id: str,
    ) -> tuple[bool, list[dict[str, Any]]]:
        """Fetch ``isResolved`` and all paginated comments for one thread."""
        all_comments: list[dict[str, Any]] = []
        is_resolved: bool | None = None
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            data = self._run_graphql(
                _THREAD_DETAIL_QUERY,
                {"threadId": thread_id, "cursor": cursor},
            )
            node = _require_dict(data.get("node"), f"node({thread_id})")
            if is_resolved is None:
                if "id" not in node or "isResolved" not in node:
                    raise GhCommandError(
                        f"Node {thread_id} is not a PullRequestReviewThread"
                    )
                is_resolved = bool(node.get("isResolved"))
            comments_conn = _require_dict(
                node.get("comments"),
                f"node({thread_id}).comments",
            )
            raw_nodes = _require_list(
                comments_conn.get("nodes"),
                f"node({thread_id}).comments.nodes",
            )
            all_comments.extend(
                self._normalize_comment(_require_dict(item, "thread comment"))
                for item in raw_nodes
            )
            has_next, end_cursor = _extract_page_info(
                comments_conn,
                f"node({thread_id}).comments",
            )
            cursor = _advance_cursor(
                has_next,
                end_cursor,
                seen_cursors,
                f"node({thread_id}).comments",
            )
            if cursor is None:
                break
        return bool(is_resolved), all_comments

    def _fetch_issue_comments(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """Fetch all PR issue comments with pagination."""
        comments: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            data = self._run_graphql(
                _ISSUE_COMMENTS_QUERY,
                {"owner": owner, "repo": repo, "pr": pr_number, "cursor": cursor},
            )
            connection = self._extract_pr_connection(data, "comments")
            raw_nodes = _require_list(connection.get("nodes"), "comments.nodes")
            comments.extend(
                self._normalize_comment(_require_dict(item, "issue comment"))
                for item in raw_nodes
            )
            has_next, end_cursor = _extract_page_info(connection, "comments")
            cursor = _advance_cursor(has_next, end_cursor, seen_cursors, "comments")
            if cursor is None:
                break
        return comments

    def _fetch_reviews(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """Fetch all PR reviews excluding empty ``COMMENTED`` wrappers."""
        reviews: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            data = self._run_graphql(
                _REVIEWS_QUERY,
                {"owner": owner, "repo": repo, "pr": pr_number, "cursor": cursor},
            )
            connection = self._extract_pr_connection(data, "reviews")
            raw_nodes = _require_list(connection.get("nodes"), "reviews.nodes")
            for raw_review in raw_nodes:
                review_node = _require_dict(raw_review, "review")
                if _is_empty_wrapper_review(review_node):
                    continue
                body = review_node.get("body")
                body_text = body if isinstance(body, str) else ""
                author_login = _extract_author_login(review_node.get("author"))
                reviews.append(
                    {
                        "id": review_node.get("id"),
                        "databaseId": review_node.get("databaseId"),
                        "state": review_node.get("state"),
                        "body": body_text,
                        "author": author_login,
                        "author_type": self.classify_comment(
                            body_text, author=author_login
                        ),
                        "submittedAt": review_node.get("submittedAt"),
                        "url": review_node.get("url"),
                    }
                )
            has_next, end_cursor = _extract_page_info(connection, "reviews")
            cursor = _advance_cursor(has_next, end_cursor, seen_cursors, "reviews")
            if cursor is None:
                break
        return reviews

    def _fetch_head_sha(self, pr_number: int) -> str:
        """Fetch the current head commit OID for a pull request."""
        raw = _require_dict(
            self._run_json(
                ["gh", "pr", "view", str(pr_number), "--json", "headRefOid"]
            ),
            f"PR #{pr_number} headRefOid",
        )
        head_sha: object = raw.get("headRefOid")
        if not isinstance(head_sha, str):
            raise GhCommandError(f"Could not determine headRefOid for PR #{pr_number}")
        stripped = head_sha.strip()
        if not stripped:
            raise GhCommandError(f"Could not determine headRefOid for PR #{pr_number}")
        return stripped

    def _fetch_actions_check_runs(self, head_sha: str) -> list[dict[str, Any]]:
        """Fetch the latest GitHub Actions job statuses for a commit SHA."""
        owner, repo = self._get_repo_owner_and_name()
        encoded_sha = quote(head_sha.strip(), safe="")
        runs_pages = _require_list(
            self._run_json(
                [
                    "gh",
                    "api",
                    "--paginate",
                    "--slurp",
                    (
                        f"repos/{owner}/{repo}/actions/runs"
                        f"?head_sha={encoded_sha}&per_page=100"
                    ),
                ]
            ),
            f"Actions runs for {head_sha}",
        )
        runs: list[Any] = []
        for page in runs_pages:
            runs_payload = _require_dict(page, f"Actions runs page for {head_sha}")
            raw_runs = runs_payload.get("workflow_runs")
            runs.extend(
                _require_list(raw_runs if raw_runs is not None else [], "workflow_runs")
            )
        latest_by_workflow: dict[int, dict[str, Any]] = {}
        for raw_run in runs:
            run = _require_dict(raw_run, "workflow run")
            workflow_id = run.get("workflow_id")
            run_id = run.get("id")
            if (
                isinstance(workflow_id, bool)
                or not isinstance(workflow_id, int)
                or isinstance(run_id, bool)
                or not isinstance(run_id, int)
            ):
                continue
            current = latest_by_workflow.get(workflow_id)
            if current is None or run_id > int(current["id"]):
                latest_by_workflow[workflow_id] = run

        check_runs: list[dict[str, Any]] = []
        for run in latest_by_workflow.values():
            run_id = run["id"]
            workflow_name = run.get("name")
            jobs_pages = _require_list(
                self._run_json(
                    [
                        "gh",
                        "api",
                        "--paginate",
                        "--slurp",
                        f"repos/{owner}/{repo}/actions/runs/{run_id}/jobs?per_page=100",
                    ]
                ),
                f"Actions jobs for run {run_id}",
            )
            jobs: list[Any] = []
            for jobs_page in jobs_pages:
                jobs_payload = _require_dict(
                    jobs_page, f"Actions jobs page for run {run_id}"
                )
                raw_jobs = jobs_payload.get("jobs")
                jobs.extend(
                    _require_list(raw_jobs if raw_jobs is not None else [], "jobs")
                )
            for raw_job in jobs:
                job = _require_dict(raw_job, "workflow job")
                raw_status = job.get("status")
                raw_conclusion = job.get("conclusion")
                check_runs.append(
                    {
                        "__typename": "CheckRun",
                        "name": job.get("name"),
                        "workflowName": workflow_name,
                        "status": (
                            raw_status.upper() if isinstance(raw_status, str) else None
                        ),
                        "conclusion": (
                            raw_conclusion.upper()
                            if isinstance(raw_conclusion, str)
                            else None
                        ),
                        "startedAt": job.get("started_at"),
                        "completedAt": job.get("completed_at"),
                        "detailsUrl": job.get("html_url"),
                    }
                )
        return check_runs

    def _fetch_valid_diff_lines(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> dict[str, set[int]]:
        """Fetch all PR files via paginated slurp and parse valid RIGHT lines."""
        pages = _require_list(
            self._run_json(
                [
                    "gh",
                    "api",
                    "--paginate",
                    "--slurp",
                    f"repos/{owner}/{repo}/pulls/{pr_number}/files",
                ]
            ),
            f"PR #{pr_number} files",
        )
        valid_lines_by_path: dict[str, set[int]] = {}
        for page in pages:
            entries = _require_list(page, f"PR #{pr_number} files page")
            for raw_entry in entries:
                entry = _require_dict(raw_entry, "PR file entry")
                filename = entry.get("filename")
                if not isinstance(filename, str) or not filename:
                    raise GhCommandError("PR file entry is missing filename")
                raw_patch = entry.get("patch")
                patch = raw_patch if isinstance(raw_patch, str) else None
                valid_lines_by_path[filename] = DiffLineParser.parse_right_side_lines(
                    patch
                )
        return valid_lines_by_path

    def _partition_review_comments(
        self,
        comments: list[dict[str, Any]],
        valid_lines_by_path: dict[str, set[int]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Split inline comments into valid in-diff and out-of-diff lists."""
        valid_comments: list[dict[str, Any]] = []
        out_of_diff_comments: list[dict[str, Any]] = []
        for raw_comment in comments:
            item = _require_dict(raw_comment, "review comment")
            path = item.get("path")
            line = item.get("line")
            comment_body = item.get("body")
            if not isinstance(path, str) or not path:
                raise GhCommandError("Review comment must include a non-empty path")
            if isinstance(line, bool) or not isinstance(line, int) or line < 1:
                raise GhCommandError(
                    f"Review comment for {path} must include a positive integer line"
                )
            if not isinstance(comment_body, str) or not comment_body.strip():
                raise GhCommandError(
                    f"Review comment for {path}:{line} must include a non-empty body"
                )

            side = item.get("side", "RIGHT")
            valid_lines = valid_lines_by_path.get(path, set())
            start_line = item.get("start_line")
            start_side = item.get("start_side", "RIGHT")
            has_valid_start = True
            if start_line is not None:
                has_valid_start = (
                    not isinstance(start_line, bool)
                    and isinstance(start_line, int)
                    and 1 <= start_line < line
                    and start_line in valid_lines
                    and start_side == "RIGHT"
                )

            if side == "RIGHT" and line in valid_lines and has_valid_start:
                formatted: dict[str, Any] = {
                    "path": path,
                    "line": line,
                    "side": "RIGHT",
                    "body": _append_marker(comment_body, REVIEW_MARKER),
                }
                if start_line is not None:
                    formatted["start_line"] = start_line
                    formatted["start_side"] = "RIGHT"
                valid_comments.append(formatted)
            else:
                ood_entry: dict[str, Any] = {
                    "path": path,
                    "line": line,
                    "body": comment_body,
                }
                if isinstance(start_line, int) and not isinstance(start_line, bool):
                    ood_entry["start_line"] = start_line
                out_of_diff_comments.append(ood_entry)
        return valid_comments, out_of_diff_comments


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``gh_pr.py``."""
    parser = argparse.ArgumentParser(
        prog="python3 scripts/gh_pr.py",
        description="GitHub PR and GraphQL helper CLI for agent PR workflows.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    threads_parser = subparsers.add_parser(
        "threads",
        help="List PR review threads, issue comments, and filtered reviews.",
    )
    threads_parser.add_argument("--pr", type=int, required=True)
    threads_parser.add_argument("--unresolved-only", action="store_true")

    checks_parser = subparsers.add_parser(
        "checks",
        help="Fetch PR metadata and statusCheckRollup.",
    )
    checks_parser.add_argument("--pr", type=int, required=True)

    review_parser = subparsers.add_parser(
        "review",
        help="Submit a single COMMENT review with diff-range validation.",
    )
    review_parser.add_argument("--pr", type=int, required=True)
    review_parser.add_argument("--body-file", type=Path, required=True)
    review_parser.add_argument("--comments-json", type=Path, default=None)
    review_parser.add_argument("--strict", action="store_true")

    reply_parser = subparsers.add_parser(
        "reply",
        help="Reply to a PR review thread via GraphQL.",
    )
    reply_parser.add_argument("--pr", type=int, required=True)
    reply_parser.add_argument("--thread-id", type=str, required=True)
    reply_body_group = reply_parser.add_mutually_exclusive_group(required=True)
    reply_body_group.add_argument("--body", type=str)
    reply_body_group.add_argument("--body-file", type=Path)
    reply_parser.add_argument(
        "--agent-tag",
        choices=("pr-comments", "pr-review", "none"),
        default="pr-comments",
    )

    resolve_parser = subparsers.add_parser(
        "resolve",
        help="Resolve a PR review thread with human-comment guard.",
    )
    resolve_parser.add_argument("--pr", type=int, required=True)
    resolve_parser.add_argument("--thread-id", type=str, required=True)
    resolve_parser.add_argument("--comment", type=str, default=None)
    resolve_parser.add_argument(
        "--agent-tag",
        choices=("pr-review", "pr-comments", "none"),
        default="pr-review",
    )
    resolve_parser.add_argument("--force-human", action="store_true")

    images_parser = subparsers.add_parser(
        "image-urls",
        help="Generate GitHub blob raw=true URLs for pushed image paths.",
    )
    images_parser.add_argument("--paths", nargs="+", required=True)
    images_parser.add_argument("--sha", type=str, default=None)

    return parser


def _dispatch(args: argparse.Namespace, client: GhPrClient) -> object:
    """Dispatch parsed CLI arguments to ``GhPrClient`` methods."""
    command = str(args.command)
    if command == "threads":
        return client.list_threads(args.pr, unresolved_only=args.unresolved_only)
    if command == "checks":
        return client.get_checks(args.pr)
    if command == "review":
        body = Path(args.body_file).read_text(encoding="utf-8")
        comments: list[dict[str, Any]] | None = None
        if args.comments_json is not None:
            raw_comments = json.loads(
                Path(args.comments_json).read_text(encoding="utf-8")
            )
            comments_list = _require_list(raw_comments, "--comments-json")
            comments = [
                _require_dict(entry, "--comments-json entry") for entry in comments_list
            ]
        return client.submit_review(
            pr_number=args.pr,
            body=body,
            comments=comments,
            strict=args.strict,
        )
    if command == "reply":
        body = (
            str(args.body)
            if args.body is not None
            else Path(args.body_file).read_text(encoding="utf-8")
        )
        return client.reply_thread(
            pr_number=args.pr,
            thread_id=args.thread_id,
            body=body,
            agent_tag=args.agent_tag,
        )
    if command == "resolve":
        return client.resolve_thread(
            pr_number=args.pr,
            thread_id=args.thread_id,
            comment=args.comment,
            agent_tag=args.agent_tag,
            force_human=args.force_human,
        )
    if command == "image-urls":
        return client.build_image_urls(list(args.paths), sha=args.sha)
    raise GhCommandError(f"Unknown subcommand: {command}")


def main(argv: list[str] | None = None) -> int:
    """Run the ``gh_pr.py`` CLI and return a process exit code.

    Parameters
    ----------
    argv : list[str] | None, optional
        Command-line arguments excluding the program name.

    Returns
    -------
    int
        ``0`` on success, ``2`` when blocked by ``HumanThreadGuardError``, and
        ``1`` for other command or input errors.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    client = GhPrClient()
    try:
        result = _dispatch(args, client)
    except HumanThreadGuardError as exc:
        error_payload = {"error": str(exc), "code": "HUMAN_THREAD_GUARD"}
        print(json.dumps(error_payload, ensure_ascii=False), file=sys.stderr)
        return 2
    except (GhCommandError, OSError, json.JSONDecodeError, ValueError) as exc:
        error_payload = {"error": str(exc), "code": "GH_COMMAND_ERROR"}
        print(json.dumps(error_payload, ensure_ascii=False), file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
