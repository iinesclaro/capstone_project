"""The traveller's documents: read, then stored whole in the database."""

import io
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from capstone_project import config

if TYPE_CHECKING:
    from capstone_project.storage import Doc, DocStore


def read_text(name: str, data: bytes) -> str:
    """The text of an uploaded file: .txt and .md as UTF-8, .pdf page by page."""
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
    """One user's uploaded documents, kept in the same DocStore as the trips (so they live in
    MongoDB when the trips do). Each document is stored whole under its name; uploading a
    document with an existing name replaces it."""

    def __init__(self, store: "DocStore", user_id: str) -> None:
        self.store, self.user_id = store, user_id

    def _rows(self, name: str | None = None) -> "list[Doc]":
        where: dict[str, Any] = {"user_id": self.user_id}
        if name is not None:
            where["name"] = name
        return self.store.find("documents", where)

    def names(self) -> list[str]:
        """The names of the user's documents, sorted."""
        return sorted({r["name"] for r in self._rows()})

    def text(self, name: str) -> str | None:
        """The whole text of a document, or None if there is none with that name."""
        rows = self._rows(name)
        return rows[0]["text"] if rows else None

    def add(self, name: str, text: str) -> None:
        """Store a document whole, replacing one of the same name."""
        self.remove(name)
        self.store.insert("documents", {"user_id": self.user_id, "name": name, "text": text})

    def remove(self, name: str) -> None:
        for row in self._rows(name):
            self.store.delete("documents", row["id"])

    def mentions_amount(self, name: str, amount: float) -> bool:
        """Whether the document writes this amount: 249, 249.00, 249,00, 1,249.50 or 1.249,50."""
        text = self.text(name)
        if text is None:
            return False
        whole = f"{amount:.2f}"
        integer, cents = whole.split(".")
        forms = {whole, whole.replace(".", ","), integer if cents == "00" else whole}
        forms |= {f"{int(integer):,}.{cents}", f"{int(integer):,}".replace(",", ".") + f",{cents}"}
        digits = re.sub(r"[^\d.,]", " ", text)
        return any(re.search(rf"(?<![\d.,]){re.escape(form)}(?![\d]|[.,]\d)", digits) for form in forms)
