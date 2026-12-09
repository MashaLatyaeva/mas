"""An offline HTML trace player; no CDN, server, installation or internet."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    datasets = {}
    for lab in (2,3,4):
        for path in sorted((ROOT/f'Результаты/ЛР{lab}/Трассы').glob('*.json')):
            data = json.loads(path.read_text('utf-8'))
            datasets[f'ЛР{lab} / {path.stem}'] = dict(
                config=data['config'], metrics=data['metrics'],
                trace=[x for x in data['trace'] if x['event'] not in ('SEND','DELIVER')])
    html = '''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Котоприют — демонстрация МАС</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f3ed;color:#243b38;font:16px/1.5 system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:30px}h1{font-size:36px;margin:0}p{margin:8px 0 20px}
.bar,.card{background:white;border:1px solid #d5ded6;border-radius:12px;padding:18px;margin:12px 0}
.bar{display:flex;gap:14px;align-items:center;flex-wrap:wrap}select,button{font:inherit;padding:8px;border:1px solid #93aaa1;border-radius:6px;background:white;color:inherit}
button{cursor:pointer}input{flex:1;min-width:220px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.cat{border-left:6px solid #93aaa1}.active{border-color:#ad763c;background:#fff3dc}.reserved{border-color:#6596ac;background:#edf7ff}
.done{border-color:#54966e}.warn{color:#a02b29}h2{font-size:21px;margin:24px 0 10px}.muted{color:#5d706b;font-size:14px}
pre{white-space:pre-wrap;max-height:300px;overflow:auto;background:#173d35;color:#e1eee8;padding:18px;border-radius:10px;font-size:13px}
</style><main><h1>Котоприют</h1><p>Автономные кошки и станции ухода · Мария Латяева · Б24-517</p>
<div class="bar"><label>Сценарий <select id="case"></select></label><button id="play">▶ Воспроизвести</button>
<button id="reset">Сначала</button><input id="time" type="range" min="0" value="0"><b id="tick"></b></div>
<p class="muted">Воспроизведение сохранённых трасс seed=0. Время условное. Итоги относятся ко всему прогону, карточки — к выбранному такту.</p>
<div id="metrics" class="bar"></div><h2>Станции</h2><div id="stations" class="grid"></div>
<h2>Кошки</h2><div id="cats" class="grid"></div><h2>События до выбранного такта</h2><pre id="log"></pre>
<p class="muted">Полные журналы с сообщениями находятся в Результаты/ЛР*/Трассы. Новые эксперименты запускаются через Проект/catmas.py.</p></main>
<script>const DATA=__DATA__;
const names=['Муся','Барсик','Луна','Персик','Соня','Тиша','Буся','Феликс','Ася','Пломбир','Мотя','Сима'];
const kind={food:'кормление',groom:'уход',play:'игра'};
const el=id=>document.getElementById(id);let timer=null;
for(const key of Object.keys(DATA)){const o=document.createElement('option');o.textContent=key;el('case').append(o)}
function render(){const d=DATA[el('case').value],t=Number(el('time').value);el('tick').textContent='Такт '+t;
const jobs=Object.fromEntries(d.config.tasks.map(j=>[j.id,{...j,state:'future'}]));const leases={};const events=d.trace.filter(e=>e.t<=t);
for(const e of events){const j=jobs[e.job];if(e.event==='NEED')j.state='waiting';
if(e.event==='RESERVE'){j.state='reserved';j.station=e.station;leases[e.station]=e.job}
if(e.event==='START')j.state='active';
if(e.event==='COMPLETE'){j.state='done';if(leases[e.station]===e.job)delete leases[e.station]}
if(e.event==='INTERRUPT'||e.event==='LEASE_EXPIRED'||e.event==='CANCEL_RESERVATION'){j.state='waiting';delete leases[e.station]}
if(e.event==='UNAUTHORIZED_RELEASE')delete leases[e.station];}
el('stations').innerHTML=d.config.stations.map(s=>{const active=Object.values(jobs).filter(j=>j.station===s.id&&j.state==='active');
const offline=d.config.attack==='station_outage'&&s.id==='F1'&&t>=d.config.offline[0]&&t<d.config.offline[1];
return `<div class="card"><b>${s.id}</b> · ${s.kinds.map(k=>kind[k]).join(', ')}<br>${offline?'Недоступна':active.length?active.map(j=>names[j.cat]).join(', '):leases[s.id]?'Резерв '+leases[s.id]:'Свободна'}${active.length>1?'<br><b class="warn">Нарушение вместимости</b>':''}</div>`}).join('');
el('cats').innerHTML=Array.from({length:d.config.cats},(_,c)=>{const all=Object.values(jobs).filter(j=>j.cat===c);const live=all.find(j=>j.state==='active'||j.state==='reserved');const done=all.filter(j=>j.state==='done').length;
const waiting=all.filter(j=>j.state==='waiting').length;return `<div class="card cat ${live?live.state:done===all.length?'done':''}"><b>${names[c]}</b><br>${live?(live.state==='active'?'Занята: ':'Резерв: ')+kind[live.kind]+' · '+live.station:'Ожидает потребностей: '+waiting}<br><span class="muted">Выполнено ${done} из ${all.length}</span></div>`}).join('');
const m=d.metrics;el('metrics').innerHTML=`<b>Итоги прогона</b><span>Выполнено ${m.completed}/${m.total}</span><span>В срок ${(100*m.on_time).toFixed(1)}%</span><span>Сообщений ${m.messages}</span><span>Нарушений вместимости ${m.unsafe}</span>`;
el('log').textContent=events.slice(-45).map(e=>JSON.stringify(e)).join('\\n');el('log').scrollTop=el('log').scrollHeight;}
function stop(){if(timer)clearInterval(timer);timer=null;el('play').textContent='▶ Воспроизвести'}
function load(){stop();el('time').max=DATA[el('case').value].config.horizon;el('time').value=0;render()}
el('case').onchange=load;el('time').oninput=render;el('reset').onclick=load;
el('play').onclick=()=>{if(timer){stop();return}el('play').textContent='Пауза';timer=setInterval(()=>{if(+el('time').value>=+el('time').max){stop();return}el('time').value=+el('time').value+1;render()},180)};load();
</script></html>'''
    dest=ROOT/'Демонстрация'
    dest.mkdir(exist_ok=True)
    (dest/'Котоприют.html').write_text(html.replace('__DATA__',json.dumps(datasets,ensure_ascii=False)),encoding='utf-8')
    print('Saved offline demo:',len(datasets),'traces')


if __name__=='__main__':
    build()
