"""Frozen contracts shared by agent/, collector/, api/, replay/ and infra/ (owner: @A).

Import submodules explicitly (``from shared.schemas import Trip``). This package must stay
importable with nothing but the standard library + pydantic, and ``shared.keys`` /
``shared.corridor`` must stay importable with the standard library alone (infra/ uses them).

Changes here are contract changes: only @A edits, with a heads-up to the team first.
"""
