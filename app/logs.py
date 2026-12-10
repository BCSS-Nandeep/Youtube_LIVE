"""Log files: one per day in logs/, and only the last few days are kept."""
import logging
from datetime import date, timedelta
from pathlib import Path

KEEP_DAYS = 3  # today and the two days before
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Uvicorn's own loggers do not pass messages up to the root logger.
LOGGERS = ("", "uvicorn", "uvicorn.access")


class DailyFileHandler(logging.FileHandler):
    def __init__(self, folder: Path, today=date.today):
        self.folder, self.today, self.day = Path(folder), today, today()
        self.folder.mkdir(parents=True, exist_ok=True)
        super().__init__(self._path(), encoding="utf-8", delay=True)
        self.setFormatter(logging.Formatter(FORMAT))
        self._remove_old()

    def _path(self) -> Path:
        return self.folder / f"live-{self.day.isoformat()}.log"

    def _remove_old(self) -> None:
        oldest = f"live-{(self.day - timedelta(days=KEEP_DAYS - 1)).isoformat()}.log"
        for path in self.folder.glob("live-????-??-??.log"):
            if path.name < oldest:
                path.unlink(missing_ok=True)

    def emit(self, record: logging.LogRecord) -> None:
        if self.today() != self.day:
            self.close()  # the next write opens the new day's file
            self.day = self.today()
            self.baseFilename = str(self._path().resolve())
            self._remove_old()
        super().emit(record)


def start_file_logging(folder: Path) -> DailyFileHandler:
    handler = DailyFileHandler(folder)
    for name in LOGGERS:
        logging.getLogger(name).addHandler(handler)
    return handler


def stop_file_logging(handler: DailyFileHandler) -> None:
    for name in LOGGERS:
        logging.getLogger(name).removeHandler(handler)
    handler.close()
