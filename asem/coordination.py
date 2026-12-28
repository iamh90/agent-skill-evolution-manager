"""按步骤核对来源，按能力和场景引用经验。仅处理脱敏摘要，不读取聊天。"""
import datetime
import unicodedata
from .release import *

# Narrow recognition is intentional. An inferred profile never grants permission.
HINTS=(
    ('设计','动效','交互',r'动效|动画|弹簧|手势|motion|animation|gesture'),
    ('设计','布局','页面',r'布局|排版|栅格|layout|typography'),
    ('设计','视觉','页面',r'视觉|配色|色彩|visual|colou?r'),
    ('开发','接口','服务端',r'接口|后端|后臺|backend|rest api|openapi'),
    ('开发','测试','回归',r'回归|单元测试|单测|regression|unit test'),
    ('开发','前端','交互',r'前端|frontend|react|vue'),
    ('写作','校对','审阅',r'校对|proofread'),
)
LOCAL=re.compile(r'本次|仅此|暂时|临时|试试看|试一下|试一试|先试|先用(?![^，。]{0,14}(?:再|然后|之后))|试用|试验|尝试|改着看|先看看|先看.{0,8}(?:效果|决定)|看看效果|再决定|对比一下|做一版看看|换个.{0,6}看看|不代表以后|其他地方不动|试一版|试下|试试|暂用|局部调整|先这样|这回|这次|这一?[版页轮稿次]|(?:仅|只|当前|本|这个|当前这|这一|就这).{0,9}(?:页|版|轮|稿|一处|一回|界面|模块|组件|屏幕)|其他.{0,3}(?:页|版|地方|项目).{0,4}(?:原样|不变|别动|不动)|保持原样|先(?:(?:把|将|给).{0,12}?)?(?:改|调(?!试|用|度|查)|换|缩|放大)|(?:换|切|改).{0,8}看一?下|(?:别的|其他).{0,5}别动|\b(?:just this|for now|try out|only this|experiment)\b',re.I)
UNCERTAIN=re.compile(r'可能|随便|感觉|好像|有点|不好看|难看|太丑|糟糕|太(?:差|快|慢|大|小|丑|重|亮|暗|突兀|生硬)|生硬|不太合适|不舒服|不好用|很奇怪|垃圾|讨厌|怎么又|不满意|不喜欢|不太好|不行|很差|不对劲|再看看|不确定|考虑一下|算了|[?？]|(?:选|换成|改用|要|换回|切回)[了用]?\s*(?:方案\s*)?[a-z甲乙丙一二三](?:[版稿项]|[吧呀啊了，。,! ]|$)|(?:缩小|放大|大|小|慢|快|淡|浅|深)(?:一?点|些)',re.I)
MEMORY=re.compile(r'^(?:请|帮我|请帮我|以后)?(?:记住(?:这次(?:的)?(?:修复|改动|修改|经验))?|记录这次(?:的)?(?:修复|改动|修改|经验)|记下来|请记录)[\s:：,，。]+(.+)$')
PRIVATE=re.compile(r'[/\\]|项目|客户|公司|代码片段|专属|私有|私人|专用|品牌|我喜欢|我偏好|我的偏好|我习惯|个人风格|我的|此产品|本产品|保密|内部|工号|订单|\.com\b|@|#(?:[0-9a-f]{3}){1,2}\b|品牌色|只用.{1,8}风|苹果风|配色偏好',re.I)

def intent(text,remember=False):
    line=unicodedata.normalize('NFKC',text).strip()
    hit=MEMORY.match(line)
    if hit:
        line=hit[1].strip()
        remember=True
    if re.search(r'不要记|别记录|别记|不用记|不必保存|不作为偏好',line) or LOCAL.search(line):
        return 'temporary',line
    if re.fullmatch(r'(?:记录|记住)(?:这次)?(?:改动|修复|修改|经验)?[。！!]*',line):
        return 'unknown',line
    if re.search(r'^(?:请问|解释|为何|为什么|比较|能否|是否|能不能|有没有必要|有必要|怎么|如何|要不要)|吗[。 ]*$',line):
        return 'unknown',line
    if re.match(r'^(?:我|请)?(?:授权执行|确认执行|直接执行|取消授权|别再|先不要|就选|选定)',line):
        return 'unknown',line
    if UNCERTAIN.search(line):
        return 'unknown',line
    if re.search(r'已经(?:要求|说过|规定)|没(?:有)?按.{0,9}(?:要求|规范)|未执行(?:已有)?(?:规则|规范)',line):
        return 'execution',line
    return ('remember' if remember else 'ordinary'),(line if hit else text.strip())

def job(s,key,default=None):
    row=s.sql('select data from jobs where id=?',key).fetchone()
    return json.loads(row[0]) if row else default

def put(s,key,data):
    value=pack(data)
    s.sql("""insert into jobs values(?,?,?) on conflict(id) do update set
             data=excluded.data,stamp=excluded.stamp where jobs.data!=excluded.data""",key,time.time(),value)

def label(text):
    from .learning import safe_text
    value=safe_text(text)
    require(len(value)<=48 and re.fullmatch(r'[\w .+#-]+',value) and not xp.MANDATE.search(value),'请提供简短、匿名的领域、能力或场景名',2)
    return value

def detect(meta):
    text=meta.get('name','')+' '+meta.get('description','')
    return [dict(domain=d,ability=a,scene=c) for d,a,c,p in HINTS if re.search(p,text,re.I)]

def area(data):
    require(type(data) is dict and set(data)=={'domain','ability','scene'},'每项都需要领域、能力和场景',2)
    return {k:label(v) for k,v in data.items()}

def profile(s,i,data=None,apply=False,digest=''):
    row=instance(s,i)
    current=job(s,'profile:'+i)
    inferred=detect(metadata(load(s,release(s,i)['D'])['SKILL.md'][0]))
    if data is None:
        return dict(id=i,name=row['info']['name'],suggestions=inferred,confirmed=current,share=bool(current and current['share']))
    require(type(data) is dict and set(data)=={'areas','share'} and type(data['share']) is bool
            and type(data['areas']) is list and 0<len(data['areas'])<=32,'需要明确提供能力列表和共享选择',2)
    areas=sorted([area(a) for a in data['areas']],key=pack)
    require(len(set(map(pack,areas)))==len(areas),'能力条目重复',2)
    desired=dict(areas=areas,share=data['share'])
    seal=sha([i,row,current,desired,str(s.home)])
    if apply:
        require(seal==digest,'请核对能力和共享范围的预览摘要',3)
        with s.db:
            s.sql('begin immediate')
            require(row==instance(s,i) and current==job(s,'profile:'+i),'实例或授权已变化')
            if current!=desired:
                if current:
                    pause_source(s,i,shared_only=True)
                put(s,'profile:'+i,desired)
                s.log(i,'profile',seal)
    return dict(id=i,before=current,after=desired,digest=seal,applied=apply)

def pause_source(s,i,shared_only=False):
    # A fresh grant must not consume old observations, pending signals or approvals.
    put(s,'fence:shared:'+i if shared_only else 'fence:'+i,uid())
    for key,raw in list(s.sql("select id,data from jobs where id glob ?",'link:'+i+':*')):
        state=json.loads(raw)
        if state.get('active') or state.get('previous'):
            put(s,key,dict(active=False,previous=None,reason='权限改变'))
    if shared_only:
        return
    for rid,raw in list(s.sql("select id,data from rules where state='proposed' and instr(data,?)>0",pack(i))):
        if i in json.loads(raw)['targets']:
            s.sql("update rules set state='superseded' where id=?",rid)
    s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)

def fence(s,ids):
    return sha([[i,job(s,'fence:'+i)] for i in sorted(ids)])

def share_fence(s,i):
    return sha([fence(s,[i]),job(s,'fence:shared:'+i)])

def route(s,data):
    """Accept only a named step and a verifiable direct participant on that step."""
    require(type(data) is dict and set(data)<={'steps','step','task','origin','text','cause','stage','scope','area','remember','actor','generalizable','kind'},'协作反馈字段不匹配',2)
    require('step' in data and 'steps' in data,'需要反馈步骤和参与记录',2)
    step=label(data['step'])
    entries=data['steps']
    require(type(entries) is list and 0<len(entries)<=40,'缺少实际步骤',2)
    matches={}
    for rec in entries:
        require(type(rec) is dict and set(rec)<={'id','name','step','role','proof'} and rec.get('role') in ('主','辅'),'步骤须标明主辅职责',2)
        if rec.get('proof')!='执行' or rec.get('step')!=step:
            continue
        if rec.get('id'):
            rows=[instance(s,rec['id'])]
            if rec.get('name') and rec['name']!=rows[0]['info']['name']:
                return None
        else:
            rows=[dict(id=r[0]) for r in s.sql('select id from instances where json_extract(info,?)=?','$.name',rec.get('name'))]
        if len(rows)!=1:
            return None
        actor=rows[0]['id']
        if actor in matches and matches[actor]!=rec['role']:
            return None
        matches[actor]=rec['role']
    return responsible(matches,data.get('actor'))


def responsible(matches,target=None):
    if target:
        return target if target in matches else None
    leads=[i for i,r in matches.items() if r=='主']
    if len(matches)==1:
        return next(iter(matches))
    return leads[0] if len(leads)==1 else None

def submit(s,data):
    from .learning import feedback
    i=route(s,data)
    require('text' in data,'请提供匿名摘要',2)
    if not i:
        return dict(status='待核',reason='步骤、实际执行者或同名实例不明确')
    require(type(data.get('remember',False)) is bool,'是否记录须明确',2)
    scope=data.get('scope','skill')
    context=None
    if scope in ('domain','global','project'):
        require(data.get('generalizable') is True,'未核实可复用范围，不跨技能推广',3)
        context=area(data['area'])
        require(context['ability']==data['step'],'反馈步骤与共享能力不一致',3)
    return feedback(s,i,data.get('task'),data.get('kind','correction'),data['text'],scope,
                    origin=data.get('origin'),cause=data.get('cause'),stage=data.get('stage'),
                    remember=data.get('remember',False),context=context)

def shared_match(s,i,match):
    row=instance(s,i)
    pref=job(s,'profile:'+i)
    if row['learn'] not in ('suggest','review','auto') or not pref or not pref['share']:
        return False
    if match['project'] and sha(row['info']['project'])!=match['project']:
        return False
    return any(all(a[k]==match[k] for k in ('ability','scene')) and
               (match['scope']=='global' or a['domain']==match['domain']) for a in pref['areas'])

def share_key(s,i,context,scope,text):
    project=instance(s,i)['info']['project']
    require(scope in ('domain','project','global') and (scope!='project' or project),'项目规则必须绑定项目',3)
    require(not PRIVATE.search(text) and not xp.MANDATE.search(text),'专属或私有内容不能跨技能复用',3)
    match=dict(area(context),scope=scope,project=sha(project) if scope=='project' else '')
    if scope=='global':
        match['domain']=''
    require(shared_match(s,i,match),'能力、场景或共享授权不匹配',3)
    return match

def method_rows(s):
    for key,body in s.sql("select id,data from jobs where id glob 'method:*' order by id"):
        yield key[7:],json.loads(body)

def forget_evidence(s,event):
    for rid,m in list(method_rows(s)):
        if event in m.get('proof',[]):
            put(s,'method:'+rid,dict(id=rid,revoked=True))
            put(s,'retired-method:'+rid,True)
            for (key,) in list(s.sql("select id from jobs where id glob ?",'link:*:'+rid)):
                put(s,key,dict(active=False,previous=None,reason='依据失效'))

def available(s,i,m):
    return (not m.get('revoked') and shared_match(s,i,m['match']) and not xp.covered(s,i,m['text'])
            and (m['explicit'] or m['tasks']>=thresholds(s,i)['corrections'])
            and not job(s,'withdraw:'+i+':'+m['id']) and shared_valid(s,m))

def options(s,i):
    return [dict(id=rid,scope=m['match']['scope'],scene=m['match']['scene'],ability=m['match']['ability'],
                 text=m['text'],tasks=m['tasks'],sources=m['sources'],
                 state=job(s,'link:'+i+':'+rid,{}).get('reason','待核对'))
            for rid,m in method_rows(s) if available(s,i,m)]

def shared_valid(s,m):
    if m.get('revoked') or not m.get('proof'):
        return False
    tasks=set()
    skills=set()
    explicit=False
    for event in m['proof']:
        rec=s.sql("select i,task,kind,text from events where id=?",event).fetchone()
        if not rec or rec['kind']!='correction':
            return False
        data=json.loads(rec['text'])
        att=data.get('attribution',{})
        if (xp.covered(s,rec['i'],data['text']) or data.get('match')!=m['match']
                or xp.evidence_key(data['text'])!=xp.evidence_key(m['text'])
                or not (att.get('remember') or att.get('stage') in ('用户认可','验证有效'))
                or att.get('bucket')!=m['id'] or intent(data['text'])[0]!='ordinary'):
            return False
        explicit |= att.get('remember') is True
        tasks.add(att.get('root') or rec['task'])
        skills.add(instance(s,rec['i'])['info']['name'].casefold())
    return (m['explicit'] and explicit) or (len(tasks)>=5 and len(skills)>=2)

def consolidate(s,groups):
    out=[]
    for key,g in groups.items():
        # Store one canonical method. Target rows contain only a reference and local state.
        existing=job(s,'method:'+key)
        if job(s,'retired-method:'+key) or (existing and (existing.get('revoked') or not shared_valid(s,existing))):
            continue
        proofs=list(g['evidence'].values())
        sources={instance(s,j)['info']['name'].casefold() for j,_ in proofs}
        if existing:
            if existing['explicit'] or len(proofs)<=existing['tasks'] or not set(existing['proof']).issubset({e for _,e in proofs}):
                continue
        minimum=max([5]+[thresholds(s,j)['corrections'] for j,_ in proofs])
        if not g['explicit'] and (len(proofs)<minimum or len(sources)<2):
            continue
        method=dict(id=key,text=g['text'],match=g['match'],proof=[e for _,e in proofs],
                    tasks=len(proofs),sources=len(sources),explicit=g['explicit'],created=time.time())
        if shared_valid(s,method):
            if existing:
                put(s,'method:'+key,dict(existing,proof=method['proof'],tasks=len(proofs),sources=len(sources)))
                continue
            put(s,'method:'+key,method)
            out.append(dict(id=key,kind='共享待核',tasks=len(proofs),sources=len(sources),scope=g['match']['scope']))
    return out

def context_for(body,methods,scene):
    extra=[m['text'] for m in methods if m['match']['scene']==scene and m['text'] not in body.splitlines()]
    return body.rstrip()+'\n'+'\n'.join(extra)+'\n' if extra else body

def check_methods(s,i,methods,previous=None):
    from .evaluate import case_rows,run_case,ReplayClock
    current=instance(s,i)
    require(current['learn'] in ('review','auto'),'仅审阅或自动档可启用引用',3)
    body=check_live(s,current,record=False)['SKILL.md'][0].decode('utf-8-sig')
    require(not xp.stale_sources(s,i),'权威依据已变化，需重新核对',3)
    items=[m['text'] for m in methods]
    scene=methods[0]['match']['scene']
    cache={}
    authoritative=[xp.read_source(d,cache)[1] if 'path' in d else d['text'] for _,d in xp.refs(s,i,scene)]
    require(not semantic(body,authoritative+items),'与现行技能或其他引用有冲突')
    require(all(line not in body.splitlines() for line in items),'现行技能已包含此项，避免重复引用')
    for text in items:
        require(not xp.MANDATE.search(text) and not PRIVATE.search(text) and intent(text)[0]=='ordinary','不适合共享')
    clock=ReplayClock()
    testbody=clock.run(1,context_for,body,methods,scene)
    require(context_for(body,methods,None)==body,'跨场景泄漏',5)
    cases=[r for r in case_rows(s,i) if r['status']=='enabled']
    def checks(text):
        return [run_case(text,r['data'])==r['data']['expected'] for r in cases]
    verified=clock.run(1,checks,testbody)
    require(all(verified),'目标回归未通过，保留原状',5)
    # Positive rendering in the requested scene, negative with the scene excluded.
    require(all(item in testbody.splitlines() for item in items),'场景注入不完整',5)
    result=dict(cases=len(cases),controls=2,baseline=sha(body),candidate=sha(testbody),passed=True)
    if previous is not None:
        old=clock.run(0,context_for,body,previous,scene)
        pairs=list(zip(clock.run(0,checks,old),verified))
        identity=['sharing',scene,sha(old),sha(testbody),[m['id'] for m in methods],cases]
        result['comparison']=clock.compare(s,i,identity,pairs,sources_changed=['场景共享'],joint=len(methods)>1)
    return result

def related(s,i,scene):
    matches=[]
    for key,body in s.sql("select id,data from jobs where id glob ? order by id",'link:'+i+':*'):
        state=json.loads(body)
        if not state.get('active'):
            continue
        m=job(s,'method:'+key.split(':')[-1])
        if m and not m.get('revoked') and m['match']['scene']==scene and available(s,i,m):
            matches.append(m)
    return matches

def use(s,i,scene):
    methods=related(s,i,scene)
    if not methods:
        return []
    try:
        check_methods(s,i,methods)
    except (Block,OSError,UnicodeError):
        return [dict(id=m['id'],state='目标变化或回归失败，停用待复核') for m in methods]
    return [dict(id=m['id'],value=m['text'],kind='共享经验',state='有效',scene=scene,
                 evidence=m['tasks'],scope=m['match']['scope']) for m in methods]

def link(s,i,rid,op,apply=False,digest='',review_digest=''):
    from .evaluate import stable_test,check_cost
    require(op in ('enable','pause','rollback','withdraw','revoke'),'引用操作无效',2)
    key='link:'+i+':'+rid
    with s.db:
        if apply:
            s.sql('begin immediate')
        row=instance(s,i)
        m=job(s,'method:'+rid)
        require(m and not m.get('revoked'),'共享经验未找到或已撤回',3)
        state=job(s,key,{})
        others=[v for v in related(s,i,m['match']['scene']) if v['id']!=rid]
        active=op=='enable' or (op=='rollback' and state.get('previous') is True)
        if op=='rollback':
            require(state.get('previous') is not None,'没有可回滚的引用版本',3)
        if op=='revoke':
            require(any(s.sql('select 1 from events where id=? and i=?',e,i).fetchone() for e in m['proof']),
                    '整体撤回请指定原始贡献实例',3)
        elif not active:
            require(state or available(s,i,m),'不在该实例范围内',3)
        test={}
        if active:
            require(available(s,i,m),'共享依据失效或该实例未获授权',3)
            test=check_methods(s,i,others+[m],previous=others+([m] if state.get('active') else []))
        targets=sorted(r[0] for r in s.sql('select id from instances') if
                       op=='revoke' and (job(s,'link:'+r[0]+':'+rid) or available(s,r[0],m)))
        seal=sha([str(s.home),op,i,row,m,state,stable_test(test),targets,others,job(s,'profile:'+i),policy_key(s,row)])
        if apply:
            require(digest==seal,'请按当前实例、用例和影响范围重新核对摘要',3)
            if active:
                check_cost(test['comparison'],review_digest)
                s.sql('insert into runs values(?,?,?)',uid(),i,pack(dict(test,action=op,method=rid)))
            if op=='revoke':
                put(s,'method:'+rid,dict(id=rid,revoked=True))
                put(s,'retired-method:'+rid,True)
                for j in targets:
                    put(s,'link:'+j+':'+rid,dict(active=False,previous=None,reason='已撤回'))
            elif op=='withdraw':
                put(s,'withdraw:'+i+':'+rid,True)
                put(s,key,dict(active=False,previous=None,reason='已撤回'))
            elif active!=bool(state.get('active')):
                put(s,key,dict(active=active,previous=bool(state.get('active')),reason='已引用' if active else '已暂停'))
            s.log(i,'method_'+op,rid)
        return dict(id=rid,instance=i,action=op,targets=targets if op=='revoke' else [i],tests=test,digest=seal,applied=apply)

def review_month(s):
    from .learning import monthly
    issues=monthly(s)
    values={}
    parallels={}
    def inspect(rid,text,scope):
        key=(scope,xp.evidence_key(text))
        if key in values:
            issues.append(dict(id=rid,other=values[key],status='可能重复'))
        values[key]=rid
        for k,v in facts(text):
            prior=parallels.get((scope,k))
            if prior and prior[1]!=v:
                issues.append(dict(id=rid,other=prior[0],status='冲突或偏好变化，待核对'))
            parallels[(scope,k)]=(rid,v)
    for (raw,) in s.sql("select data from rules where state in ('selected','proposed')"):
        r=json.loads(raw)
        for target in r['targets']:
            inspect(r['id'],r['text'],target)
    for rid,m in method_rows(s):
        if m.get('revoked'):
            continue
        inspect(rid,m['text'],pack(m['match']))
        if time.time()-m['created']>90*86400 or not shared_valid(s,m):
            issues.append(dict(id=rid,status='共享依据需复核'))
    for row in s.sql("select id,i,state from insights where state in ('改变偏好','误读更正')"):
        issues.append(dict(id=row['id'],status=row['state']))
    return issues

def cadence(s,today=None):
    today=today or datetime.date.today()
    return dict(daily=job(s,'organize-day'),cycle=job(s,'organize-last'),
                pending_groups=s.sql("select count(*) from jobs where id glob 'dirty:*'").fetchone()[0],
                monthly_review=job(s,today.strftime('month-%Y-%m')))

def ready_groups(s,dirty):
    """Cheap admission check. learn rechecks all grants, scopes and independence."""
    if not dirty:
        return set()
    groups={}
    limits={}
    predicate=''
    args=[]
    if len(dirty)<400:
        args=list(dirty)
        predicate=" and json_extract(e.text,'$.attribution.bucket') in ("+','.join('?' for _ in args)+')'
    fences={}
    names={}
    for event in s.sql("""select e.i,e.task,e.kind,e.text from events e join instances i on i.id=e.i
                           where i.learn in ('suggest','review','auto') and e.kind in
                               ('correction','success','failure','recovered')""" + predicate,*args):
        data=json.loads(event['text'])
        att=data.get('attribution',{})
        k=att.get('bucket')
        targets=tuple(data['targets'])
        grant=(targets,bool(data.get('match')))
        if grant not in fences:
            fences[grant]=share_fence(s,event['i']) if data.get('match') else fence(s,targets)
        if k not in dirty or att.get('grant')!=fences[grant]:
            continue
        group=groups.setdefault(k,dict(accepted=set(),wins=set(),failures=set(),targets=set(),
                                       names=set(),explicit=False,cross=bool(data.get('match') or
                                       len(data['targets'])>1 or data['scope'] in ('category','global'))))
        task=att.get('root') or event['task']
        group['targets'].update(data['targets'])
        if event['kind']=='correction':
            if att.get('remember'):
                group['explicit']=True
            if att.get('stage') in ('用户认可','验证有效'):
                group['accepted'].add(task)
                if event['i'] not in names:
                    names[event['i']]=instance(s,event['i'])['info']['name'].casefold()
                group['names'].add(names[event['i']])
        elif event['kind']=='failure':
            group['failures'].add(task)
        else:
            group['wins'].add(task)
    ready=set()
    for k,g in groups.items():
        for i in g['targets']:
            if i not in limits:
                limits[i]=thresholds(s,i)
        def limit(name):
            return max(limits[i][name] for i in g['targets'])
        if g['explicit'] or (len(g['accepted'])>=limit('corrections') and
                (not g['cross'] or (len(g['accepted'])>=5 and len(g['names'])>=2))) or (
                not g['cross'] and (len(g['wins'])>=limit('successes')
                or len(g['wins'] & g['failures'])>=limit('recoveries'))):
            ready.add(k)
    return ready

def ingest(s,result):
    """Only the just-submitted topic can trigger an early review. Never publish here."""
    from .learning import learn
    if result.get('status')!='recorded':
        return result
    event=result['event']
    row=s.sql("select text from events where id=?",event).fetchone()
    att=json.loads(row[0]).get('attribution',{})
    k=att.get('bucket')
    if not k or not (att.get('remember') or att.get('stage') in ('用户认可','验证有效')):
        return result
    if not att.get('remember') and not ready_groups(s,{k}):
        return result
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(lock(s,'worker'))
        except Block:
            return dict(result,notice='证据已保存，当前正在处理其他任务，下一轮核对')
        items=learn(s,only={k})
        with s.db:
            s.sql('delete from jobs where id=? and data=?','dirty:'+k,pack(event))
            if items:
                put(s,'organize-last',dict(mode='明确记录' if att.get('remember') else '积累达标',
                    date=datetime.date.today().isoformat(),created_count=len(items)))
    return dict(result,created_count=len(items),candidates=[r['id'] for r in items])

def organize(s,today=None):
    from .learning import learn
    today=today or datetime.date.today()
    day=today.isoformat()
    week=today.strftime('%G-%V')
    weekly=job(s,'organize-week')!=week
    dirty={row[0][6:]:row[1] for row in s.sql("select id,data from jobs where id glob 'dirty:*'")}
    ready=None if weekly else ready_groups(s,dirty)
    results=learn(s,only=ready) if weekly or ready else []
    mode='每周整理' if weekly else '积累达标' if ready else '轻量检查' if dirty or job(s,'organize-day')!=day else '无需整理'
    summary=dict(mode=mode,week=week,created_count=len(results))
    with s.db:
        if weekly:
            put(s,'organize-week',week)
        if weekly or ready:
            put(s,'organize-last',dict(summary,date=day))
        if job(s,'organize-day')!=day:
            put(s,'organize-day',day)
        for k,data in dirty.items():
            s.sql('delete from jobs where id=? and data=?','dirty:'+k,data)
    return dict(summary,items=results)
