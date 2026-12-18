"""Upload validation. The client's file name and content type are never trusted for anything but display."""

import codecs
from dataclasses import dataclass

ALLOWED = {  # extension -> content type that the SERVER assigns
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "md": "text/markdown",
}
HEAD_BYTES = 4096


class InvalidFileName(ValueError):
    pass


class UnsupportedFile(ValueError):
    pass


@dataclass(frozen=True)
class Checked:
    name: str
    extension: str
    content_type: str


def clean_filename(raw: str | None) -> str:
    """Display name only. Anything that looks like a path is rejected, not repaired."""
    name = (raw or "").strip()
    if not name or len(name) > 255:
        raise InvalidFileName("File name is missing or longer than 255 characters")
    if "/" in name or "\\" in name or ".." in name or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise InvalidFileName("File name must not contain path separators, '..' or control characters")
    return name


def check_upload(raw_name: str | None, head: bytes, *, complete: bool = False) -> Checked:
    """Extension must be allowed AND the leading bytes must fit it. (docx is only checked as a ZIP.)

    `complete` says the head is the whole file, so a UTF-8 sequence cut off at its end is an error, not a
    sequence that continues past the head.
    """
    name = clean_filename(raw_name)
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in ALLOWED:
        raise UnsupportedFile("Only pdf, docx, txt and md files are accepted")
    if extension == "pdf":
        ok = head.startswith(b"%PDF-")
    elif extension == "docx":
        ok = head.startswith(b"PK\x03\x04")
    else:  # txt, md: UTF-8 text without NUL bytes (UTF-16 is not accepted)
        ok = b"\x00" not in head
        if ok:
            try:
                codecs.getincrementaldecoder("utf-8-sig")("strict").decode(head, final=complete)
            except UnicodeDecodeError:
                ok = False
    if not ok:
        raise UnsupportedFile(f"The file's content does not look like a .{extension} file")
    return Checked(name, extension, ALLOWED[extension])
