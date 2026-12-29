"""The traveller's documents: reading uploads, storing them per user, finding amounts."""

import pytest

from capstone_project import config, documents
from capstone_project.documents import DocumentIndex, read_text


def make_pdf(*pages):
    """A minimal PDF with one line of text per page (ASCII, no brackets), so no file is needed."""
    n = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {n} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("ascii")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


@pytest.fixture
def docs(store):
    return DocumentIndex(store, "u1")


# read_text

@pytest.mark.parametrize("name", ["a.txt", "a.md", "a.csv", "a.json", "A.TXT"])
def test_text_files_are_decoded_as_utf8(name):
    assert read_text(name, "Belém: 12,50 €".encode()) == "Belém: 12,50 €"


def test_bytes_that_are_not_utf8_are_replaced_not_refused():
    assert read_text("a.txt", b"caf\xe9") == "caf\ufffd"


@pytest.mark.parametrize("name", ["photo.png", "file.docx", "no_extension"])
def test_other_file_types_are_refused(name):
    with pytest.raises(ValueError, match="files are read"):
        read_text(name, b"data")


def test_the_size_limit_is_inclusive(monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 10)

    assert read_text("a.txt", b"x" * 10) == "x" * 10
    with pytest.raises(ValueError, match="larger than"):
        read_text("a.txt", b"x" * 11)


def test_a_pdf_is_read_page_by_page():
    text = read_text("booking.pdf", make_pdf("Hotel Alfama", "Total paid 389.00 EUR"))

    first, second = text.split("\n\n")
    assert "Hotel Alfama" in first
    assert "389.00" in second


def test_a_pdf_page_without_text_gives_an_empty_string():
    assert read_text("scan.pdf", make_pdf("")).strip() == ""


def test_a_broken_pdf_raises():
    from pypdf.errors import PyPdfError

    with pytest.raises(PyPdfError):
        read_text("broken.pdf", b"not a pdf")


# DocumentIndex

def test_a_new_index_is_empty(docs):
    assert docs.names() == []
    assert docs.text("missing.txt") is None


def test_documents_are_stored_and_listed_in_order(docs):
    docs.add("b.txt", "second")
    docs.add("a.txt", "first")

    assert docs.names() == ["a.txt", "b.txt"]
    assert docs.text("a.txt") == "first"


def test_adding_the_same_name_replaces_the_document(docs, store):
    docs.add("a.txt", "old")
    docs.add("a.txt", "new")

    assert docs.text("a.txt") == "new"
    assert len(store.find("documents", {"user_id": "u1"})) == 1


def test_remove_deletes_only_that_document(docs):
    docs.add("a.txt", "1")
    docs.add("b.txt", "2")

    docs.remove("a.txt")
    docs.remove("missing.txt")  # nothing to remove: no error

    assert docs.names() == ["b.txt"]


def test_users_cannot_see_or_change_each_others_documents(docs, store):
    other = DocumentIndex(store, "u2")
    docs.add("a.txt", "mine 50")

    assert other.names() == []
    assert other.text("a.txt") is None
    assert not other.mentions_amount("a.txt", 50)
    other.add("a.txt", "theirs")
    other.remove("a.txt")

    assert docs.text("a.txt") == "mine 50"


# mentions_amount

@pytest.mark.parametrize(("written", "amount"), [
    ("389", 389),
    ("89.4", 89.4),
    ("74,50", 74.5),
    ("1,249.50", 1249.5),
    ("1.249,50", 1249.5),
    ("1 249,00", 1249),
    ("1\u00a0249,00", 1249),
    ("1\u202f249", 1249),
])
def test_common_number_formats_are_found(docs, written, amount):
    docs.add("a.txt", f"Total: {written} EUR.")

    assert docs.mentions_amount("a.txt", amount)


def test_a_different_amount_is_not_found(docs):
    docs.add("a.txt", "Total 389.00 EUR")

    assert not docs.mentions_amount("a.txt", 389.01)
    assert not docs.mentions_amount("a.txt", 38)
    assert not docs.mentions_amount("missing.txt", 389)


@pytest.mark.parametrize("amount", [2027, 3, 10, 7, 15])
def test_dates_and_times_are_not_amounts(docs, amount):
    docs.add("a.txt", "Check-in 2027-03-10, paid 10/03/2027, departs 07:15.")

    assert not docs.mentions_amount("a.txt", amount)


def test_csv_cells_are_read_apart(docs):
    docs.add("a.csv", "nights,price\n3,389")

    assert docs.mentions_amount("a.csv", 389)
    assert docs.mentions_amount("a.csv", 3)


def test_parse_number_rejects_what_is_not_an_amount():
    assert documents._parse_number("1.2.3") is None
    assert documents._parse_number("10.03.2027") is None
