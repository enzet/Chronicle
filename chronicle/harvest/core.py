"""Harvest data from external services."""

import argparse
import logging
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar

from chronicle.duplicates import DuplicateDetector
from chronicle.timeline import Timeline

if TYPE_CHECKING:
    from chronicle.event.core import Event

logger: logging.Logger = logging.getLogger(__name__)


class ImportManager(ABC):
    """Manager for import of data from an external service."""

    @staticmethod
    @abstractmethod
    def add_argument(parser: argparse._ArgumentGroup) -> None:
        """Add arguments to the parser."""
        raise NotImplementedError

    @staticmethod
    @abstractmethod
    def process_arguments(
        arguments: argparse.Namespace, timeline: Timeline
    ) -> None:
        """Process arguments."""
        raise NotImplementedError


class Importer(ABC):
    """Importer for data from an external service."""

    duplicate_detector: ClassVar[type[DuplicateDetector]] = DuplicateDetector
    """Detector of imported events that are already in the timeline."""

    def import_into(self, timeline: Timeline) -> int:
        """Import data and skip events that are already in the timeline.

        :param timeline: timeline to store new events
        :return: number of skipped duplicate events
        """
        size: int = len(timeline.events)
        self.import_data(timeline)

        existing: list[Event] = timeline.events[:size]
        detector: DuplicateDetector = self.duplicate_detector(existing)
        new: list[Event] = [
            event
            for event in timeline.events[size:]
            if not detector.is_duplicate(event)
        ]
        duplicates: int = len(timeline.events) - size - len(new)
        timeline.events[size:] = new

        if duplicates:
            logger.info(
                "%s: skipped %d events already present in the timeline.",
                type(self).__name__,
                duplicates,
            )
        return duplicates

    @abstractmethod
    def import_data(self, timeline: Timeline) -> None:
        """Import data from an external service.

        :param timeline: timeline to store new events
        """
        raise NotImplementedError
