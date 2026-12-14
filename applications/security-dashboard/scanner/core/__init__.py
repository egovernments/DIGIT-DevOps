"""Cross-cutting helpers: page caching and request context."""
from .cache import cached_page
from .context import view_branch, branch_context
