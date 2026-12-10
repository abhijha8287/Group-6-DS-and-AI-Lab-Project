"""Resumable enquiries with human handoff (Solar, M6 novelty feature).

A shared SQLite case store (``store``) keeps a caller's enquiry across calls: confirmed facts, one
staff handoff per case and at most one active callback per case on a shared one-line calendar.
``sandbox.ResumableSandbox`` is the per-session validation layer over it (harness-managed identity,
time-bound callback confirmation from ``readback``); ``tools`` holds the agent-facing schemas.
"""
