from __future__ import annotations

from github import Github
from github.Issue import Issue
from github.PullRequest import PullRequest
from github.Repository import Repository


class GitHubClient:
    def __init__(self, token: str) -> None:
        if not token:
            raise ValueError("GitHub token is required (GITHUB_TOKEN or Actions GITHUB_TOKEN).")
        self._gh = Github(token)

    def get_repo(self, repo_full_name: str) -> Repository:
        return self._gh.get_repo(repo_full_name)

    def get_issue(self, repo_full_name: str, issue_number: int) -> Issue:
        repo = self.get_repo(repo_full_name)
        return repo.get_issue(number=issue_number)

    def comment_on_issue(self, repo_full_name: str, issue_number: int, body: str) -> None:
        issue = self.get_issue(repo_full_name, issue_number)
        issue.create_comment(body)

    def get_pull(self, repo_full_name: str, pr_number: int) -> PullRequest:
        repo = self.get_repo(repo_full_name)
        return repo.get_pull(number=pr_number)

    def create_pr(
        self,
        repo_full_name: str,
        title: str,
        body: str,
        head: str,
        base: str = "main",
    ) -> PullRequest:
        repo = self.get_repo(repo_full_name)
        return repo.create_pull(title=title, body=body, head=head, base=base)

    def find_open_pr_by_head(self, repo_full_name: str, head_ref: str) -> PullRequest | None:
        """
        head_ref: branch name (e.g. "agent/issue-20")
        """
        repo = self.get_repo(repo_full_name)
        for pr in repo.get_pulls(state="open"):
            if pr.head.ref == head_ref:
                return pr
        return None

    def comment_on_pr(self, repo_full_name: str, pr_number: int, body: str) -> None:
        pr = self.get_pull(repo_full_name, pr_number)
        pr.create_issue_comment(body)

    def review_pr(self, repo_full_name: str, pr_number: int, body: str) -> None:
        pr = self.get_pull(repo_full_name, pr_number)
        pr.create_review(body=body, event="COMMENT")

    def list_pr_comments(self, repo_full_name: str, pr_number: int) -> list[str]:
        pr = self.get_pull(repo_full_name, pr_number)
        out: list[str] = []
        for c in pr.get_issue_comments()[:50]:
            if c.body:
                out.append(c.body)
        return out
