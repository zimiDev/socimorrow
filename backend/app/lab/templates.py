"""Experiment and population templates. All populations are synthetic and illustrative:
the numbers are starting assumptions to edit, not measurements of real groups."""

from __future__ import annotations

import copy


def _normal(mean: float, std: float) -> dict:
    return {"type": "normal", "mean": mean, "std": std}


def _group(name: str, share: float, opinion: float, spread: float = 0.3, **traits) -> dict:
    group = {"name": name, "share": share, "opinion": _normal(opinion, spread)}
    if traits:
        group["traits"] = {key: _normal(value, 0.12) for key, value in traits.items()}
    return group


def _population(groups: list, network: dict, demographics: dict | None = None, size: int = 300) -> dict:
    spec = {"size": size, "groups": groups, "network": network}
    if demographics:
        spec["demographics"] = demographics
    return spec


_AGES = {"age_band": {"18-29": 25, "30-44": 35, "45-64": 28, "65+": 12}}

POPULATIONS = {
    "consumers": _population([
        _group("enthusiasts", 0.2, 0.4, openness=0.7, influence=0.4),
        _group("mainstream", 0.55, 0.0),
        _group("sceptics", 0.25, -0.35, stubbornness=0.5)],
        {"type": "small_world", "k": 8, "beta": 0.1}, _AGES),
    "customers": _population([
        _group("price_sensitive", 0.45, -0.3, stubbornness=0.4),
        _group("value_seekers", 0.4, 0.0),
        _group("loyalists", 0.15, 0.35, influence=0.45)],
        {"type": "scale_free", "m": 4}, _AGES),
    "general_public": _population([
        _group("supportive", 0.3, 0.35), _group("undecided", 0.4, 0.0, 0.2),
        _group("opposed", 0.3, -0.35)],
        {"type": "small_world", "k": 8, "beta": 0.15}, _AGES),
    "employees": _population([
        _group("leadership", 0.08, 0.45, influence=0.65),
        _group("managers", 0.17, 0.15, influence=0.45),
        _group("staff", 0.75, -0.1)],
        {"type": "groups", "p_in": 0.05, "p_out": 0.008}),
    "community": _population([
        _group("core_members", 0.15, 0.1, influence=0.55, activity=0.65),
        _group("regulars", 0.45, 0.0), _group("lurkers", 0.4, -0.05, activity=0.15)],
        {"type": "scale_free", "m": 4}),
}


def _campaign(tick: int, stance: float, message: str, fraction: float, group: str | None = None) -> dict:
    spec = {"type": "inject_post", "tick": tick, "stance": stance, "text": message,
            "target": {"fraction": fraction}}
    if group:
        spec["target"]["group"] = group
    return spec


def _hypothesis(statement: str, scenario: str, metric: str = "mean_opinion",
                direction: str = "increase") -> dict:
    return {"statement": statement, "scenario": scenario, "metric": metric, "direction": direction}


def _objective(metric: str, direction: str, weight: float) -> dict:
    return {"metric": metric, "direction": direction, "weight": weight}


_OBJECTIVES = [_objective("mean_opinion", "maximize", 0.5),
               _objective("variance", "minimize", 0.3),
               _objective("share_oppose", "minimize", 0.2)]


def _experiment(title, question, objective, topic, population, alternatives, hypotheses,
                objectives=None) -> dict:
    return {
        "title": title, "research_question": question, "decision_objective": objective,
        "config": {"ticks": 48, "topic": topic}, "population": population,
        "scenarios": [{"name": "Baseline", "description": "No intervention.", "baseline": True,
                       "interventions": []}]
        + [{"name": name, "description": description, "baseline": False, "interventions": steps}
           for name, description, steps in alternatives],
        "hypotheses": hypotheses, "objectives": copy.deepcopy(objectives or _OBJECTIVES),
    }


EXPERIMENTS = {
    "product_launch": _experiment(
        "Product launch", "Which launch approach builds more support for the new product?",
        "Choose a launch approach that raises support without splitting the audience.",
        "the new product", "consumers",
        [("Broad announcement", "One announcement to 60% of the audience.",
          [_campaign(2, 0.6, "Announcing the new product.", 0.6)]),
         ("Early adopters first", "Enthusiasts hear first, a wider message follows.",
          [_campaign(2, 0.7, "Early access for enthusiasts.", 1.0, "enthusiasts"),
           _campaign(12, 0.5, "What early users are saying.", 0.4)])],
        [_hypothesis("A broad announcement raises mean support.", "Broad announcement"),
         _hypothesis("Seeding enthusiasts raises mean support.", "Early adopters first")]),
    "pricing_decision": _experiment(
        "Pricing decision", "How could a price change be communicated with least backlash?",
        "Keep opposition to the new price low.", "the new price", "customers",
        [("Explain the reasons", "Explain the cost drivers.",
          [_campaign(2, 0.3, "Why the price is changing.", 0.7)]),
         ("Loyalty discount", "Offer price sensitive customers a discount.",
          [{"type": "shift_opinion", "tick": 2, "delta": 0.2,
            "target": {"group": "price_sensitive", "fraction": 0.8}},
           _campaign(4, 0.4, "A discount for existing customers.", 0.6)])],
        [_hypothesis("A loyalty discount reduces opposition.", "Loyalty discount",
                     "share_oppose", "decrease")],
        [_objective("share_oppose", "minimize", 0.5), _objective("mean_opinion", "maximize", 0.3),
         _objective("variance", "minimize", 0.2)]),
    "marketing_campaign": _experiment(
        "Marketing campaign", "Does one burst or a sustained campaign work better?",
        "Maximise support and reach.", "the campaign offer", "consumers",
        [("Single burst", "One large push.", [_campaign(2, 0.7, "Big launch offer.", 0.8)]),
         ("Sustained drip", "Three smaller waves.",
          [_campaign(t, 0.5, "A reminder about the offer.", 0.3) for t in (2, 8, 14)])],
        [_hypothesis("A sustained campaign raises mean support.", "Sustained drip"),
         _hypothesis("A single burst raises mean support.", "Single burst")],
        [_objective("mean_opinion", "maximize", 0.6), _objective("reach", "maximize", 0.4)]),
    "policy_research": _experiment(
        "Policy research", "How does outreach change support and polarisation for a policy?",
        "Raise support without increasing polarisation.", "the proposed policy", "general_public",
        [("Information campaign", "Neutral-to-positive factual messages.",
          [_campaign(t, 0.25, "Facts about the proposed policy.", 0.5) for t in (2, 12)]),
         ("Advocacy campaign", "Strongly supportive messaging.",
          [_campaign(t, 0.9, "Back the proposed policy now.", 0.5) for t in (2, 12)])],
        [_hypothesis("Advocacy increases polarisation.", "Advocacy campaign", "variance"),
         _hypothesis("Information raises support.", "Information campaign")]),
    "organizational_decision": _experiment(
        "Organizational decision", "How should a change be introduced to staff?",
        "Gain staff support and agreement.", "the reorganisation", "employees",
        [("Top-down announcement", "Leadership announces to everyone.",
          [_campaign(2, 0.8, "Leadership announces the change.", 1.0)]),
         ("Consultation first", "Staff activity and balanced messages before the decision.",
          [{"type": "set_activity", "tick": 1, "multiplier": 1.4, "target": {"group": "staff"}},
           _campaign(6, 0.3, "Open questions about the change.", 0.8, "staff")])],
        [_hypothesis("Consultation raises consensus.", "Consultation first", "consensus")],
        [_objective("mean_opinion", "maximize", 0.4), _objective("consensus", "maximize", 0.4),
         _objective("share_oppose", "minimize", 0.2)]),
    "community_management": _experiment(
        "Community management", "Which response calms a contested community rule?",
        "Reduce polarisation around the rule.", "the new community rule", "community",
        [("Moderator statement", "One statement to everyone.",
          [_campaign(2, 0.4, "Moderators explain the rule.", 0.9)]),
         ("Engage core members", "Brief the most active members first.",
          [{"type": "shift_opinion", "tick": 2, "toward": 0.3, "amount": 0.5,
            "target": {"group": "core_members"}}])],
        [_hypothesis("Engaging core members reduces polarisation.", "Engage core members",
                     "variance", "decrease")],
        [_objective("variance", "minimize", 0.5), _objective("mean_opinion", "maximize", 0.3),
         _objective("consensus", "maximize", 0.2)]),
}


def experiment(key: str) -> dict | None:
    found = EXPERIMENTS.get(key)
    return copy.deepcopy(found) if found else None


def population(key: str) -> dict | None:
    found = POPULATIONS.get(key)
    return copy.deepcopy(found) if found else None
