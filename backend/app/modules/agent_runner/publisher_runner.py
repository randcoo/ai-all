import logging
import os
import signal
import threading
from typing import Callable

from sqlalchemy import create_engine

from app.modules.agent_runner.final_finding_publication import FinalFindingPublicationService
from app.modules.agent_runner.github_publication_adapter import GhesPublicationAdapter, UrllibGitHubClient
from app.modules.github_app.client import GitHubAppClient
from app.modules.github_app.secrets import EnvironmentSecretResolver
from app.modules.github_app.service import GitHubAppService


logger = logging.getLogger(__name__)


class PublisherRunner:
    def __init__(
        self,
        service: FinalFindingPublicationService,
        *,
        interval: float = 60,
        stop_event: threading.Event | None = None,
        wait: Callable[[float], None] | None = None,
    ) -> None:
        self.service = service
        self.interval = interval
        self.stop_event = stop_event or threading.Event()
        self.wait = wait or self.stop_event.wait

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.service.recover_stale("publisher", older_than_seconds=900)
            except Exception:
                logger.exception("Publication recovery failed")
            self.wait(self.interval)


def main() -> None:
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")
    engine = create_engine(database_url)
    resolver = EnvironmentSecretResolver()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        service = FinalFindingPublicationService(
            engine,
            GhesPublicationAdapter(
                engine,
                GitHubAppService(engine, GitHubAppClient(engine, resolver, UrllibGitHubClient()), resolver),
                resolver,
                UrllibGitHubClient(),
            ),
        )
        PublisherRunner(service, stop_event=stop).run()
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
