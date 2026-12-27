"""SociMorrow native multi-agent simulation engine (pure core: stdlib + numpy).

Specification: docs/architecture/engine-spec.md. Models: docs/engine/models.md.
"""

from .agent_runtime import AgentRuntime
from .behavior import AsyncPolicy, Decision, DecisionContext, FeedItem, Policy, RuleBehavior
from .checkpoint import CHECKPOINT_VERSION, CheckpointError, CheckpointManager
from .clock import SimulationClock
from .config import DEFAULT_CONFIG, make_config
from .events import Event, EventScheduler
from .experiment import ExperimentResult, ExperimentRunner, RunRecord, Scenario, parameter_sweep
from .governor import BudgetExceeded, Limits, ResourceGovernor
from .interaction import InteractionEngine
from .memory import InMemoryMemory, MemoryEngine, SQLiteMemory
from .metrics import METRIC_KINDS, MetricsCollector, bimodality_coefficient, kmeans, opinion_metrics
from .network import Network, barabasi_albert, erdos_renyi, stochastic_block, watts_strogatz
from .population import Population, PopulationEngine, PopulationSpec
from .rng import PCG32
from .simulation import RunResult, RunStatus, SimulationEngine
from .version import ENGINE_VERSION
from .world import Agent, Post, WorldState

__all__ = [name for name in dir() if not name.startswith("_")]
