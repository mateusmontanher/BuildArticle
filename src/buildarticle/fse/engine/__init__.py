"""FSE trajectory engine (T2): elapsed-day clock, private state, persistence and sealing.

The engine reuses the frozen LP1/LP2 simulator dynamics and the frozen STAPLE correction read-only.
It adds the FSE clock, blinding, the attempts ledger, the state hash chain, retries and sealing.
"""

from buildarticle.fse.engine.engine import EngineStep, TrajectoryEngine
from buildarticle.fse.engine.errors import FseIntegrityError, TrajectorySpecError
from buildarticle.fse.engine.guard import assert_blinded_request
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.engine.plan import AgendaLesson
from buildarticle.fse.engine.seal import verify_trajectory
from buildarticle.fse.engine.spec import TrajectorySpec, make_trajectory_spec
from buildarticle.fse.engine.transport import MockRenderer, RenderPending, Transport
from buildarticle.fse.engine.validate import ResponseInvalid, parse_rendering

__all__ = [
    "AgendaLesson",
    "EngineStep",
    "FseIntegrityError",
    "MockRenderer",
    "RenderPending",
    "ResponseInvalid",
    "Transport",
    "TrajectoryEngine",
    "TrajectoryLayout",
    "TrajectorySpec",
    "TrajectorySpecError",
    "assert_blinded_request",
    "make_trajectory_spec",
    "parse_rendering",
    "verify_trajectory",
]
