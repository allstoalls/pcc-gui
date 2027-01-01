"""File drops carry metadata, never an implicit read or a network request."""

import json


class DroppedFile:
    def __init__(self, uri, name, mime_type):
        self.uri = uri
        self.name = name
        self.mime_type = mime_type


class FileDrop:
    def __init__(self, files, x, y, modifiers):
        self.files = files
        self.x = x
        self.y = y
        self.modifiers = modifiers


def decode_file_drop(value):
    """Validate the complete native message before running application code."""
    if not isinstance(value, str) or len(value.encode("utf-8")) > 1048576:
        return None
    try:
        packet = json.loads(value)
    except (ValueError, RecursionError):
        return None
    if not isinstance(packet, dict):
        return None
    entries = packet.get("files")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 128:
        return None
    x = packet.get("x")
    y = packet.get("y")
    for coordinate in (x, y):
        if type(coordinate) not in (int, float) or not -10000000 <= coordinate <= 10000000:
            return None
    modifiers = packet.get("modifiers")
    if not isinstance(modifiers, list) or len(modifiers) > 4:
        return None
    if any(item not in ("cmd", "ctrl", "alt", "shift") for item in modifiers):
        return None
    if len(set(modifiers)) != len(modifiers):
        return None
    files = []
    for item in entries:
        if not isinstance(item, dict):
            return None
        uri = item.get("uri")
        name = item.get("name")
        mime = item.get("mime")
        if (not isinstance(uri, str) or not uri.startswith("file:///") or uri.startswith("file:////")
                or not isinstance(name, str) or not name or "/" in name or name in (".", "..")
                or not isinstance(mime, str) or "\0" in uri or "\0" in name or "\0" in mime):
            return None
        files.append(DroppedFile(uri, name, mime))
    return FileDrop(files, x, y, modifiers)
