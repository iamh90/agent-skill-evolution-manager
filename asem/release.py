"""发布是唯一修改受管目录的入口。每次切换均受磁盘日志及实例锁保护。"""
from .merge import *
from . import experience as xp

@contextlib.contextmanager
def lock(s,i):
    require(re.fullmatch('[0-9a-f]{32}|worker|hook-config',i),'实例号无效',2)
    p=trusted(s.home/'locks'/i)
    p.parent.mkdir(exist_ok=True)
    with p.open('a+b') as f:
        try:
            if os.name=='nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise Block('已有任务在运行',3)
        yield

def instance(s,i):
    row=s.one('select * from instances where id=?',i)
    row['info']=json.loads(row['info'])
    return row

def release(s,i,r=None):
    r=r or instance(s,i)['active']
    return json.loads(s.one('select data from releases where id=? and i=?',r,i)['data'])

def writable(s,path):
    p=trusted(path)
    require(str(p)==str(path) and not protected(p) and p not in s.home.parents and s.home not in p.parents and p!=s.home,'目标受保护或与数据库重叠')
    volume=next(parent for parent in (s.home,*s.home.parents) if parent.exists())
    require(p.parent.stat().st_dev==volume.stat().st_dev,'数据区与目标须在同卷')
    require(not (s.home/'restored').exists(),'恢复库须先重新核对并绑定目录')
    require(not (s.home/'sandbox').exists() or p.is_relative_to(s.home.parent/'skills'),'隔离环境禁止真实接管')
    return p

def adopt(s,path,src='',ref='',project='',sub='',network=False,apply=False,confirm='',owner='direct'):
    path=trusted(path)
    writable(s,path)
    if project and Path(project).is_absolute():
        project=str(trusted(project))
        require(path.is_relative_to(project),'项目专用安装须位于项目目录内，不能使用共用副本')
    require(owner=='direct','外部更新器管理，仅可观察')
    local=read_tree(path)
    require('SKILL.md' in local,'入口缺失')
    name=metadata(local['SKILL.md'][0])['name']
    require(name.casefold() not in MANAGER_IDS,'管理器不能接管自身')
    require(not has_marker(local['SKILL.md'][0]),'目录已有其他管理器标记，请使用原库核对')
    checked_access(path)
    require(not confidential(local),'疑似凭据，不能保存')
    require(not any(path.is_relative_to(p) or p.is_relative_to(path) for p in (Path(row[0])
                    for row in s.sql('select path from instances'))),'同一目录或子目录已接管')
    if src and not src.startswith('https://'):
        src=str(trusted(src))
    info=dict(source=src,sub=sub,project=project,network=network,name=name,owner=owner)
    base={}
    if src.startswith('https://'):
        require(re.fullmatch(r'https://github\.com/[\w.-]+/[\w.-]+',src),'仅接受不含凭据的 GitHub 来源')
    require(not ref or src,'提供提交时需要指定来源',2)
    if src and ref:
        _,base=upstream(info,ref)
        require(metadata(base['SKILL.md'][0])['name']==name,'来源名称与本地名称不符，不能绑定')
        require(not any(SECRET.search(raw.decode(errors='ignore')) for raw,_ in base.values()),'原始提交包含敏感字段')
    else:
        ref=''
    baseline=index(base)
    latest=index(local)
    diff=[k for k in sorted(baseline.keys()|latest.keys()) if baseline.get(k)!=latest.get(k)]
    digest=sha([str(s.home),str(path),info,baseline,latest,ref])
    result=dict(name=name,digest=digest,changes=diff,source=src,baseline=ref or '未知，禁止升级',status='preview')
    if not apply:
        return result
    require(confirm==digest,'须确认本次预览摘要',3)
    info['source_id']=sha([src,sub]) if src else uid()
    info['skill_id']=uuid.uuid5(uuid.NAMESPACE_URL,info['source_id']).hex
    i=uuid.uuid5(uuid.NAMESPACE_URL,pack([info['skill_id'],'codex',project,os.path.normcase(str(path))])).hex
    rid=uid()
    data=dict(B=save(s,base),L=save(s,local),D=latest,R=[],commit=ref,covered=[])
    with s.db:
        s.sql('insert into instances values(?,?,?,?,?,?)',i,str(path),pack(info),rid,'observe','notify' if ref else 'off')
        s.sql('insert into releases values(?,?,?,?)',rid,i,None,pack(data))
        s.log(i,'adopt',rid)
    return dict(result,id=i,release=rid,status='active')

def current(s,row):
    return release(s,row['id'],row['active'])

def check_live(s,row,*,record=True):
    path=writable(s,row['path'])
    tree=read_tree(path)
    if index(tree)!=current(s,row)['D']:
        require(record and not s.readonly and not s.db.in_transaction,'发现外部修改，未覆盖现场')
        note_drift(s,row,tree)
        raise Block('发现外部修改，已保留现场，需审阅差异')

    require(all(mode & stat.S_IWUSR for _,mode in tree.values()) and path.stat().st_mode & stat.S_IWUSR,'只读目标')
    return tree

def target_rules(s,i):
    # Filter by the quoted ID in SQLite before parsing. Verify target membership
    # in Python as well, since any ID in evidence or an origin can match.
    return s.sql('select * from rules where instr(data,?)>0 order by id',pack(i))

DEFAULTS=dict(corrections=3,successes=3,failures=2,recoveries=1,review_days=90,min_holdout=5)

def validate_thresholds(data):
    require(type(data) is dict and set(data)==set(DEFAULTS),'学习门槛字段不完整',2)
    for k,v in data.items():
        minimum=5 if k=='min_holdout' else 1
        maximum=3650 if k=='review_days' else 1000
        require(type(v) is int and minimum<=v<=maximum,
                f'参数 --{k.replace("_","-")} 须在 {minimum} 到 {maximum} 之间',2)
    return data

def thresholds(s,i):
    row=s.sql('select data from jobs where id=?','thresholds:'+i).fetchone()
    return validate_thresholds(json.loads(row[0])) if row else DEFAULTS.copy()

def policy_key(s,row):
    return sha(['engine-6',MANAGER_ID,row,thresholds(s,row['id']),s.sql("select count(*) from audit where i=? and action in ('drift','rebind','policy','thresholds','bind_source','upstream_changed','case_retire','case_restore','pause','resume')",row['id']).fetchone()[0],xp.stamp(s,row['id']),[list(x) for x in s.sql('select * from cases where i=? order by id',row['id'])],
                [list(x) for x in target_rules(s,row['id']) if row['id'] in json.loads(x['data'])['targets']]])

def observed_source(s,i,parent,commit):
    """A new fetched author revision invalidates older upgrade approvals, even on merge failure."""
    if not s.sql("select 1 from proposals where i=? and state in ('awaiting_review','approved') limit 1",i).fetchone():
        return
    with s.db:
        changed=s.sql("""update proposals set state='stale' where i=? and state in ('awaiting_review','approved')
                       and json_extract(data,'$.new.commit') not in (?,?)""",i,parent,commit)
        if changed.rowcount:
            s.log(i,'upstream_changed',commit)

def applicable(rules,i):
    return [r for r in rules if i in r['targets']]

def stage(s,i,rules=None,update=True,cache=None):
    with lock(s,i):
        return _stage(s,i,rules,update,cache)

def _stage(s,i,rules,update,cache):
    row=instance(s,i)
    old=current(s,row)
    live=check_live(s,row)
    ref=old['commit']
    job=s.sql('select data from jobs where id=?','rebuild:'+i).fetchone()
    previous=old
    if job:
        pending=json.loads(job[0])
        require(pending['snapshot']==row['active'],'重建所依据的现场已变化')
        previous=release(s,i,pending['previous'])
        rules=previous['R']
        update=False
    base=load(s,previous['B'])
    if update:
        require(ref and row['updating']!='off','无已核验基准或升级关闭',3)
        ref,u=batch_upstream(row['info'],ref,cache)
        # A commit elsewhere in this repository is not a revision of this skill.
        # Keep the verified base for local rules. A reverted upgrade must still expire.
        if u==base:
            ref=old['commit']
        observed_source(s,i,old['commit'],ref)
    else:
        u=base if previous['B']==old['B'] else load(s,old['B'])
    require(not confidential(u),'上游包含敏感字段')
    local=base if previous['B']==previous['L'] else load(s,previous['L'])
    merged,risks=combine(base,local,u)
    if job:
        risks.append('重装恢复，须人工核对个人正文、资源和规则')
    if rules is None:
        rules=old['R']
    rules=xp.valid(s,i,rules)
    xp.check_body(s,i,merged)
    require(applicable(rules,i)==rules,'规则作用域越界')
    if xp.stale_sources(s,i):
        risks.append('权威引用已变化，需核对')
    if rules!=old['R']:
        require(row['learn'] in ('review','auto') or all(r in previous['R'] for r in rules),'未开启规则审阅',3)
        from . import coordination as co
        for rule in rules:
            if rule not in old['R'] and rule not in previous['R']:
                require(rule.get('scope')!='turn' and co.intent(rule['text'])[0]=='ordinary','临时或意图不明确，拒绝发布',3)
                if 'grant' in rule:
                    require(rule['grant']==co.fence(s,rule['targets']),'学习授权已变化，拒绝沿用候选',3)
            require(not xp.MANDATE.search(rule['text']),'强制规范、审批及权限不能经学习改写')
        if any(RISK.search(r['text']) or len(r['targets'])>1 or r.get('scope') in ('category','global','project')
               for r in rules if r not in old['R']):
            risks.append('规则需审阅')
    try:
        out,covered=render(merged,rules)
    except Block as exc:
        if hasattr(exc,'field'):
            from .evaluate import explain_conflict
            exc.impact=explain_conflict(s,i,merged,rules,exc.field)
        raise
    if (not job and ref==old['commit'] and base==u and merged==local and same_output(live,out) and
            rules==old['R'] and covered==old['covered']):
        # B and L have already been read and verified. Also verify D if distinct.
        if old['D'] not in (old['B'],old['L']):
            load(s,old['D'])
        return dict(status='no_change',id=i)
    data=dict(B=save(s,u),L=save(s,merged),D=save(s,out),R=rules,commit=ref,covered=covered)
    if s.sql("select 1 from audit where i=? and action='rolled_back' and detail=?",i,sha(data)).fetchone():
        risks.append('曾经回滚')
    change=s.sql("""select action from audit where i=? and action in
                 ('pause','resume','case_retire','case_restore','deploy') order by rowid desc limit 1""",i).fetchone()
    if change and change[0]!='deploy':
        risks.append('已调整绑定或测试范围，须人工审阅')
    obj=dict(i=i,parent=row['active'],policy=policy_key(s,row),new=data,risks=risks,
             assessment=6,access=sha(checked_access(Path(row['path']))))
    seal=sha(obj)
    p=seal[:32]
    with s.db:
        s.sql("insert or ignore into proposals values(?,?,'awaiting_review',?,?)",p,i,pack(obj),seal)
    return dict(id=i,proposal=p,digest=seal,status=s.one('select state from proposals where id=?',p)['state'],risks=risks)

def proposal(s,p,states=('awaiting_review','approved'),*,inspect=False):
    rec=s.one('select * from proposals where id=?',p)
    obj=json.loads(rec['data'])
    row=instance(s,rec['i'])
    require(obj.get('assessment')==6,'旧候选缺少成本对照，重新同步后审阅',3)
    require(rec['state'] in states and obj['i']==rec['i'] and sha(obj)==rec['seal']
            and obj['parent']==row['active'] and policy_key(s,row)==obj['policy'],'审批或候选已失效')
    check_live(s,row,record=not inspect)
    require(sha(checked_access(Path(row['path'])))==obj.get('access'),'访问权限发生变化，须重新审阅')
    require(not xp.stale_sources(s,row['id']),'权威引用已变化，先核实来源再批准或发布',3)
    new=obj['new']
    out,_=render(load(s,new['L']),new['R'])
    require(index(out)==new['D'],'候选已变化')
    require(new['R']==xp.valid(s,row['id'],new['R']),'规则已失效')
    load(s,new['D'])
    load(s,new['B'])
    return obj

def diff(s,p):
    obj=proposal(s,p)
    prior=release(s,obj['i'])
    a=load(s,prior['D'])
    b=load(s,obj['new']['D'])
    out,manifests=tree_diff(a,b)
    return dict(digest=sha(obj),changes=out,files=manifests,risks=obj['risks'],instance=obj['i'],
                rollback=obj['parent'],source_commit=obj['new']['commit'],
                rules=[r['id'] for r in obj['new']['R']],covered=obj['new']['covered'])

def tree_diff(a,b):
    out={}
    manifests={}
    def describe(item):
        if item is None:
            return None
        data,mode=item
        return dict(size=len(data),sha256=sha(data),mode=oct(mode),bom=data.startswith(b'\xef\xbb\xbf'),
                    crlf=data.count(b'\r\n'),lf=data.count(b'\n')-data.count(b'\r\n'))
    for name in sorted(a.keys()|b.keys()):
        if a.get(name)==b.get(name):
            continue
        original,current=a.get(name),b.get(name)
        manifests[name]=dict(before=describe(original),after=describe(current))
        if name.endswith('/'):
            out[name]='空目录新增或属性变化' if current else '空目录移除'
            continue
        try:
            lines=[t.get(name,(b'',))[0].decode('utf8').splitlines(keepends=True) for t in (a,b)]
            require(not any(re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',x) for v in lines for x in v),'非文本')
            patch=''.join(difflib.unified_diff(*lines,fromfile='原版/'+name,tofile='候选/'+name))
            out[name]=patch or '空文件或文件属性变化，详见摘要'
        except (UnicodeError,Block):
            out[name]='二进制文件，详见前后字节数与 SHA-256 摘要'
    return out,manifests

def approve(s,p,digest,*,review_digest='',repeat=None):
    obj=proposal(s,p,('awaiting_review',))
    require(sha(obj)==digest,'批准摘要不匹配')
    from .evaluate import evaluate,check_cost,stable_test,meter_stamp
    test=evaluate(s,p,save_run=False)
    check_cost(test['comparison'],review_digest)
    require(test['passed'],'旧用例退化或新规则未通过',5)
    if repeat is not None:
        require(not test['reasons'] and stable_test(test)==stable_test(repeat),'复测不一致',5)
    with s.db:
        s.sql('begin immediate')
        require(proposal(s,p,('awaiting_review',))==obj,'验证时发生变更')
        require(test['meter_stamp']==meter_stamp(s,obj['i'],test['comparison']['ticket']),
                '成本依据有变化，需重新评测',3)
        run=uid()
        s.sql('insert into runs values(?,?,?)',run,obj['i'],pack(test))
        s.sql('insert or replace into jobs values(?,?,?)','approval:'+p,time.time(),pack(dict(run=run,test_digest=sha(test))))
        require(s.sql("update proposals set state='approved' where id=? and state='awaiting_review'",p).rowcount==1,'候选不再有效')
        s.log(obj['i'],'approved',digest)
    return test

def release_history(s,i):
    from .evaluate import followup_for
    instance(s,i)
    trail={}
    for row in s.sql("select action,stamp,detail from audit where i=? and action in ('publication','adopt','bind_source','drift_import','deploy','rollback','filtered_restore') order by rowid",i):
        if row['action']=='publication':
            data=json.loads(row['detail'])
            trail.setdefault(data['release'],{}).update(data)
        else:
            trail.setdefault(row['detail'],{}).update(action=row['action'],time=row['stamp'])
    items=[]
    for r in s.sql('select * from releases where i=? order by rowid desc',i):
        data=json.loads(r['data'])
        item=dict(release=r['id'],parent=r['parent'],commit=data['commit'],rules=[x['id'] for x in data['R']],
                  digest=sha(data),transaction=None,proposal=None,test_digest=None,restored_from=None)
        item.update(trail.get(r['id'],{}))
        if item.get('run'):
            raw=s.sql('select data from runs where id=? and i=?',item['run'],i).fetchone()
            if raw:
                report=json.loads(raw[0])
                if sha(report)==item['test_digest']:
                    item['comparison']=report.get('comparison')
        item['followup']=followup_for(s,i,r['id'])
        items.append(item)
    return items

def approval_evidence(s,i,p):
    rec=s.one('select data from jobs where id=?','approval:'+p)
    proof=json.loads(rec['data'])
    run=s.one('select data from runs where i=? and id=?',i,proof['run'])
    report=json.loads(run['data'])
    from .evaluate import RUNNER,meter_stamp
    require(report.get('passed') and report['proposal']==p and report['runner']==RUNNER
            and report['digest']==s.one('select seal from proposals where id=?',p)['seal']
            and sha(report)==proof['test_digest'] and 'comparison' in report
            and report.get('meter_stamp')==meter_stamp(s,i,report['comparison']['ticket']),
            '审批的验证记录不完整，需重新验证',5)
    return proof

def journal_records(s,log):
    require(log.parent==s.home/'journal' and not linked(log) and trusted(log)==log
            and re.fullmatch(r'[a-f0-9]{32}\.json',log.name),'事务日志路径异常',6)
    try:
        records=json.loads(log.read_bytes())
        require(isinstance(records,list) and records,'事务日志损坏',6)
        for rec in records:
            require(all(re.fullmatch('[a-f0-9]{32}',rec[k]) for k in ('i','parent','rid'))
                    and isinstance(rec['new'],dict),'事务日志记录异常',6)
        require(all(len({r[k] for r in records})==len(records) for k in ('i','rid')),'重复事务记录',6)
    except (ValueError,TypeError,KeyError):
        raise Block('事务日志无法识别，未改工作目录',6)
    return records

def note_drift(s,row,tree):
    """Always invalidate stale approvals, even if snapshotting is unsafe."""
    tag='敏感内容未复制'
    if not confidential(tree):
        tag=pack(save(s,tree))
    with s.db:
        last=s.sql("select detail from audit where i=? and action='drift' order by rowid desc limit 1",row['id']).fetchone()
        changed=s.sql("update proposals set state='stale' where i=? and state in ('approved','awaiting_review')",row['id']).rowcount
        if changed or not last or last[0]!=tag:
            s.log(row['id'],'drift',tag)

def recover_one(s,rec):
    row=instance(s,rec['i'])
    path=writable(s,row['path'])
    folder=s.home/'staging'/rec['rid']
    require(trusted(folder)==folder and row['active'] in (rec['parent'],rec['rid']),'事务状态不明')
    committed=row['active']==rec['rid']
    current_tree=release(s,row['id'])['D']
    original=release(s,row['id'],rec['parent'])['D']
    require(not committed or current_tree==rec['new'],'事务与版本不一致')
    backup=folder/'old'
    live=read_tree(path) if path.exists() else None
    returned_original=False
    if live is not None and index(live)!=current_tree:
        if committed or index(live)!=rec['new']:
            note_drift(s,row,live)
            raise Block('现场已被外部修改，保留检查点和原件')
        require(not (folder/'aborted').exists(),'中止副本已存在，待核对')
        path.rename(folder/'aborted')
        live=None
    if live is None:
        if not committed and backup.exists():
            # Restore the directory itself, including a late edit through an open handle.
            require(not linked(backup) and not path.exists(),'原件或恢复目标已变化')
            backup.rename(path)
            returned_original=True
        else:
            folder.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                dst=Path(tmp)/'checked'
                materialize(load(s,current_tree),dst)
                require(index(read_tree(dst))==current_tree and not path.exists(),'重建时现场已变化')
                dst.rename(path)
    final=read_tree(path)
    changed=index(final)!=current_tree
    if changed:
        note_drift(s,row,final)
        require(returned_original,'恢复后目录仍有未知变动')
    retained=False
    if folder.exists():
        for child in list(folder.iterdir()):
            expected=original if child.name=='old' else rec['new']
            if (child.name not in ('new','aborted','old','recover') or linked(child)
                    or not child.is_dir() or index(read_tree(child))!=expected):
                retained=True
                break
        if retained:
            # Never delete a partial write or an unknown external edit.
            keep=s.home/'retained'/rec['rid']
            require(trusted(keep)==keep and not keep.exists(),'保留区路径冲突')
            keep.parent.mkdir(exist_ok=True)
            folder.rename(keep)
            with s.db:
                s.log(row['id'],'retained',rec['rid'])
    return changed or retained

def restore_journal(s,log):
    records=journal_records(s,log)
    pending=[]
    details=[]
    finished=[]
    for rec in records:
        try:
            if recover_one(s,rec):
                details.append(rec['i']+' 已保留额外改动或未完成副本')
            finished.append(rec)
        except (Block,OSError,sqlite3.Error,ValueError,KeyError) as exc:
            pending.append(rec)
            details.append(rec['i']+' '+(str(exc) if isinstance(exc,Block) else type(exc).__name__))
    if pending:
        if finished:
            atomic(log,pack(pending).encode())
    else:
        log.unlink()
    for rec in finished:
        folder=s.home/'staging'/rec['rid']
        if folder.exists() and trusted(folder).parent==s.home/'staging':
            shutil.rmtree(folder,ignore_errors=True)
    require(not details,'；'.join(details))

def recover(s,targets=None,strict=True):
    blocked={}
    for log in (s.home/'journal').glob('*.json'):
        try:
            ids={r['i'] for r in journal_records(s,log)}
            if targets is not None and not ids.intersection(targets):
                continue
            with contextlib.ExitStack() as stack:
                for i in sorted(ids):
                    stack.enter_context(lock(s,i))
                if log.exists():
                    try:
                        restore_journal(s,log)
                    except Block as error:
                        remaining={r['i'] for r in journal_records(s,log)} if log.exists() else ids
                        blocked.update({i:str(error) for i in remaining})
        except FileNotFoundError:
            if log.exists():
                raise
        except Block as error:
            if error.code==6:
                raise
            blocked.update({i:str(error) for i in ids})
    if targets is not None:
        blocked={i:error for i,error in blocked.items() if i in targets}
    if strict and blocked:
        raise Block(next(iter(blocked.values())))
    return dict(status='blocked',blocked=blocked,code=4) if blocked else dict(status='recovered')

def safe_release(s,i,r,*,persist=False):
    data=release(s,i,r)
    rules=xp.valid(s,i,data['R'])
    local=load(s,data['L'])
    xp.check_body(s,i,local)
    if rules!=data['R']:
        out,covered=render(local,rules)
        data=dict(data,R=rules,D=save(s,out) if persist else index(out),covered=covered)
    return data

def publish(s,proposals=(),rollback=None,inject=lambda step:None):
    proposals=list(proposals)
    targets={s.one('select i from proposals where id=?',p)['i'] for p in proposals}
    recover(s,targets.union(rollback or {}))
    group={}
    for p in proposals:
        obj=proposal(s,p,('approved',))
        require(obj['i'] not in group,'重复实例')
        approval_evidence(s,obj['i'],p)
        group[obj['i']]=(p,obj['new'])
    for i,r in (rollback or {}).items():
        require(i not in group,'同一实例不能同时回滚和发布')
        group[i]=(None,safe_release(s,i,r,persist=True))
    require(group,'未指定目标',2)
    with contextlib.ExitStack() as stack:
        records=[]
        for i in sorted(group):
            stack.enter_context(lock(s,i))
            row=instance(s,i)
            check_live(s,row)
            p,new=group[i]
            for k in ('B','L','D'):
                load(s,new[k])
            records.append(dict(i=i,rid=uid(),parent=row['active'],new=new['D']))
        trusted(s.home/'staging')
        log=trusted(s.home/'journal'/(uid()+'.json'))
        atomic(log,pack(records).encode())
        try:
            for rec in records:
                folder=s.home/'staging'/rec['rid']
                materialize(load(s,rec['new']),folder/'new')
                inject('prepared')
            with s.db:
                s.sql('begin immediate')
                for rec in records:
                    i,rid=rec['i'],rec['rid']
                    p,new=group[i]
                    row=instance(s,i)
                    require(row['active']==rec['parent'],'并发版本改变')
                    if p:
                        require(proposal(s,p,('approved',))['new']==new,'批准已失效')
                    else:
                        require(new==safe_release(s,i,rollback[i]),'失效清单已变化，须重新预览')
                        check_live(s,row)
                    path=Path(row['path'])
                    folder=s.home/'staging'/rid
                    before,after=compatible_access(path,folder/'new')
                    path.rename(folder/'old')
                    inject('renamed')
                    require(checked_access(folder/'old')==before,'切换期间原权限变化')
                    require(index(read_tree(folder/'old'))==current(s,row)['D'],'切换期间被修改')
                    (folder/'new').rename(path)
                    inject('switched')
                    require(index(read_tree(path))==new['D'],'回读不一致',6)
                    require(checked_access(path)==after,'回读访问权限不一致',6)
                    s.sql('insert into releases values(?,?,?,?)',rid,i,row['active'],pack(new))
                    evidence=dict(transaction=log.stem,release=rid,proposal=p)
                    if p:
                        evidence.update(approval_evidence(s,i,p))
                        s.sql("update proposals set state='active' where id=?",p)
                    else:
                        prior=current(s,row)
                        s.log(i,'rolled_back',sha(prior))
                        evidence['restored_from']=rollback[i]
                        restored={r['id'] for r in new['R']}
                        for rule in prior['R']:
                            if rule['id'] not in restored and s.sql("select 1 from rules where id=? and state='selected'",rule['id']).fetchone():
                                xp.set_hold(s,i,rule['id'],'pause','实例已回滚')
                    s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)
                    s.sql('delete from jobs where id=?','rebuild:'+i)
                    s.log(i,'publication',pack(evidence))
                    s.sql('update instances set active=? where id=?',rid,i)
                    s.log(i,'deploy' if p else 'rollback',rid)
                for p,new in group.values():
                    if p:
                        for rule in new['R']:
                            s.sql("update rules set state='selected' where id=? and state='proposed'",rule['id'])
                inject('commit')
        except Exception:
            restore_journal(s,log)
            raise
        restore_journal(s,log)
    return dict(status='active',releases={r['i']:r['rid'] for r in records})
