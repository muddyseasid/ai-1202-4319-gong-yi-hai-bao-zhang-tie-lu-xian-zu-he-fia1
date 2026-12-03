from functools import lru_cache

from .contracts import Hit, Retrieval, visible_listing
from .postings import Postings, domain_lane, rank_fuse
from ..primitives import Problem, decode, posted_boards, stable


@lru_cache(maxsize=12)
def _index(edition_stamp, corpus_stamp):
    return Postings(decode(corpus_stamp))


def carried_boards(intent, live):
    """Boards the continuation keeps in hand even when the query did not recall them.

    A posted stop is already behind the crew, so a block that arrives later
    cannot pull it back into the walk. A board with a successful outcome or an
    open reservation is likewise continued. A booking that is currently blocked,
    or a record whose audience the caller cannot see, is not continued.
    """
    named = set(intent.continuation)
    posted = set(posted_boards(intent.facts))
    for identifier, signal in live.items():
        if signal is None:
            continue
        if any(item.get('success') is True for item in signal.outcome):
            posted.add(identifier)
        if signal.reservations:
            named.add(identifier)
    return named, posted


def _reachable(row, frame, live, posted):
    identifier = row['key']
    signal = live.get(identifier)
    if row['market'] != frame.actor.market or not row['audience'] or not frame.actor.permits(row['audience']):
        return False
    if signal is not None and signal.audience is not None and not frame.actor.permits(signal.audience):
        return False
    if identifier in posted:
        return True
    if signal is not None and signal.blocked:
        return False
    return row['opens'] <= frame.at < row['closes']


def retrieve(intent, edition, frame, live):
    if (intent.edition, intent.stamp) != (edition.number, edition.stamp) or live.edition != edition.number:
        raise Problem('RETRIEVAL_VERSION_CHANGED', status=409)
    rows = [row for name, row in sorted(edition.rows.items())
            if visible_listing(row, frame.actor, frame.at, live.states.get(name))]
    roster = {row['key']: row for row in rows}
    named, posted = carried_boards(intent, live.states)
    carried = named | posted
    for identifier in sorted(carried):
        row = edition.rows.get(identifier) if identifier not in roster else roster[identifier]
        if row is not None and _reachable(row, frame, live.states, posted):
            roster[identifier] = row
    if not intent.positive or not rows:
        return Retrieval(edition.number, edition.stamp, (), len(rows),
                         {'lexical': 0, 'facet': 0, 'domain': 0}, roster=roster)
    postings = _index(edition.stamp, stable(rows))
    eligible = postings.eligible(intent.excluded)
    channels = {'lexical': postings.lexical(intent.positive, eligible),
                'facet': postings.secondary(intent.positive, eligible)}
    recognized = set().union(*(lane.keys() for lane in channels.values()))
    channels['domain'] = domain_lane(postings, intent, recognized)
    pool = rank_fuse(channels, max(16, frame.size * 4))
    seen = sorted(pool, key=lambda name: (-pool[name][0], name))
    hits = [Hit(postings.documents[name], pool[name][0], pool[name][1],
                postings.matched(name, intent.positive), edition.number)
            for name in seen]
    hits.extend(Hit(roster[name], 0.0, ('continuation',), (), edition.number, True)
                for name in sorted(roster) if name in carried and name not in seen)
    return Retrieval(edition.number, edition.stamp, tuple(hits), len(rows),
                     {label: len(items) for label, items in channels.items()}, roster=roster)


def cache_status():
    return _index.cache_info()
