"""Provider-agnostic intelligence layer (engine spec section 7). See docs/providers.md."""

from .base import Capabilities, ChatProvider, Completion, Message
from .budget import Budget, BudgetHook, ConcurrencyLimiter
from .errors import (AuthError, BudgetExceeded, InvalidResponse, ProviderError, ProviderTimeout,
                     RateLimited)
from .pricing import PriceTable
from .registry import PROVIDERS, build_provider, describe, test_connection
from .retry import RetryPolicy
from .ssrf import UnsafeURL, validate_base_url
from .usage import UsageLedger

__all__ = [
    "AuthError", "Budget", "BudgetExceeded", "BudgetHook", "Capabilities", "ChatProvider",
    "Completion", "ConcurrencyLimiter", "InvalidResponse", "Message", "PROVIDERS", "PriceTable",
    "ProviderError", "ProviderTimeout", "RateLimited", "RetryPolicy", "UnsafeURL", "UsageLedger",
    "build_provider", "describe", "test_connection", "validate_base_url",
]
