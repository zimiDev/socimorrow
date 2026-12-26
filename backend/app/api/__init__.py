"""
API routes module

``lab_bp`` (``.lab``) is part of the core runtime. The three blueprints below
belong to the optional legacy pipeline: their route modules are imported only by
``app.legacy``, so importing this package loads no legacy code.
"""

from flask import Blueprint

graph_bp = Blueprint('graph', __name__)
simulation_bp = Blueprint('simulation', __name__)
report_bp = Blueprint('report', __name__)


def _validate_legacy_request():
    from .guards import validate_request

    return validate_request()


for _blueprint in (graph_bp, simulation_bp, report_bp):
    _blueprint.before_request(_validate_legacy_request)
