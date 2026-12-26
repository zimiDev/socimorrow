"""Security regression tests reuse the lab fixtures (temporary database, no network)."""

from lab.conftest import api, app, service  # noqa: F401  (fixtures)
