"""Read declared evidence and publish local receipts."""

import hashlib
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
import unicodedata


class ReceiptError(ValueError):
    """A path or receipt cannot be used."""


WINDOWS_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³"
}


def portable_path(value):
    if not isinstance(value, str) or not value:
        raise ReceiptError("file paths must be nonempty strings")
    if any(
        character in '<>:"\\|?*' or unicodedata.category(character) in {"Cc", "Cs"}
        for character in value
    ):
        raise ReceiptError(f"invalid relative file path {value!r}")

    for component in value.split("/"):
        if (
            not component
            or component.endswith((".", " "))
            or component.split(".", 1)[0].rstrip().upper() in WINDOWS_DEVICES
        ):
            raise ReceiptError(f"invalid relative file path {value!r}")
    return value


def distinct_paths(receipt_path, inputs, outputs):
    keys = set()
    for path in (receipt_path, *inputs, *outputs):
        key = unicodedata.normalize("NFC", portable_path(path)).casefold()
        if key in keys:
            raise ReceiptError(f"file path is declared more than once: {path!r}")
        keys.add(key)

    for key in keys:
        parents = key.split("/")[:-1]
        for index in range(1, len(parents) + 1):
            if "/".join(parents[:index]) in keys:
                raise ReceiptError(f"a declared file is also a parent directory: {key!r}")


def file_path(root, relative, *, allow_missing=False):
    current = root
    parts = relative.split("/")
    for index, part in enumerate(parts):
        current /= part
        is_leaf = index == len(parts) - 1
        try:
            info = current.lstat()
        except FileNotFoundError:
            if allow_missing and is_leaf:
                break
            raise

        is_reparse_point = (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
        if stat.S_ISLNK(info.st_mode) or is_reparse_point:
            raise ReceiptError(f"links are not allowed in {relative!r}")
        expected_type = stat.S_ISREG if is_leaf else stat.S_ISDIR
        if not expected_type(info.st_mode):
            raise ReceiptError(f"expected a regular file path: {relative!r}")
    return current


def _open_regular(root, relative):
    path = file_path(root, relative)
    regular_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        return os.open(path, regular_flags)

    # Open each component relative to its parent to reject exchanged symlinks.
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(root, directory_flags)
    try:
        parts = relative.split("/")
        for part in parts[:-1]:
            child = os.open(part, directory_flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return os.open(
            parts[-1],
            regular_flags | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=descriptor,
        )
    finally:
        os.close(descriptor)


def fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_file(root, relative, reader):
    with os.fdopen(_open_regular(root, relative), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ReceiptError(f"expected a regular file: {relative!r}")

        contents = reader(stream)
        after = os.fstat(stream.fileno())
        current = file_path(root, relative).lstat()
        if fingerprint(before) != fingerprint(after) or fingerprint(after) != fingerprint(current):
            raise ReceiptError(f"file changed during read: {relative!r}")
    return contents, before.st_size


def evidence(root, relative):
    try:
        digest, size = read_file(root, relative, lambda stream: hashlib.file_digest(stream, "sha256"))
    except FileNotFoundError:
        return {"path": relative, "problem": "missing"}
    except (OSError, ReceiptError):
        return {"path": relative, "problem": "unreadable"}
    return {"path": relative, "sha256": digest.hexdigest(), "size": size}


def publish(root, relative, data, previous=None):
    destination = file_path(root, relative, allow_missing=previous is None)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        if previous is None:
            try:
                os.link(temporary, destination)
            except FileExistsError:
                raise ReceiptError(f"receipt already exists: {relative!r}") from None
        else:
            if fingerprint(destination.lstat()) != previous:
                raise ReceiptError(f"receipt was modified by another writer: {relative!r}")
            os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    if previous is None:
        return fingerprint(destination.lstat())
    return None
