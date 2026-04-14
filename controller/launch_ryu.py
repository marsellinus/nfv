#!/usr/bin/env python3
"""Compatibility launcher for Ryu on newer eventlet versions."""

from __future__ import annotations

import sys

import eventlet.wsgi

# Ryu 4.x imports ALREADY_HANDLED from eventlet.wsgi, but newer eventlet
# versions removed it. Inject a compatibility sentinel before Ryu imports.
if not hasattr(eventlet.wsgi, "ALREADY_HANDLED"):
    eventlet.wsgi.ALREADY_HANDLED = object()

from ryu.cmd import manager


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.argv = [sys.argv[0], "/app/controller/ryu_app.py"]
    manager.main()
