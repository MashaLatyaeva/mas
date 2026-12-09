"""Package only final reports, sources, instructions, scenarios, data and demo."""
import hashlib
import json
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def package():
    qa=json.loads((ROOT/'Результаты/quality_check.json').read_text('utf-8'))
    assert qa['status']=='PASS' and qa['replayed']==560
    target=ROOT/'Архив';target.mkdir(exist_ok=True)
    archive=target/'Латяева_Мария_Б24-517_Все_лабораторные.zip'
    files=[]
    for folder in ['Проект','Эксперименты','Сценарии','Результаты','Отчёты','Демонстрация']:
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file()
                     and '__pycache__' not in p.parts and p.suffix not in ('.pyc',))
    files.append(ROOT/'README.md')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        for path in sorted(files):
            target = Path('МАС')/path.relative_to(ROOT)
            if path.parent == ROOT/'Отчёты':
                lab = path.stem.rsplit('_ЛР',1)[-1]
                assert lab in {'1','2','3','4'}, path
                target = Path('МАС')/f'ЛР{lab}'/path.name
            z.write(path,target)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(files)
        assert len([n for n in z.namelist() if n.endswith('.pdf')])==4
        assert all(sum(n.startswith(f'МАС/ЛР{lab}/') and n.endswith('.pdf')
                       for n in z.namelist()) == 1 for lab in range(1,5))
        excluded = {'ДО_СДАЧИ.md','КАК_ТЕСТИРОВАТЬ_И_ЧТО_СДАВАТЬ.md',
                    'КРАТКО_ДЛЯ_ЗАЩИТЫ.md','ПЕРЕПРОВЕРКА.md','СПЕЦИФИКАЦИЯ.md'}
        assert not any(Path(name).name in excluded for name in z.namelist())
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix('.sha256.txt').write_text(f'{digest}  {archive.name}\n',encoding='utf-8')
    print(json.dumps(dict(archive=str(archive),files=len(files),bytes=archive.stat().st_size,sha256=digest),ensure_ascii=False))


if __name__=='__main__':
    package()
