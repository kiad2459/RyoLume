"""Stable developer-facing contract for explicitly registered tool plugins.

This is a development contract, not an untrusted-code sandbox. V0.3 will add
manifests, installation consent and permission isolation.
"""
from __future__ import annotations
from typing import Protocol, runtime_checkable

@runtime_checkable
class ToolPlugin(Protocol):
    name: str
    version: str
    permissions: tuple[str, ...]
    def register(self, registry) -> object: ...
