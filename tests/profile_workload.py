"""Offline workload. No ambient skill roots, hosted providers or scheduled tasks."""
import sys,time,contextlib,json,tempfile,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo.host import Store,adopt,policy,pack,sha,worker,release,read_tree,index
from skillevo.report import report,review
from skillevo.learning import bucket,co,instance

def footprint(root):
    return sum(f.stat().st_size for f in root.rglob('*') if f.is_file())

def run(n,events,rounds):
    with tempfile.TemporaryDirectory(prefix='sem-soak-') as tmp,contextlib.closing(Store(Path(tmp)/'data')) as s:
        root=s.home.parent
        (s.home/'sandbox').touch()
        ids=[]
        for k in range(n):
            path=root/'skills'/('demo-'+str(k))
            path.mkdir(parents=True)
            (path/'SKILL.md').write_text(f'---\nname: local-{k}\ndescription: offline\n---\nformat=text\n',encoding='utf8')
            (path/'guide.md').write_bytes(b'a'*4096)
            q=adopt(s,path)
            ids.append(adopt(s,path,apply=True,confirm=q['digest'])['id'])
        policy(s,ids,'review','off',True)
        now=time.time()
        grants={i:co.fence(s,[i]) for i in ids}
        active={i:instance(s,i)['active'] for i in ids}
        with s.db:
            for seq in range(events):
                i=ids[seq%n]
                task=sha([i,seq])
                record=dict(scope='skill',targets=[i],text='同组方法'+str((seq//n)%10))
                record['attribution']=dict(root=task,channel='manual',grant=grants[i],bucket=bucket(record),
                                           release=active[i],remember=False,stage=None)
                text=pack(record)
                s.sql('insert into events values(?,?,?,?,?,?)',sha([i,task,text]),i,task,'success',text,now-seq)
        timing={}
        def measure(key,fn):
            t=time.perf_counter()
            result=fn()
            timing.setdefault(key,[]).append(round(time.perf_counter()-t,4))
            return result
        def cycle():
            result=worker(s)
            assert len(result)==n and all(r['status']=='no_change' for r in result)
        measure('first_sync',cycle)
        start=footprint(s.home)
        base=s.db.total_changes
        for _ in range(rounds):
            measure('steady_sync',cycle)
        writes=s.db.total_changes-base
        growth=footprint(s.home)-start
        count=s.sql('select count(*) from rules').fetchone()[0]
        assert writes==0 and growth==0
        if events>=30*n:
            assert count==10*n and all(json.loads(r[0])['kind']=='效果线索' for r in s.sql('select data from rules'))
        data=measure('review',lambda:review(s))
        assert len(data['instances'])==n and len(data['rules'])==count
        res=measure('report',lambda:report(s))
        assert res['count']==n and Path(res['path']).read_text(encoding='utf8').count('<article ')==n
        assert all(index(read_tree(Path(path)))==release(s,i)['D'] for i,path in list(s.sql('select id,path from instances')))
        print(json.dumps(dict(instances=n,events=events,rules=count,seconds=timing,
                             median=round(statistics.median(timing['steady_sync']),4),
                             repeated_writes=writes,growth_bytes=growth,all_trees_verified=True),ensure_ascii=False))

if __name__=='__main__':
    run(*map(int,sys.argv[1:])) if len(sys.argv)>1 else run(100,3000,3)
