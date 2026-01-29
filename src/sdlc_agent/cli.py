import argparse
from rich.console import Console

from sdlc_agent.config import Settings
from sdlc_agent.logging import setup_logging

console = Console()


def main() -> int:
    parser = argparse.ArgumentParser(prog="agentctl")
    parser.add_argument("command", choices=["version", "doctor"])
    args = parser.parse_args()

    settings = Settings()
    setup_logging(settings.log_level)

    if args.command == "version":
        from sdlc_agent import __version__

        console.print(__version__)
        return 0

    if args.command == "doctor":
        console.print("[green]OK[/green] CLI is working")
        console.print(f"LLM provider: {settings.llm_provider}")
        return 0

    return 0
