from app.engine import Agent, Network, Population, PopulationEngine, PopulationSpec, SimulationEngine


def population(size=60, seed=5, **spec):
    return PopulationEngine().build({"size": size, **spec}, seed)


def engine(pop=None, ticks=12, seed=3, config=None, **kwargs):
    return SimulationEngine(pop or population(), {"ticks": ticks, **(config or {})}, seed=seed, **kwargs)


def manual_population(opinions, edges=(), activity=1.0, **traits):
    """Hand-built population: agent i follows j for each (i, j) in edges."""
    agents = []
    for i, opinion in enumerate(opinions):
        values = {"openness": 0.5, "conformity": 0.5, "activity": activity, "influence": 1.0,
                  "stubbornness": 0.0, **traits}
        agents.append(Agent(id=f"a{i + 1:04d}", name=f"Agent {i + 1}", group="g", demographics={},
                            traits=values, opinion=opinion, confidence=0.5, memory_key=f"a{i + 1:04d}"))
    net = Network(len(opinions))
    for a, b in edges:
        net.add_edge(a, b)
    return Population(PopulationSpec(size=len(opinions)), 0, agents, net)
