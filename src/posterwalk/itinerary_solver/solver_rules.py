from dataclasses import dataclass

from ..primitives import Problem

from .contracts import allow, refuse


POSTED_REASON = 'POSTED_ALREADY'


@dataclass(frozen=True)
class Tour:
    bonus: int
    covered: tuple[str, ...]
    route: tuple
    essential_hits: int = 0
    booked_kept: int = 0


@dataclass(frozen=True)
class Continuation:
    """What the crew already did before this walk starts."""

    posted: dict
    reserved: tuple[str, ...]
    spent: int
    covered: tuple[str, ...]
    unknown: tuple[str, ...]

    def remaining_minutes(self, plan):
        return max(0, plan.max_minutes-self.spent)

    def remaining_stops(self, plan):
        return max(0, plan.max_stops-len(self.posted))


def continuation(plan, records, states=None):
    """Resolve continued stops against the current edition and live signals.

    A posted stop is not dispatched again, but its block still counts as covered
    and its minutes still come out of the budget. A stop the crew has already
    visited keeps that coverage even if the board was blocked afterwards. Booked
    stops stay preferred so the crew has fewer appointments to move, and a
    booking that is blocked now cannot be honoured. A successful outcome and a
    still-open reservation are also read as continued stops.
    """
    records = records or {}
    live = states or {}
    named = set(plan.posted)
    posted, unknown = {}, []
    for identifier in named:
        row = records.get(identifier)
        if row is None:
            unknown.append(identifier)
        else:
            posted[identifier] = row
    reserved = set(plan.reserved) - set(posted)
    for identifier, signal in live.items():
        row = records.get(identifier)
        if row is None or identifier in posted or signal is None:
            continue
        done = any(item.get('success') is True for item in signal.outcome)
        if done:
            posted[identifier] = row
        if signal.blocked:
            reserved.discard(identifier)
            continue
        if signal.reservations:
            reserved.add(identifier)
    spent = sum(_visit(row) for row in posted.values())
    covered = tuple(sorted({row['fields']['block'] for row in posted.values()}))
    return Continuation(posted, tuple(sorted(reserved)), spent, covered, tuple(unknown))


def _visit(row):
    return row['fields']['walking_min']+row['fields']['service_min']


def solve(pool, plan, covered=(), spent=0, stops=0, preferred=()):
    """Plan the next walk from the blocks and minutes already accounted for."""
    essential = set(plan.essential)
    preferred = set(preferred)
    start = tuple(sorted(set(covered)))
    hits = sum(1 for block in start if block in essential)
    budget = plan.max_minutes-spent
    capacity = plan.max_stops-stops
    states = {(0, 0, (hits, start)): Tour(0, start, (), hits, 0)}
    for hit, cost in pool:
        if budget <= 0 or capacity <= 0:
            break
        block = hit.row['fields']['block']
        for (walked, taken, (essential_hits, named)), partial in tuple(states.items()):
            if (walked+cost > budget or spent+walked+cost > hit.row['fields']['open_minutes']
                    or taken >= capacity or block in named):
                continue
            segment = (walked+cost, taken+1, (essential_hits+(block in essential), tuple(sorted((*named, block)))))
            kept = partial.booked_kept + (hit.row['key'] in preferred)
            points = hit.row['fields']['reach'] + (500 if block in essential else 0)
            trial = Tour(partial.bonus+points, segment[2][1], partial.route+((hit, walked+cost, cost),),
                         segment[2][0], kept)
            if segment not in states or _rank(trial) > _rank(states[segment]):
                states[segment] = trial
        if len(states) > 2500:
            states = dict(sorted(states.items(), key=lambda pair: (_order(pair[1]), pair[0]))[:2500])
    winner = min(states, key=lambda key: (_order(states[key]), key))
    return states[winner]


def _rank(tour):
    return (tour.essential_hits, tour.booked_kept, tour.bonus)


def _order(tour):
    """Required blocks outrank booked stops, which outrank raw reach."""
    return (-tour.essential_hits, -tour.booked_kept, -tour.bonus)


def evaluate(hits, plan, frame, states, records=None, progress=None):
    records = records or {}
    progress = progress or continuation(plan, records, states)
    pool, ignored = [], []
    budget = progress.remaining_minutes(plan)
    for hit in hits:
        site = hit.row['fields']
        elapsed = _visit(hit.row)
        if hit.row['key'] in progress.posted:
            ignored.append(refuse(hit, POSTED_REASON, block=site['block'],
                                  stop_minutes=elapsed, already_posted=True))
        elif site['slot_cm'] < plan.fit_cm or site['permission'] != plan.authorization:
            ignored.append(refuse(hit, 'POSTING_SLOT_NOT_AUTHORIZED'))
        elif elapsed <= 0 or elapsed > min(budget, site['open_minutes']-progress.spent):
            ignored.append(refuse(hit, 'POSTING_DEADLINE_UNREACHABLE'))
        else:
            pool.append((hit, elapsed))
    # Required boards with the earliest closing time are considered first.
    pool.sort(key=lambda entry: (entry[0].row['fields']['open_minutes'], entry[0].row['key']))
    tour = solve(pool, plan, progress.covered, progress.spent, len(progress.posted), progress.reserved)
    route_keys = {hit.row['key'] for hit, _, _ in tour.route}
    ignored.extend(refuse(hit, 'ROUTE_BUDGET_OR_DUPLICATE_BLOCK')
                   for hit, _ in pool if hit.row['key'] not in route_keys)
    missing = tuple(sorted(set(plan.essential)-set(tour.covered)))
    approved = [allow(hit, 'BOARD_IN_ITINERARY', float(tour.bonus), sequence=position,
                      cumulative_minutes=progress.spent+walked, stop_minutes=cost,
                      posted_before=len(progress.posted),
                      neighborhoods=tour.covered, essential_missing=missing)
                for position, (hit, walked, cost) in enumerate(tour.route, 1)]
    return approved + ignored


def poster_size(hit, requirements, frame):
    """The margin is recorded before combining boards into a route."""
    listing = hit.row
    row = listing['fields']
    value = row['slot_cm']-requirements.fit_cm
    return {
        'posting_width_margin_cm': round(value, 6),
        'published_slot_cm': row['slot_cm'],
        'listing_revision': listing['revision'],
        'record_opens': listing['opens'],
        'record_closes': listing['closes'],
    }


def verify_need(self):
    if len(self.essential) > self.max_stops:
        raise Problem('REQUIRED_BOARDS_EXCEED_ROUTE_SIZE')


def route_disposition(requirements, confirmed, excluded, progress=None):
    progress = progress or Continuation({}, (), 0, (), ())
    covered = set(progress.covered)
    if confirmed:
        covered |= set(confirmed[0].details['neighborhoods'])
    missing = tuple(sorted(set(requirements.essential)-covered))
    kept = sorted(set(progress.reserved) & {decision.hit.row['key'] for decision in confirmed})
    review = {
        'maximum_minutes': requirements.max_minutes,
        'compulsory_neighborhoods': len(requirements.essential),
        'requested_width_cm': requirements.fit_cm,
        'continuation': {
            'already_posted': sorted(progress.posted),
            'already_posted_minutes': progress.spent,
            'covered_by_posted': list(progress.covered),
            'reserved_boards': list(progress.reserved),
            'reserved_kept': kept,
            'unknown_posted': list(progress.unknown),
            'remaining_minutes': progress.remaining_minutes(requirements),
            'remaining_stops': progress.remaining_stops(requirements),
            'covered_neighborhoods': sorted(covered),
            'essential_missing': list(missing),
        },
    }
    effects = {reason: 0 for reason in
               ('ROUTE_BUDGET_OR_DUPLICATE_BLOCK', 'POSTING_SLOT_NOT_AUTHORIZED', POSTED_REASON)}
    measurements = {}
    for decision in confirmed:
        part = decision.details.get('cumulative_minutes')
        if part is not None:
            measurements[decision.hit.row['key']] = part
    for deferred in excluded:
        restriction = deferred.reason
        if restriction in effects:
            effects[restriction] += 1
    review['dispositions'] = effects
    review['observed_cumulative_minutes'] = measurements
    review['material_checks_complete'] = all(item.hit.row['revision'] > 0 for item in confirmed)
    return {'posting_authority': review}
