"""整版离线验证。只接受可信接入方明确列举的脱敏文件，受测程序永不执行。"""
from copy import deepcopy
from pathlib import Path, PureWindowsPath
import re
import tempfile
import time

from .agent_store import Vault
from .core import Block, linked, require, sha, trusted
from .evaluate import DEFAULT_BUDGET, _budget, _rise
from .signals import LABELS, place, private

ENGINE = 'document-replay-1'
DENIED = {'.git', '.codex', 'auth.json', 'config.toml', 'credentials.json',
          'hooks.json', 'settings.json', 'session.json', 'node_modules', 'secrets'}


def _path(s):
    require(type(s) is str and 0 < len(s) <= 200 and all(
            re.fullmatch(r'[\w .-]+', part) and not part.startswith(('.', ' '))
            and not part.endswith(('.', ' ')) and part.casefold() not in DENIED
            and not PureWindowsPath(part).is_reserved() for part in s.split('/'))
            and Path(s).suffix.lower() in ('.md', '.txt', '.json', '.py', '.ps1', '.js'),
            '需要已批准的包内相对文件名')
    return s


def _read(root, name):
    f = root / _path(name)
    require(trusted(f) == f and f.is_file() and f.stat().st_nlink == 1
            and f.stat().st_size <= 65536, '文件缺失、过大或存在共享链接')
    with f.open('rb') as stream:
        data = stream.read(65537)
    require(len(data) <= 65536 and trusted(f) == f and f.stat().st_nlink == 1,
            '输入已被替换')
    return data.decode('utf8')


def _manifest(files):
    require(0 < len(files) <= 256 and len({k.casefold() for k in files}) == len(files)
            and sum(len(v.encode()) for v in files.values()) <= 2**20, '清单为空、重名或过大')
    for name, body in files.items():
        _path(name)
        require(len(body.encode()) <= 65536 and '\0' not in body
                and not any(private(body[i:i+8192]) for i in range(0,len(body),8000)),
                '仅支持已脱敏的小型文本包')
        require(not re.search(r'(?i)(?:[a-z]:[\\/]|[/\\]{2}|(?:^|[\s"(\x27=])[/\\~]|\.\.[/\\]|\w+://)', body),
                '请先把外部或上级依赖重新绑定到包内')
        for ref in re.findall(r'\]\(([^)]+)\)|^@include ([^\n\r]+)', body, re.M):
            target = (ref[0] or ref[1]).split('#')[0]
            if target:
                require((Path(name).parent / _path(target)).as_posix() in files,'未声明的引用')
    return {n:sha(v.encode()) for n,v in files.items()}


def _save(db, files):
    manifest = _manifest(files)
    key = sha(manifest)
    for n,d in manifest.items():
        if db.get('lab_text',d) is None:
            db.put('lab_text',d,files[n])
    db.put('lab_bundle',key,manifest)
    return key


def _load(db,key):
    files = {p:db.need('lab_text',d) for p,d in db.need('lab_bundle',key).items()}
    require(sha(_manifest(files)) == key,'快照内容校验未通过')
    return files


def _cases(rounds, learned):
    require(type(rounds) is list and len(rounds)==2,'需要两轮独立验证')
    seen = {sha(k) for k in learned}
    inputs = set()
    for group in rounds:
        require(type(group) is list and 1 <= len(group) <= 128, '缺少保留样例')
        for case in group:
            require(type(case) is dict and set(case)=={'root','file','input','expected'}
                    and all(type(v) is str and not private(v) for v in case.values())
                    and case['root'] and sha(case['root']) not in seen
                    and (case['file'],case['input']) not in inputs,'保留样例缺失或与其他来源同源')
            _path(case['file'])
            seen.add(sha(case['root']))
            inputs.add((case['file'],case['input']))


def _run(files,cases):
    start=time.perf_counter_ns()
    # 不改环境变量，不启动宿主或解释器。受测文档没有获得任何文件或进程接口。
    with tempfile.TemporaryDirectory(prefix='sesas-check-') as work:
        root=trusted(work)
        for name in ('.git','home','config','memory','database','queue','logs','backups','reports','cache'):
            (root/name).mkdir()
        project=root/'work'
        for name,text in files.items():
            path=project/name
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as out:
                out.write(text.encode())
        view={n:_read(project,n) for n in files}
        require(view==files,'副本与冻结清单不一致')
        results=[]
        for case in cases:
            content=view.get(case['file'])
            # 只有声明式动作由内置执行器解释。其他文件仅可作逐字断言。
            if case['input']:
                op=content.strip() if content is not None else ''
                require(op in (*LABELS,'keep'),'此行为无法在隔离回放中验证')
                actual=case['input'] if op=='keep' else place(case['input'],op)
            else:
                actual=content
            results.append(dict(root=sha(case['root']),passed=actual==case['expected'],
                                output=sha(actual)))
        require(all(_read(project,n)==v for n,v in files.items()),'回放期间副本有变化')
    return dict(run=sha(work),results=results,elapsed_ms=(time.perf_counter_ns()-start)/1e6,
                model_calls=0,tokens=None)


def _judge(rows, limits, changed, cases):
    failed=gain=spike=over=False
    for pair in rows:
        a,b=pair['stable'],pair['draft']
        for x,y in zip(a['results'],b['results'],strict=True):
            failed |= not y['passed']
            gain |= y['passed'] and not x['passed']
        spike |= _rise(max(50,a['elapsed_ms']),max(50,b['elapsed_ms']),1000)
        over |= b['elapsed_ms'] > limits['max_ms']
    if failed:
        return '退化或断言失败'
    if over:
        return '超预算'
    if (limits['require_usage'] or any(n.lower().endswith(('.js','.ps1','.py')) for n in changed)
            or not all(changed <= {c['file'] for c in group} for group in cases)):
        return '证据不足'
    if not gain:
        return '保留原版'
    return '成本待审' if spike else '通过'


class Laboratory:
    """只管理本地测试稳定指针。grant 是由可信宿主每次重新核对的授权代次。"""
    def __init__(self,home,user,project,*,grant,conditions,limits=None):
        require(grant and conditions and user and project,'缺少授权或环境条件')
        self.store=Vault(home,user,project)
        self.grant=sha(grant)
        self.limits=_budget(dict(DEFAULT_BUDGET if limits is None else limits))
        require(self.limits['max_ms']<=120000 and self.limits['max_tokens']<=65536,
                '不能放宽默认硬上限')
        self.context=sha([ENGINE,self.grant,conditions,self.limits])

    def _state(self,db):
        require(not db.get('lab_stop',self.grant),'授权已撤回')
        s=db.need('lab','state')
        require(s['grant']==self.grant,'授权已改变，请重新核对')
        return s

    def initialize(self,source,allowed,*,protected=()):
        require(type(allowed) in (tuple,list) and 0<len(allowed)<=256
                and len(set(allowed))==len(allowed),'需要逐文件授权')
        root=trusted(source)
        require(root.is_dir() and not self.store.home.is_relative_to(root)
                and not root.is_relative_to(self.store.home),'请隔离原件与测试库')
        with self.store.open(write=True) as db:
            require(db.get('lab','state') is None,'初始原件不可替换')
            files={n:_read(root,n) for n in allowed}
            require(set(protected)<=files.keys(),'保护项须属于初始清单')
            base=_save(db,files)
            require(all(_read(root,n)==v for n,v in files.items()),'复制时原件有变化')
            db.put('lab','state',dict(initial=base,current=base,grant=self.grant,revision=0,
                                       excluded=[],blocked=[],protected=sorted(protected),head=''))
            return base

    def contents(self,*,original=False):
        with self.store.open() as db:
            s=self._state(db)
            return _load(db,s['initial' if original else 'current'])

    def freeze(self,patch,rounds,*,parent,reason,learned=(),protection=()):
        require(type(patch) is dict and patch and reason and not private(reason),'需要变更与脱敏原因')
        patch,rounds=deepcopy((patch,rounds))
        learned,protection=tuple(learned),tuple(protection)
        _cases(rounds,learned)
        start=time.perf_counter_ns()
        with self.store.open(write=True) as db:
            s=self._state(db)
            require(parent==s['current'],'稳定版已更换')
            before=_load(db,parent)
            after=before.copy()
            for name,body in patch.items():
                _path(name)
                require(type(body) is str or body is None,'草稿须为文本或删除')
                if body is None:
                    after.pop(name,None)
                else:
                    after[name]=body
            changes=sorted(n for n in before.keys()|after.keys() if before.get(n)!=after.get(n))
            require(changes and not set(changes)&(set(protection)|set(s['protected'])),'零变更或触及保护项')
            candidate=_save(db,after)
            require(candidate not in s['excluded'] and not any(
                    sha([n,after.get(n)]) in s['blocked'] for n in changes),'已撤销版本不得重新启用')
            key=sha([self.context,parent,s['revision'],candidate,rounds,sorted(protection),
                     sorted(sha(k) for k in learned)])
            # 在同一稳定版上重新冻结验证条件或修复内容，使旧审批失效。
            db.put('lab','selected',key)
            old=db.get('lab_job',key)
            if old:
                return dict(old,cached=True)
            job=dict(id=key,context=self.context,parent=parent,candidate=candidate,base=s['revision'],
                     status='核验中',rounds=[],changes=changes,reason=sha(reason),
                     protection=sorted(protection),assertions=sha(rounds),cached=False)
            db.put('lab_job',key,job)
        # 先持久化唯一任务。异常退出后保留不确定态，禁止在状态不明时自动重复消耗。
        try:
            for group in rounds:
                with self.store.open() as check:
                    require(self._state(check)==s and check.need('lab_job',key)==job,
                            '已暂停或验证条件有变化')
                pair=dict(stable=_run(before,group),draft=_run(after,group))
                with self.store.open(write=True) as db:
                    require(self._state(db)==s and db.need('lab_job',key)==job,'运行已停止或过期')
                    job['rounds'].append(pair)
                    db.put('lab_job',key,job)
            status=_judge(job['rounds'],self.limits,set(changes),rounds)
        except (OSError,Block,UnicodeError):
            status='环境错误'
        with self.store.open(write=True) as db:
            current=db.need('lab_job',key)
            if current!=job or self._state(db)!=s:
                return dict(current,status='已失效')
            job.update(status=status,total_ms=(time.perf_counter_ns()-start)/1e6)
            job['review']=sha(job)
            db.put('lab_job',key,job)
        return job

    def interrupt(self,key):
        with self.store.open(write=True) as db:
            self._state(db)
            job=db.need('lab_job',key)
            if job['status']=='核验中':
                job['status']='中断待核'
                db.put('lab_job',key,job)
            return job['status']

    def adopt(self,key,*,review,automatic=False):
        with self.store.open(write=True) as db:
            s=self._state(db)
            job=db.need('lab_job',key)
            require(not automatic,'离线结果不能授权自动采用')
            require(db.get('lab','selected')==key and job.get('review')
                    and review==job['review'] and job['context']==self.context
                    and job['base']==s['revision'] and job['parent']==s['current']
                    and job['status'] in ('通过','成本待审'),'审批无效或验证未通过')
            _load(db,job['candidate'])
            db.put('lab_history',key,dict(parent=s['head'],version=s['current']))
            s.update(current=job['candidate'],head=key,revision=s['revision']+1)
            db.put('lab','state',s)
            return s['current']

    def inspect(self,key):
        with self.store.open() as db:
            self._state(db)
            job=db.need('lab_job',key)
            before=_load(db,job['parent'])
            after=_load(db,job['candidate'])
            return dict(job,diff=[dict(name=n,before=before.get(n),after=after.get(n))
                                  for n in job['changes']])

    def undo(self,key,*,digest='',withdraw=False):
        with self.store.open(write=bool(digest)) as db:
            s=self._state(db)
            job=db.need('lab_job',key)
            db.need('lab_history',key)
            require(not db.get('lab_undo',key),'该次更改已撤销')
            files=_load(db,s['current'])
            draft=_load(db,job['candidate'])
            base=_load(db,job['parent'])
            for name in job['changes']:
                require(files.get(name)==draft.get(name),'存在后续依赖或同文件变化')
                if name in base:
                    files[name]=base[name]
                else:
                    files.pop(name,None)
            require(not any(sha([n,files.get(n)]) in s['blocked'] for n in job['changes']),
                    '被撤回的内容不能随其他文件一同恢复')
            seal=sha([self.context,s,key,_manifest(files),withdraw])
            if digest:
                require(digest==seal,'恢复预览已失效')
                target=_save(db,files)
                require(target not in s['excluded'],'不能恢复已撤回版本')
                db.put('lab_undo',key,seal)
                s['excluded'].append(job['candidate'])
                if withdraw:
                    s['blocked'].extend(sha([n,draft.get(n)]) for n in job['changes'])
                s.update(current=target,revision=s['revision']+1)
                db.put('lab','state',s)
            return dict(digest=seal,files=job['changes'],applied=bool(digest),withdraw=withdraw)

    def stop(self):
        with self.store.open(write=True) as db:
            self._state(db)
            db.put('lab_stop',self.grant,True)
