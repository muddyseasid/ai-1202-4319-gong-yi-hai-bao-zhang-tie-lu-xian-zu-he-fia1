from collections import Counter


class Disposition:
    def __init__(self, frame, query, retrieved, decided):
        self.route_size = frame.size
        self.visits = []
        self.denials = Counter()
        self.bag = set()
        self.query_terms = frozenset(query.positive)
        self.edition = decided.edition
        self.routes = dict(retrieved.route_counts)
        self.total = len(retrieved.hits)
        self.population = retrieved.pool_size
        self.approved = len(decided.allowed)
        for blocked in decided.withheld:
            self.denials[blocked.reason] += 1
        if self.approved+sum(self.denials.values()) != self.total:
            raise RuntimeError('disposition count changed during publication')
        for position,item in enumerate(decided.allowed[:self.route_size],1):
            entity = item.hit.row
            self.bag.update(item.hit.overlap)
            self.visits.append({'rank':position,'key':entity['key'],'label':entity['label'],
                                'details':dict(item.details),'revision':entity['revision'],
                                'group':entity['group'],'reason':item.reason,'score':round(item.value,6),
                                'sources':list(item.hit.routes),'matched':list(item.hit.overlap),'until':entity['closes']})

    def metrics(self):
        ratio = len(self.bag & self.query_terms)/len(self.query_terms) if self.query_terms else 0.0
        return {'eligible':self.approved,'considered':self.total,'query_coverage':ratio,
                'indexed':self.population,'withheld':sum(self.denials.values()),'rendered':len(self.visits)}


def compile_result(frame, query, retrieved, decided):
    checklist = Disposition(frame, query, retrieved, decided)
    return checklist.visits, checklist.denials, checklist.metrics()


from collections import Counter
from dataclasses import asdict

from .contracts import Receipt
from ..primitives import Problem


def render(frame, terms, retrieval, policy):
    if terms.edition != policy.edition or retrieval.edition != terms.edition:
        raise Problem('RECEIPT_VERSION_MISMATCH', status=409)
    entries, reasons, metrics = compile_result(frame, terms, retrieval, policy)
    continuation = policy.review['posting_authority']['continuation']
    receipt = {'status':'matched' if entries else 'insufficient_evidence', 'operation':'plan-walk',
               'rows':entries, 'metrics':metrics, 'filters':dict(sorted(reasons.items())),
               'query':{'effective':terms.changed,'follows_context':terms.carried,
                        'changes':[asdict(span) for span in terms.rewrites]},
               'business_checks':policy.review,'retrieval_paths':retrieval.route_counts, 'versions':{'terms':terms.edition,'index':retrieval.edition,
                   'policy':policy.edition,'receipt':policy.edition},
               'business_result':operational_view(entries,reasons,continuation),
               'posting_itinerary': posting_itinerary(entries,metrics,continuation)}
    return Receipt(policy.edition, terms.stamp, policy.signal_head, frame.request, receipt)


def operational_view(rows, suppressed, continuation):
    steps, elapsed = [], continuation['already_posted_minutes']
    for place in rows:
        plan = place['details']
        minutes = plan.get('stop_minutes')
        if minutes is None:
            minutes = plan['cumulative_minutes']-elapsed
        elapsed = plan['cumulative_minutes']
        steps.append({'board':place['key'],'minutes':minutes,'stop':plan['sequence']})
    return {'steps':steps,'total_minutes':elapsed,
            'missing_neighborhoods':continuation['essential_missing'],
            'already_posted':continuation['already_posted'],
            'covered_by_posted':continuation['covered_by_posted'],
            'reserved_kept':continuation['reserved_kept']}


def posting_itinerary(rows, stat, continuation=None):
    continuation = continuation or {}
    issued = tuple(row for row in rows if row['revision'] > 0)
    reported = [line['details']['cumulative_minutes'] for line in issued
                if line['details'].get('cumulative_minutes') is not None]
    if continuation.get('already_posted_minutes'):
        reported.append(continuation['already_posted_minutes'])
    minutes_for_whole_route = max(reported, default=None)
    scoped = {}
    for delivered in issued:
        bucket = delivered['group']
        row = {'record':delivered['key'], 'revision':delivered['revision'], 'reason':delivered['reason']}
        scoped.setdefault(bucket,[]).append(row)
    return {'minutes_for_whole_route':minutes_for_whole_route,'issued_by_group':scoped,
            'already_posted':continuation.get('already_posted', []),
            'covered_by_posted':continuation.get('covered_by_posted', []),
            'omitted_candidates':stat['eligible']-stat['rendered']}
