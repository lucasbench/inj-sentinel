# Sentipedia — Function and Class Index

**Status: NOT YET GENERATED.** This document intentionally does not invent function names or line numbers.

## Planned catalog
For each tracked Python file, produce a source-derived record for:
- module path and Git commit
- top-level functions, async functions, classes, and methods
- start/end line, signature, annotations, docstring
- imports and a link to the exact commit/line
- human-reviewed summary of side effects (database writes, network requests, order submission, process control)

## Generation approach
Use Python's standard-library `ast` module to parse files **without importing or executing application code**. The index must be deterministic and should record syntax errors rather than silently skipping files. Generated data cannot prove dynamic dispatch or side effects.

## Next implementation
Add `tools/generate_function_index.py`, generate the catalog from a pinned checkout, inspect its completeness, then add a CI drift check. Keep generated data and manually reviewed architectural notes distinct.

Until that work is complete, use [FILE_INDEX.md](FILE_INDEX.md) and inspect source directly. Never claim this placeholder is an exhaustive code encyclopedia.
