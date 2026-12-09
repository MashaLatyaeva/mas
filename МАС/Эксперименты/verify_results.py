"""Independent replay of all runs and traces plus aggregate/hash checks."""
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from run_all import ROOT, METRICS, designs, describe, write_json
from catmas import Simulation


def verify():
    manifest = json.loads((ROOT/'Результаты/manifest.json').read_text('utf-8'))
    for path, digest in manifest['sha256'].items():
        assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest() == digest, path

    def check_description(values, recorded, label):
        expected = describe(values)
        assert expected.keys() == recorded.keys(), label
        for key, value in expected.items():
            saved = recorded[key]
            if isinstance(value, float):
                assert math.isclose(value, saved, rel_tol=1e-12, abs_tol=1e-12), (
                    label, key, value, saved)
            else:
                assert value == saved, (label, key, value, saved)

    tables = {}
    for lab in (2,3,4):
        with (ROOT/f'Результаты/ЛР{lab}/raw.csv').open(encoding='utf-8-sig',newline='') as f:
            tables[lab] = list(csv.DictReader(f))
        summary = json.loads((ROOT/f'Результаты/ЛР{lab}/summary.json').read_text('utf-8'))
        paired = json.loads((ROOT/f'Результаты/ЛР{lab}/paired.json').read_text('utf-8'))
        for r in summary:
            rows = [x for x in tables[lab] if x['case']==r['case'] and x['variant']==r['variant']]
            for k in METRICS:
                check_description([float(x[k]) for x in rows], r[k], (lab,r['case'],k))
        for r in paired:
            a,b = r['difference'].split(' - ')[::-1]
            aa = {int(x['seed']):x for x in tables[lab] if x['case']==r['case'] and x['variant']==a}
            bb = {int(x['seed']):x for x in tables[lab] if x['case']==r['case'] and x['variant']==b}
            for k in METRICS:
                check_description([float(bb[s][k])-float(aa[s][k]) for s in aa],
                                  r[k], (lab,r['case'],k))
    replayed, traces = 0,0
    for seed in range(manifest['seeds']):
        for lab,case,expected,variants in designs(seed):
            cfg = json.loads((ROOT/f'Сценарии/ЛР{lab}'/case/f'seed{seed:02}.json').read_text('utf-8'))
            assert cfg == expected
            for variant,options in variants:
                sim = Simulation(cfg,**options)
                result = sim.run()
                row = next(x for x in tables[lab] if x['case']==case and x['variant']==variant
                           and int(x['seed'])==seed)
                for k in METRICS:
                    assert math.isclose(result[k],float(row[k]),rel_tol=1e-12,abs_tol=1e-12),(lab,case,variant,k)
                if options.get('defense'):
                    assert result['unsafe']==0,(case,seed)
                assert all(0<=result[k]<=1 for k in ['completion','on_time','fairness','honest_completion'])
                assert result['completed'] + len(result['unfinished']) == result['total']
                if seed == 0:
                    trace = json.loads((ROOT/f'Результаты/ЛР{lab}/Трассы'/f'{case}__{variant}.json').read_text('utf-8'))
                    assert trace['trace']==sim.trace
                    assert trace['metrics']==result
                    traces += 1
                replayed += 1
    assert replayed == manifest['runs']
    result = dict(status='PASS',replayed=replayed,full_traces=traces,
                  hash_checked=len(manifest['sha256']),protected_capacity_violations=0)
    write_json(ROOT/'Результаты/quality_check.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    verify()
