"""Codex 最小信号、Windows 计划与非阻断队列。"""
import datetime, tomllib
from .evaluate import *

ROOT=Path(__file__).resolve().parent.parent
EVENTS=('UserPromptSubmit','PostToolUse','Stop')

def command_args(home,op):
    args=[sys.executable,'-X','utf8',str(ROOT/'run.py'),op,'--home',str(home),'--apply']
    require(not any(re.search(r'[\r\n"&|<>%$;]',v) for v in args),'命令路径含不支持的符号')
    return args

def command(home,op):
    args=command_args(home,op)
    if os.name=='nt':
        return subprocess.list2cmdline(args)
    import shlex
    return shlex.join(args)

def has_command(value,cmd):
    if isinstance(value,list):
        return any(has_command(v,cmd) for v in value)
    if isinstance(value,dict):
        return any((k in ('command','command_windows','commandWindows') and v==cmd) or has_command(v,cmd)
                   for k,v in value.items())
    return False

def private_config(value):
    if isinstance(value,dict):
        return any(re.search(r'(?i)(?:token|password|secret|api[_-]?key|authorization|cookie)$',k)
                   or private_config(v) for k,v in value.items())
    if isinstance(value,list):
        return any(private_config(v) for v in value)
    return isinstance(value,str) and (SECRET.search(value) or re.search(r'(?i)\bbearer\s+\S+',value))

def hooks(home,root,op='plan',apply=False,digest=''):
    home=trusted(home)
    root=trusted(root)
    require(op in ('install','remove','plan'),'未知钩子操作',2)
    if apply and op=='install':
        require(not any((home/k).exists() for k in ('restored','sandbox')),'恢复或模拟库不能安装宿主钩子')
        require((home/'state.sqlite3').is_file(),'请先建立独立资料库')
    if apply and op!='plan':
        with contextlib.closing(Store(home,True)) as db:
            require(all(Path(r[0])!=root and Path(r[0]) not in root.parents for r in db.sql('select path from instances')),
                    '不能向技能目录写入宿主配置')
            with lock(db,'hook-config'):
                return hook_changes(home,root,op,True,digest)
    return hook_changes(home,root,op,False,digest)

def hook_changes(home,root,op,apply,digest):
    file=trusted(root/'hooks.json')
    cfg=trusted(root/'config.toml')
    manifest=trusted(home/'registrations'/('hooks-'+sha(os.path.normcase(str(file)))+'.json'))
    exists=file.exists()
    require(not exists or (file.is_file() and file.stat().st_nlink==1 and file.stat().st_size<=4194304),
            '钩子配置文件异常或过大')
    raw=file.read_bytes() if exists else b''
    doc=json.loads(raw.decode('utf-8-sig')) if raw else {}
    require(isinstance(doc,dict) and isinstance(doc.get('hooks',{}),dict),'未知钩子配置格式')
    receipt=json.loads(manifest.read_bytes()) if manifest.exists() else None
    if receipt is not None:
        require(isinstance(receipt,dict) and isinstance(receipt.get('events'),list) and
                bool(receipt['events']) and set(receipt['events'])<=set(EVENTS) and
                all(re.fullmatch('[0-9a-f]{64}',receipt[k]) for k in ('installed','prior')),
                '钩子登记记录不完整')
    desired=command(home,'hook')
    if receipt:
        require(receipt['target']==str(file),'钩子登记目标不一致')
        require(op=='remove' or receipt['command']==desired,'运行时路径已变化，先核对并移除旧登记，不能重复安装')
    cmd=receipt['command'] if receipt else desired
    if cfg.exists() and op!='remove':
        with cfg.open('rb') as f:
            require(not has_command(tomllib.load(f).get('hooks',{}),cmd),'已在用户配置中登记，请先核对')
    entry={'hooks':[{'type':'command','command':cmd,'timeout':5,'async':True}]}
    slots=doc.setdefault('hooks',{})
    owned=receipt['events'] if receipt else []
    edits=[]
    for event in EVENTS:
        rows=slots.get(event,[])
        require(type(rows) is list,'未知钩子列表格式')
        matching=[v for v in rows if has_command(v,cmd)]
        if event in owned:
            require(matching==[entry],'已登记钩子被改动、移走或重复，原样保留')
            if op=='remove':
                rows.remove(entry)
                if not rows:
                    del slots[event]
                edits.append(event)
        elif op!='remove':
            require(not matching or matching==[entry],'同命令已有不同定义，保留原配置')
            if not matching:
                slots[event]=rows+[entry]
                edits.append(event)
    seal=sha([str(file),exists,sha(raw),receipt,doc])
    if apply and edits:
        require(digest==seal,'须核对本次钩子预览摘要',3)
        require(not private_config(doc),'钩子配置可能含敏感内容，不另存副本或修改',3)
        backup=trusted(home/'backups'/('hooks-'+sha(raw)+'.json'))
        result=json.dumps(doc,ensure_ascii=False,indent=2).encode()
        def unchanged():
            require(file.exists()==exists and (not exists or file.read_bytes()==raw),'配置发生变化')
        if op=='remove':
            if sha(raw)==receipt['installed']:
                if receipt['existed']:
                    saved=trusted(home/'backups'/('hooks-'+receipt['prior']+'.json'))
                    require(saved.is_file() and sha(saved.read_bytes())==receipt['prior'],'找不到完整的原始配置')
                    result=saved.read_bytes()
                else:
                    result=None
            unchanged()
            if result is None:
                file.unlink()
            else:
                atomic(file,result)
            manifest.unlink()
        else:
            require(not receipt,'仅部分登记有效，先复核后再安装',3)
            if exists:
                atomic(backup,raw)
            record=dict(target=str(file),command=cmd,events=edits,prior=sha(raw),installed=sha(result),existed=exists)
            unchanged()
            atomic(manifest,pack(record).encode())
            try:
                unchanged()
                atomic(file,result)
            except BaseException:
                if not file.exists() or file.read_bytes()!=result:
                    manifest.unlink(missing_ok=True)
                raise
        require((file.read_bytes() if file.exists() else None)==result,'配置回读不一致')
    return dict(events=edits,entry=entry,digest=seal,action=op,trust='须本人核验，未确认前仅手工反馈')

def capture(home,event):
    if not isinstance(event,dict) or event.get('agent_id') or event.get('agent_type'):
        return
    if os.getenv('SESAS_INTERNAL') or os.getenv('ASEM_INTERNAL') or event.get('internal') or not event.get('session_id') or not event.get('turn_id'):
        return
    typ=event.get('hook_event_name')
    if typ not in EVENTS:
        return
    task=sha([event['session_id'],event['turn_id']])
    with contextlib.closing(Store(home,True)) as s:
        s.sql('pragma busy_timeout=80')
        rows=[dict(r) for r in s.sql("select *, (select count(*) from audit where i=instances.id and action in ('policy','rebind','bind_source')) as revision from instances")]
    if not any(r['learn']!='off' for r in rows):
        return
    info=dict(task=task,kind=typ)
    if typ=='UserPromptSubmit':
        prompt=event.get('prompt','')
        if (any(name in prompt.casefold() for name in MANAGER_IDS if name != MANAGER_ID) or
                re.search(r'(?<![\w.-])(?:sesas|asem|skillevo)(?:\.ps1)?(?=\s|$)',prompt,re.I)):
            return
        names=set(re.findall(r'(?<!\w)\$([\w.-]+)',prompt))
        candidates=[r for r in rows if json.loads(r['info'])['name'] in names]
        def matches(r):
            project=json.loads(r['info'])['project']
            if not project:
                return True
            cwd=event.get('cwd','')
            return bool(cwd and Path(project).is_absolute() and Path(cwd).resolve().is_relative_to(Path(project).resolve()))
        candidates=[r for r in candidates if matches(r)]
        if not any(r['learn']!='off' for r in candidates):
            return
        info['i']=candidates[0]['id'] if len(candidates)==1 and len(names)==1 else None
        info['revision']=candidates[0]['revision'] if info['i'] else 0
        if info['i']:
            info['release']=candidates[0]['active']
        m=re.fullmatch(r'\s*\$[\w.-]+\s+(纠正|建议|记住|记住这次修复|记录这次改动|认可|验证有效|成功|失败|修复成功|仅本次)[：:]\s*(.+)',prompt)
        if m and info['i'] and candidates[0]['learn']!='observe':
            info['signal']={'成功':'success','失败':'failure','修复成功':'recovered'}.get(m[1],'correction')
            action,value=co.intent(safe_text(m[2]),m[1] in ('记住','记住这次修复','记录这次改动'))
            if m[1]=='仅本次' or action not in ('ordinary','remember'):
                return
            info['text']=safe_text(value)
            info['root']=sha(event.get('root_task_id') or event.get('task_id') or event['session_id'])
            info['remember']=action=='remember'
            info['stage']={'认可':'用户认可','验证有效':'验证有效'}.get(m[1])
            with contextlib.closing(Store(home,True)) as s:
                # Keep the read snapshot through the spool write. A concurrent forget
                # either commits first, or purges this packet after the read closes.
                s.sql('pragma busy_timeout=80')
                s.sql('begin')
                if xp.covered(s,info['i'],info['text']) or xp.MANDATE.search(info['text']):
                    return
                atomic(trusted(Path(home)/'spool'/(sha(info)+'.json')),pack(info).encode())
                return
    if typ=='PostToolUse':
        tool=str(event.get('tool_name',''))
        if not tool or tool.lower() in ('read','read_file') or 'skill.md' in str(event.get('tool_input','')).casefold():
            return
        info['kind']='tool'
        if re.search('503|timed? out|timeout|超时',str(event.get('tool_response','')),re.I):
            info['kind']='environment'
    if typ!='Stop':
        atomic(trusted(Path(home)/'spool'/(sha(info)+'.json')),pack(info).encode())

def validate_event(e):
    require(isinstance(e,dict) and re.fullmatch('[0-9a-f]{64}',e['task']),'事件编号错误')
    if e['kind'] in ('tool','environment','Stop'):
        require(set(e)=={'kind','task'},'工具事件只允许标记')
        return
    require(e['kind']=='UserPromptSubmit' and e['i'] is not None and re.fullmatch('[0-9a-f]{32}',e['i'])
            or e['kind']=='UserPromptSubmit' and e['i'] is None,'事件归属格式错误')
    keys={'kind','task','i','revision'}
    if 'release' in e:
        require(e['i'] and re.fullmatch('[0-9a-f]{32}',e['release']),'反馈来源版本无效')
        keys.add('release')
    require(type(e.get('revision')) is int,'缺少采集版本')
    if 'signal' in e:
        require(e['i'] and e['signal'] in ('correction','success','failure','recovered')
                and safe_text(e['text'])==e['text'] and not xp.MANDATE.search(e['text']),'未通过脱敏')
        keys.update(('signal','text'))
        if 'root' in e:
            require(isinstance(e['root'],str) and re.fullmatch('[a-f0-9]{64}',e['root']) and
                    type(e.get('remember')) is bool and e.get('stage') in (None,'用户认可','验证有效'),'任务来源不明确',2)
            keys.update(('root','remember','stage'))
    require(set(e)==keys,'异常字段')

def disputed(s,event,task):
    """One turn produced incompatible attribution. Do not let a late packet confirm it."""
    if not event:
        return
    updated=s.sql("update events set kind='disputed' where id=? and task=? and kind!='disputed'",event,sha(task))
    if not updated.rowcount:
        return
    for r in list(s.sql("select * from rules where state in ('selected','proposed')")):
        item=json.loads(r['data'])
        if event not in item['evidence']:
            continue
        s.sql("update rules set state='disputed' where id=?",r['id'])
        for j in item['targets']:
            xp.set_hold(s,j,r['id'],'pause','同轮反馈不一致，须重新核实')
            s.log(j,'disputed',r['id'])

def same_collection(s,i,at,now):
    """Updating an author policy is not a withdrawal of collection consent."""
    if at==now:
        return True
    if not 0<=at<now:
        return False
    changes=list(s.sql("""select action,detail from audit where i=? and action in
                          ('policy','rebind','bind_source') order by rowid limit -1 offset ?""",i,at))
    return len(changes)==now-at and all(action=='policy' and json.loads(detail)[0] in ACTIVE for action,detail in changes)

def queue_status(s):
    stats=dict(queued_signals=0,delayed_signals=0,queued_markers=0,invalid_packets=0)
    cutoff=time.time()-172800
    folder=trusted(s.home/'spool')
    if not folder.exists():
        return stats
    for path in folder.iterdir():
        if not path.name.endswith('.json'):
            continue
        try:
            e=read_event(path)
            if 'signal' in e:
                stats['queued_signals']+=1
                stats['delayed_signals']+=int(path.stat().st_mtime<cutoff)
            else:
                stats['queued_markers']+=1
        except FileNotFoundError:
            continue
        except (ValueError,TypeError,KeyError,Block,OSError,RecursionError):
            stats['invalid_packets']+=1
    return stats

def queue(s,apply=False):
    if not apply:
        return dict(queue_status(s),applied=False,notice='仅统计匿名反馈与事件标记。确认后只处理队列，不归纳、更新或发布')
    with lock(s,'worker'):
        before=queue_status(s)
        n=drain(s)
        return dict(before=before,processed_packets=n,after=queue_status(s),applied=True,
                    notice='已按当前权限处理。超过两天的明确反馈只作历史线索，停用期间的信号不会补录')

def prior_conflict(s,task,event):
    """The short-lived tool summary can expire before a retry. Check retained evidence as well."""
    conflict=False
    for rid,i,kind,body in list(s.sql("""select id,i,kind,text from events where task=?
                                        and kind in ('unknown','disputed','correction','success','failure','recovered')""",sha(task))):
        old=json.loads(body)
        if old.get('attribution',{}).get('channel')!='hook':
            continue
        if kind in ('unknown','disputed'):
            conflict=True
        elif (i,kind,old['text'])!=(event['i'],event['signal'],event['text']):
            disputed(s,rid,task)
            conflict=True
    return conflict

def accept_events(s,task,records,*,delayed=False):
    # 只保存任务标识与必要标记。重复到达的事件按同一轮合并。
    key='hook:'+task+':summary'
    row=s.sql('select data from jobs where id=?',key).fetchone()
    state=json.loads(row[0]) if row else {}
    prompts={}
    for entry in records:
        if entry['kind']=='UserPromptSubmit':
            marker=sha({k:v for k,v in entry.items() if k!='release'})
            # A retry can arrive after publication. Keep the original attribution.
            if marker not in prompts or entry.get('release')!=prompts[marker].get('release'):
                if marker in prompts:
                    entry={k:v for k,v in entry.items() if k!='release'}
                prompts[marker]=entry
    for e in records:
        if e['kind'] in ('tool','environment'):
            state[e['kind']]=True
    if len(set(prompts)|({state['prompt']} if 'prompt' in state else set()))>1:
        disputed(s,state.get('event'),task)
        state=dict(unknown=True)
    if not state and not prompts:
        return
    if not s.sql("select 1 from instances where learn!='off'").fetchone():
        s.sql('delete from jobs where id=?',key)
        return
    if state.get('unknown'):
        feedback(s,None,task,'unknown','待认领',channel='hook')
    else:
        e=next(iter(prompts.values()),None)
        if e and 'prompt' not in state:
            state.update(i=e['i'],revision=e['revision'],prompt=next(iter(prompts)),release=e.get('release'))
        if 'i' in state:
            i=state['i']
            if not i:
                feedback(s,None,task,'unknown','待认领',channel='hook')
                state=dict(unknown=True)
            else:
                row=s.sql("""select learn, (select count(*) from audit where i=? and action in
                             ('policy','rebind','bind_source')) as revision from instances where id=?""",i,i).fetchone()
                if not row or row['learn']=='off' or not same_collection(s,i,state['revision'],row['revision']):
                    s.sql('delete from jobs where id=?',key)
                    return
                origin=dict(channel='hook',at_release=state.get('release'),delayed=delayed)
                if origin['at_release'] and not s.sql('select 1 from releases where i=? and id=?',i,origin['at_release']).fetchone():
                    s.log(i,'event_invalid',sha(task))
                    s.sql('delete from jobs where id=?',key)
                    return
                if e and 'signal' in e and row['learn']!='observe':
                    if 'event' not in state and prior_conflict(s,task,e):
                        feedback(s,None,task,'unknown','待认领',channel='hook')
                        state=dict(unknown=True,explicit=True)
                    else:
                        state['event']=feedback(s,i,task,e['signal'],e['text'],root=e.get('root'),
                                                remember=e.get('remember',False),stage=e.get('stage'),**origin).get('event')
                        state['explicit']=True
                if not state.get('explicit'):
                    if state.get('environment'):
                        feedback(s,i,task,'environment','环境故障',**origin)
                    elif state.get('tool'):
                        feedback(s,i,task,'use','显式调用线索，效果未确认',**origin)
    s.sql('insert or replace into jobs values(?,?,?)',key,time.time(),pack(state))

def read_event(file):
    trusted(file)
    require(file.is_file() and file.stat().st_nlink==1 and file.stat().st_size<=8192,'事件文件无效')
    raw=file.read_bytes()
    e=json.loads(raw)
    require(sha(e)==file.stem and raw==pack(e).encode(),'事件队列损坏')
    validate_event(e)
    return e

def purge_pending(s,i,keys):
    """Only remove verified, attributable packets. Never operate on a preview or an authority file."""
    removed=unknown=0
    try:
        spool=trusted(s.home/'spool')
        for file in spool.glob('*.json'):
            try:
                event=read_event(file)
                if (event.get('i')==i and 'text' in event and xp.fingerprints(event['text']) & keys
                        and read_event(file)==event):
                    file.unlink()
                    removed+=1
            except FileNotFoundError:
                continue
            except (Block,OSError,ValueError,TypeError,KeyError,RecursionError):
                unknown+=1
    except (Block,OSError):
        unknown+=1
    return dict(removed_pending=removed,unverified_pending=unknown)

def drain(s):
    n=0
    groups={}
    delayed=set()
    cutoff=time.time()-172800
    spool=trusted(s.home/'spool')
    with s.db:
        s.sql("delete from jobs where id like 'hook:%' and (stamp<? or id not like 'hook:%:summary')",cutoff)
    for file in spool.glob('*.json'):
        try:
            e=read_event(file)
            if file.stat().st_mtime<cutoff:
                if 'signal' in e:
                    delayed.add(e['task'])
                else:
                    file.unlink()
                    continue
        except (ValueError,TypeError,KeyError,Block,OSError,RecursionError):
            with s.db:
                s.log(None,'event_invalid',sha(file.name))
            if not linked(file) and file.is_file():
                with contextlib.suppress(OSError):
                    file.rename(file.with_suffix('.invalid-'+uid()))
            continue
        groups.setdefault(e['task'],[]).append((file,e))
    if groups:
        with s.db:
            s.sql('create index if not exists event_task_lookup on events(task)')
    for task,entries in groups.items():
        with s.db:
            accept_events(s,task,[e for _,e in entries],delayed=task in delayed)
        for file,_ in entries:
            file.unlink(missing_ok=True)
            n+=1
    return n

def sync_outcome(s,i,item):
    """One latest result per instance, with no filenames or free user text."""
    if s.readonly or hasattr(s,'source') or item['status'] in ('disabled','detached'):
        return
    active=s.sql('select active,learn,updating from instances where id=?',i).fetchone()
    if not active:
        return
    reason=item.get('reason','')
    category='other'
    for token,tag in [('外部修改','drift'),('语义冲突','semantic'),('冲突','conflict'),('权威引用','authority'),
                      ('只读','readonly'),('权限','access'),('找不到','missing'),('来源','source'),('敏感','sensitive')]:
        if token in reason:
            category=tag
            break
    if category=='semantic' and 'round' in reason:
        category='round'
    info=item.get('impact',{})
    impact=dict(rule_ids=info.get('rule_ids',[]),
                failed_cases=[c['case'] for c in info.get('failed_cases',[])]) if info else {}
    latest=pack(dict(version=list(active),status=item['status'],category=category,impact=impact,
                     available=(item.get('upstream') or item).get('status')=='available'))
    key='sync-result:'+i
    with s.db:
        previous=s.sql('select data from jobs where id=?',key).fetchone()
        if previous and previous[0]==latest:
            return
        s.sql('insert or replace into jobs values(?,?,?)',key,time.time(),latest)
        if item['status']=='blocked':
            s.log(i,'blocked',category)

def batch(s,ids,check=False,worker=False):
    out=[]
    ids=list(ids)
    sources={}
    blocked={} if s.readonly or hasattr(s,'source') else recover(s,ids,strict=False).get('blocked',{})
    for i in ids:
        try:
            if i in blocked:
                raise Block(blocked[i])
            row=instance(s,i)
            if s.sql("select 1 from jobs where id=?",'detach:'+i).fetchone():
                out.append(dict(id=i,status='detached'))
                continue
            updating=row['updating']
            if worker and row['learn']=='off' and updating=='off':
                out.append(dict(id=i,status='disabled'))
                continue
            old=current(s,row)
            notification=None
            if check or (worker and updating=='notify'):
                check_live(s,row)
                if updating!='off' and old['commit']:
                    ref,tree=batch_upstream(row['info'],old['commit'],sources)
                    changed=ref!=old['commit'] and index(tree)!=old['B']
                    if not check:
                        observed_source(s,i,old['commit'],ref if changed else old['commit'])
                    notification=dict(id=i,status='available' if changed else 'no_change',commit=ref)
                    if check:
                        out.append(notification)
                elif check:
                    out.append(dict(id=i,status='disabled'))
                if check:
                    continue
            rules=selected(s,i,worker) if row['learn'] in ('review','auto') else old['R']
            update=updating in ('auto','review') or (not worker and updating=='notify')
            q=stage(s,i,rules,update,cache=sources)
            if q.get('proposal') and q['status']=='awaiting_review':
                q['tests']=evaluate(s,q['proposal'],reuse=worker)
                if not q['tests']['passed']:
                    q['code']=5
                if worker and not q['tests']['reasons']:
                    q.update(auto(s,q['proposal'],initial=q['tests']))
            if notification:
                if q['status']=='no_change':
                    q=notification
                else:
                    q['upstream']=notification
            out.append(q)
        except (Block,KeyError,TypeError,ValueError,OSError,subprocess.SubprocessError,sqlite3.Error) as exc:
            code=exc.code if isinstance(exc,Block) else 6
            out.append(dict(id=i,status='blocked',reason=str(exc) if isinstance(exc,Block) else type(exc).__name__,code=code))
            if hasattr(exc,'impact'):
                out[-1]['impact']=exc.impact
        if not check:
            sync_outcome(s,i,out[-1])
    return out

def worker(s,today=None):
    with lock(s,'worker'):
        drain(s)
        now=today or datetime.date.today()
        co.organize(s,now)
        out=batch(s,[r[0] for r in s.sql('select id from instances')],worker=True)
        for key in [now.strftime('week-%G-%V'),now.strftime('month-%Y-%m')]:
            if not s.sql('select 1 from jobs where id=?',key).fetchone():
                if key.startswith('week'):
                    from .report import report
                    result=report(s)
                else:
                    result=co.review_month(s)
                with s.db:
                    s.sql('insert into jobs values(?,?,?)',key,time.time(),pack(result))
        return out

def schedule(home,op='plan',apply=False,digest=''):
    if apply and op=='enable':
        require(not any((Path(home)/k).exists() for k in ('restored','sandbox')),'恢复或模拟库不能启用后台任务')
    name=DATA_DIRECTORY+'-'+sha(str(home))[:12]
    exe=Path(sys.executable).with_name('pythonw.exe')
    args=subprocess.list2cmdline(command_args(home,'worker')[1:])
    plan=dict(name=name,exe=str(exe),args=args,when='每天 19:00 空闲时，当日错过补跑，不并发',action=op)
    seal=sha(plan)
    if op!='plan' and apply:
        require(os.name=='nt' and exe.exists() and digest==seal,'需要 Windows 和当前预览摘要',3)
        env={**os.environ,'SESAS_NAME':name,'SESAS_EXE':str(exe),'SESAS_ARGS':plan['args'],'SESAS_ACTION':op}
        script="""
$ErrorActionPreference='Stop'
$t=Get-ScheduledTask -TaskName $env:SESAS_NAME -TaskPath '\\' -ErrorAction SilentlyContinue
if($t){
 if($t.Description -ne $env:SESAS_NAME -or $t.Actions.Count -ne 1 -or $t.Actions[0].Execute -ne $env:SESAS_EXE -or $t.Actions[0].Arguments -ne $env:SESAS_ARGS){throw 'task changed'}
 if($env:SESAS_ACTION -eq 'disable'){Unregister-ScheduledTask -InputObject $t -Confirm:$false}
}elseif($env:SESAS_ACTION -eq 'enable'){
 $a=New-ScheduledTaskAction -Execute $env:SESAS_EXE -Argument $env:SESAS_ARGS
 $b=New-ScheduledTaskTrigger -Daily -At 19:00
 $c=New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfIdle -MultipleInstances IgnoreNew -DontStopOnIdleEnd
 $d=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
 Register-ScheduledTask -TaskName $env:SESAS_NAME -Description $env:SESAS_NAME -Action $a -Trigger $b -Settings $c -Principal $d
}
"""
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,timeout=30,check=True,capture_output=True)
    return dict(plan,digest=seal)
