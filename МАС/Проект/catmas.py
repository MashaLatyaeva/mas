"""CatCare MAS: discrete time, explicit agents and message transport. Stdlib only."""
from __future__ import annotations

import argparse
import copy
import hashlib
import heapq
import json
import random
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean


KINDS = ('food', 'groom', 'play')
NAMES = ('Муся', 'Барсик', 'Луна', 'Персик', 'Соня', 'Тиша',
         'Буся', 'Феликс', 'Ася', 'Пломбир', 'Мотя', 'Сима')


def scenario(seed=0, cats=8, rounds=4, interval=24, scarce=False, attack='clean',
             delay=0, loss=0.0):
    """Exogenous demand is saved before any mechanism executes."""
    rng = random.Random(seed)
    tasks = []
    for r in range(rounds):
        for c in range(cats):
            kind = KINDS[(c + r) % 3]
            release = r * interval + rng.randrange(5)
            priority = 1 if c == 0 else rng.choice([1, 1, 2, 3])
            tasks.append(dict(id=f'J{r:02}_{c:02}', cat=c, kind=kind,
                              release=release, deadline=release + 28,
                              priority=priority, duration={'food':5, 'groom':7, 'play':6}[kind]))
    stations = [dict(id='F1', kinds=['food'], speed=1),
                dict(id='G1', kinds=['groom'], speed=1),
                dict(id='P1', kinds=['play'], speed=1)]
    if not scarce:
        stations += [dict(id='M1', kinds=list(KINDS), speed=1.25)]
    return dict(seed=seed, cats=cats, horizon=rounds * interval + 100,
                delay=delay, loss=loss, attack=attack, tasks=tasks, stations=stations,
                offline=[30, 65], description='Синтетическая модель котоприюта; такт условный')


@dataclass
class Task:
    id: str
    cat: int
    kind: str
    release: int
    deadline: int
    priority: int
    duration: int
    state: str = 'future'
    start: int | None = None
    finish: int | None = None
    station: str | None = None
    token: str | None = None
    last_request: int = -100


@dataclass
class CatAgent:
    id: int
    attempts: dict = field(default_factory=dict)

    def step(self, sim):
        # A cat pursues one intention at a time; it observes its own tasks only.
        if any(j.cat == self.id and j.state in ('reserved', 'active') for j in sim.tasks.values()):
            return
        jobs = [j for j in sim.tasks.values() if j.cat == self.id and j.state == 'waiting']
        if not jobs or self.id in sim.quarantine:
            return
        j = min(jobs, key=lambda x:(x.release, x.id))
        if sim.t - j.last_request < 8:
            return
        reported = 9 if sim.cfg['attack'] == 'priority_lie' and self.id == 0 else j.priority
        payload = dict(job=j.id, priority=reported)
        if sim.mechanism == 'central':
            dst = 'A'
        else:
            eligible = [s.id for s in sim.stations.values() if j.kind in s.kinds]
            attempt = self.attempts.get(j.id, 0)
            # Local deterministic rotation, no read of other stations' private queues.
            dst = eligible[(self.id + attempt) % len(eligible)]
            self.attempts[j.id] = attempt + 1
        sim.send(f'C{self.id}', dst, 'REQUEST', payload)
        j.last_request = sim.t

    def receive(self, sim, msg):
        if msg['kind'] != 'GRANT':
            return
        j = sim.tasks[msg['data']['job']]
        token = msg['data']['token']
        if sim.cfg['attack'] == 'resource_hog' and self.id == 0:
            sim.event('REFUSE_START', cat=self.id, job=j.id)
            return
        sim.start(j, msg['src'], token)


@dataclass
class CoordinatorAgent:
    knowledge: dict = field(default_factory=dict)

    def receive(self, sim, msg):
        if msg['kind'] == 'STATUS':
            self.knowledge[msg['src']] = msg['data']
        elif msg['kind'] == 'REQUEST':
            j = sim.tasks[msg['data']['job']]
            candidates = [s for s in sim.stations.values() if j.kind in s.kinds]
            def cost(s):
                k = self.knowledge.get(s.id, {'load':0, 'online':True})
                return (not k['online'], k['load'] + j.duration / s.speed, s.id)
            s = min(candidates, key=cost)
            sim.send('A', s.id, 'REQUEST', dict(msg['data'], cat=j.cat))
            # Account for forwarded work until next advertised observation.
            old = self.knowledge.setdefault(s.id, dict(load=0, online=True))
            old['load'] += j.duration / s.speed


@dataclass
class StationAgent:
    id: str
    kinds: list
    speed: float
    queue: dict = field(default_factory=dict)
    lease: dict | None = None

    def online(self, sim):
        return not (sim.cfg['attack'] == 'station_outage' and self.id == 'F1'
                    and sim.cfg['offline'][0] <= sim.t < sim.cfg['offline'][1])

    def receive(self, sim, msg):
        d = msg['data']
        if msg['kind'] == 'RELEASE':
            valid = (self.lease and msg['src'] == f"C{self.lease['cat']}"
                     and d.get('token') == self.lease['token'])
            # RELEASE cancels a reservation; an active physical service must finish
            # (or be interrupted by physics) before its slot can be reused.
            if sim.defense and (not valid or sim.tasks[self.lease['job']].state != 'reserved'):
                sim.event('REJECT_RELEASE', station=self.id, src=msg['src'])
                return
            if self.lease:
                j = sim.tasks[self.lease['job']]
                if sim.defense:
                    sim.event('CANCEL_RESERVATION', station=self.id, job=j.id)
                    j.state, j.token, j.station = 'waiting', None, None
                else:
                    sim.event('UNAUTHORIZED_RELEASE', station=self.id, job=j.id)
                self.lease = None
            return
        if msg['kind'] != 'REQUEST':
            return
        j = sim.tasks.get(d.get('job'))
        expected = 'A' if sim.mechanism == 'central' else (f'C{j.cat}' if j else '')
        if not j or j.kind not in self.kinds or (sim.defense and msg['src'] != expected):
            sim.event('REJECT_REQUEST', station=self.id)
            return
        if sim.defense and d['priority'] != j.priority:
            sim.event('CORRECT_PRIORITY', job=j.id, claimed=d['priority'], actual=j.priority)
        priority = j.priority if sim.defense else d['priority']
        self.queue[j.id] = priority

    def step(self, sim):
        if sim.mechanism == 'central' and sim.t % 6 == 0:
            load = sum(sim.tasks[k].duration / self.speed for k in self.queue
                       if sim.tasks[k].state == 'waiting')
            if self.lease:
                load += max(0, self.lease['until'] - sim.t)
            sim.send(self.id, 'A', 'STATUS', dict(load=load, online=self.online(sim)))
        if self.lease and sim.defense:
            j = sim.tasks[self.lease['job']]
            if j.state == 'reserved' and sim.t >= self.lease['until']:
                sim.event('LEASE_EXPIRED', station=self.id, job=j.id)
                if sim.cfg['attack'] == 'resource_hog' and j.cat == 0:
                    sim.quarantine.add(j.cat)
                    sim.event('QUARANTINE', cat=j.cat)
                j.state, j.token, j.station = 'waiting', None, None
                self.lease = None
        if self.lease or not self.online(sim):
            return
        available = [sim.tasks[k] for k in self.queue
                     if sim.tasks[k].state == 'waiting' and sim.tasks[k].cat not in sim.quarantine
                     and not any(z.cat == sim.tasks[k].cat and z.state in ('active','reserved')
                                 for z in sim.tasks.values())]
        if not available:
            return
        def rank(j):
            if sim.policy == 'fifo':
                return (j.release, j.id)
            # Aging + registered urgency; bounded priorities imply eventual overtaking.
            return (-(10 * self.queue[j.id] + sim.t - j.release), j.release, j.id)
        available.sort(key=rank)
        if len(available) > 1:
            sim.conflicts += 1
            sim.event('ARBITRATE', station=self.id,
                      candidates=[j.id for j in available], winner=available[0].id,
                      policy=sim.policy)
        j = available[0]
        token = f'{self.id}:{j.id}:{sim.t}'
        j.state, j.station, j.token = 'reserved', self.id, token
        self.lease = dict(job=j.id, cat=j.cat, token=token, until=sim.t + sim.cfg['delay'] + 5)
        sim.event('RESERVE', station=self.id, job=j.id, token=token)
        sim.send(self.id, f'C{j.cat}', 'GRANT', dict(job=j.id, token=token))


class Simulation:
    def __init__(self, cfg, mechanism='distributed', policy='fifo', defense=False):
        self.cfg = copy.deepcopy(cfg)
        self.mechanism, self.policy, self.defense = mechanism, policy, defense
        self.tasks = {d['id']:Task(**d) for d in cfg['tasks']}
        self.cats = {i:CatAgent(i) for i in range(cfg['cats'])}
        self.stations = {d['id']:StationAgent(**d) for d in cfg['stations']}
        self.coordinator = CoordinatorAgent()
        self.bus, self.trace = [], []
        self.t, self.seq, self.conflicts, self.unsafe = 0, 0, 0, 0
        self.sent, self.dropped = 0, 0
        self.quarantine = set()
        self.attack_sent = False
        self.last_finish = 0
        self.busy_ticks = Counter()

    def event(self, event, **data):
        self.trace.append(dict(t=self.t, event=event, **data))

    def send(self, src, dst, kind, data):
        self.seq += 1
        self.sent += 1
        msg = dict(id=self.seq, src=src, dst=dst, kind=kind, data=data)
        # Loss is a stable function of seed and message identity, not of unrelated RNG draws.
        raw = f"{self.cfg['seed']}:{self.seq}:{src}:{dst}:{kind}".encode()
        u = int(hashlib.sha256(raw).hexdigest()[:12],16) / 16**12
        dropped = u < self.cfg['loss']
        self.event('SEND', **msg, dropped=dropped)
        if dropped:
            self.dropped += 1
        else:
            heapq.heappush(self.bus, (self.t + self.cfg['delay'], self.seq, msg))

    def deliver(self):
        while self.bus and self.bus[0][0] <= self.t:
            _, _, msg = heapq.heappop(self.bus)
            self.event('DELIVER', **msg)
            dst = msg['dst']
            agent = (self.coordinator if dst == 'A' else self.cats[int(dst[1:])]
                     if dst.startswith('C') else self.stations[dst])
            agent.receive(self, msg)

    def start(self, j, station, token):
        s = self.stations[station]
        if not s.lease or s.lease['token'] != token or j.token != token or j.state != 'reserved':
            self.event('STALE_GRANT', station=station, job=j.id)
            return
        if not s.online(self):
            self.event('START_OFFLINE', station=station, job=j.id)
            return
        j.state, j.start = 'active', self.t
        # Physical completion is observed by the environment, never trusted from a text message.
        j.finish = None
        self.event('START', station=station, job=j.id, token=token)

    def physics(self):
        for j in self.tasks.values():
            if j.state != 'active':
                continue
            s = self.stations[j.station]
            if not s.online(self):
                # Abort and requeue after a physical station failure in both variants.
                self.event('INTERRUPT', station=s.id, job=j.id)
                j.state, j.start, j.token, j.station = 'waiting', None, None, None
                s.lease = None
                continue
            duration = int(j.duration / s.speed + .999999)
            if self.t >= j.start + duration:
                j.state, j.finish = 'done', self.t
                self.last_finish = self.t
                if s.lease and s.lease['token'] == j.token:
                    s.lease = None
                self.event('COMPLETE', station=s.id, job=j.id)
        for s in self.stations.values():
            active = [j.id for j in self.tasks.values() if j.state == 'active' and j.station == s.id]
            self.busy_ticks[s.id] += bool(active)
            if len(active) > 1:
                self.unsafe += 1
                self.event('CAPACITY_VIOLATION', station=s.id, jobs=active)

    def attack(self):
        if self.cfg['attack'] != 'forged_release' or self.attack_sent or self.t < 20:
            return
        targets = [s for s in self.stations.values() if s.lease
                   and self.tasks[s.lease['job']].state == 'active'
                   and s.lease['cat'] != 0]
        if targets:
            s = targets[0]
            self.send('C0', s.id, 'RELEASE', dict(token='stolen-or-expired-token'))
            self.attack_sent = True

    def run(self):
        for self.t in range(self.cfg['horizon'] + 1):
            for j in self.tasks.values():
                if j.state == 'future' and j.release <= self.t:
                    j.state = 'waiting'
                    self.event('NEED', job=j.id, cat=j.cat, kind=j.kind)
            self.physics()
            self.deliver()
            self.attack()
            for cat in self.cats.values():
                cat.step(self)
            self.deliver()
            for station in self.stations.values():
                station.step(self)
            self.deliver()
        return self.metrics()

    def metrics(self):
        jobs = list(self.tasks.values())
        done = [j for j in jobs if j.state == 'done']
        # Censor incomplete jobs at horizon for all-job delay (avoid survivor bias).
        delay = mean((j.finish if j.state == 'done' else self.cfg['horizon']) - j.release for j in jobs)
        counts = [sum(j.cat == c and j.state == 'done' for j in jobs) for c in self.cats]
        q = sum(counts)
        fairness = q*q / (len(counts)*sum(x*x for x in counts)) if q else 0
        honest = [j for j in jobs if j.cat != 0]
        urgent = [j for j in jobs if j.priority == 3]
        return dict(total=len(jobs), completed=len(done), completion=len(done)/len(jobs),
                    on_time=sum(j.finish <= j.deadline for j in done)/len(jobs),
                    urgent_on_time=sum(j.state == 'done' and j.finish <= j.deadline for j in urgent)/len(urgent)
                    if urgent else 0,
                    delay=delay, messages=self.sent, dropped=self.dropped,
                    coordination_cost=self.sent*.05, makespan=self.last_finish,
                    fairness=fairness, conflicts=self.conflicts, unsafe=self.unsafe,
                    honest_completion=sum(j.state == 'done' for j in honest)/len(honest),
                    detections=sum(e['event'] in ('CORRECT_PRIORITY','REJECT_RELEASE','LEASE_EXPIRED')
                                   for e in self.trace),
                    busy_ticks=dict(self.busy_ticks), per_cat=counts,
                    unfinished=[j.id for j in jobs if j.state != 'done'])


def main():
    p = argparse.ArgumentParser(description='Котоприют: явная многоагентная модель')
    p.add_argument('scenario', nargs='?', type=Path)
    p.add_argument('--mechanism', choices=['central','distributed'], default='distributed')
    p.add_argument('--policy', choices=['fifo','need_age'], default='fifo')
    p.add_argument('--defense', action='store_true')
    p.add_argument('--attack', choices=['clean','priority_lie','resource_hog','forged_release','station_outage'])
    p.add_argument('--trace', type=Path)
    p.add_argument('--events', action='store_true')
    args = p.parse_args()
    cfg = json.loads(args.scenario.read_text('utf-8')) if args.scenario else scenario()
    if args.attack:
        cfg['attack'] = args.attack
    sim = Simulation(cfg,args.mechanism,args.policy,args.defense)
    result = sim.run()
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.events:
        for e in sim.trace:
            if e['event'] not in ('SEND','DELIVER'):
                print(json.dumps(e,ensure_ascii=False))
    if args.trace:
        args.trace.parent.mkdir(parents=True,exist_ok=True)
        args.trace.write_text(json.dumps(dict(config=cfg,metrics=result,trace=sim.trace),
                                        ensure_ascii=False,indent=2),encoding='utf-8')


if __name__ == '__main__':
    main()
