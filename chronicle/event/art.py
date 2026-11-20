"""Events about reading, watching or listening things."""

import re
from dataclasses import dataclass, field
from typing import ClassVar, override

from chronicle.argument import Argument, Arguments
from chronicle.errors import ChronicleSummaryError, ChronicleValueError
from chronicle.event.core import Event
from chronicle.objects.core import (
    Audiobook,
    Ballet,
    Concert,
    Objects,
    Opera,
    Place,
    Podcast,
    Service,
    Standup,
    Text,
    Video,
)
from chronicle.summary.core import Summary
from chronicle.time import Timedelta
from chronicle.value import (
    MAX_PERCENT,
    SECONDS_IN_DAY,
    AudiobookVolume,
    Episode,
    Interval,
    Language,
    Season,
    Subject,
    Tags,
    Volume,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


@dataclass
class ListenEvent(Event):
    """Event representing listening to audio content."""

    title: str | None = None
    """Title of what was listened to."""

    duration: Timedelta | None = None
    """Duration of the listening session."""

    language: Language | None = None
    """Language of the audio content."""

    service: Service | None = None
    """Service used to listen to the audio content."""

    arguments: ClassVar[Arguments] = (
        Arguments(["listen"], "listen")
        .add(Argument("title"))
        .add_class_argument("duration", Timedelta)
        .add_class_argument("language", Language)
        .add_object_argument("service", Service)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if self.language:
            duration: float | None = self.get_duration()
            if duration:
                summary.register_listen(
                    duration * ratio, self.language, self.service
                )


@dataclass
class ListenPodcastEvent(Event):
    """Event representing listening to a podcast episode."""

    podcast: Podcast | None = None
    """Podcast that was listened to."""

    season: int | None = None
    """Season number of the podcast."""

    episode: str | None = None
    """Episode number or name."""

    speed: float | None = None
    """Speed at which the podcast was listened to."""

    interval: Interval | None = None
    """Duration of the podcast listening session."""

    duration: Timedelta | None = None
    """Duration of the podcast listening session."""

    service: Service | None = None
    """Service used to listen to the podcast."""

    arguments: ClassVar[Arguments] = (
        Arguments(["podcast"], "listen to podcast")
        .add_object_argument("podcast", Podcast)
        .add_class_argument("season", Season)
        .add_class_argument("episode", Episode)
        .add_class_argument("interval", Interval)
        .add_class_argument("duration", Timedelta)
        .add_object_argument("service", Service)
        .add(
            Argument(
                "speed",
                patterns=[re.compile(r"x(\d+(\.\d*))")],
                extractors=[lambda groups: float(groups(1))],
                command_printer=lambda x: f"x{float(x)}",
            )
        )
    )

    def get_duration(self) -> float | None:
        """Get duration of the listening session in seconds."""
        if self.interval:
            return self.interval.get_duration()
        if self.duration:
            return self.duration.total_seconds()
        return self.time.get_duration()

    def get_language(self) -> Language | None:
        """Get language of the podcast."""
        if self.podcast:
            return self.podcast.language
        return None

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        language: Language | None = self.get_language()

        if not language:
            message: str = f"Event `{self}` has no language."
            raise ChronicleValueError(message, self)

        if duration := self.get_duration():
            service: Service | None = self.service or (
                self.podcast.service if self.podcast else None
            )
            summary.register_listen(duration * ratio, language, service)


@dataclass
class ListenMusicEvent(Event):
    """Event representing listening to music."""

    title: str | None = None
    """Title of the song or music description."""

    interval: Interval = field(default_factory=Interval)
    """Duration of the music listening session."""

    artist: str | None = None
    """Artist who performed the song."""

    album: str | None = None
    """Album the song appears on."""

    language: Language | None = None
    """Language of the lyrics."""

    def get_language(self, _: Objects) -> Language | None:
        """Get language of the music."""
        return self.language

    arguments: ClassVar[Arguments] = (
        Arguments(["music", "song"], "listen music")
        .add(Argument("title"))
        .add(Argument("artist", prefix="by"))
        .add(Argument("album", prefix="on"))
        .add_class_argument("language", Language)
        .add_class_argument("interval", Interval)
    )

    def get_duration(self) -> float | None:
        """Get duration of the listening session in seconds."""

        if self.interval:
            return self.interval.get_duration()
        return self.time.get_duration()


@dataclass
class ListenLectureEvent(Event):
    """Event representing attending or listening to a lecture or a talk."""

    title: str | None = None
    """Title of the lecture."""

    language: Language | None = None
    """Language the lecture was given in."""

    interval: Interval = field(default_factory=Interval)
    """Duration of the lecture listening session."""

    arguments: ClassVar[Arguments] = (
        Arguments(["lecture", "listen_lecture"], "lecture")
        .add(Argument("title"))
        .add_class_argument("language", Language)
    )

    def get_language(self, _: Objects) -> Language | None:
        """Get language of the lecture."""
        return self.language

    def get_duration(self) -> float | None:
        """Get duration of the listening session in seconds."""
        if self.interval:
            return self.interval.get_duration()
        return self.time.get_duration()


@dataclass
class ReadEvent(Event):
    """Event representing reading a text in a natural language."""

    text: Text | None = None
    """Book, paper, or other text that was read."""

    language: Language | None = None
    """Language of the book."""

    volume: Volume | None = None
    """Volume or portion of the book that was read."""

    subject: Subject | None = None
    """Subject category of the book (fiction, non-fiction, science, etc)."""

    duration: Timedelta | None = None
    """Duration of the reading session."""

    arguments: ClassVar[Arguments] = (
        Arguments(["read"], "read")
        .add_object_argument("text", Text)
        .add_class_argument("language", Language)
        .add_class_argument("volume", Volume)
        .add_class_argument("subject", Subject)
        .add_class_argument("duration", Timedelta)
    )

    def __post_init__(self) -> None:
        if (
            self.text
            and self.text.volume is None
            and self.volume
            and self.volume.of
        ):
            self.text.volume = self.volume.of

    def get_language(self) -> Language:
        """Get language of the book."""

        if self.language:
            return self.language
        if self.text and self.text.language:
            return self.text.language
        message: str = f"Event {self} has no language."
        raise ChronicleValueError(message, self)

    def get_pages(self) -> float | None:
        """Get number of pages read."""

        pages: float | None = None
        if (
            self.volume
            and (ratio := self.volume.get_ratio())
            and self.text
            and self.text.volume
        ):
            pages = ratio * self.text.volume

        if self.volume and self.volume.measure in (
            "four_inches_pages",
            "pages",
            "screens",
            "slides",
            "words",
        ):
            match self.volume.measure:
                case "screens":
                    coef = 0.5
                case "slides":
                    coef = 0.5
                case "four_inches_pages":
                    coef = 0.5
                case "words":
                    coef = 1.0 / 2000.0 * 6.5
                case "pages":
                    coef = 1.0
            if self.volume and self.volume.value:
                pages = self.volume.value * coef
            if self.volume.to_ is not None and self.volume.from_ is not None:
                pages = self.volume.to_ - self.volume.from_

        return pages

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        # Use language from the event or language of the book.

        language: Language
        if self.language:
            language = self.language
        elif self.text and self.text.language:
            language = self.text.language
        else:
            return

        # Compute duration.
        duration: float | None = self.get_duration()

        pages: float | None = self.get_pages()

        # Register finished book.
        if (
            is_main
            and (
                (
                    self.volume
                    and self.volume.measure == "percent"
                    and self.volume.to_ == MAX_PERCENT
                )
                or (
                    self.volume
                    and self.text
                    and self.text.volume
                    and self.volume.to_ == self.text.volume
                )
                or (
                    self.volume
                    and self.volume.of
                    and self.volume.to_ == self.volume.of
                )
            )
            and self.text
        ):
            summary.register_finished_book(self.text)

        # Register reading pages.
        if pages is not None:
            summary.register_read_pages(pages * ratio, language)
        elif duration is not None:
            summary.register_read_pages(duration / 60 / 3 * ratio, language)
        else:
            # E.g. old records with only start time, nothing to register.
            return

        # Register reading duration.
        # TODO(enzet): Check precision of the duration instead of the arbitrary
        # limit.
        if duration is not None and duration < 16 * 3600.0:
            summary.register_read(duration * ratio, language)
        elif pages is not None:
            summary.register_read(pages * 60 * 5 * ratio, language)


@dataclass
class StandupEvent(Event):
    """Event representing attending a standup comedy show."""

    title: str | None = None
    """Title or name of the standup show."""

    artist: str | None = None
    """Artist that performed."""

    language: Language | None = None
    """Language the show was performed in."""

    place: Place | None = None
    """Venue where the show took place."""

    arguments: ClassVar[Arguments] = (
        Arguments(["standup"], "standup")
        .add(Argument("title"))
        .add(Argument("artist", prefix="by"))
        .add_class_argument("language", Language)
        .add_object_argument("place", Place)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if not is_main:
            return
        id_: str = self.title or self.artist or "standup"
        summary.register_show(Standup(id_, artist=self.artist))


@dataclass
class WatchEvent(Event):
    """Event representing watching video content."""

    video: Video | None = None
    """Movie or TV show that was watched."""

    season: int | None = None
    """Season number for TV shows."""

    episode: int | str | None = None
    """Episode number or name."""

    interval: Interval | None = None
    """Interval of the movie or TV show that was watched."""

    duration: Timedelta | None = None
    """Duration of the watching session."""

    language: Language | None = None
    """Audio language of the content."""

    subtitles: Language | None = None
    """Language of subtitles if used."""

    service: Service | None = None
    """Streaming service used (e.g. cinema, Netflix, YouTube, TV, etc)."""

    subject: Subject | None = None
    """Categorised subject."""

    place: Place | None = None
    """Place where the video was watched."""

    imdb_id: str | None = None
    """IMDb identifier of the movie or episode, e.g. `tt0103064`."""

    year: int | None = None
    """Year of the movie or episode release."""

    arguments: ClassVar[Arguments] = (
        Arguments(["watch"], "watch")
        .add_object_argument("video", Video)
        .add_class_argument("language", Language)
        .add(
            Argument(
                "subtitles",
                prefix="subs:",
                loader=lambda value, _: Language(value),
                command_printer=lambda x: f"subs: {x.code}",
            )
        )
        .add_class_argument("season", Season)
        .add_object_argument("service", Service)
        .add_class_argument("episode", Episode)
        .add_class_argument("interval", Interval)
        .add_class_argument("duration", Timedelta)
        .add_class_argument("subject", Subject)
        # Not `at`: it is often a part of video titles.
        .add_object_argument("place", Place, prefix="place:")
        .add(
            Argument(
                "imdb_id",
                patterns=[re.compile(r"(tt\d+)")],
                extractors=[lambda groups: groups(1)],
            )
        )
        .add(
            Argument(
                "year",
                prefix="year:",
                loader=lambda value, _: int(value),
                command_printer=lambda x: f"year: {x}",
            )
        )
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        language: Language | None = (
            self.subtitles if self.subtitles else self.language
        )
        if language:
            summary.register_watch(
                self.get_duration() * ratio, language, self.service
            )

        subject: Subject | None = None
        if self.subject:
            subject = self.subject
        elif self.video and self.video.subject:
            subject = self.video.subject
        if subject:
            summary.register_learn(
                self.get_duration() * ratio, subject, self.service
            )

    def get_duration(self) -> float:
        """Get duration of the watching session in seconds."""

        if self.interval:
            return self.interval.get_duration()
        if self.duration:
            return self.duration.total_seconds()
        if (
            not self.time.is_assumed
            and self.time.has_hours()
            and (duration := self.time.get_duration())
        ):
            return duration

        # Estimate episode length to be 40 minutes.
        if self.episode or self.season:
            return 40.0 * 60.0

        # Estimate movie length to be 2 hours.
        return 2.0 * 60.0 * 60.0

    @override
    def to_string(self) -> str:
        result: str = "watch"
        if self.video and self.video.title:
            result += f" {self.video.title}"
        if self.season:
            result += f" S {self.season}"
        if self.episode:
            result += f" E {self.episode}"
        return result


@dataclass
class ListenAudiobookEvent(Event):
    """Event representing listening to an audiobook."""

    audiobook: Audiobook | None = None
    """Audiobook that was listened to."""

    interval: Interval | None = None
    """Interval of the audiobook that was listened to."""

    volume: AudiobookVolume | None = None
    """Volume or portion of the audiobook that was listened to."""

    duration: Timedelta | None = None
    """Duration of the listening session."""

    speed: float | None = None
    """Playback speed multiplier."""

    service: Service | None = None
    """Service used to listen to the audiobook."""

    part: str | None = None
    """Part, chapter, or lecture of the audiobook, e.g. `38` or `Socrates`."""

    arguments: ClassVar[Arguments] = (
        Arguments(["audiobook"], "listen to audiobook")
        .add_object_argument("audiobook", Audiobook)
        .add_class_argument("interval", Interval)
        .add_class_argument("duration", Timedelta)
        .add_class_argument("volume", AudiobookVolume)
        .add_object_argument("service", Service)
        .add(
            Argument(
                "speed",
                loader=lambda value, _: float(value),
                patterns=[re.compile(r"x(\d*\.\d*)")],
                command_printer=lambda x: f"x{float(x)}",
            )
        )
        .add(
            Argument(
                "part",
                prefix="part:",
                command_printer=lambda x: f"part: {x}",
            )
        )
    )

    def get_language(self) -> Language | None:
        """Get language of the audiobook."""
        return self.audiobook.get_language() if self.audiobook else None

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        """Register this audiobook event in the summary statistics."""

        message: str
        time_duration: float | None = (
            self.time.get_duration()
            if not self.time.is_assumed and self.time.has_hours()
            else None
        )
        if (
            not self.interval
            and not self.volume
            and not self.duration
            and not time_duration
        ):
            message = (
                f"Event {self} has neither interval, duration, volume, nor "
                "time span."
            )
            raise ChronicleSummaryError(message, self)

        language: Language | None = self.get_language()
        if not language:
            # Old records may lack the language, there is nothing to register.
            return

        duration: float | None = None

        if self.interval:
            duration = self.interval.get_duration()
        elif self.duration:
            duration = self.duration.total_seconds()
        elif not self.volume:
            duration = time_duration
        elif self.volume:
            if not self.audiobook:
                message = f"Cannot get audiobook for event {self}."
                raise ChronicleValueError(message, self)
            if not isinstance(self.audiobook, Audiobook):
                message = f"{self.audiobook} is not an audiobook."
                raise ChronicleValueError(message, self)
            if not self.audiobook.duration:
                message = f"{self.audiobook} has no duration."
                raise ChronicleValueError(message, self)
            duration = (
                self.volume.get_ratio()
                * self.audiobook.duration.total_seconds()
            )

        # Register finished audiobook.
        if is_main and (
            self.volume
            and self.volume.measure == "percent"
            and self.volume.to_ == MAX_PERCENT
            and self.audiobook
            and self.audiobook.book
        ):
            summary.register_finished_book(self.audiobook.book)

        if duration:
            if duration > SECONDS_IN_DAY:
                message = f"Event {self} has duration {duration}."
                raise ChronicleValueError(message, self)
            summary.register_listen(duration * ratio, language, self.service)
            if (
                self.audiobook
                and self.audiobook.book
                and self.audiobook.duration
                and self.audiobook.book.volume
            ):
                summary.register_read_pages(
                    duration
                    / self.audiobook.duration.total_seconds()
                    * ratio
                    * self.audiobook.book.volume,
                    language,
                )


@dataclass
class BalletEvent(Event):
    """Event representing attending a ballet performance."""

    ballet: Ballet | None = None
    """Show that was attended."""

    arguments: ClassVar[Arguments] = Arguments(
        ["ballet"], "ballet"
    ).add_object_argument("ballet", Ballet)

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if is_main and self.ballet:
            summary.register_show(self.ballet)


@dataclass
class ConcertEvent(Event):
    """Event representing attending a concert."""

    concert: Concert | None = None
    """Concert that was attended."""

    musician: str | None = None
    """Name of the musician or band performing."""

    arguments: ClassVar[Arguments] = (
        Arguments(["concert"], "concert")
        .add_object_argument("concert", Concert)
        .add(Argument("musician", prefix="by"))
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if not is_main:
            return
        if self.concert:
            summary.register_show(self.concert)
        else:
            summary.register_show(Concert("", artist=self.musician))


@dataclass
class OperaEvent(Event):
    """Event representing attending an opera performance."""

    opera: Opera | None = None
    """Opera that was attended."""

    arguments: ClassVar[Arguments] = Arguments(
        ["opera"], "opera"
    ).add_object_argument("opera", Opera)

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if not is_main:
            return
        if self.opera:
            summary.register_show(self.opera)


@dataclass
class DrawEvent(Event):
    """Event representing drawing."""

    project: str | None = None
    """Project that was drawn."""

    service: Service | None = None
    """Service used to draw: graphical editor, CAD, etc."""

    duration: Timedelta | None = None
    """Duration of the drawing session."""

    arguments: ClassVar[Arguments] = (
        Arguments(["draw"], "draw")
        .add(Argument("project"))
        .add_object_argument("service", Service)
        .add_class_argument("duration", Timedelta)
        .add_class_argument("tags", Tags)
    )
