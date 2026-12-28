"""只接收可信宿主获准提供的短摘要。不读文件、不采集对话，也不调用模型。"""
from datetime import date
from difflib import SequenceMatcher
import re
from unicodedata import normalize

from . import agent_learning as learning, coordination as co
from .agent_policy import names, note, policy
from .core import require, sha
from .evaluate import compare_host


def fingerprint(value):
    require(type(value) is str and re.fullmatch('[0-9a-f]{64}',value),'请传入小写的成果摘要',2)
    return value


def _lines(text):
    require(type(text) is str and len(text)<=8192 and len(text.splitlines())<=128,
            '一次只对比不超过 128 行、8192 字符的同一片段',2)
    return [' '.join(line.split()) for line in text.splitlines() if line.strip()]


def edits(p):
    """仅比较可逐行对照的普通文本。混合来源由宿主按来源切分，无法切分就跳过。"""
    fields={'authorized','author','saved','comparable','before','after','provenance'}
    require(set(p)<=fields and p.get('authorized') is True,'须先授权对比指定成果片段',3)
    if (p.get('author')!='用户' or p.get('saved') is not True or p.get('comparable') is not True
            or p.get('provenance') not in ('用户修订记录','编辑器作者记录')):
        return dict(status='ignored',reason='缺少可靠的本人保存记录、可比版本或明确来源')
    before,after=_lines(p['before']),_lines(p['after'])
    counts=dict(删除=0,改写=0,新增=0,保留=0)
    for op,i,j,k,l in SequenceMatcher(None,before,after,autojunk=False).get_opcodes():
        if op=='equal':
            counts['保留']+=j-i
        else:
            common=min(j-i,l-k)
            counts['改写']+=common
            counts['删除']+=j-i-common
            counts['新增']+=l-k-common
    return dict(status='compared',counts=counts,changed=before!=after)


def _short(value):
    return normalize('NFKC',note(value)).strip(' 。!！')


def _intent(request,before,after,subject):
    """只从可验证的改变提炼方向。数值仅在用户原话明确给出且实际相符时归给用户。"""
    line=_short(request)
    source=co.intent(line)[0]
    if source in ('temporary','execution') or re.search(r'先看|试着|试做|试个|仅限|这一处|别学|不记录',line):
        return None
    if subject in ('按钮','标题','图标','字号','间距'):
        direction=''
        if re.fullmatch(r'(?:请|把|请把)?(?:按钮|标题|图标|字号|间距)?(?:太大了?|再?小一?点|再?缩小(?:一?点)?|调小(?:一?点)?)',line):
            direction='缩小'
        elif re.fullmatch(r'(?:请|把|请把)?(?:按钮|标题|图标|字号|间距)?(?:太小了?|再?大一?点|再?放大(?:一?点)?|调大(?:一?点)?)',line):
            direction='放大'
        exact=re.fullmatch(r'(?:请|把|请把)?(?:按钮|标题|图标|字号|间距)?(?:改为|改到|调到|改成|用)\s*(\d{1,4})\s*(?:像素|px)',line)
        for word in ('按钮','标题','图标','字号','间距'):
            if word in line and word!=subject:
                return None
        def pixels(v):
            m=re.fullmatch(r'\s*(\d{1,4})\s*(?:像素|px)?\s*',v)
            return int(m[1]) if m else None
        old,new=pixels(before),pixels(after)
        if not old or not new or old==new:
            return None
        actual='缩小' if old>new else '放大'
        if exact:
            if int(exact[1])!=new:
                return None
            value=subject+'使用'+str(new)+'像素'
        elif actual==direction:
            value='本场景适当'+direction+subject
        else:
            return None
        return dict(key='prompt',value=value,direction=actual,before=old,after=new,
                    chosen_by='用户' if exact else '执行者')
    if subject!='文本' or source!='ordinary':
        return None
    left,right=_lines(before),_lines(after)
    if not right or left==right:
        return None
    if (re.fullmatch(r'(?:请|帮我)?(?:只留|只保留|只显示|只要|仅保留)(?:第一行|首行)(?:结论)?',line)
            and right==left[:1]):
        return dict(key='format',value='brief',direction='仅保留首行')
    if (re.fullmatch(r'(?:请|帮我)?(?:去重|去掉重复行|删除重复行|合并重复行|移除重复行)',line)
            and right==list(dict.fromkeys(left))):
        return dict(key='workflow',value=['dedupe'],direction='去掉重复行')
    return None


def expire(db,today=None,*,actor=None,rule=None):
    for key,row in list(db.rows('revision')):
        if ((today and (today-date.fromisoformat(row['date'])).days>2)
                or row['id']==actor or (rule and row.get('rule')==rule)):
            db.drop('revision',key)
            db.drop('revision_ref',row['token'])


def _remove_vote(db,row):
    """只撤销由本次变化产生的证据，不删除同一主题的独立任务或原有直接反馈。"""
    key=row.get('rule')
    if not key:
        return
    kind='rule' if db.get('rule',key) else 'topic'
    r=db.get(kind,key)
    if not r or r['proof'].get(row['root'],{}).get('revision')!=row['token']:
        return
    del r['proof'][row['root']]
    info=learning.evidence(db,r)
    if kind=='rule' and not info['eligible']:
        if any(key in v['refs'] for _,v in db.rows('version')):
            from .agent_versions import ban
            ban(db,dict(rule=key,reason='误读更正'))
            return
        db.drop('rule',key)
        kind='topic'
    if r['proof']:
        db.put(kind,key,dict(r,**info))
    else:
        db.drop(kind,key)
        db.drop('dirty',key)


def revise(db,p,today,resolve,owner):
    fields={'authorized','receipts','step','actor','request','artifact','subject','author','cause',
            'scope','generalizable','except','before','after','provenance','saved','comparable'}
    require(set(p)<=fields and p.get('authorized') is True,'仅关联已授权的脱敏修改与执行收据',3)
    found=learning.attributed(db,p,today,resolve)
    if found and not p.get('actor'):
        actors={r['id'] for r in (db.need('receipt',k) for k in p['receipts']) if r['step']==p['step']}
        if len({db.need('target',i)['name'].casefold() for i in actors})<len(actors):
            return dict(status='ambiguous')
    if not found:
        return dict(status='ambiguous')
    receipt,t=found
    actor=t['id']
    area=receipt['area']
    scope=p.get('scope','personal')
    if not receipt['success'] or p.get('cause')!='缺失':
        return dict(status='ignored',reason='先核查执行和归因')
    before,after=p['before'],p['after']
    left,right=_lines(before),_lines(after)
    manual=p.get('author')=='用户'
    diff=None
    if manual:
        diff=edits({k:p[k] for k in ('authorized','before','after','author','saved','comparable','provenance') if k in p})
        if not diff.get('changed'):
            return dict(status='ignored',reason='没有可归属的用户手改')
    elif p.get('author')!='执行者':
        return dict(status='ambiguous')
    require(receipt.get('outcome')==sha(before if manual else after),'修改与实际执行结果不相符',3)
    subject=p.get('subject','文本')
    request=_short(p.get('request','未知'))
    immediate=co.MEMORY.fullmatch(request)
    change=_intent(immediate[1] if immediate else request,before,after,subject)
    lineage=sha([owner,area,co.label(p['artifact']),subject])
    lane=sha([lineage,actor])
    prior=db.get('revision',lane)
    raw=receipt['root']
    root=db.get('root_link',raw,raw)
    if not change or scope=='turn':
        # 已核实同一步骤改了同一稿，即使后稿只试用，也不再为前稿累积证据。
        if (prior and prior['root']==root and prior['after_hash']==sha(left)
                and left!=right and (scope=='turn' or p.get('request'))):
            _remove_vote(db,prior)
            db.drop('revision_ref',prior['token'])
            db.drop('revision',lane)
        return dict(status='ignored',reason='临时、意图不明或执行结果未吻合')
    if manual and change.get('chosen_by'):
        change['chosen_by']='用户手改'
    policy({change['key']:change['value']},t)
    shared=scope in ('project','domain')
    require(scope=='personal' or (shared and change['key']=='workflow' and t['share']
            and p.get('generalizable') is True),'专属格式、私有信息或未核实的场景不得共享',3)
    flags=sorted(names(p.get('except',[])))
    # 同一成果沿用稳定谱系标识，真正独立的交付即使内容一致也应使用不同标识。
    artifact=sha([lineage,right])
    previous=db.get('artifact',artifact)
    if previous and previous!=root:
        require(root==raw and not db.get('root_link',raw),'同一任务不能改归不同成果',3)
        root=previous
    if prior and prior['root']!=root:
        require(prior['after_hash']==sha(left) and not db.get('root_link',raw),
                '成果链不连续，请核实根任务或提供独立的成果编号',3)
        root=prior['root']
    db.put('root_link',raw,root)
    if previous:
        if prior and prior['artifact']!=artifact and prior['after_hash']==sha(left):
            _remove_vote(db,prior)
            db.drop('revision_ref',prior['token'])
            db.drop('revision',lane)
        if prior and prior['artifact']==artifact and raw==prior['task']:
            return _view(prior,True)
        return dict(status='duplicate',tasks=1)
    if prior:
        require(prior['after_hash']==sha(left),'前稿与最近结果不一致，不覆盖当前修改',3)
        _remove_vote(db,prior)
    token=sha([owner,lane,raw,artifact,receipt['snapshot'],scope,flags])
    step=dict(direction=change['direction'],modifier=p['author'])
    if 'before' in change:
        step.update(before=change['before'],after=change['after'],chosen_by=change['chosen_by'])
    history=prior['history'][-7:] if prior else []
    if history:
        history[-1]['corrected']=True
    history.append(step)
    row=dict(id=actor,root=root,task=raw,area=area,step=p['step'],role=receipt['role'],token=token,
             receipt=next(k for k in p['receipts'] if db.need('receipt',k)==receipt),
             date=receipt['date'],artifact=artifact,after_hash=sha(right),before_hash=sha([owner,left]),
             subject=subject,history=history,scope=scope,flags=flags,level='未知',choices=[],
             change=change,verified=False,manual=diff and diff['counts'])
    db.put('artifact',artifact,root)
    if prior:
        db.drop('revision_ref',prior['token'])
    db.put('revision_ref',token,lane)
    db.put('revision',lane,row)
    if immediate:
        return reaction(db,dict(authorized=True,revision=token,message='记住这次改动',scope=scope),
                        today,resolve,owner)
    return _view(row)


def _view(row,duplicate=False):
    return dict(status='recorded',id=row['id'],revision=row['token'],tasks=1,role=row['role'],
                history=row['history'],level=row['level'],verified=row['verified'],scope=row['scope'],
                manual=row['manual'],duplicate=duplicate)


LEVELS=('未知','暂时接受','持续采用','主动复用','明确认可','长期记住')


def _signal(p,row):
    line=_short(p.get('message') or '未知')
    # 新步骤自己的“改为”不能追溯性否定上一成果。
    if (p.get('progressed') is True and re.match(r'^(?:接下来|然后|下一项|下一步)',line)
            and not re.search(r'忘掉|遗忘|撤回|不满意|改回|不要记|别记|这次|不用了|不采用',line)):
        return '暂时接受' if p.get('viewed') is True else '未知'
    if re.fullmatch(r'(?:请)?撤回这次(?:改动|修改|选择)',line):
        return '更正'
    if re.fullmatch(r'(?:请)?(?:撤回|忘掉|遗忘|不再沿用|取消记录|我改主意了)(?:这条|这个|这次)?(?:经验|改动|记录|偏好)?',line):
        return '遗忘' if line.startswith(('忘','遗忘','请忘','请遗忘')) else '撤回'
    if re.fullmatch(r'(?:请|帮我)?(?:(?:记住|记录)(?:这次|这条|这个)?(?:的)?(?:改动|修改|经验|修复|偏好)|(?:长期)?记住)',line):
        return '长期记住'
    if re.fullmatch(r'(?:我)?(?:明确)?(?:认可|满意|确认采用|这就是我要的)(?:这个|这项|这次)?(?:修改|改动|效果|结果)?',line):
        return '明确认可'
    if (co.intent(line)[0] in ('temporary','execution') or
            re.search(r'反悔|误会|误读|理解错|不满意|别沿用|不要沿用|不再使用|改回|还要改|再小|再大|太大|太小|不合适|不喜欢|不对|不要记|不记录|别学|不用了|不采用|取消|还是原来|不认可|还不够|不要这样|改成|改为',line)):
        return '更正'
    if re.fullmatch(r'(?:同场景|其他页面|后续同类任务|其他同类任务|以后)(?:也|都|仍|继续)*(?:照此办理|沿用|复用|照用)(?:这个|这种|这项)?(?:按钮|标题|图标|间距|字号|做法|格式|处理|方案|样式)?',line):
        if '其他页面' in line and row['area']['scene']!='页面':
            return '未知'
        if any(x in line and x!=row['subject'] for x in ('按钮','标题','字号','间距','图标')):
            return '未知'
        return '主动复用'
    if line!='未知' and (co.intent(line)[0]=='unknown' or re.search('自动|复制|保存|离开|没看到|未查看|没看过',line)):
        return '未知'
    if p.get('viewed') is False:
        return '未知'
    if p.get('choice') and p.get('deliberate') is True and 'kept' in p:
        if not p['kept']:
            return '更正'
        opportunity=sha(co.label(p['choice']))
        if opportunity not in row['choices'] and len(row['choices'])<2:
            row['choices'].append(opportunity)
        if len(row['choices'])>=2:
            return '持续采用'
    if p.get('viewed') is True and p.get('progressed') is True:
        return '暂时接受'
    return '未知'


def reaction(db,p,today,resolve,owner):
    require(set(p)<={'authorized','revision','message','viewed','progressed','kept','choice',
                     'deliberate','effective','scope'} and p.get('authorized') is True,
            '只接收授权的后续行为和短反馈',3)
    require(all(type(p[k]) is bool for k in ('viewed','progressed','kept','deliberate','effective') if k in p),
            '未观察到的行为请留空',2)
    token=fingerprint(p['revision'])
    lane=db.get('revision_ref',token)
    require(lane,'变化已过期、被替代或不属于此分区',3)
    row=db.need('revision',lane)
    require(row['token']==token,'修改已被取代',3)
    if row['scope']!='personal':
        require(p.get('scope')==row['scope'],'跨目标学习须再次核对用户指定范围',3)
    else:
        require(p.get('scope','personal')=='personal','不得扩大用户指定范围',3)
    signal=_signal(p,row)
    if signal in ('遗忘','撤回','更正') or p.get('effective') is False:
        if row.get('rule') and signal in ('遗忘','撤回'):
            from .agent_versions import ban
            ban(db,dict(rule=row['rule'],reason=signal))
        else:
            _remove_vote(db,row)
        db.drop('revision',lane)
        db.drop('revision_ref',token)
        return dict(status='revoked',reason='效果未通过' if p.get('effective') is False else signal)
    evidence=dict(receipts=[row['receipt']],actor=row['id'],step=row['step'])
    require(learning.attributed(db,evidence,today,resolve),'来源不明确',3)
    if LEVELS.index(signal)>LEVELS.index(row['level']):
        row['level']=signal
    if p.get('effective') is True:
        row['verified']=True
    result=_view(row)
    result['learning']=dict(status='unconfirmed')
    level=row['level']
    remember=level=='长期记住'
    if remember or (row['verified'] and LEVELS.index(level)>=2):
        change=row['change']
        data=dict(evidence,note=change['direction']+'符合当前场景',cause='缺失',
                  stage='用户认可' if level=='明确认可' else '验证有效' if row['verified'] else '讨论',
                  remember=remember,scope=row['scope'],generalizable=row['scope']!='personal',
                  key=change['key'],value=change['value'],reason='已核对修改方向与实际执行',
                  **{'except':row['flags']})
        behavior=dict(behavior=level,revision=token,artifact=row['artifact'],before_hash=row['before_hash'])
        result['learning']=learning.feedback(db,data,today,resolve,behavior=behavior)
        if result['learning'].get('rule'):
            row['rule']=result['learning']['rule']
    db.put('revision',lane,row)
    return result


def _verdict(report,before,after):
    """效果与预算分开判定。未观察到纠正次数时不能当作零。"""
    usage=report['usage']
    delta=usage['delta']['passed_count']
    if delta<0 or (None not in (before,after) and after>before):
        return '退化'
    if None in (before,after) or not usage['after']['passed_count']:
        return '证据不足'
    if delta>0 or after<before:
        return '有改善'
    return '无变化'


def track(db,p,today,resolve,owner):
    """配对来自同一个后续任务。实际执行收据固定右侧版本，左侧由可信宿主提供。"""
    fields={'id','authorized','previous','version','receipt','source','before','after'}
    require(set(p)==fields and p['authorized'] is True and p['source'] in ('live','replay'),
            '仅接受获准、区分实测与回放的单次配对',3)
    i=p['id']
    version=p['version']
    live=db.need('target',i)
    v=db.need('version',version)
    require(live['head']==version and v['id']==i and v['parent']==p['previous'] and v['parent'],
            '请核对当前实例和实际相邻版本',3)
    receipt=db.need('receipt',p['receipt'])
    found=learning.attributed(db,dict(actor=i,step=receipt['step'],receipts=[p['receipt']]),today,resolve)
    require(found and receipt['id']==i,'找不到该执行者的后续任务',3)
    raw=receipt['root']
    root=db.get('root_link',raw,raw)
    require(not db.get('blind_root',root) and all(root not in db.get('rule',rid,{}).get('proof',{}) for rid in v['refs']) and
            all(sha(c['family']) not in (raw,root) for _,c in db.rows('case') if c['id']==i),
            '学习任务与回归用例不能重复充当后续任务',5)
    pair={}
    rework={}
    for side in ('before','after'):
        require(type(p[side]) is dict,'请提供同一任务前后的已核实数据',2)
        row=p[side].copy()
        count=row.pop('rework',None)
        require(count is None or type(count) is int and 0<=count<=10000,'返工次数应是实际观察值或未知',2)
        require(row.get('task')==raw,'对照不属于这次实际执行',3)
        rework[side]=count
        pair[side]=row
    require(receipt['success'] or pair['after'].get('passed') is False,'执行失败不能记为效果通过',5)
    source=p['source']
    key=sha([owner,i,version,root])
    old=db.get('tracked',key)
    stamp=sha([source,pair,rework])
    require(old is None or old['stamp']==stamp,'同一后续任务不能更换结果或重复计数',3)
    summary=db.get('meter','followup:impact:'+version,{})
    if old:
        return dict(id=i,duplicate=True,impact=summary,verdict=old['verdict'],decision=summary[source]['decision'])
    report=compare_host(db,i,['track',version,source,root],[pair])
    result=_verdict(report,**rework)
    outcome='block' if result=='退化' else report['decision']
    if result=='证据不足' and outcome=='pass':
        outcome='review'
    totals=summary.setdefault(source,dict(tasks=0,decision='pass',counts={}))
    totals['tasks']+=1
    totals['counts'][result]=totals['counts'].get(result,0)+1
    totals['decision']=max([totals['decision'],outcome],key=('pass','review','block').index)
    # 数值与来源分开累计，保留最差判定，不以总分冲销单项退化。
    for side in ('before','after'):
        usage=report['usage'][side]
        total=totals.setdefault(side,{})
        for name,value in dict(passed=usage['passed_count'],rework=rework[side],
                               elapsed_ms=usage['elapsed_ms'],tokens=usage['tokens']).items():
            last=total.get(name,0)
            total[name]=None if None in (value,last) else last+value
    db.put('meter','followup:impact:'+version,summary)
    db.put('tracked',key,dict(stamp=stamp,verdict=result,decision=outcome))
    if source=='live':
        db.put('meter','observed:'+i,True)
    return dict(id=i,version=version,source=source,impact=summary,decision=totals['decision'],
                verdict=result,duplicate=False,comparison=report,rework=rework,
                advice=('须复核并单独回滚或停用该目标' if totals['decision']=='block'
                        else '先核实额外成本或缺失证据' if totals['decision']=='review'
                        else '保留当前适用范围'))


def demo():
    """仅限合成演示。预览后自动核准只发生在这个临时分区。"""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from .agents import Client, local_text

    with TemporaryDirectory(prefix='修改对照 ') as tmp:
        c=Client(Path(tmp).resolve()/'vault','甲','示例')
        area=dict(domain='设计',ability='布局',scene='页面')
        text=dict(domain='写作',ability='汇总',scene='交付')

        def fixture(op,**p):
            draft=c.request(op,p)
            require(draft.get('status') not in ('blocked','review'),'演示未通过回归',5)
            return c.request(op,p,apply=True,digest=draft['digest'])

        def adjust(task,scene,subject,request,before,after,**options):
            event=dict(authorized=True,artifact=task,subject=subject,request=request,
                       before=before,cause='缺失',**options)
            call=c.invoke('助手',task,scene,after,local_text,capture=True,change=event)
            return call['change']['revision']

        fixture('register',id='助手',name='示例助手',platform='本机',kind='agent',access='owned',
                mode='review',confirm=False,areas=[area,text],author='原版')
        adjust('首页',area,'按钮','太大了','48','40')
        token=adjust('首页',area,'按钮','再小一点','40','36')
        weak=fixture('reaction',revision=token,authorized=True,viewed=True,progressed=True,
                     message='接下来改导航栏')
        for index in range(3):
            task='独立汇总'+str(index)
            token=adjust(task,text,'文本','只保留第一行',task+'\n过程',task,**{'except':['明细']})
            if index==0:
                for choice in ('审阅后选择保留','交付前再选保留'):
                    event=fixture('reaction',revision=token,authorized=True,choice=choice,
                                  kept=True,deliberate=True,effective=True)
            else:
                event=fixture('reaction',revision=token,authorized=True,message='同场景也沿用这个做法',
                              effective=True)
        rule=event['learning']['rule']
        for family,flags,expected in [('普通',[],'已完成'),('例外',['明细'],'已完成\n过程')]:
            fixture('case',id='助手',area=text,family=family,flags=flags,
                    input='已完成\n过程',expect=dict(output=expected))
        task='后续交付'
        source='检查通过\n详细步骤'
        before=c.invoke('助手',task,text,source,local_text)
        decision=fixture('enable',id='助手',rule=rule)
        after=c.invoke('助手',task,text,source,local_text,capture=True)
        details=c.invoke('助手','单独明细',text,source,local_text,flags=['明细'])
        def measure(call):
            correct=call['output']=='检查通过'
            return dict(task=sha(task),conditions=sha([source,text,'首行']),passed=correct,
                        elapsed_ms=call['elapsed_ms'],input_tokens=call['input_tokens'],
                        output_tokens=call['output_tokens'],rework=int(not correct))
        report=fixture('track',id='助手',authorized=True,source='replay',previous=before['version'],
                       version=after['version'],receipt=after['receipt'],before=measure(before),after=measure(after))
        bad=c.request('upgrade',dict(id='助手',previous='原版',author='新版',base={'workflow':['number']}))
        require(bad.get('status')=='blocked' and before['output']==details['output']==source
                and after['output']=='检查通过' and report['verdict']=='有改善'
                and c.request('plan',dict(id='助手',area=text))['version']==after['version'],
                '修改演示结果与预期不一致',5)
        return dict(button=dict(history=weak['history'],level=weak['level'],tasks=weak['tasks']),
                    evidence=event['learning']['tasks'],controls_passed=decision['test']['groups'],
                    before=before['output'],after=after['output'],details=details['output'],
                    impact=report['impact'],verdict=report['verdict'],regression=bad['status'])
