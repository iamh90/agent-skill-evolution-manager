"""可选的个人偏好来源。复用收据、独立任务门槛和原版本事务。"""
from datetime import date
from . import agent_learning as learning, agent_versions as versions, signals
from .agent_policy import ACTIVE, names, transform
from .coordination import label
from .core import Block, require, sha
from .revisions import edits, _lines

SOURCES=('批注','要求','选择','手改','流程','Codex')
SKIP=dict(status='ignored')
TTL=30


def active(db,t):
    g=db.get('pref_grant',t['id'])
    if (g and t['enabled'] and t['mode'] in ACTIVE and g['generation']==t['generation']
            and t['access'] in ('owned','partner','context')):
        return g


def index(db,actor,rid,*,drop=False):
    keys=set(db.get('pref_index',actor,[]))
    if drop:
        keys.discard(rid)
    else:
        keys.add(rid)
    if keys:
        db.put('pref_index',actor,sorted(keys))
    else:
        db.drop('pref_index',actor)


def entries(db,actor):
    for rid in db.get('pref_index',actor,[]):
        for kind in ('topic','rule'):
            r=db.get(kind,rid)
            if r:
                yield kind,rid,r
                break


def clear(db,actor,rule=None):
    from .working import clean
    clean(db,actor,rule)
    if rule is not None:
        index(db,actor,rule,drop=True)
    for kind in ('pref_offer','pref_link','pref_turn','pref_session','pref_clue','pref_correction'):
        for k,row in list(db.rows(kind)):
            if row['id']==actor and (rule is None or row.get('rule')==rule or kind in ('pref_turn','pref_session','pref_clue')):
                db.drop(kind,k)


def close(db,actor):
    if not db.get('pref_grant',actor):
        return
    db.drop('pref_grant',actor)
    clear(db,actor)
    # 不因暂停此来源而删除原有经验或其他入口的证据。
    in_use={r for _,v in db.rows('version') for r in v['refs']}
    for kind in ('topic','rule'):
        for key,r in list(db.rows(kind)):
            if key in in_use or r.get('origin')!=actor:
                continue
            kept={k:v for k,v in r['proof'].items() if not v.get('preference')}
            if len(kept)==len(r['proof']):
                continue
            db.drop(kind,key)
            db.drop('study_trace',key)
            index(db,actor,key,drop=True)
            db.drop('dirty',key)
            if kept:
                r.update(proof=kept)
                for f in ('eligible','tasks','created','owners','sources','minimum','explicit'):
                    r.pop(f,None)
                db.put('topic',key,r)
                db.put('dirty',key,True)


def expire(db,today):
    if db.get('meta','pref_purged')==today.isoformat() or not next(db.rows('pref_grant'),None):
        return
    from .working import expire as expire_work
    expire_work(db,today)
    db.put('meta','pref_purged',today.isoformat())
    for kind in ('pref_turn','pref_session','pref_clue','pref_link'):
        for k,r in list(db.rows(kind)):
            if (today-date.fromisoformat(r['date'])).days>(2 if kind!='pref_link' else TTL):
                db.drop(kind,k)
    for actor,_ in list(db.rows('pref_index')):
        for kind,k,r in list(entries(db,actor)):
            if kind=='topic':
                _expire_topic(db,k,r,today)


def _expire_topic(db,k,r,today):
    rest={j:x for j,x in r['proof'].items() if not x.get('preference') or
          0<=(today-date.fromisoformat(x['date'])).days<=TTL}
    if len(rest)!=len(r['proof']):
        if rest:
            db.put('topic',k,dict(r,proof=rest))
        else:
            db.drop('topic',k)
            db.drop('dirty',k)
            db.drop('study_trace',k)
            index(db,r['origin'],k,drop=True)


def category(key,value):
    if key=='layout':
        return '文章排版'
    if key=='workflow':
        return '工作习惯'
    return next((name for name,_,_,text in signals.PATTERNS.values() if text==value),'其他')


def suggestion(key,value):
    if key=='layout':
        return signals.LABELS[value]
    if key=='workflow':
        return '，再'.join(signals.STEPS[x] for x in value)
    return value


def grant(client,db,t,p):
    require(set(p)<={'id','sources','area','areas','directory'} and t['enabled'] and t['mode'] in ACTIVE
            and t['access'] in ('owned','partner','context') and p['area'] in t['areas'],
            '只允许明确授权给已登记的可学习目标和场景',3)
    sources=sorted(names(p['sources']))
    require(sources and set(sources)<=set(SOURCES),'未识别的来源',2)
    g=dict(id=t['id'],sources=sources,area=p['area'],generation=t['generation'])
    if 'areas' in p:
        rows=p['areas']
        require('Codex' in sources and type(rows) is list and 1<=len(rows)<=24
                and p['area'] in rows and all(a in t['areas'] for a in rows)
                and len({sha(a) for a in rows})==len(rows),'扩展场景需逐项登记并明确授权',3)
        g['areas']=sorted(rows,key=sha)
    if 'Codex' in sources:
        from .dialogue import directory
        g['directory']=directory(p['directory'])
    previous=active(db,t)
    if previous and dict(g,since=previous['since'])==previous:
        return dict(status='no_change',**previous)
    if previous:
        close(db,t['id'])
        db.drop('pref_host',t['id'])
    g.update(since=db.get('meta','revision',0)+1)
    db.put('pref_grant',t['id'],g)
    return dict(status='granted',**g)


def path_change(p,before,after):
    steps=p.get('steps')
    if (type(steps) is not list or not 1<=len(steps)<=5 or any(x not in signals.STEPS for x in steps)
            or len(set(steps))!=len(steps) or not before.strip() or not after.strip()
            or p.get('external') is not False or p.get('required') is not False
            or p.get('repeated') is not True or p.get('inputs_complete') is not True
            or p.get('one_off') is not False or type(p.get('saved_steps')) is not int or not 0<p['saved_steps']<=50
            or 'dedupe' in steps and p.get('duplicates_safe') is not True):
        return None
    if before!=after and transform({'workflow':steps,'format':'plain'},before)==after:
        return ('workflow',steps,False)


def submit(client,db,p,*,hook=None):
    """可信接入方提供本次实际变化。没有已授权、已执行的收据就不产生投票。"""
    t=db.need('target',p['id'])
    g=active(db,t)
    source=p.get('source')
    if not g or source not in g['sources'] or (source=='Codex' and not hook):
        return dict(status='off')
    if p.get('author')!='用户' or p.get('history') is not False or p.get('verified') is not True:
        return SKIP
    if p.get('cause')!='缺失' or p.get('temporary') is True or p.get('forced') is True:
        return dict(status='redirected',reason='先核对条件、执行与已有规范')
    a=g['area']
    work=None
    scope=db.get('work_scope',t['id'])
    if scope is not None:
        from .working import _live,permits
        context={'领域':a['domain'],'能力':a['ability'],'场景':a['scene'],'来源':source,
                 '层级':'偏好','技能':t['id'] if t['kind']=='skill' else '无'}
        if not _live(scope,g) or not all(permits(scope,context,k) for k in ('读取','学习','生成')):
            return dict(status='off')
        work=dict(epoch=scope['epoch'],context=context)
    def snapshot(actor,area):
        return versions.plan(db,actor,area,client._external)['snapshot']
    found=learning.attributed(db,dict(step=a['ability'],actor=t['id'],receipts=[p['receipt']]),
                              client.today(),snapshot)
    if not found:
        return dict(status='ambiguous')
    rec,_=found
    if (rec['revision']<=g['since'] or rec['area']!=a or not rec['success']
            or work and rec['revision']<=work['epoch']):
        return SKIP
    before,after,text=p['before'],p['after'],p.get('text','')
    if any(signals.private(x) or signals.PROTECTED.search(x) for x in (before,after,text)):
        return SKIP
    if not before.strip() or not after.strip() or p.get('comparable') is not True:
        return SKIP
    if source=='手改':
        info=edits(dict(authorized=True,author='用户',saved=p.get('saved'),provenance=p.get('provenance'),
                        comparable=True,before=before,after=after))
        if not info.get('changed') or p.get('generated') is not False:
            return SKIP
    require(rec.get('outcome')==sha(before if source=='手改' else after),'收据未绑定可比成果',3)
    if source=='选择' and not signals.chosen(p.get('options')):
        return dict(status='unknown',reason='默认、受限、未复用或缺少选择依据')
    if text and signals.intent(text)[0] in ('temporary','unknown','execution'):
        return SKIP
    diff=signals.changes(before,after,attributes=p.get('attributes'))
    if source=='流程':
        # 宿主只上报真实步骤，不需要用户先编写流程。必要确认由宿主保留，不能作为节省。
        if 'path' in p:
            path=p['path']
            if (type(path) is not list or len(path)>20 or not path or
                any(type(item) is not dict or item.get('done') is not True or
                    item.get('external') is not False or item.get('required') is not False
                    or item.get('op') not in signals.STEPS for item in path)):
                return dict(status='advisory',executed=False,reason='保留未登记、外部操作和确认步骤')
            steps=list(dict.fromkeys(item['op'] for item in path))
            p=dict(p,steps=steps,saved_steps=len(path)-1,external=False,required=False,repeated=True)
        match=path_change(p,before,after)
    elif source=='手改':
        match=signals.manual(before,after,a,p.get('duplicates_safe') is True)
    else:
        match=hook or signals.instruction(text,a,subject=p.get('subject',''),after=signals.location(after))
        if match and match[0]=='layout' and signals.manual(before,after,a)!=(*match[:2],False):
            match=None
    if not match or before==after or p.get('independent_details') is True:
        return dict(status='unknown',difference=diff)
    key,value,remember=match
    expire(db,client.today())
    if t['access']=='context' and key!='prompt':
        return SKIP
    if key=='prompt' and p.get('direction_verified') is not True:
        return dict(status='unknown',difference=diff)
    if key=="layout":
        diff["before"]=signals.location(before,value.split("-")[0])
    artifact=sha([label(p['artifact']),'手工反馈']) if work else p['artifact']
    return link(client,db,t,rec,p['receipt'],artifact,match,source,diff,sha([client.vault.owner,_lines(before)]),
                saved=p.get('saved_steps') if source=='流程' else None,work=work)


def link(client,db,t,rec,receipt,artifact,match,source,diff,before_hash,*,saved=None,work=None):
    key,value,remember=match
    today=client.today()
    actor=t['id']
    area=rec['area']
    raw=rec['root']
    root=db.get('root_link',raw,raw)
    lane=sha([client.vault.owner,actor,area,artifact if work else label(artifact)])
    old=db.get('pref_link',lane)
    if old:
        root=old['root']
        require(db.get('root_link',raw,root)==root,'根任务归属矛盾',3)
    require(not db.get('blind_root',root),'盲题不能计入学习',5)
    flags=sorted(signals.EXCEPT)
    rid=sha([actor,'personal',area,key,value,flags])
    if db.get('ban',rid) or db.get('ban','revision:'+sha([actor,'personal',area,key,value])):
        return dict(status='revoked')
    existing=db.get('topic',rid) or db.get('rule',rid)
    level=work['context']['层级'] if work else '偏好'
    if existing and any(x.get('work',{}).get('context',{}).get('层级','偏好')!=level
                        for x in existing['proof'].values()):
        return dict(status='已覆盖待核对范围')
    if db.get('pref_offer',rid,{}).get('state')=='拒绝':
        return SKIP
    if old and old['rule']==rid and (not remember or old['remember']):
        if raw!=root:
            db.put('root_link',raw,root)
        return dict(status='duplicate',rule=rid)
    # 同根任务中的终稿修正优先，不把之前被推翻的要求留在待学队列。
    for kind,k,r in list(entries(db,actor)):
        if r['origin']!=actor or r['area']!=area or r['key']!=key or rid==k:
            continue
        if any(x.get('work',{}).get('context',{}).get('层级','偏好')!=level
               for x in r['proof'].values()):
            continue
        if key=='layout' and r['value'].split('-')[0]!=value.split('-')[0]:
            continue
        if k in db.need('version',t['head'])['refs']:
            db.put('pref_correction',k,dict(id=actor,rule=k,state='待核对范围、误读或偏好变化'))
            continue
        if r['proof'].get(root,{}).get('preference') and not any(k in v['refs'] for _,v in db.rows('version')):
            del r['proof'][root]
            db.drop(kind,k)
            db.drop('dirty',k)
            db.drop('pref_offer',k)
            if not r['proof']:
                clear(db,actor,k)
                db.drop('study_trace',k)
            if r['proof']:
                db.put('topic',k,r)
                db.put('dirty',k,True)
    db.put('root_link',raw,root)
    db.put('pref_link',lane,dict(id=actor,root=root,rule=rid,remember=remember,date=today.isoformat()))
    summary=suggestion(key,value)
    meta=dict(preference=True,source=source,date=today.isoformat(),before_hash=before_hash,
              revision=sha([lane,rid,root]),motive=None,difference=diff['types'],saved_steps=saved)
    if work:
        meta['work']=work
    if key=='layout':
        meta.update(subject=value.split('-')[0],before=diff.get('before'),after=value.split('-')[1])
    result=learning.feedback(db,dict(receipts=[receipt],step=area['ability'],actor=actor,
         key=key,value=value,note=summary,cause='缺失',stage='验证有效',remember=remember,
         reason='已核实局部变化，动机未知',counterexample='明确要求、强制要求及保留明细时不变',
         verify='独立同场景保留题和例外题',**{'except':flags}),today,
         lambda target,a:versions.plan(db,target,a,client._external)['snapshot'],behavior=meta)
    if result.get('rule'):
        require(result['rule']==rid,'候选标识不一致')
        index(db,actor,rid)
    return dict(result,summary=summary,category=category(key,value),difference=diff,recognized=False)


def pending(client,db,t,*,collect=False):
    """只对候选核实保留题。重复整理按证据、环境、用例及期限索引。"""
    rows=[]
    refs=db.need('version',t['head'])['refs']
    for kind,rid,r in entries(db,t['id']):
        proof=[x for x in r['proof'].values() if x.get('preference')]
        if r.get('origin')!=t['id'] or not proof or db.get('ban',rid):
            continue
        linked=rid in refs and versions.allowed(db,t,rid,r)
        meta=db.get('pref_offer',rid,{})
        status='已采用' if linked else meta.get('state','待核' if kind=='topic' else '待验')
        if not t['enabled'] or (r.get('portable') and not linked):
            status='恢复后待核'
        row=dict(rule=rid,version=sha([t['head'],rid,r])[:32],category=category(r['key'],r['value']),change=suggestion(r['key'],r['value']),
                 tasks=len(r['proof']),area=r['area'],exceptions=r['except'],state=status,
                 sources=sorted({x['source'] for x in proof}),reason=r['reason'],recovery='暂停引用或撤回此条',
                 correction=bool(db.get('pref_correction',rid)),saved_steps=min((x['saved_steps'] for x in proof
                 if x.get('saved_steps')),default=None),recognized=False)
        if r['key']=='workflow':
            row['draft']=dict(input='同场景新数据',steps=r['value'],required='原确认不变',
                              stop='条件不明或需保留明细时保持原样',external=False)
        if collect:
            if linked or kind=='topic' or status in ('拒绝','暂缓') or t['mode'] not in ('review','auto'):
                continue
            from .evaluate import budget_for
            stamp=sha([t,r,versions.cases_for(db,t['id']),budget_for(db,t['id']),
                       db.get('meter','observed:'+t['id']),db.get('validity',sha([t['id'],rid]))])
            if stamp==meta.get('stamp'):
                continue
            try:
                test=versions.transition(db,dict(id=t['id'],rule=rid),'enable',client._external,False,dry_run=True)
            except Block:
                continue
            if test['status'] not in ('accepted','review'):
                continue
            row.update(state='待审',cost=test['test']['comparison']['decision'],improved=test['test']['improved'])
            row['stamp']=stamp
        rows.append(row)
    return rows

def request(client,op,p,apply,digest):
    if op in ('pref-list','pref-status','pref-trial','pref-plan','pref-diff'):
        require(not apply,'此操作只读',2)
        with client.vault.open() as db:
            t=db.need('target',p['id'])
            g=active(db,t)
            if op=='pref-status':
                return dict(active=bool(g),sources=g['sources'] if g else [],host=db.get('pref_host',t['id'],{}),
                            status='已收到事件' if g and db.get('pref_host',t['id']) else '未接通',
                            clues=[r for _,r in db.rows('pref_clue') if r['id']==t['id']])
            if op=='pref-list':
                return dict(items=pending(client,db,t))
            if op=='pref-plan':
                a=p['area']
                flags=names(p.get('flags',[]))
                if p.get('current') or p.get('protected') or p.get('project_override'):
                    flags.append('明确要求')
                result=versions.plan(db,t,a,client._external,list(set(flags)),p.get('mandatory',False))
                return dict(result,style=p.get('style_available') is True)
            require(g,'请先核对学习范围',3)
            if op=='pref-diff':
                require('手改' in g['sources'],'手改未获授权',3)
                data={k:v for k,v in p.items() if k not in ('id','attributes')}
                if edits(data).get('status')!='compared':
                    return SKIP
                return signals.changes(p['before'],p['after'],attributes=p.get('attributes'))
            rid=p['rule']
            test=versions.transition(db,dict(id=t['id'],rule=rid),'enable',client._external,False,dry_run=True)
            require(test['status']=='accepted','试用须先通过独立用例和成本核对',5)
            r=db.need('rule',rid)
            require(r['origin']==t['id'] and r['area'] in g.get('areas',[g['area']]) and p.get('input')
                    and not signals.private(p['input']),'仅试用同场景的合成输入',3)
            flags=names(p.get('flags',[]))
            old=db.need('version',t['head'])
            prior,_=versions.resolve(db,t,old,client._external)
            from .agent_policy import render
            views=[render(t,old,entries,r['area'],flags,p.get('mandatory',False)) for entries in (prior,prior+[(rid,r)])]
            if any(v['confirm'] for v in views) and p.get('confirmed') is not True:
                return dict(status='confirmation',executed=False)
            return dict(status='trial',executed=False,local=True,
                        results=[(transform(v,p['input']),v['prompt']) for v in views],rule=rid)
    def run(db):
        t=db.need('target',p['id'])
        i=t['id']
        if op=='pref-grant':
            return grant(client,db,t,p)
        if op=='pref-stop':
            close(db,i)
            db.drop('pref_host',i)
            return dict(id=i,status='off')
        if op=='pref-signal':
            return submit(client,db,p)
        if op=='pref-collect':
            if not active(db,t):
                return dict(status='off',items=[])
            expire(db,client.today())
            rows=pending(client,db,t,collect=True)
            for r in rows:
                db.put('pref_offer',r['rule'],dict(id=i,rule=r['rule'],stamp=r['stamp'],state=r['state']))
            return dict(id=i,items=rows,questions=0,model_calls=0)
        require(op=='pref-decide','未知偏好操作',2)
        rid=p['rule']
        r=db.get('rule',rid) or db.need('topic',rid)
        require(r['origin']==i and any(x.get('preference') for x in r['proof'].values()),
                '只允许处理此目标的个人偏好',3)
        state=p['state']
        if state in ('撤回','遗忘','误读更正','改变偏好'):
            return versions.ban(db,dict(rule=rid,reason=state))
        require(db.get('rule',rid) is not None,'线索未到候选门槛',3)
        require(rid not in db.need('version',t['head'])['refs'],'已采用的条目请暂停或撤回',3)
        if state=='采用':
            return versions.transition(db,p,'enable',client._external,apply)
        if state=='修改':
            require(not any(rid in v['refs'] for _,v in db.rows('version')),
                    '已入历史的条目须走原更正和撤回流程',3)
            # 只可收窄条件。方向改变需重新取得对应证据，不能复制投票。
            flags=sorted(set(r['except'])|set(names(p['except'])))
            require(len(flags)<=24 and flags!=r['except'],'修改只能补充例外',3)
            new=sha([i,'personal',r['area'],r['key'],r['value'],flags])
            require(not db.get('rule',new) and not db.get('ban',new),'目标已存在或已撤回',3)
            db.put('rule',new,dict(r,**{'except':flags}))
            index(db,i,new)
            if db.get('study_trace',rid):
                db.put('study_trace',new,db.need('study_trace',rid))
                db.drop('study_trace',rid)
            db.drop('rule',rid)
            db.put('ban',rid,dict(reason='修订',replacement=new))
            clear(db,i,rid)
            return dict(rule=new,status='待验',previous=rid)
        require(state in ('暂缓','拒绝','重新审阅'),'请逐项决定',2)
        db.put('pref_offer',rid,dict(id=i,rule=rid,state=state))
        return dict(id=i,rule=rid,state=state)
    return client.vault.change(op,p,run,apply,digest)

def demo():
    """十二个独立合成任务和隔离批准。此处的自动确认只限刚创建的空资料库。"""
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from time import perf_counter_ns
    from .agents import Client, local_text
    with TemporaryDirectory(prefix='偏好回放-') as tmp:
        home=Path(tmp).resolve()/'独立库'
        def fresh():
            return Client(home,'样例','沙盒')
        def save(client,op,**fields):
            preview=client.request(op,fields)
            return client.request(op,fields,apply=True,digest=preview['digest'])
        a=signals.ARTICLE
        b=dict(domain='工作',ability='整理',scene='清单')
        targets={'排版':a,'表格':b}
        c=fresh()
        for actor,area in targets.items():
            save(c,'register',id=actor,name=actor,kind='agent',platform='离线',mode='review',
                 access='owned',author='初始',areas=[area],confirm=False)
            save(c,'pref-grant',id=actor,area=area,sources=['流程','选择','手改'])
        groups=('重复整理','本人移动','默认选项','保留明细')
        scores={g:0 for g in groups}
        notes=[]
        for group in groups:
            for n in range(3):
                c=fresh()
                actor='排版' if group in ('本人移动','默认选项') else '表格'
                task=group+str(n)
                if actor=='排版':
                    before='声明：样例\n第'+str(n)+'篇'
                    after='\n'.join(reversed(before.splitlines()))
                    extra=(dict(source='手改',saved=True,generated=False,provenance='编辑器作者记录')
                           if group=='本人移动' else dict(source='选择',options=dict(default=0,selected=0,
                           changed=False,alternatives=1,constrained=True,recommended=0),text='声明放到最后面'))
                else:
                    before='乙\n甲\n乙\n丙'+str(n)
                    after='丙'+str(n)+'\n乙\n甲'
                    extra=dict(source='流程',steps=['dedupe','sort'],saved_steps=2,repeated=True,one_off=False,
                               external=False,inputs_complete=True,required=False,duplicates_safe=group=='重复整理',
                               independent_details=group=='保留明细')
                rec=c.invoke(actor,task,targets[actor],before if extra['source']=='手改' else after,
                             local_text,capture=True,link=True)
                result=save(c,'pref-signal',id=actor,author='用户',verified=True,history=False,artifact=task,
                            comparable=True,cause='缺失',receipt=rec['receipt'],before=before,after=after,**extra)
                scores[group]+=int(result.get('status') in ('candidate','pending'))
                notes.append(dict(task=task,decision=result['status']))
        inputs={'排版':('声明：核验\n独立题','独立题\n声明：核验'),
                '表格':('乙\n乙\n丙','丙\n乙')}
        for actor,(sample,expected) in inputs.items():
            for control in (False,True):
                save(c,'case',id=actor,family=actor+('反例' if control else '正例'),input=sample,
                     area=targets[actor],expect=dict(output=sample if control else expected),
                     flags=['保留明细'] if control else [])
        def collect():
            start=perf_counter_ns()
            items=[row for actor in targets for row in save(c,'pref-collect',id=actor)['items']]
            return items,(perf_counter_ns()-start)/1e6
        rows,elapsed=collect()
        repeats,repeat_ms=collect()
        before='声明：模拟\n新的文章'
        def next_task():
            return fresh().invoke('排版','独立试题',a,before,local_text)['output']
        unapproved=next_task()
        require(len(rows)==2 and not repeats and before==unapproved,'候选或未批准行为不符',5)
        review=next(r for r in rows if r['area']==a)
        rid=review['rule']
        trial=c.request('pref-trial',dict(id='排版',rule=rid,input=before))
        save(c,'pref-decide',id='排版',rule=rid,state='采用')
        applied=next_task()
        save(c,'pref-decide',id='排版',rule=rid,state='撤回')
        withdrawn=next_task()
        require(applied=='新的文章\n声明：模拟' and withdrawn==before and
                trial['results'][1][0]==applied,'采用或撤回未按预期生效',5)
        return dict(合成任务=len(notes),有效线索=scores,独立候选=len(rows),重复通知=len(repeats),
                    主动评价请求=0,首次整理毫秒=round(elapsed,3),复查毫秒=round(repeat_ms,3),
                    采用前=unapproved,模拟批准后=applied,撤回后=withdrawn,
                    本机模型调用=0,真实宿主用量=None,真实用户认可=None)
