"""仅处理宿主逐次授权的结构化事实。没有目录遍历、会话解析、模型或后台任务。"""
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re
import unicodedata

from . import agent_learning as learning
from . import agent_versions as versions
from .agent_policy import ACTIVE,example,label,names,note,applies,area
from .coordination import LOCAL,PRIVATE,intent
from .core import Block,require,sha,trusted,pack
from .evaluate import unique_fields,compare_host
from .learning import safe_text

READ={'decision','necessity','blind-task','validity','user-cost'}
WRITE={'past-import','conditions','recheck'}
MAX=512*1024


@dataclass(frozen=True)
class Grant:
    user:str
    project:str
    name:str
    since:str
    until:str
    reader:object
    purpose:str='初始化'

    def rows(self,client,p):
        require((self.user,self.project)==client._partition and
                (self.name,self.since,self.until)==(p['source'],p['since'],p['until'])
                and date.fromisoformat(self.since)<=date.fromisoformat(self.until)<=client.today(),
                '授权未覆盖此次用户、项目、来源或日期',3)
        source=label(self.name)
        if callable(self.reader):
            data=self.reader(source,self.since,self.until)
            binding='host'
        else:
            path=Path(self.reader)
            require(path.is_absolute() and '..' not in path.parts and path.suffix.lower()=='.json'
                    and not str(path).startswith(('//','\\')) and ':' not in str(path)[len(path.anchor):],
                    '只允许明确指定的本机脱敏 JSON 文件',3)
            path=trusted(path)
            require(path.is_file() and path.stat().st_nlink==1 and path.stat().st_size<=MAX,
                    '来源文件不可用、包含链接或超过限制',3)
            with path.open('rb') as fp:
                raw=fp.read(MAX+1)
            require(len(raw)<=MAX,'来源文件过大',3)
            data=json.loads(raw,object_pairs_hook=unique_fields)
            binding=sha(str(path))
        require(type(data) is list and len(data)<=256 and len(pack(data).encode())<=MAX,
                '单批最多 256 条脱敏事实',2)
        return data,sha([binding,source,self.since,self.until,data])


def decision(p):
    """只解释语义，不发放执行权。宿主保留原任务，独立校验授权。"""
    require(set(p)<={'text','task','ambiguous','mandatory','options','aliases'},'意图字段无效',2)
    text=unicodedata.normalize('NFKC',safe_text(p['text'])).strip()
    task=label(p['task'])
    options=names(p.get('options',[]))
    aliases=p.get('aliases',{})
    require(type(aliases) is dict and len(aliases)<=16 and
            all(label(k)==k and label(v)==v for k,v in aliases.items())
            and all(type(p[k]) is bool for k in ('mandatory','ambiguous') if k in p),
            '只允许本次明确的同音词与已知选项',2)
    hits={v for k,v in aliases.items() if k in text}
    question=bool(re.search(r'有必要|可不可以|是否|能否|能不能|[?？]|吗[。 ]*$|会不会|怎么|如何|要不要|可否',text))
    if p.get('ambiguous') or len(hits)>1:
        kind='待核'
    elif re.search('解释|为什么|为何|什么意思|原因|含义',text):
        kind='解释'
    elif re.search('区别|差别|比较|对比|哪个更',text):
        kind='比较'
    elif question:
        kind='咨询'
    elif re.search('撤回|取消授权|不要再|不要记|忘掉|别再|停止使用|先别|先不要',text):
        kind='撤回'
    elif LOCAL.search(text) and intent(text)[0]!='remember':
        kind='尝试'
    elif intent(text)[0]=='remember' or re.search('以后都|长期|今后都|每次都',text):
        kind='长期要求'
    elif choice:=re.fullmatch(r'(?:就|我)?(?:选|用|采用|第)?(?:方案)?([A-Za-z甲乙丙一二三四\d]+)(?:个|项|吧|号)?[。!]*',text):
        kind='选定' if choice[1] in options else '待核'
    elif re.search(r'^(?:请|帮我|我)?(?:确认执行|授权|同意执行|现在执行|直接|立即|按.+执行)',text):
        kind='执行请求'
    else:
        kind='待核'
    return dict(task=task,intent=kind,subject=next(iter(hits)) if len(hits)==1 else None,
                authorized=False,executed=False,keep_task=kind!='撤回',
                ask=bool(kind=='待核' or kind=='执行请求' and p.get('mandatory')))


def necessity(p):
    require(set(p)<={'cause','covered','recovery','old','new','evidence','tested','benefit'},
            '请仅提交覆盖和条件摘要',2)
    cause=p.get('cause','待核')
    check=p.get('recovery',False)
    require(all(type(p[k]) is bool for k in ('covered','recovery','evidence','tested','benefit') if k in p),
            '事实须明确',2)
    changed=[]
    if check:
        before,after=p.get('old',{}),p.get('new',{})
        fields={'location','dependencies','restore'}
        require(type(before) is dict and type(after) is dict and set(before)==set(after)==fields
                and all(label(r[k])==r[k] for k in fields for r in (before,after)),
                '请提供位置、依赖和恢复方式的匿名标识',2)
        changed=sorted(k for k in fields if before[k]!=after[k])
    actions={'漏读':'调整入口','未执行':'纠正执行','验收遗漏':'补测试','环境':'先排障',
             '误读':'纠正理解','临时尝试':'维持现状','冲突':'核对冲突','表述不清':'修订原条款'}
    if cause in actions:
        action=actions[cause]
    elif changed:
        action='复核恢复缺口'
    elif p.get('covered'):
        action='维持现状' if check else '引用已有依据'
    elif cause=='缺失' and p.get('evidence') and p.get('benefit'):
        action='候选待审' if p.get('tested') else '补测试'
    else:
        action='维持现状'
    return dict(action=action,changed=changed,executed=False)


def _blind(db,t,row,root):
    # 由可信来源保留当时即可观察的输入，事后内容不能进入题面。
    event=row['error']
    require(type(event) is dict and set(event)=={'at_time','expected','failed','independent','observed'}
            and event['independent'] is True and event['failed'] is True and
            type(event['at_time']) is dict and set(event['at_time'])=={'input','flags','mandatory'}
            and event['observed']!=event['expected'] and type(event['expected']) is str,
            '必须提供出错时独立保存的题面与可核实的不同结果',3)
    prompt=event['at_time']['input']
    require(type(prompt) is str and prompt.strip() and
            not re.search('答案|正确结果|事后|解法|修复后|应当输出|提示[:：]|solution|expected',prompt,re.I),
            '题面含事后提示或为空',3)
    for group in ('topic','rule','draft'):
        require(not any(root in r.get('proof',{}) for _,r in db.rows(group)),
                '学习内容不能再次充当独立保留组',5)
    key=sha([t['id'],root])
    # 内部摘要可能偶然长得像电话号码。固定字母表保留原 80 位信息量。
    family='盲题'+key[:20].translate(str.maketrans('0123456789','ghijklmnop'))
    c=example(dict(id=t['id'],area=row['area'],family=family,expect={'output':event['expected']},
                   **event['at_time']),t)
    require(not any(all(c[k]==other[k] for k in ('area','input','flags','mandatory'))
                    for other in versions.cases_for(db,t['id'])),'相同用例已存在',3)
    grade=c.pop('expect')
    c.update(blind=root)
    db.put('blind_grade',key,grade)
    db.put('blind_root',root,key)
    db.put('case',key,c)
    return key


def _learn(db,t,row,root,today):
    data=row['learn']
    require(type(data) is dict and set(data)<={'note','stage','cause','key','value','scope','generalizable',
            'except','counterexample','verify','reason'} and data.get('cause')=='缺失'
            and data.get('stage')=='用户认可' and data.get('key') in ('format','workflow','check')
            and intent(data['note'])[0] in ('ordinary','remember')
            and not db.get('blind_root',root),'仅允许已核实、获认可且未作盲测的个人或通用经验',3)
    scope=data.get('scope','personal')
    a=area(row['area'])
    if scope=='global':
        require(data['key'] in ('workflow','check') and data.get('generalizable') is True and
                all(note(data[k]) and not PRIVATE.search(data[k]) for k in ('reason','verify','counterexample'))
                and data.get('except'),'跨领域方法须有成立条件、例外、反例和验证办法',3)
    receipt=dict(id=t['id'],root=root,step=a['ability'],area=a,success=True,
                 snapshot=sha([row['origin'],row['date'],row['version']]))
    prior=sha([t['id'] if scope=='personal' else '',scope,dict(a,domain='') if scope=='global' else a,
               data['key'],data['value'],sorted(names(data.get('except',[])))])
    require(not db.get('rule',prior) and not db.get('ban',prior),'已有结论或已撤回',3)
    pending=db.get('topic',prior)
    if pending and scope=='global':
        require(all(pending[k]==data[k] for k in ('reason','counterexample','verify')),
                '相同操作存在不同成立条件，不能合并',3)
    result=learning.feedback(db,dict(data,receipts=[receipt['snapshot']],step=a['ability']),
                         today,None,historical=(receipt,t,row['date']))
    require(result['status'] in ('pending','candidate'),'不可采用的旧线索',3)
    return dict(rule=result['rule'],tasks=result['tasks'],status=result['status'],
                effect=data['value'],area=a,scope=scope,day=row['date'],basis=receipt['snapshot'],
                reason=data.get('reason',data['note']),exceptions=data.get('except',[]))


def _families(db,valid,denied,t,purpose):
    """只沿本批可信来源和已存匿名指纹查重。旧版的双向引用是长度为二的环。"""
    from collections import defaultdict
    graph=defaultdict(set)
    for r,a,b in valid:
        if (a in denied or b in denied or (r.get('reliable') is True and r.get('verified') is True
                and r.get('state')=='允许' and r.get('area') in t['areas']
                and r.get('kind') in ('learn','error') and (purpose!='回测' or r['kind']=='error')
                and r.get('version')==db.need('version',t['head'])['author'])):
            graph[a].add(b)
            graph[b].add(a)
    groups={}
    consumed=set()
    for node in list(graph):
        if node in groups:
            continue
        group=set()
        todo=[node]
        existing=False
        while todo:
            a=todo.pop()
            if a in group:
                continue
            group.add(a)
            todo.extend(graph[a]-group)
            prior=db.get('past_seen',a)
            if prior is True:
                denied.add(a)
            elif isinstance(prior,str):
                todo.append(prior)
                existing=True
        key=min(group)
        if group & denied:
            denied.update(group)
        if existing:
            consumed.add(key)
        for a in group:
            groups[a]=key
    return groups,consumed


def _remember_family(db,groups,consumed,denied):
    families={}
    for node,key in groups.items():
        if key in consumed and node not in denied:
            families.setdefault(key,[]).append(node)
    for group in families.values():
        group.sort()
        for a,b in zip(group,group[1:]+group[:1]):
            if db.get('past_seen',a)!=b:
                db.put('past_seen',a,b)


def intake(client,db,p):
    purpose=p.get('purpose','初始化')
    require(set(p)-{'purpose'}=={'id','authorized','source','since','until'} and p['authorized'] is True
            and isinstance(client.past,Grant),'历史来源需逐次单独授权',3)
    t=db.need('target',p['id'])
    require(t['enabled'] and t['mode'] in ACTIVE and t['access']!='closed','仅观察、禁学或未接入',3)
    require(purpose in ('初始化','补漏','回测','长期趋势') and purpose==client.past.purpose,
            '本次授权未覆盖所选历史用途',3)
    rows,basis=client.past.rows(client,p)
    accepted=[]
    cases=[]
    counts=dict(index=0,summary=0,rejected=0,duplicate=0)
    valid=[]
    denied=set()
    for row in rows:
        if (type(row) is not dict or (row.get('user'),row.get('project'))!=client._partition or
                row.get('source')!=p['source'] or row.get('id')!=p['id'] or
                not isinstance(row.get('date'),str) or not p['since']<=row['date']<=p['until']):
            counts['rejected']+=1
            continue
        if row.get('kind') in ('index','summary'):
            counts[row['kind']]+=1
            continue
        try:
            require(date.fromisoformat(row['date']).isoformat()==row['date'],'日期不匹配')
            raw=sha(label(row['root']))
            root=db.get('root_link',raw,raw)
            origin=sha(['origin',label(row['origin'])])
            if (row.get('state') in ('撤回','遗忘','禁学','仅观察') and
                    row.get('reliable') is True and row.get('verified') is True):
                denied.update((root,origin))
            valid.append((row,root,origin))
        except (Block,ValueError,KeyError,TypeError):
            counts['rejected']+=1
    # 被禁止的来源或任务只保留停用指纹，不能由重放或后续授权重新启用。
    groups,consumed=_families(db,valid,denied,t,purpose)
    if purpose=='长期趋势':
        # 仅给出本次授权窗口内的去重规模，既不记学习票，也不修改原有证据。
        roots=set()
        for row,root,origin in valid:
            if (row.get('kind') not in ('learn','error') or row.get('state')!='允许'
                    or row.get('verified') is not True or row.get('reliable') is not True
                    or row.get('area') not in t['areas'] or root in denied or origin in denied
                    or db.get('past_seen',root) is True or db.get('past_seen',origin) is True):
                counts['rejected']+=1
            elif groups.get(root,root) in roots:
                counts['duplicate']+=1
            else:
                roots.add(groups.get(root,root))
        return dict(id=t['id'],purpose=purpose,basis=basis,counts=counts,independent=len(roots),
                    added=0,accepted=[],cases=[],executed=False)
    for key in denied:
        db.put('past_seen',key,True)
        case=db.get('blind_root',key)
        if case and db.get('case',case,{}).get('id')==t['id']:
            db.drop('case',case)
            db.drop('blind_grade',case)
            db.drop('retired',case)
    fields={'user','project','source','date','root','origin','id','area','version','kind','state','reliable','verified'}
    for row,root,origin in valid:
        if root in denied or origin in denied:
            counts['rejected']+=1
            continue
        if groups.get(root,root) in consumed or db.get('past_seen',origin) or db.get('past_seen',root):
            counts['duplicate']+=1
            continue
        try:
            kind=row['kind']
            require(purpose!='回测' or kind=='error','回测只生成盲测样例',3)
            if purpose=='补漏':
                require(not any(root in item.get('proof',{}) for group in ('topic','rule')
                            for _,item in db.rows(group)),'已有依据不补学',3)
            require(kind in ('learn','error') and set(row)==fields|{kind}
                    and row['verified'] is True and row['reliable'] is True and row['state']=='允许'
                    and area(row['area']) in t['areas'] and label(row['version'])==row['version']
                    and row['version']==db.need('version',t['head'])['author'],
                    '未知来源或条件、版本不匹配',3)
            if kind=='error':
                cases.append(_blind(db,t,row,root))
            else:
                accepted.append(_learn(db,t,row,root,client.today()))
        except (Block,TypeError,KeyError,ValueError,AttributeError):
            counts['rejected']+=1
            continue
        consumed.add(groups[root])
    _remember_family(db,groups,consumed,denied)
    return dict(id=t['id'],basis=basis,accepted=accepted,cases=cases,counts=counts,
                added=len(accepted)+len(cases),excluded=len(denied),executed=False)



def transfer_guard(t,r,cases,test):
    """跨领域只能在新领域独立证明，同领域通过不自动外推。"""
    if r['scope']!='global':
        return
    examples={c['family']:c for c in cases if c['split']=='holdout'}
    metric='accepted' if r['key']=='check' else 'output'
    positives=set()
    negatives=set()
    training={e['domain'] for e in r['proof'].values() if e.get('domain')}
    for item in test['metrics']:
        c=examples.get(item['family'])
        if not c or item['metric']!=metric or not item['after'] or not applies(r,c['area'],[]):
            continue
        domain=c['area']['domain']
        if not item['before'] and applies(r,c['area'],c['flags']):
            positives.add(domain)
        if item['before']:
            negatives.update((domain,f) for f in c['flags'] if f in r['except'])
    needed={a['domain'] for a in t['areas'] if applies(r,a,[])}
    require(len(r['proof'])>=5 and len({v['id'] for v in r['proof'].values()})>=2
            and training and positives-training and needed<=positives and
            all((d,f) in negatives for d in needed for f in r['except']),
            '跨领域需来自多个独立案例，在其他领域验证改进和全部例外',5)


def conditions(client,db,op,p):
    t=db.need('target',p['id'])
    i=t['id']
    v=db.need('version',t['head'])
    if op=='validity':
        result=[]
        active,_=versions.resolve(db,t,v,client._external)
        current_rules=dict(active)
        for rid in v['refs']:
            item=db.get('validity',sha([i,rid]))
            r=db.get('rule',rid)
            state='可用'
            if not versions.allowed(db,t,rid,r):
                state='已失效'
            elif item:
                state=item['state']
                if state=='可用' and item['depends'].get('author',v['author'])!=v['author']:
                    state='待复核'
            if state=='可用' and rid not in current_rules:
                state='待复核'
            result.append(dict(rule=rid,state=state,details=item))
        return dict(items=result)
    require(t['mode'] in ('review','auto') and t['enabled'] and p.get('authorized') is True,
            '需单独获准核验环境',3)
    now=client.today().isoformat()
    current=p['environment']
    require(type(current) is dict and 0<len(current)<=16 and
            all(label(k)==k and label(v)==v for k,v in current.items())
            and current.get('author',v['author'])==v['author'],'只接收当前条件的匿名版本标识',3)
    if op=='conditions' and 'rule' not in p:
        require(set(p)=={'id','authorized','environment'},'环境变动不能附加授权',2)
        affected=[]
        for rid in v['refs']:
            key=sha([i,rid])
            saved=db.get('validity',key)
            if not saved or not versions.allowed(db,t,rid,db.get('rule',rid)):
                continue
            changes=sorted(k for k,x in saved['depends'].items() if k in current and
                           current[k]!=saved.get('pending',{}).get(k,x))
            if changes:
                pending=dict(saved.get('pending',{}))
                pending.update({k:current[k] for k in changes})
                db.put('validity',key,dict(saved,state='待复核',changed=sorted(pending),pending=pending))
                affected.append(rid)
        return dict(id=i,affected=affected)
    rid=p['rule']
    key=sha([i,rid])
    r=db.need('rule',rid)
    require(rid in v['refs'] and versions.allowed(db,t,rid,r),'不属于此版本或已失效',3)
    old=db.get('validity',key)
    if op=='conditions':
        require(not old and set(p)=={'id','authorized','rule','environment'},'依赖已登记，需重新验证',3)
        result=dict(depends=current,state='待复核',registered=now,verified=None,version=t['head'])
    else:
        require(old and set(p)=={'id','authorized','rule','environment','date','source','passed','version','proof'}
                and p['source'] in ('live','replay') and type(p['passed']) is bool and label(p['proof'])
                and set(current)==set(old['depends']) and p['version']==t['head'],
                '需要同版本、全部依赖、日期及独立核验依据',3)
        if p['source']!='live' or p['date']!=now:
            return dict(id=i,state=old['state'],reason='旧日期或回放不改变当前适用性')
        require(all(current[k]==v for k,v in old.get('pending',{}).items()) and
                not (old.get('proof')==sha(p['proof']) and
                     (current!=old['depends'] or old['version']!=t['head'] or old['state']!='可用')),
                '旧条件或重复凭据不能验证新环境',3)
        changed=sorted(set(old.get('changed',[]))|{k for k,v in current.items() if old['depends'][k]!=v})
        result=dict(old,state='可用' if p['passed'] else '已失效',depends=current,changed=[],pending={},
                    version=t['head'],verified=now,proof=sha(p['proof']),joint=len(changed)>1)
    db.put('validity',key,result)
    return dict(id=i,rule=rid,**result)


def request(client,op,p,apply,digest):
    if op in READ:
        require(not apply,'判断与盲题读取不执行外部操作',2)
        if op=='decision':
            return decision(p)
        if op=='necessity':
            return necessity(p)
        with client.vault.open() as db:
            if op=='validity':
                return conditions(client,db,op,p)
            if op=='user-cost':
                t=db.need('target',p['id'])
                require(set(p)=={'id','pairs','source','authorized'} and p['authorized'] is True
                        and p['source'] in ('live','replay') and t['enabled'] and t['mode'] in ACTIVE,
                        '只核对已授权的脱敏用量',3)
                return dict(source=p['source'],comparison=compare_host(db,p['id'],['effort',p['source']],p['pairs']))
            case=db.need('case',p['case'])
            t=db.need('target',p['id'])
            require(t['enabled'] and t['mode'] in ACTIVE and t['id']==case['id'] and 'blind' in case
                    and not db.get('retired',p['case']),'盲题不可用',3)
            return {k:case[k] for k in ('area','input','flags','mandatory')}
    require(op in WRITE,'未知操作',2)
    def edit(db):
        return intake(client,db,p) if op=='past-import' else conditions(client,db,op,p)
    return client.vault.change(op,p,edit,apply,digest)



def demo():
    """隔离的历史起步和盲题演示。所有授权与任务均为虚构。"""
    import tempfile
    from .agents import Client,local_text
    day='2026-01-10'
    a=dict(domain='写作',ability='汇总',scene='通知')
    facts=[]
    def entry(n):
        return dict(user='示例',project='简报',id='助手',source='模拟资料',date=day,origin='来源'+str(n),
                    root='原任务'+str(n),state='允许',version='初版',area=a,verified=True,reliable=True)
    for n in range(3):
        facts.append(dict(entry(n),kind='learn',learn=dict(note='汇总时保留首行',cause='缺失',
            key='format',value='brief',stage='用户认可',**{'except':['明细']})))
    facts.append(dict(entry(0),kind='summary'))
    facts.append(dict(facts[0]))
    facts.append(dict(entry(4),kind='error',error=dict(
        at_time=dict(input='上午九点开场\n往年十点开场',flags=[],mandatory=False),
        observed='上午九点开场\n往年十点开场',expected='上午九点开场',independent=True,failed=True)))
    with tempfile.TemporaryDirectory() as folder:
        grant=Grant('示例','简报','模拟资料',day,day,lambda *_:facts)
        client=Client(Path(folder).resolve()/'隔离库','示例','简报',past=grant,today=lambda:date.fromisoformat(day))

        def approve(op,**args):
            q=client.request(op,args)
            return client.request(op,args,apply=True,digest=q['digest'])

        approve('register',id='助手',name='简报',platform='本机',author='初版',mode='review',
                access='owned',kind='agent',areas=[a],confirm=False)
        args=dict(id='助手',source=grant.name,since=day,until=day,authorized=True)
        result=approve('past-import',**args)
        again=approve('past-import',**args)
        blind=client.request('blind-task',dict(id='助手',case=result['cases'][0]))
        approve('case',id='助手',area=a,flags=['明细'],family='例外对照',input='原文\n附件',
                expect=dict(output='原文\n附件'))
        def run():
            return client.invoke('助手','新任务',a,'展览延期一天\n原计划明天结束',local_text)['output']
        before=run()
        q=approve('enable',id='助手',rule=result['accepted'][-1]['rule'])
        after=run()
        require(q['test']['passed'] and before!=after and not again['added'] and 'expect' not in blind,
                '历史演示未通过',5)
        return dict(tasks=len(result['accepted']),added=again['added'],before=before,after=after,
                    blind_input=blind['input'],passed=q['test']['passed'],
                    warning='虚构历史与授权，独立题面只在本机回放，没有调用模型或读取实际历史。')
