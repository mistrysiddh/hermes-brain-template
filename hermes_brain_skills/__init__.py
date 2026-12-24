"""Hermes Brain Agent Skills - Multi-harness agent skills for Obsidian vaults.

Available skills:
- borg: Artifact intake/TRUST/ART adapters, record schema, pipeline agents
- system_one: System One Memory OS — invariants, storage, data model, decision layer

skill_pack and paper_mapping used to live here. They moved to _System/Scripts/ on
2026-11-09 and are not importable from this package.

All skills are multi-harness compliant:
- --vault CLI arg, deferred path resolution
- --dry-run default / --apply for human-in-the-loop
- Stdlib-only
- --test self-tests
"""

__version__ = "1.0.0"

from hermes_brain_skills import borg, system_one

__all__ = ["borg", "system_one", "__version__"]
