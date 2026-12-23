"""Explicitly reviewed workflows beyond standard ModelAdmin CRUD and changelist actions."""

from . import adapters, interface, mail, protected, site  # noqa: F401
from .framework import browser  # noqa: F401
from .framework.registry import register_operation

__all__ = ["register_operation"]
