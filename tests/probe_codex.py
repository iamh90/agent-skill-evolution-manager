"""真实 Codex 可执行文件的离线兼容性检查。只用临时的用户目录，不创建任务或会话。"""
import contextlib, json, os, queue, shutil, subprocess, sys, tempfile, threading
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sesas.host import hooks,policy,adopt,approve,publish,stage,Store

def environment(root):
    env={k:v for k,v in os.environ.items() if k.upper() in (
        'WINDIR','SYSTEMROOT','SYSTEMDRIVE','PROGRAMFILES','PATH','PATHEXT','COMSPEC',
        'PROCESSOR_ARCHITECTURE','OS','NUMBER_OF_PROCESSORS','USERNAME','LANG','LC_ALL')}
    env.update({k:str(root) for k in ['HOME','USERPROFILE','TEMP','TMP','APPDATA','LOCALAPPDATA','XDG_CONFIG_HOME']})
    env.update(CODEX_HOME=str(root/'codex'),PYTHONUTF8='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',
               OPENAI_BASE_URL='http://127.0.0.1:9/v1',NO_PROXY='localhost,127.0.0.1',
               HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',ALL_PROXY='http://127.0.0.1:9')
    return env

@contextlib.contextmanager
def server(exe,work,env):
    events=queue.Queue()
    completed=queue.Queue()
    with tempfile.TemporaryFile() as log,subprocess.Popen(
        [exe,'app-server','--stdio','--strict-config'],cwd=work,env=env,stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    ) as proc:
        def observe():
            try:
                for line in proc.stdout:
                    item=json.loads(line)
                    if item.get('method')=='turn/completed':
                        completed.put(item['params']['turn'])
                    events.put(item)
            finally:
                events.put(None)
        thread=threading.Thread(target=observe,daemon=True)
        thread.start()
        def send(method,params,seq=None):
            packet=dict(method=method,params=params)
            if seq is not None:
                packet['id']=seq
            proc.stdin.write((json.dumps(packet)+'\n').encode())
            proc.stdin.flush()
            while seq is not None:
                item=events.get(timeout=12)
                if item is None:
                    log.seek(0)
                    raise RuntimeError(log.read(1600).decode(errors='replace').replace(str(work.parent),'<tmp>'))
                if item.get('id')==seq and 'method' not in item:
                    if 'error' in item:
                        raise RuntimeError(item['error'])
                    return item['result']
        try:
            send('initialize',dict(clientInfo=dict(name='agent_skill_evolution_offline_check',title='Offline test',version='0.1.0'),
                                   capabilities=dict(experimentalApi=True)),0)
            send('initialized',{})
            send.completed=completed
            yield send
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=5)
            thread.join(timeout=3)

def run(root):
    exe=shutil.which('codex')
    if not exe:
        raise RuntimeError('没有可用的 Codex 命令')
    env=environment(root)
    home=root/'codex'
    work=root/'work'
    data=root/'manager'
    work.mkdir()
    home.mkdir()
    (home/'config.toml').write_text('[analytics]\nenabled=false\n[feedback]\nenabled=false\n',encoding='utf8')
    version=subprocess.check_output([exe,'--version'],cwd=work,env=env,stderr=subprocess.DEVNULL,timeout=10).decode().strip()
    for name in ('sesas-demo-a','sesas-demo-b'):
        skill=home/'skills'/name
        skill.mkdir(parents=True)
        (skill/'SKILL.md').write_text(f'---\nname: {name}\ndescription: fixture-v1\n---\nOffline.\n',encoding='utf8')
    manager=ROOT/'skill'/'self-evolution-system-for-agents-and-skills'/'SKILL.md'
    optional=home/'skills'/'self-evolution-system-for-agents-and-skills'
    optional.mkdir()
    (optional/'SKILL.md').write_bytes(manager.read_bytes())
    assert version.startswith('codex-cli ')
    repo=root/'offline-source'
    repo.mkdir()
    def git(*args):
        result=subprocess.run(['git','-c','core.hooksPath='+os.devnull,'-c','core.autocrlf=false',
                               '-c','user.name=fixture','-c','user.email=test@example.invalid',*args],env=env,
                              cwd=repo,check=True,timeout=15,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        return result.stdout.decode().strip()
    def commit(raw):
        (repo/'SKILL.md').write_bytes(raw)
        git('add','SKILL.md')
        git('commit','-qm','fixture')
        return git('rev-parse','HEAD')
    git('init','--template=','.')
    path=home/'skills'/'sesas-demo-b'
    original=(path/'SKILL.md').read_bytes()
    base=commit(original)
    first={'sesas-demo-a':'fixture-v1','sesas-demo-b':'fixture-v1'}
    updated=dict(first,**{'sesas-demo-b':'fixture-v2'})
    with contextlib.closing(Store(data)) as store:
        args=store,path,str(repo),base
        adoption=adopt(*args,apply=True,confirm=adopt(*args)['digest'])
        i=adoption['id']
        policy(store,[i],'review','review',True)
        q=hooks(data,home,'install')
        hooks(data,home,'install',True,q['digest'])
        def listed(ask,n):
            skills=ask('skills/list',dict(cwds=[str(work)],forceReload=True),n)['data'][0]
            entry=[x for x in skills['skills'] if x['name']=='self-evolution-system-for-agents-and-skills']
            assert len(entry)==1 and '保留个人优化' in entry[0]['description'] and Path(entry[0]['path']).resolve()==(optional/'SKILL.md').resolve()
            return {x['name']:x['description'] for x in skills['skills'] if x['name'].startswith('sesas-demo-')}
        with server(exe,work,env) as ask:
            assert listed(ask,1)==first
            status=ask('hooks/list',dict(cwds=[str(work)]),2)['data'][0]
            events=[(v['eventName'],v['enabled'],v['trustStatus']) for v in status['hooks'] if v['source']=='user']
            assert not status['errors'] and not status['warnings'], '用户目录加载异常'
            assert sorted(events)==[(k,True,'untrusted') for k in ['postToolUse','stop','userPromptSubmit']],events
            print('隔离用户目录中中文管理技能的唯一名称、说明和加载路径均已确认')
            print(version,'2 fixtures v1, trust:',events)
            commit(original.replace(b'fixture-v1',b'fixture-v2'))
            p=stage(store,i)
            assert '触发信息变更' in p['risks']
            approve(store,p['proposal'],p['digest'])
            assert listed(ask,3)==first
            publish(store,[p['proposal']])
            assert listed(ask,4)==updated
            print('候选未提前生效，发布后列表只更新 B')
        with server(exe,work,env) as ask:
            assert listed(ask,1)==updated
            publish(store,rollback={i:adoption['release']})
            assert listed(ask,2)==first
            assert (path/'SKILL.md').read_bytes()==original
            print('新进程读取新版，回滚后两个技能均为 v1，字节一致')
        q=hooks(data,home,'remove')
        hooks(data,home,'remove',True,q['digest'])
        with server(exe,work,env) as ask:
            assert listed(ask,1)==first
            status=ask('hooks/list',dict(cwds=[str(work)]),2)['data'][0]
            assert not [v for v in status['hooks'] if v['source']=='user']
            assert not status['errors']
        assert not (data/'spool').exists()
        assert not store.sql('select 1 from events').fetchone()
        print('仅发现状态，未执行或信任任何钩子。移除后零用户钩子、零事件。')

if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='sesas-cli-') as tmp:
        run(Path(tmp).resolve())
