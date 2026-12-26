"""离线测量合成队列。不会读取或登记宿主钩子，也不运行上游代码。"""
import contextlib,json,os,statistics,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo.host import Store,adopt,policy,capture,queue,queue_status,learn,selected
from skillevo.archive import export,restore

def run():
    with tempfile.TemporaryDirectory(prefix='queue-soak-') as tmp,contextlib.closing(Store(Path(tmp)/'state')) as s:
        root=s.home.parent
        (s.home/'sandbox').touch()
        ids=[]
        for n in range(100):
            name='sample-'+str(n)
            target=root/'skills'/name
            target.mkdir(parents=True)
            (target/'SKILL.md').write_text(f'---\nname: {name}\ndescription: fixture\n---\n',encoding='utf8')
            key=adopt(s,target,apply=True,confirm=adopt(s,target)['digest'])['id']
            ids.append(key)
        policy(s,ids,'review','off',True)
        durations=[]
        for period in ('old','fresh'):
            for n in range(100):
                packet=dict(session_id='mock-session',turn_id=period+'-'+str(n),hook_event_name='UserPromptSubmit',
                            prompt=f'$sample-{n} 记住：{period}=ok')
                for _ in range(2):
                    start=time.perf_counter()
                    capture(s.home,packet)
                    durations.append((time.perf_counter()-start)*1000)
            if period=='old':
                old=time.time()-7*86400
                for path in (s.home/'spool').glob('*.json'):
                    os.utime(path,(old,old))
        stats=queue_status(s)
        assert stats['queued_signals']==200 and stats['delayed_signals']==100
        t=time.perf_counter()
        done=queue(s,True)
        elapsed=time.perf_counter()-t
        assert done['processed_packets']==200 and not done['after']['queued_signals']
        assert s.sql('select count(*) from events').fetchone()[0]==200
        assert not s.sql('select 1 from rules').fetchone()
        assert len(learn(s))==200
        assert not learn(s)
        for i in ids:
            assert [r['text'] for r in selected(s,i,True)]==['fresh=ok']
        package=root/'backup.zip'
        proof=export(s,package)
        new=root/'copy'
        restore(new,package,True,proof['digest'],current=s.home)
        with contextlib.closing(Store(new,True)) as db:
            assert db.sql('select count(*) from events').fetchone()[0]==200
            assert db.sql('select count(*) from rules').fetchone()[0]==200
            assert not db.sql("select 1 from rules where state in ('proposed','selected')").fetchone()
            assert db.sql("select count(*) from instances where learn='off' and updating='off'").fetchone()[0]==100
        print(json.dumps(dict(instances=100,submitted=400,unique_packets=200,delayed_only=100,fresh_for_review=100,
                              queue_seconds=round(elapsed,4),capture_median_ms=round(statistics.median(durations),3),
                              capture_p95_ms=round(statistics.quantiles(durations,n=100)[94],3),
                              restored_evidence=200,restored_rules=200,active_after_import=0),indent=2))

if __name__=='__main__':
    run()
