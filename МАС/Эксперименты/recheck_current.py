"""Additional state invariants and independent consistency checks for the review."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Эксперименты'))
from run_all import designs
from catmas import Simulation


class AuditedSimulation(Simulation):
    def event(self, event, **data):
        super().event(event, **data)
        if event != 'START':
            return
        live = [j for j in self.tasks.values() if j.state in ('reserved', 'active')]
        assert max(Counter(j.cat for j in live).values(), default=0) <= 1
        active = [j for j in live if j.state == 'active']
        if self.defense:
            assert max(Counter(j.station for j in active).values(), default=0) <= 1


rows = {}
for lab, count in [(2, 240), (3, 80), (4, 240)]:
    with (ROOT / f'Результаты/ЛР{lab}/raw.csv').open(encoding='utf-8-sig', newline='') as f:
        rows[lab] = list(csv.DictReader(f))
    keys = [(r['case'], r['variant'], r['seed']) for r in rows[lab]]
    assert len(keys) == len(set(keys)) == count

checked = 0
for seed in range(20):
    for lab, case, cfg, variants in designs(seed):
        for variant, options in variants:
            sim = AuditedSimulation(cfg, **options)
            m = sim.run()
            done = [j for j in sim.tasks.values() if j.state == 'done']
            assert m['messages'] == sum(e['event'] == 'SEND' for e in sim.trace)
            assert m['dropped'] == sum(e['event'] == 'SEND' and e['dropped'] for e in sim.trace)
            assert m['unsafe'] == sum(e['event'] == 'CAPACITY_VIOLATION' for e in sim.trace)
            assert len(done) == m['completed'] == sum(e['event'] == 'COMPLETE' for e in sim.trace)
            assert all(j.start >= j.release and j.finish >= j.start for j in done)
            if lab == 2:
                assert m['completion'] == 1
            checked += 1

result = dict(status='PASS', runs=checked, unique_rows=True,
              one_live_task_per_cat=True, protected_capacity_at_every_start=True,
              message_and_completion_counts=True, all_lab2_tasks_completed=True)
(ROOT / 'Результаты/recheck_current.json').write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, indent=2))
