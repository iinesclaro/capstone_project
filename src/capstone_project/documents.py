""" The traveller's documents: read, then stored whole in the database. """

import io
import csv
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from capstone_project import config

if TYPE_CHECKING:
    from capstone_project.storage import Doc, DocStore

# "1 249,00": thousands separated by spaces
SPACED_NUMBER = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# dates (2027-03-10, 10/03/2027) and times (07:15) are not prices
DATE_OR_TIME = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2}:\d{2}")


def _parse_number(token: str) -> float | None:
    """ 389, 89.4, 74,50, 1,249.50 or 1.249,50 as a float. None for dates and the like. """
    if re.fullmatch(r"\d+([.,]\d{1,2})?", token):
        return float(token.replace(",", "."))
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{1,2})?", token):
        return float(token.replace(",", ""))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", token):
        return float(token.replace(".", "").replace(",", "."))
    return None


def read_text(name: str, data: bytes) -> str:
    """ The text of an uploaded file: .txt and .md as UTF-8, .pdf page by page. """
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ValueError(f"{name} is larger than {config.MAX_UPLOAD_BYTES // 1_000_000} MB")
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader  # imported here: only a PDF needs it

        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix in (".txt", ".md", ".csv", ".json"):
        return data.decode("utf-8", errors="replace")
    raise ValueError(f"{name}: only .txt, .md, .csv, .json and .pdf files are read")


class DocumentIndex:
    """ One user's uploaded documents, kept in the same DocStore as the trips (so they live in
    MongoDB when the trips do). Each document is stored whole under its name; uploading a
    document with an existing name replaces it. """

    def __init__(self, store: "DocStore", user_id: str) -> None:
        """ Initializes the document index for a specific user. """
        self.store, self.user_id = store, user_id

    def _rows(self, name: str | None = None) -> "list[Doc]":
        """ Retrieves the user's documents, optionally filtering by document name. """
        where: dict[str, Any] = {"user_id": self.user_id}
        if name is not None:
            where["name"] = name
        return self.store.find("documents", where)

    def names(self) -> list[str]:
        """ The names of the user's documents, sorted. """
        return sorted({r["name"] for r in self._rows()})

    def text(self, name: str) -> str | None:
        """ The whole text of a document, or None if there is none with that name. """
        rows = self._rows(name)
        return rows[0]["text"] if rows else None

    def add(self, name: str, text: str) -> None:
        """ Stores a document whole, replacing one of the same name. """
        self.remove(name)
        self.store.insert("documents", {"user_id": self.user_id, "name": name, "text": text})

    def remove(self, name: str) -> None:
        """ Deletes all documents with the specified name belonging to the current user. """
        for row in self._rows(name):
            self.store.delete("documents", row["id"])

    def mentions_amount(self, name: str, amount: float) -> bool:
        """ Whether the document writes this amount, in any common number format. """
        text = self.text(name)
        if text is None:
            return False
        readings = [text]
        if name.lower().endswith(".csv"):  # also cell by cell: a comma may separate two cells
            rows = csv.reader(io.StringIO(text))
            readings.append("\n".join(";".join(row) for row in rows))
        for reading in readings:
            reading = DATE_OR_TIME.sub(" ", reading)
            tokens = NUMBER.findall(reading)
            tokens += [re.sub(r"\s", "", t) for t in SPACED_NUMBER.findall(reading)]
            for token in tokens:
                value = _parse_number(token)
                if value is not None and abs(value - amount) < 0.005:
                    return True
        return False
