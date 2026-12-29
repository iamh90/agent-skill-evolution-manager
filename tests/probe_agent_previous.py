"""单独运行。仅执行已核对的公开 v0.2.0、v0.3.0、v0.4.0、v0.5.4、v0.6.0、v0.7.0 和 v0.8.0 下载包，测试旧库读写、并存与回退。"""
from contextlib import closing
from pathlib import Path
import hashlib, json, os, subprocess, sys, tempfile, zipfile, io
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sesas.core import Store,sha
from sesas.agents import Client
from sesas.release import instance,release,stage,publish
from sesas.learning import selected,binding
from test_agents import enroll,learn,call,case,write

CREATE=r"""
import sys,contextlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from skillevo.host import *
from skillevo.archive import export
base=Path.cwd().parent
live=base/'live'
live.mkdir()
(live/'SKILL.md').write_bytes(b'---\nname: migrate\ndescription: fixture\n---\nlegacy=1\n')
(live/'resource.bin').write_bytes(b'\0\xff')
with contextlib.closing(Store(base/'old')) as s:
    result=adopt(s,live,apply=True,confirm=adopt(s,live)['digest'])
    i=result['id']
    policy(s,[i],'review','off',True)
    feedback(s,i,'fixture','correction','style=plain',remember=True)
    r=learn(s)[0]
    decision(s,r['id'],'selected')
    q=stage(s,i,selected(s,i),False)
    approve(s,q['proposal'],q['digest'])
    publish(s,[q['proposal']])
    case_add(s,i,dict(kind='option',family='format',key='style',expected='plain',split='train'))
    backup=export(s,base/'legacy.zip')
    print(pack(dict(id=i,first=result['release'],active=instance(s,i)['active'],rule=r['id'],**backup)))
"""

SHA='c1bdfb5643fbbcdb3d8ad35c8a545d086e7a966df61cac04635463c2a956e412'
CHECK="""
import sys,contextlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from skillevo.host import *
with contextlib.closing(Store(Path.cwd().parent/'old')) as s:
    i=sys.argv[1]
    assert instance(s,i)['active']==sys.argv[2]
    assert release(s,i)['R']==selected(s,i) and len(selected(s,i))==1
    s.log(i,'old_version_write')
    s.db.commit()
    print('verified')
"""


# 使用发布包自身的程序建库、写入、导出和再次打开。新旧程序轮流访问。
AGENT=r"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from asem.agents import Client,local_text
from asem.core import pack
base=Path.cwd().parent
a=dict(domain='开发',ability='检查',scene='交付')
c=Client(base/'legacy-agent','甲','项目')
def apply(op,**p):
    draft=c.request(op,p)
    return c.request(op,p,apply=True,digest=draft['digest'])
def run():
    return c.invoke('writer','独立任务',a,'甲\n乙',local_text,capture=True)
if sys.argv[1]=='create':
    apply('register',id='writer',name='作者',access='owned',kind='agent',author='旧版',
          areas=[a],platform='one',mode='review',confirm=False)
    data=apply('feedback',receipts=[run()['receipt']],step='检查',note='首行结论',
               cause='缺失',stage='用户认可',key='format',value='brief',remember=True)
    apply('case',id='writer',area=a,input='例\n细节',expect=dict(output='例'),family='保留')
    apply('enable',id='writer',rule=data['rule'])
    assert run()['output']=='甲'
    print(apply('backup',path=str(base/'legacy.json'))['epoch'])
else:
    assert run()['output']=='甲'
    history=c.request('history',dict(id='writer'))['items']
    assert history[0]['author']=='新版'
    c=Client(base/'fallback','甲','项目')
    apply('restore',path=str(base/'next.json'),latest=sys.argv[2])
    assert c.request('list')['items'][0]['enabled'] is False
    print('verified')
"""

def roundtrip(root,old,version):
    stamp=old(AGENT,'create').strip()
    migrated=Client(root/'migrated','甲','项目')
    write(migrated,'restore',path=str(root/'legacy.json'),latest=stamp)
    assert not migrated.request('list')['items'][0]['enabled']
    c=Client(root/'legacy-agent','甲','项目')
    assert call(c)['output']=='甲'
    state=write(c,'upgrade',id='writer',previous='旧版',author='新版',base=dict(check='nonempty'))
    result=call(c,task='新任务')
    row=dict(task=sha('新任务'),conditions=sha('相同条件'),passed=True,rework=0,
             elapsed_ms=result['elapsed_ms'],input_tokens=0,output_tokens=0)
    report=write(c,'track',id='writer',receipt=result['receipt'],previous=state['previous'],
                 version=state['version'],before=row,after=row,authorized=True,source='replay')
    assert report['verdict']=='无变化'
    latest=write(c,'backup',path=str(root/'next.json'))['epoch']
    assert old(AGENT,'check',latest).strip()=='verified'
    assert call(c)['output']=='甲'
    assert c.request('history',dict(id='writer'))['items'][0]['impact']['replay']['tasks']==1
    print(f'{version} 智能体旧库与新库轮流读写，双向备份恢复均需重新授权，后续效果汇总保留。')

PACKAGES={
    'v0.8.0':('self-evolution-system-for-agents-and-skills-v0.8.0.zip','6f6c548cb1cf9335d62d4016b775cb4fb571a9c2ff0e294875476fea24c8a5f3'),
    'v0.7.0':('self-evolution-system-for-agents-and-skills-v0.7.0.zip','ea41350c68ee838b77bd6a2dad56295c89207e6b7fb30096eed433b80ab3e47f'),
    'v0.6.0':('agent-skill-evolution-manager-v0.6.0.zip','0b4bd537b6fe35237aedd5309388c38bd9da3ae4bb9b1793b16ae95f11f65d23'),
    'v0.5.4':('agent-skill-evolution-manager-v0.5.4.zip','89d234449ee7395263d3aee26e81e81508ce1a1be12cdc4c5ccaeef59f531465'),
    'v0.4.0':('agent-skill-evolution-manager-v0.4.0.zip','fd610b128b55be6a9fc1ba600ef6487f2039f94baef3e5832318c42ffada32ca'),
    'v0.2.0':('skill-evolution-manager-v0.2.0.zip',SHA),
    'v0.3.0':('agent-skill-evolution-manager-v0.3.0.zip','871aa1ec26f9d76c992abf3011e6a573694d93209a9edacc22a11458efca83b4'),
}

def run(version):
    name,expected=PACKAGES[version]
    raw=(ROOT.parent/name).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected or not __debug__:
        raise RuntimeError('原包不匹配或断言关闭')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        src=root/'old-program'
        modern=version in ('v0.4.0','v0.5.4','v0.6.0','v0.7.0','v0.8.0')
        pkg=src/('asem' if modern else 'skillevo')
        prefix='agent-skill-evolution-manager/asem/' if modern else 'skill-evolution-manager/skillevo/'
        if version in ('v0.7.0','v0.8.0'):
            pkg=src/'sesas'
            prefix='self-evolution-system-for-agents-and-skills/sesas/'
        pkg.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as files:
            for path in files.namelist():
                if path.startswith(prefix) and path.endswith('.py'):
                    (pkg/Path(path).name).write_bytes(files.read(path))
        def old(script,*args):
            if modern:
                script=script.replace('from skillevo.','from asem.')
            if version in ('v0.7.0','v0.8.0'):
                script=script.replace('from asem.','from sesas.')
            env=dict(os.environ,HOME=tmp,USERPROFILE=tmp,CODEX_HOME=str(root/'isolated'))
            return subprocess.check_output([sys.executable,'-I','-B','-X','utf8','-c',script,*args],
                                           cwd=src,env=env,timeout=60).decode()
        if modern:
            roundtrip(root,old,version)
        data=json.loads(old(CREATE))
        home=root/'old'
        path=home/'state.sqlite3'
        original=sha(path.read_bytes())
        live=root/'live'/'SKILL.md'
        body=live.read_bytes()
        with closing(Store(home,True)) as s:
            assert instance(s,data['id'])['active']==data['active']
            assert len(release(s,data['id'])['R'])==1
        c=Client(root/'local','甲','项目')
        enroll(c)
        r=learn(c)
        case(c)
        write(c,'enable',id='writer',rule=r)
        assert call(c)['output']=='甲'
        assert original==sha(path.read_bytes())
        assert old(CHECK,data['id'],data['active']).strip()=='verified'
        assert original!=sha(path.read_bytes())
        assert live.read_bytes()==body and call(c)['output']=='甲'
        i=data['id']
        with closing(Store(home)) as s:
            assert stage(s,i,selected(s,i),False)['status']=='no_change'
            assert instance(s,i)['active']==data['active'] and live.read_bytes()==body
            publish(s,rollback={i:data['first']})
            assert b'style=plain' not in live.read_bytes()
            publish(s,rollback={i:data['active']})
            # 退回无规则的版本会暂停该实例的规则。历史快照不能越过暂停。
            assert b'style=plain' not in live.read_bytes() and not selected(s,i)
            args=(s,i,data['rule'],'resume','已核实旧版规则')
            binding(*args,True,binding(*args)['digest'])
            publish(s,rollback={i:data['active']})
            assert live.read_bytes()==body and live.read_bytes().count(b'style=plain')==1
        print(f'{version} → v0.9.0 → {version} 旧库可读写，个人规则无重复，原件可回滚，智能体资料独立保留')


if __name__=='__main__':
    if len(sys.argv)>2 or (len(sys.argv)==2 and sys.argv[1] not in PACKAGES):
        raise SystemExit('可选的旧版本为 v0.2.0、v0.3.0、v0.4.0、v0.5.4、v0.6.0、v0.7.0 或 v0.8.0')
    run(sys.argv[1] if len(sys.argv)>1 else 'v0.2.0')
