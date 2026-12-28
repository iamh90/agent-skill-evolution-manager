"""三条路径共用相同六个任务。系统进程退出并清除临时副本后才启动读取方。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT=Path(__file__).resolve().parents[1]
DEV=dict(domain='开发',ability='检查',scene='交付')
ART=dict(domain='设计',ability='动效',scene='交互')
OTHER=dict(domain='写作',ability='改稿',scene='预览')
MOTION='{"motion": "bounce"}'
TASKS=[dict(area=a,flags=f,input=text,actor='日程助理') for a,f,text in (
    (DEV,[],'构建通过\n共检查三个模块'),(DEV,['明细'],'一\n二'),
    (ART,[],MOTION),(ART,['庆典'],MOTION),(OTHER,[],'完整\n记录'),(OTHER,[],MOTION))]
WANT=['构建通过','一\n二','{"motion": "fade"}',MOTION,'完整\n记录',MOTION]
ORIGINAL="""# 卡片出场
* 理由 让阅读更连贯
* 范围 本项目的「日程助理」，仅在「设计 / 动效 / 交互」
* 程度 轻微
* 建议 卡片优先淡入
* 备选 未指定
* 例外 庆典
* 反例 庆典保留原动效
* 验证 对比普通卡片和庆典卡片
"""


def generate(app,project):
    sys.path.insert(0,str(app))
    from sesas.agents import Client,local_text
    from sesas.standards import Library,Source
    assert Path(sys.modules['sesas'].__file__).resolve().is_relative_to(app)
    main=project/'AGENTS.md'
    design=project/'要求'/'动效.md'
    dev=project/'要求'/'交付.md'
    design.parent.mkdir()
    design.write_bytes(ORIGINAL.encode())
    main.write_bytes('按场景查阅以下材料。\n'.encode())
    lib=Library('虚构甲','日程',{'入口':Source(main,writable=True),'审美':Source(design,'topic','交互'),
                          '开发':Source(dev,'topic','交付',True)})
    c=Client(app/'个人库','虚构甲','日程',standards=lib)
    def approve(op,**args):
        view=c.request(op,args)
        assert view.get('status') not in ('review','advisory','unchanged','blocked'),(op,view)
        return c.request(op,args,apply=True,digest=view['digest'])
    approve('register',id='helper',name='日程助理',platform='隔离',kind='agent',access='owned',
            mode='review',areas=[DEV,ART,OTHER],confirm=False,author='初版')
    def execute(text,context):
        if context.get('prompt')=='卡片优先淡入':
            return json.dumps(dict(json.loads(text),motion='fade'),sort_keys=True)
        return local_text(text,context)
    def run():
        start=perf_counter_ns()
        outputs=[]
        retries=retry_ns=0
        resident=loaded=0
        for i,x in enumerate(TASKS):
            args=dict(flags=x['flags'])
            value=c.invoke('helper','后续'+str(i),x['area'],x['input'],execute,**args)
            outputs.append(value['output'])
            if value['output']!=WANT[i]:
                # 测试方按已知标准要求返工一次。仅本次提示，无反馈入库。
                correction={'format':'brief'} if x['area']==DEV else {'prompt':'卡片优先淡入'}
                def retry(text,values):
                    return execute(text,{**values,**correction})
                begin=perf_counter_ns()
                fixed=c.invoke('helper','返工'+str(i),x['area'],x['input'],retry,**args)
                retry_ns+=perf_counter_ns()-begin
                assert fixed['output']==WANT[i]
                retries+=1
            resident+=len(main.read_bytes())
            if x['area']==ART and '审美' in lib.cache:
                loaded+=design.stat().st_size
            if x['area']==DEV and dev.is_file():
                loaded+=dev.stat().st_size
        return dict(outputs=outputs,elapsed_ns=perf_counter_ns()-start,resident=resident,loaded=loaded,
                    retries=retries,retry_ns=retry_ns)
    baseline=run()
    start=perf_counter_ns()
    params=[]
    for area,key,value,exception,source,metadata in [
            (DEV,'format','brief','明细','开发',dict(verify='检查行数',reason='帮助快速阅读')),
            (ART,'prompt','卡片优先淡入','庆典','审美',dict(reason='让阅读更连贯',strength='轻微',
                         counterexample='庆典保留原动效',verify='对比普通卡片和庆典卡片'))]:
        for i in range(3):
            receipt=c.invoke('helper',source+str(i),area,'独立材料'+str(i),local_text,capture=True)
            f=dict(receipts=[receipt['receipt']],step=area['ability'],note='优化呈现细节',
                   cause='缺失',stage='用户认可',key=key,value=value,**{'except':[exception]},**metadata)
            learned=approve('feedback',**f)
        params.append(dict(id='helper',rule=learned['rule'],file='入口',target=source,private=True))
    for family,area,flag,result in [('摘要',DEV,[],dict(output='正例')),('明细',DEV,['明细'],dict(output='正例\n对照')),
                                  ('动效',ART,[],dict(prompt='卡片优先淡入')),('庆典',ART,['庆典'],dict(prompt=''))]:
        approve('case',id='helper',area=area,family=family,input='正例\n对照',flags=flag,expect=result)
        if family=='明细':
            approve('norm-adopt',id='helper',file='入口',rule=params[0]['rule'])
            assert len(approve('norm-organize')['native_gaps'])==1
            assert not approve('norm-organize')['native_gaps']
            approve('norm-native',**params[0])
    approval=approve('norm-native',**params[1],reviewed=True)
    assert approval['impact']['reused'] and approval['files']==['入口']
    assert design.read_bytes()==ORIGINAL.encode()
    setup=perf_counter_ns()-start
    lib.cache.clear()
    managed=run()
    assert managed['outputs']==WANT and baseline['outputs']!=WANT
    for p in params:
        approve('norm-exit',id='helper',rule=p['rule'],intent='保留')
    assert run()['outputs']==baseline['outputs']
    assert all(word not in main.read_text(encoding='utf-8') for word in ('管理器','自进化系统'))
    return dict(before=baseline,managed=managed,setup_ns=setup)


def exercise():
    report={}
    with TemporaryDirectory() as root:
        root=Path(root).resolve()
        project=root/'原项目'
        project.mkdir()
        args=[sys.executable,'-I','-S','-B','-X','utf8']
        with TemporaryDirectory(dir=root) as temp:
            app=Path(temp).resolve()
            shutil.copytree(ROOT/'sesas',app/'sesas',ignore=shutil.ignore_patterns('__pycache__'))
            generated=subprocess.run([*args,str(Path(__file__).resolve()),str(app),str(project)],cwd=app,
                                     capture_output=True,encoding='utf-8',timeout=60)
            assert generated.returncode==0,generated.stderr
            report=json.loads(generated.stdout)
        assert not app.exists()
        destination=root/'迁入环境'/'任务'
        shutil.copytree(project,destination)
        (destination/'AGENTS.md').rename(destination/'CLAUDE.md')
        reader=Path(__file__).with_name('native_reader.py').read_text(encoding='utf-8')
        for label,place,entry in [('standalone',project,'AGENTS.md'),('moved',destination,'CLAUDE.md')]:
            assert (place/'要求'/'动效.md').read_bytes()==ORIGINAL.encode()
            assert (place/'要求'/'交付.md').read_bytes()==(project/'要求'/'交付.md').read_bytes()
            env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
            start=perf_counter_ns()
            proc=subprocess.run([*args,'-c',reader,entry],cwd=place,input=json.dumps(TASKS),
                                capture_output=True,encoding='utf-8',timeout=15,env=env)
            assert proc.returncode==0,proc.stderr
            r=json.loads(proc.stdout)
            r['process_ns']=perf_counter_ns()-start
            results=r.pop('results')
            r['outputs']=[x['output'] for x in results]
            assert r['outputs']==WANT
            assert [x['read'] for x in results]==[['交付.md']]*2+[['动效.md']]*2+[[],[]]
            report[label]=r
        assert sum(f.read_text(encoding='utf-8').count('卡片优先淡入') for f in project.rglob('*.md'))==1
        assert sum(f.read_text(encoding='utf-8').count('仅保留首行') for f in project.rglob('*.md'))==1
        report.update(duplicate=0,tokens=None,model_calls=0)
        for label in ('before','managed','standalone','moved'):
            row=report[label]
            row['missed']=sum(x!=y for x,y in zip(row.pop('outputs'),WANT))
            row['passed']=len(WANT)-row['missed']
            row.setdefault('retries',0)
            row['user_rework']=None
    return report


if __name__=='__main__':
    result=generate(*map(Path,sys.argv[1:])) if len(sys.argv)>1 else exercise()
    print(json.dumps(result,ensure_ascii=False,indent=2))
