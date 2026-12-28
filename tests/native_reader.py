"""只给独立读取进程用的合成任务执行器。没有自进化系统、访问网络或读取库的入口。"""
import json
from pathlib import Path
import re
import sys
from time import perf_counter_ns

root=Path.cwd()
entry=root/sys.argv[1]
assert sys.flags.isolated and sys.flags.no_site and 'sesas' not in sys.modules and 'asem' not in sys.modules
assert entry.name in ('AGENTS.md','CLAUDE.md')
assert set(root.rglob('*'))=={entry,root/'要求',root/'要求'/'动效.md',root/'要求'/'交付.md'}
assert all(not p.is_symlink() for p in root.rglob('*'))
tasks=json.load(sys.stdin)
start=perf_counter_ns()
resident=loaded=0
results=[]
for task in tasks:
    text=entry.read_text(encoding='utf-8-sig')
    assert not any(x in text for x in ('〔规范','管理器','自进化系统','sqlite',':/','..'))
    resident+=len(text.encode())
    used=[]
    result=task['input']
    area=task['area']
    scene=' / '.join(area[k] for k in ('domain','ability','scene'))
    for who,when,path,anchor in re.findall(
            r'仅本项目的「([^」]+)」在「([^」]+)」开始前查阅 \[[^\]]+\]\(([^#()]+)#([^)]+)\)',text):
        if who!=task['actor'] or when!=scene:
            continue
        dest=(root/path).resolve()
        assert dest.is_relative_to(root) and dest.suffix=='.md'
        raw=dest.read_text(encoding='utf-8-sig')
        assert '〔规范' not in raw and '管理器' not in raw and '自进化系统' not in raw
        matches=[s for s in re.split(r'(?m)^#+ +',raw) if s.split('\n')[0].casefold()==anchor]
        assert len(matches)==1
        fragment=matches[0]
        loaded+=len(raw.encode())
        used.append(dest.name)
        fields=dict(re.findall(r'(?m)^[-*] ([^ ：:]+)[ ：:]+(.+)$',fragment))
        assert '「'+scene+'」' in fields['范围'] and '「'+who+'」' in fields['范围']
        if set(task['flags']).intersection(fields['例外'].split('、')):
            continue
        if fields['建议']=='仅保留首行':
            result=result.splitlines()[0]
        elif fields['建议']=='卡片优先淡入':
            result=json.dumps(dict(json.loads(result),motion='fade'),sort_keys=True)
        else:
            raise AssertionError('无法核实的行为')
    results.append(dict(output=result,read=used))
elapsed=perf_counter_ns()-start
assert 'sesas' not in sys.modules and 'asem' not in sys.modules
print(json.dumps(dict(results=results,resident=resident,loaded=loaded,elapsed_ns=elapsed)))
