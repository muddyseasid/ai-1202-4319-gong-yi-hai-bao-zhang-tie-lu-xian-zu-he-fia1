from dataclasses import dataclass, replace
from math import isfinite

from .contracts import Decision, PosterIntent
from .solver_rules import continuation, evaluate, poster_size, verify_need, route_disposition
from ..primitives import Problem


@dataclass(frozen=True)
class ServiceResult:
    edition: int
    signal_head: int
    allowed: tuple[Decision, ...]
    withheld: tuple[Decision, ...]
    review: dict


def decide(retrieval, live, frame, intent):
    if retrieval.edition != live.edition or intent.stamp != retrieval.stamp:
        raise Problem('POLICY_VERSION_CHANGED', status=409)
    requirements = PosterIntent.read(intent.facts)
    verify_need(requirements)
    progress = continuation(requirements, retrieval.roster, live.states)
    evaluated = evaluate(retrieval.hits, requirements, frame, live.states, retrieval.roster, progress)
    evaluated = tuple(evaluated)
    expected = {hit.row['key'] for hit in retrieval.hits}
    seen = {entry.hit.row['key'] for entry in evaluated}
    if seen != expected or len(evaluated) != len(seen):
        raise RuntimeError('business decisions must account for each candidate exactly once')
    for entry in evaluated:
        if entry.hit.edition != retrieval.edition or not isfinite(entry.value):
            raise RuntimeError('decision issued with inconsistent search evidence')
    allowed = tuple(replace(entry,details={**entry.details,**poster_size(entry.hit,requirements,frame)})
                    for entry in evaluated if entry.eligible)
    withheld = tuple(entry for entry in evaluated if not entry.eligible)
    return ServiceResult(retrieval.edition, live.sequence, allowed, withheld,
                         route_disposition(requirements,allowed,withheld,progress))
