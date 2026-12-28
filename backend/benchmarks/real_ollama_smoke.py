"""Opt-in real Ollama smoke using synthetic messages and a strict call budget."""
import json

from app.providers import Budget, BudgetExceeded, Message, RetryPolicy, UsageLedger
from app.providers.ollama import OllamaProvider

MODEL = "smollm2:135m-instruct-q4_0"


def main():
    ledger = UsageLedger()
    budget = Budget(max_calls=2)
    provider = OllamaProvider(
        MODEL, base_url="http://127.0.0.1:11434", timeout=90,
        retry=RetryPolicy(max_attempts=1), budget=budget, ledger=ledger,
    )
    assert MODEL in (provider.list_models() or []), "expected model must be installed"
    capabilities = provider.capabilities()
    print("Ollama capabilities:", json.dumps(capabilities.to_dict(), sort_keys=True))
    for prompt in ("Say hello in English.", "Name a primary color."):
        result = provider.complete([Message("user", prompt)], max_tokens=24,
                                   temperature=0, stage="real_ollama_smoke")
        assert result.text.strip(), "generated response was empty"
        assert result.provider == "ollama"
        assert result.usage["completion_tokens"] > 0, "expected Ollama completion usage"
        print(json.dumps({"provider": result.provider, "model": result.model,
                          "usage": result.usage, "latency_s": round(result.latency_s, 3)}))
    try:
        provider.complete([Message("user", "This call must be blocked.")], max_tokens=1)
    except BudgetExceeded:
        print("PASS: third request refused by max_calls=2")
    else:
        raise AssertionError("call budget did not block request")
    summary = ledger.aggregate()["totals"]
    assert summary["calls"] == 2 and summary["errors"] == 0
    assert budget.calls == 2
    print("PASS: two real Ollama completions, token accounting and budget guard")


if __name__ == "__main__":
    main()
