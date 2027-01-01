"""Prepares text for places with little space."""

from __future__ import annotations


def shorten(text: str, letters: int) -> str:
    """Return a text with at most this many letters. Three dots show that something is missing."""
    if len(text) <= letters:
        return text
    return f"{text[: letters - 1].rstrip()}…"
