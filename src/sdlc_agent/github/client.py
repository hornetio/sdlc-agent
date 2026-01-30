from __future__ import annotations

from dataclasses import dataclass

from github import Github
from github.Issue import Issue
from github.PullRequest import PullRequest
from github.Repository import Repository


@dataclass(frozen=True)
class RepoRef:
    full_name: str  # "owner/repo"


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
