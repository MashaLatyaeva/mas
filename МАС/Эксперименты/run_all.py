"""Save fixed scenarios, raw measurements, paired statistics and full seed-0 traces."""
import argparse
import csv
import hashlib
import json
import math
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'Проект'))
from catmas import Simulation, scenario

METRICS = ['completion','on_time','urgent_on_time','delay','messages','coordination_cost',
           'makespan','fairness','conflicts','unsafe','honest_completion','detections','dropped']


def write_json(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def designs(seed):
    for cats, level in [(6,'normal'),(12,'crowded')]:
        for delay, loss, network in [(0,0,'ideal'),(2,0,'delay'),(1,.15,'loss')]:
            cfg = scenario(seed,cats=cats,delay=delay,loss=loss)
            yield 2,f'{level}_{network}',cfg,[
                ('central',dict(mechanism='central',defense=True)),
                ('distributed',dict(mechanism='distributed',defense=True))]
    for scarce, name in [(False,'mixed'),(True,'scarce')]:
        cfg = scenario(seed,cats=12,rounds=8,interval=6,scarce=scarce)
        cfg['horizon'] = 110
        yield 3,name,cfg,[('fifo',dict(policy='fifo',defense=True)),
                           ('need_age',dict(policy='need_age',defense=True))]
    for attack in ['clean','priority_lie','resource_hog','forged_release','station_outage','loss']:
        cfg = scenario(seed,cats=12,rounds=6,interval=8,scarce=True,
                       attack='clean' if attack=='loss' else attack,
                       loss=.2 if attack=='loss' else 0,delay=1 if attack=='loss' else 0)
        cfg['horizon'] = 125
        yield 4,attack,cfg,[('unprotected',dict(policy='need_age',defense=False)),
                            ('protected',dict(policy='need_age',defense=True))]


def describe(values):
    n = len(values)
    sd = st.stdev(values) if n>1 else 0
    # Student t(.975,19) for default 20 seeds; normal approximation otherwise.
    critical = 2.093 if n==20 else 1.96
    margin = critical * sd/math.sqrt(n)
    return dict(mean=st.mean(values),sd=sd,low=st.mean(values)-margin,
                high=st.mean(values)+margin,n=n,ci_method='t19' if n==20 else 'normal_approx')


def run(seeds=20):
    rows = {2:[],3:[],4:[]}
    for seed in range(seeds):
        for lab, case, cfg, variants in designs(seed):
            input_path = ROOT/'Сценарии'/f'ЛР{lab}'/case/f'seed{seed:02}.json'
            write_json(input_path,cfg)
            for variant, options in variants:
                sim = Simulation(cfg,**options)
                metrics = sim.run()
                row = dict(case=case,variant=variant,seed=seed,**{k:metrics[k] for k in METRICS})
                rows[lab].append(row)
                if seed == 0:
                    write_json(ROOT/'Результаты'/f'ЛР{lab}'/'Трассы'/f'{case}__{variant}.json',
                               dict(config=cfg,options=options,metrics=metrics,trace=sim.trace))
        print(f'seed {seed+1}/{seeds}',flush=True)
    for lab, data in rows.items():
        folder = ROOT/'Результаты'/f'ЛР{lab}'
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/'raw.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            writer = csv.DictWriter(stream,fieldnames=list(data[0]))
            writer.writeheader(); writer.writerows(data)
        summary, paired = [], []
        cases = list(dict.fromkeys(r['case'] for r in data))
        for case in cases:
            variants = list(dict.fromkeys(r['variant'] for r in data if r['case']==case))
            for variant in variants:
                group = [r for r in data if r['case']==case and r['variant']==variant]
                summary.append(dict(case=case,variant=variant,
                                    **{k:describe([r[k] for r in group]) for k in METRICS}))
            a,b = variants
            ga = {r['seed']:r for r in data if r['case']==case and r['variant']==a}
            gb = {r['seed']:r for r in data if r['case']==case and r['variant']==b}
            paired.append(dict(case=case,difference=f'{b} - {a}',
                               **{k:describe([gb[s][k]-ga[s][k] for s in ga]) for k in METRICS}))
        write_json(folder/'summary.json',summary)
        write_json(folder/'paired.json',paired)
    paths = [*sorted((ROOT/'Проект').glob('*.py')),
             *sorted((ROOT/'Эксперименты').glob('*.py')),
             *sorted((ROOT/'Сценарии').rglob('*.json')),
             *sorted((ROOT/'Результаты').rglob('raw.csv')),
             *sorted((ROOT/'Результаты').rglob('summary.json')),
             *sorted((ROOT/'Результаты').rglob('paired.json')),
             *sorted((ROOT/'Результаты').rglob('Трассы/*.json'))]
    write_json(ROOT/'Результаты'/'manifest.json',dict(seeds=seeds,runs=sum(map(len,rows.values())),
               per_lab={str(k):len(v) for k,v in rows.items()},
               sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--seeds',type=int,default=20)
    args = p.parse_args()
    if args.seeds<2:
        p.error('Нужно не менее двух seed')
    run(args.seeds)
