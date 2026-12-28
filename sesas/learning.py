from .release import *
from . import coordination as co

LEARN=('off','observe','suggest','review','auto')
ACTIVE=('suggest','review','auto')
UPDATE=('off','notify','review','auto')
SCOPES=('project_skill','project','skill','category','global')
SENSITIVE=re.compile(r'(?i)客户|姓名|账号|身份证|护照|联系|住址|银行卡|邮箱|client[:=]|customer|[\w.-]+@[\w.-]+|\d{7}|[a-z]:[\\/]|/home/|/users/|<[^>]*>|bearer |cookie|验证码|地址|电话|私钥|secret')

def safe_text(text):
    require(isinstance(text,str) and 0<len(text.strip())<=350 and text.isprintable() and not SECRET.search(text)
            and not SENSITIVE.search(text),'可能包含敏感内容或多行输入，请先提炼为匿名规则',3)
    return text.strip()

def group_key(name):
    require(isinstance(name,str) and re.fullmatch(r'[\w-][\w .-]{0,47}',name) and name==safe_text(name),
            '使用 1 至 48 字的匿名分组名，以汉字、字母、数字或短线开头',2)
    return 'group:'+sha(name)

def groups(s,name=None):
    rows=s.sql("select id,data from jobs where id like 'group:%' order by id") if name is None else \
         s.sql('select id,data from jobs where id=?',group_key(name))
    result=[]
    for key,value in rows:
        data=json.loads(value)
        require(type(data) is dict and set(data)=={'name','members'} and group_key(data['name'])==key,
                '分组记录损坏')
        members=data['members']
        require(type(members) is list and members and all(isinstance(j,str) and re.fullmatch('[0-9a-f]{32}',j) for j in members)
                and sorted(set(members))==members,'分组成员异常')
        for j in members:
            instance(s,j)
        result.append(data)
    return sorted(result,key=lambda x:x['name'])

def group_ids(s,name):
    data=groups(s,name)
    require(data,'未找到指定分组',2)
    return data[0]['members']

def change_group(s,op,name,members=None,apply=False,digest=''):
    require(op in ('save','remove') and bool(members)==(op=='save'),'保存分组须指定成员，移除分组不能同时指定成员',2)
    key=group_key(name)
    with s.db:
        if apply:
            s.sql('begin immediate')
        data=groups(s,name)
        before=data[0]['members'] if data else []
        after=sorted(set(members or []))
        require(op=='save' or before,'未找到指定分组',2)
        target=[dict(id=j,name=instance(s,j)['info']['name']) for j in sorted(set(before+after))]
        seal=sha([str(s.home),key,op,before,after,target])
        if apply:
            require(seal==digest,'分组或成员发生变化，请核对当前预览摘要',3)
            if before!=after:
                if after:
                    s.sql('insert or replace into jobs values(?,?,?)',key,time.time(),pack(dict(name=name,members=after)))
                else:
                    s.sql('delete from jobs where id=?',key)
                s.log(None,'group_'+op,seal)
        return dict(group=name,before=before,after=after,targets=target,digest=seal,applied=apply,
                    notice='分组只用于选择实例，不改学习或升级权限，也不共享经验')

def group_policy(s,name,learn=None,update=None,apply=False,digest='',settings=None):
    # Validate a fixed membership and the exact before/after list in one transaction.
    with s.db:
        if apply:
            s.sql('begin immediate')
        ids=group_ids(s,name)
        plan=policy(s,ids,learn,update,settings=settings)
        states=[(j,instance(s,j)['active'],instance(s,j)['path'],
                 bool(s.sql('select 1 from jobs where id=?','detach:'+j).fetchone())) for j in ids]
        seal=sha([str(s.home),name,plan,states])
        if apply:
            require((learn or update or settings) and digest==seal,'按当前分组清单和策略确认预览摘要',3)
            policy(s,ids,learn,update,True,settings=settings)
        return dict(group=name,changes=plan,digest=seal,applied=apply)

def policy(s,ids,learn=None,update=None,apply=False,*,settings=None):
    require((learn is None or learn in LEARN) and (update is None or update in UPDATE),'未知策略',2)
    out=[]
    with (contextlib.nullcontext() if s.db.in_transaction else s.db):
        if apply and not s.db.in_transaction:
            s.sql('begin immediate')
        for i in sorted(set(ids)):
            row=instance(s,i)
            new=[learn or row['learn'],update or row['updating']]
            require(new[1]=='off' or current(s,row)['commit'],'须先核对来源',3)
            before=thresholds(s,i)
            after=validate_thresholds({**before,**(settings or {})})
            out.append(dict(id=i,name=row['info']['name'],before=[row['learn'],row['updating']],after=new,
                            old_thresholds=before,thresholds=after))
            if apply and before!=after:
                if after==DEFAULTS:
                    s.sql('delete from jobs where id=?','thresholds:'+i)
                else:
                    s.sql('insert or replace into jobs values(?,?,?)','thresholds:'+i,time.time(),pack(after))
                s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)
                s.log(i,'thresholds',pack([before,after]))
            if apply and (new!=[row['learn'],row['updating']] or s.sql('select 1 from jobs where id=?','detach:'+i).fetchone()):
                s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)
                if row['learn'] in ACTIVE and new[0] not in ACTIVE:
                    co.pause_source(s,i)
                s.sql('update instances set learn=?,updating=? where id=?',*new,i)
                if new!=['off','off']:
                    s.sql('delete from jobs where id=?','detach:'+i)
                s.sql('delete from jobs where id=?','sync-result:'+i)
                s.log(i,'policy',pack(new))
    return out

def feedback(s,i,task,kind,text,scope='skill',targets=None,*,origin=None,cause=None,stage=None,channel='manual',at_release=None,delayed=False,remember=False,context=None,root=None):
    require(kind in ('correction','failure','recovered','success','temporary','environment','unknown','use','end'),'信号不支持',2)
    for token in (task,origin):
        require(token is None or type(token) is int or (isinstance(token,str) and token.strip()
                and token.isprintable() and len(token)<=512),'任务、同源编号须为简短标识',2)
    require(channel in ('manual','hook'),'未知的反馈渠道',2)
    require(type(remember) is bool,'是否明确记录必须是布尔值',2)
    require(root is None or (channel=='hook' and isinstance(root,str) and re.fullmatch('[a-f0-9]{64}',root)),'根任务编号无效',2)
    if origin is not None:
        task=origin
    require(cause is None or cause in xp.ROUTE,'归因无效',2)
    require(stage is None or stage in xp.STAGES,'阶段无效',2)
    if cause and cause!='缺失':
        return dict(status='不增规则',next=[xp.ROUTE[cause]])
    if stage and stage not in ('验证有效','用户认可'):
        return dict(status='待确认',stage=stage)
    if not i:
        kind,text='unknown','待认领'
    elif instance(s,i)['learn']=='off':
        return {'status':'off'}
    text=safe_text(text)
    action,text=co.intent(text,remember)
    if kind=='temporary' or scope=='turn' or action=='temporary':
        return {'status':'temporary','effect':text}
    if action=='execution':
        return dict(status='不增规则',next=[xp.ROUTE['未执行']])
    if action=='unknown':
        return dict(status='待确认',reason='试用、情绪或意图不明确，不推广')
    remember=action=='remember' and kind=='correction'
    require(scope in SCOPES or (scope=='domain' and context),'作用域不支持',2)
    match=co.share_key(s,i,context,scope,text) if context else None
    if re.search(r'503|网络中断|超时|缺凭据',text) and kind!='recovered':
        kind='environment'
    ids=sorted(set(targets or ([i] if i else [])))
    if i:
        row=instance(s,i)
        require(i in ids,'目标列表不包含当前实例')
        if scope in ('project','project_skill'):
            project=row['info']['project']
            require(project and all(instance(s,j)['info']['project']==project for j in ids),'项目不同或共用安装，不能写入项目规则')
        if scope in ('skill','project_skill'):
            require(ids==[i],'单项规则禁止跨实例')
        if len(ids)>1:
            require(not (co.PRIVATE.search(text) or '代码' in text),'跨实例规则含私有上下文')
            for j in ids:
                require(instance(s,j)['learn'] in ACTIVE,'含关闭学习或仅观察的目标')
        if row['learn']=='observe' and kind not in ('use','environment','end','unknown'):
            kind,text='observation','仅观察'
        elif kind in ('use','environment','end','unknown'):
            text={'use':'显式调用线索，效果未确认','environment':'环境故障','end':'轮次结束','unknown':'待认领'}[kind]
    if kind in ('correction','success','recovered','failure'):
        require(not xp.MANDATE.search(text),'授权、安全、审批和全局规则不接受自动学习',3)
        if any(xp.covered(s,j,text) for j in ids):
            return dict(status='已有依据或已停用，不新增')
    content=dict(text=text,scope=scope,targets=ids)
    if match:
        content['match']=match
    # Formatting changes in a single task must not reopen a rejected proposal.
    payload=pack(dict(content,text=xp.evidence_key(text))) if kind=='correction' else pack(content)
    event=sha([i,task,kind,payload]+(['remember'] if remember else []))
    with s.db:
        if not s.db.in_transaction:
            s.sql('begin immediate')
        if kind in ('correction','success','recovered','failure'):
            if any(instance(s,j)['learn'] not in ACTIVE or xp.covered(s,j,text) for j in ids):
                return dict(status='已有依据、已停用或已关闭，不新增')
        live=instance(s,i)['active'] if i else None
        if channel=='manual':
            at_release=live
        if at_release:
            require(i and s.sql('select 1 from releases where i=? and id=?',i,at_release).fetchone(),
                    '反馈版本与实例不匹配')
        confidence=('待认领' if not i else '用户明示' if kind=='correction' else '仅线索')
        attribution=dict(channel=channel,release=at_release,confidence=confidence,late=bool(i and live!=at_release),
                         cause=cause,stage=stage,delayed=delayed)
        if i and kind in ('correction','failure','recovered','success'):
            attribution.update(root=root or sha(task),remember=remember,grant=co.share_fence(s,i) if match else co.fence(s,ids),bucket=bucket(content))
            if match:
                require(co.shared_match(s,i,match),'共享授权已变化',3)
            if not remember and kind=='correction' and not stage:
                attribution['confidence']='未确认的纠正'
        if stage in ('用户认可','验证有效') and kind=='correction' and not remember:
            prior=s.sql('select text from events where id=?',event).fetchone()
            if prior and not json.loads(prior[0]).get('attribution',{}).get('stage'):
                event=sha([event,'confirmed'])
        stored=pack(dict(content,attribution=attribution))
        cur=s.sql('insert or ignore into events values(?,?,?,?,?,?)',event,i,sha(task),kind,stored,time.time())
        if cur.rowcount and attribution.get('bucket'):
            co.put(s,'dirty:'+attribution['bucket'],event)
    return dict(status='recorded' if cur.rowcount else 'duplicate',event=event,remember=remember)

def bucket(data):
    if data.get('match'):
        return sha([data['match'],xp.evidence_key(data['text'])])[:32]
    return sha([min(data['targets']),xp.evidence_key(data['text']),data['scope'],data['targets']])[:24]

def learn(s,only=None):
    groups={}
    shared={}
    params=[]
    where=''
    if only is not None:
        if not only:
            return []
        if len(only)<400:
            where=" and json_extract(e.text,'$.attribution.bucket') in ("+','.join('?' for _ in only)+')'
            params=list(only)
    barriers={}
    for row in s.sql("""select e.*,i.active from events e join instances i on e.i=i.id
                        where i.learn in ('suggest','review','auto') and kind in ('correction','failure','success','recovered')"""
                        +where+' order by e.stamp,e.rowid',*params):
        parsed=json.loads(row['text'])
        proof=parsed.pop('attribution',{})
        key=proof.get('bucket')
        if not key or (only is not None and key not in only) or bucket(parsed)!=key:
            continue
        if co.intent(parsed['text'])[0]!='ordinary' or xp.MANDATE.search(parsed['text']):
            continue
        ids=tuple(parsed['targets'])
        if ids not in barriers:
            barriers[ids]=co.fence(s,ids)
        grant=co.share_fence(s,row['i']) if parsed.get('match') else barriers[ids]
        if proof.get('grant')!=grant:
            continue
        fresh=not proof.get('late') and not proof.get('delayed') and proof.get('release')==row['active']
        explicit=proof.get('remember') is True
        accepted=proof.get('stage') in ('用户认可','验证有效')
        task=proof.get('root') or row['task']
        if parsed.get('match'):
            match=parsed['match']
            if (row['kind']!='correction' or not fresh or not (explicit or accepted) or
                    not co.shared_match(s,row['i'],match) or xp.covered(s,row['i'],parsed['text'])):
                continue
            g=shared.setdefault(key,dict(match=match,text=parsed['text'],explicit=False,evidence={}))
            g['explicit'] |= explicit
            remembered=g.setdefault('remembered',set())
            if task not in g['evidence'] or (explicit and task not in remembered):
                g['evidence'][task]=(row['i'],row['id'])
            if explicit:
                remembered.add(task)
            continue
        if row['kind']=='correction' and not (explicit or accepted):
            continue
        origin=min(ids)
        group=groups.setdefault(key,dict(origin=origin,data=parsed,signals={},explicit=False,approved=set(),sources=set()))
        group['signals'].setdefault(row['kind'],{}).setdefault(task,row['id'])
        if row['kind']=='correction':
            remembered=group.setdefault('remembered',set())
            if task not in group['approved'] or (explicit and task not in remembered):
                group['approved'].add(task)
                group['signals'][row['kind']][task]=row['id']
                if fresh:
                    group.setdefault('timely',set()).add(task)
                group['sources'].add(instance(s,row['i'])['info']['name'].casefold())
            if explicit:
                remembered.add(task)
                group['explicit']=True
    limits={}
    results=[]
    with s.db:
        results.extend(co.consolidate(s,shared))
        for key,group in groups.items():
            i,rule,g=group['origin'],group['data'],group['signals']
            wins=set(g.get('success',{}))|set(g.get('recovered',{}))
            failures=set(g.get('failure',{}))
            for target in rule['targets']:
                if target not in limits:
                    limits[target]=thresholds(s,target)
            def required(key):
                return max(limits[target][key] for target in rule['targets'])
            cross=len(rule['targets'])>1 or rule['scope'] in ('global','category')
            minimum=max(5 if cross else 1,required('corrections'))
            confirmed=group['explicit'] or (len(group['approved'])>=minimum and
                       (not cross or len(group['sources'])>=2))
            if not confirmed and (cross or not (len(wins)>=required('successes')
                    or len(failures & wins)>=required('recoveries'))):
                continue
            if any(instance(s,j)['learn'] not in ACTIVE for j in rule['targets']):
                continue
            if xp.MANDATE.search(rule['text']) or any(xp.covered(s,j,rule['text']) for j in rule['targets']):
                continue
            evidence=sorted(v for kind in g.values() for v in kind.values())
            kind=('待审核纠正' if group.get('timely') and (group['explicit'] or len(group['timely'])>=minimum)
                  else '历史线索' if confirmed else '效果线索')
            rule.update(remember=group['explicit'],verified=len(group['approved']),grant=barriers[tuple(rule['targets'])])
            priority=2 if len(failures)>=required('failures') else 1
            old=s.sql('select * from rules where id glob ? order by rowid desc limit 1',key+'-*').fetchone()
            rev=1
            if old:
                past=json.loads(old['data'])
                changed=old['state']=='proposed' and (kind!=past['kind'] or priority>past['priority']
                        or not set(evidence)<=set(past['evidence']))
                if not changed and (old['state'] not in ('rejected','disputed','superseded') or set(evidence)<=set(past['evidence'])):
                    continue
                if changed:
                    s.sql("update rules set state='superseded' where id=? and state='proposed'",old['id'])
                    for j in rule['targets']:
                        s.sql("update proposals set state='stale' where i=? and state in ('approved','awaiting_review')",j)
                rev=past['revision']+1
                rule['previous']=old['id']
            rid=f'{key}-{rev}'
            rule.update(kind=kind,id=rid,origin=i,evidence=evidence,revision=rev,priority=priority,created=time.time())
            s.sql("insert into rules values(?,?,'proposed')",rid,pack(rule))
            results.append(rule)
    return results

def decision(s,rid,state,reason=''):
    require(state in ('rejected','selected','revoked'),'决定无效',2)
    rec=s.one('select * from rules where id=?',rid)
    require(rec['state']=='proposed' or (state=='revoked' and rec['state']=='selected'),'该规则已经处理')
    with s.db:
        rule=json.loads(rec['data'])
        if state=='revoked':
            for i in rule['targets']:
                xp.stop(s,i,{xp.key(rule['text']),xp.evidence_key(rule['text'])},'撤回')
        if state=='selected':
            require(rule.get('grant')==co.fence(s,rule['targets']) and co.intent(rule['text'])[0]=='ordinary',
                    '旧线索、授权变化或临时反馈不能直接选用',3)
            require(rule['kind']!='效果线索','效果线索需要明确认可，不能单独选用',3)
            require(all(instance(s,j)['learn'] in ACTIVE for j in rule['targets']),'有目标仅观察或已关闭学习，重新核对范围')
            require(not any(xp.covered(s,i,rule['text']) for i in rule['targets']),'已被权威依据覆盖或停用')
        require(s.sql('update rules set state=? where id=? and state=?',state,rid,rec['state']).rowcount==1,'已有其他决定')
        for target in rule['targets']:
            s.sql("update proposals set state='stale' where i=? and state in ('approved','awaiting_review')",target)
        s.log(None,state,pack([rid,safe_text(reason) if reason else '']))
    return json.loads(rec['data'])['targets']

def binding(s,i,rid,op,reason,apply=False,digest=''):
    require(op in ('pause','resume') and i,'指定一个实例和规则',2)
    reason=safe_text(reason)
    with s.db:
        if apply:
            s.sql('begin immediate')
        rec=s.one("select * from rules where id=? and state='selected'",rid)
        rule=json.loads(rec['data'])
        require(i in rule['targets'],'该实例不在规则范围内',3)
        before=xp.on_hold(s,i,rid)
        require(before==(op=='resume'),'该实例的规则已经处于目标状态',3)
        row=instance(s,i)
        if op=='resume':
            require(row['learn'] in ('review','auto') and not xp.covered(s,i,rule['text']),
                    '学习状态或最新依据不允许恢复',3)
        seal=sha([op,i,rid,reason,before,policy_key(s,row)])
        if apply:
            require(digest==seal,'先核对本次范围与摘要',3)
            xp.set_hold(s,i,rid,op,reason)
        return dict(id=i,rule=rid,action=op,reason=reason,digest=seal,applied=apply,
                    notice='仅改变所选实例的绑定，文件需同步、验证和发布后改变')

def timely_correction(s,i,rule,active):
    # Eligibility is checked again at selection and evaluation, independent of
    # whether the queue or the learner ran before the current version changed.
    minimum=thresholds(s,i)['corrections']
    tasks=set()
    for event in rule.get('evidence',[]):
        row=s.sql("select text,task from events where id=? and i=? and kind='correction'",event,i).fetchone()
        if row:
            proof=json.loads(row[0]).get('attribution',{})
            if (proof.get('release')==active and not proof.get('late') and not proof.get('delayed')
                    and proof.get('grant')==co.fence(s,[i]) and (proof.get('remember') or proof.get('stage')=='用户认可')):
                if proof.get('remember'):
                    return True
                tasks.add(proof.get('root') or row[1])
                if len(tasks)>=minimum:
                    return True
    return False

def selected(s,i,include_auto=False):
    row=instance(s,i)
    active={r['id']:r for r in current(s,row)['R']}
    for record in target_rules(s,i):
        r=json.loads(record['data'])
        if i not in r['targets']:
            continue
        if record['state'] in ('revoked','rejected','disputed','superseded') or xp.on_hold(s,i,r['id']) or xp.covered(s,i,r['text']):
            active.pop(r['id'],None)
        elif r['id'] not in active and (r.get('grant')!=co.fence(s,r['targets']) or co.intent(r['text'])[0]!='ordinary'):
            continue
        elif record['state']=='selected' or (include_auto and row['learn'] in ('auto','review') and record['state']=='proposed'
                and r.get('kind')=='待审核纠正' and r.get('grant')==co.fence(s,[i]) and r['scope']=='skill' and r['targets']==[i]
                and timely_correction(s,i,r,row['active'])):
            active[r['id']]=r
    ordered=sorted(active.values(),key=lambda r:(SCOPES.index(r.get('scope','skill')),r['id']))
    result=[]
    used={}
    for r in ordered:
        scope=r.get('scope','skill')
        keys=list(facts(r['text']))
        if any(k in used and used[k]!=scope for k,_ in keys):
            continue
        used.update({k:scope for k,_ in keys})
        result.append(r)
    return result

def monthly(s,days=None,instance_id=None):
    out=[]
    covered={}
    ages={}
    for row in s.sql("select * from rules where state in ('proposed','selected')"):
        r=json.loads(row['data'])
        if instance_id and instance_id not in r['targets']:
            continue
        targets=[instance_id] if instance_id else r['targets']
        for i in targets:
            if i not in covered:
                covered[i]=set(release(s,i)['covered'])
                ages[i]=thresholds(s,i)['review_days'] if days is None else days
        if any(time.time()-r['created']>ages[i]*86400 or r['id'] in covered[i] for i in targets):
            out.append(dict(id=r['id'],status='review_age_or_covered'))
    return out
