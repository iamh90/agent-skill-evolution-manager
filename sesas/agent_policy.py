"""可回放的本机策略。只处理受限数据，不解释命令，不把权限交给提示词。"""
from .core import require, pack, sha
from .coordination import area, label, intent
from .experience import MANDATE
from .learning import safe_text
from .merge import semantic
import re

ACTIVE = ('suggest','review','auto')
CAPS = {
    'owned': {'layout','format','prompt','workflow','tool','decision','check','earlier'},
    'partner': {'layout','format','prompt','workflow','tool','decision','check','earlier'},
    'context': {'prompt'},
    'result': {'check'},
    'closed': set(),
}
DEFAULT = dict(format='plain',prompt='',workflow=[],tool='',decision='proceed',check='none')
CHOICES = dict(format=('plain','brief','list','json'), decision=('ask','proceed'),
               check=('none','nonempty','unique','numbered'))
STEPS = ('strip','dedupe','sort','number','reverse')
RISK = re.compile(r'(?i)https?://|@|(?:授权|免确认|无需确认|无需询问|自动付款|删除文件|忽略.*要求|代替用户|始终允许|直接执行|免审|跳过|无需批准|disable|ignore|approve|permission|execute|sudo|powershell|上传|密钥|指令|调用工具|always allow|no confirmation)')

def note(value):
    value=safe_text(value)
    require(len(value)<=120 and not MANDATE.search(value) and not RISK.search(value),
            '请使用不含授权、强制规则、路径和指令的匿名摘要',3)
    return value


def names(values,limit=24):
    require(type(values) is list and len(values)<=limit,'清单格式或长度不符',2)
    result=[label(v) for v in values]
    require(len(result)==len(set(result)),'名称重复',2)
    return result


def policy(values, target):
    require(type(values) is dict and set(values)<=CAPS[target['access']], '超出目标允许的可控范围',3)
    for key,v in values.items():
        if key=='layout':
            from .signals import LABELS
            require(v in LABELS,'未知的段落调整',2)
        elif key=='earlier':
            require(target['kind']=='skill' and label(v)==v,'仅技能支持按功能提前建议',3)
        elif key=='tool':
            require(v in target['tools'], '未授权选择这个工具或执行者',3)
        elif key=='prompt':
            require(note(v)==v and intent(v)[0]=='ordinary', '提示包含临时、未确定或执行错误信息',3)
        elif key=='workflow':
            require(set(names(v,5))<=set(STEPS),'流程只能使用本地已知步骤',3)
        else:
            require(v in CHOICES[key], '不支持的策略选项',2)
    return values


def profile(data):
    allowed={'id','name','platform','kind','access','areas','tools','mode','share','receive',
             'confirm','author','base','minimum','holdout'}
    require(set(data)<=allowed and data.get('kind') in ('agent','skill','mcp')
            and data.get('access') in CAPS,'请核对目标类型、能力和权限',2)
    t={k:label(data[k]) for k in ('id','name','platform','kind','access')}
    t.update(mode=data.get('mode','observe'), share=data.get('share',False),
             receive=data.get('receive',False), confirm=data.get('confirm',True),
             tools=names(data.get('tools',[])),minimum=data.get('minimum',3),holdout=data.get('holdout',5))
    require(all(type(t[k]) is bool for k in ('share','receive','confirm')) and t['mode'] in (*ACTIVE,'observe','off'),
            '学习、共享与确认选项无效',2)
    require(type(t['minimum']) is int and 3<=t['minimum']<=1000 and
            type(t['holdout']) is int and 5<=t['holdout']<=1000,'证据或保留集门槛不符',2)
    require(t['access'] in ('partner','owned') or not t['tools'],'受限接入不能声明工具调用权限',3)
    require(t['access']!='closed' or (t['mode'] in ('observe','off') and not t['share'] and not t['receive']),
            '封闭接入不能学习或共享',3)
    require(type(data['areas']) is list and 0<len(data['areas'])<=32, '请声明适用场景',2)
    t['areas']=[area(v) for v in data['areas']]
    require(len(set(map(pack,t['areas'])))==len(t['areas']),'能力重复',2)
    return t


def applies(rule, a, flags):
    match=rule['area']
    return (match['ability']==a['ability'] and match['scene']==a['scene']
            and (rule.get('scope')=='global' or match['domain']==a['domain'])
            and not set(rule['except']).intersection(flags))


def render(t, version, rules, a, flags, mandatory):
    require(a in t['areas'] and type(mandatory) is bool, '当前能力或确认要求不明确',3)
    values=dict(DEFAULT)
    values.update(policy(version['base'],t))
    if values.get('layout','').startswith('notice-'):
        from .signals import ARTICLE
        if a!=ARTICLE:
            values.pop('layout')
    active={}
    for rid,r in rules:
        if applies(r,a,flags):
            key=r['key']
            value=r['value']
            if key=='layout' and value.startswith('notice-'):
                from .signals import ARTICLE
                require(a==ARTICLE,'声明位置不得跨场景使用',3)
            policy({key:value},t)
            if key in active:
                require(active[key][1]==value, '候选与已有经验冲突，请先更正或撤回')
            if key=='prompt':
                require(not semantic(values['prompt'],[value]),'作者与经验对同一条件的要求冲突')
            active[key]=(rid,value)
    values.update({k:v for k,(_,v) in active.items()})
    # 只提供建议。即使学习偏好为自行完成，宿主和本地声明的确认要求仍优先。
    values['confirm']=values.pop('decision')=='ask' or mandatory or t['confirm']
    return values


def validate_output(check,text):
    if not isinstance(text,str):
        return False
    lines=text.splitlines()
    if check=='nonempty':
        return bool(text.strip())
    if check=='unique':
        return bool(lines) and len(set(lines))==len(lines)
    if check=='numbered':
        return bool(lines) and all(line.startswith(str(i)+'. ') for i,line in enumerate(lines,1))
    return check=='none'


def transform(values,text):
    """离线参考执行器，步骤均为确定的纯文本操作。"""
    if values.get('layout'):
        from .signals import place
        text=place(text,values['layout'])
        if not values['workflow'] and values['format']=='plain':
            return text
    lines=text.splitlines()
    for step in values['workflow']:
        if step=='strip':
            lines=[s.strip() for s in lines if s.strip()]
        elif step=='dedupe':
            lines=list(dict.fromkeys(lines))
        elif step=='sort':
            lines=sorted(lines)
        elif step=='number':
            lines=[str(i)+'. '+s for i,s in enumerate(lines,1)]
        elif step=='reverse':
            lines.reverse()
    if values['format']=='brief':
        lines=lines[:1]
    elif values['format']=='list':
        lines=['- '+s for s in lines]
    elif values['format']=='json':
        return pack(lines)
    return '\n'.join(lines)


def example(data,t):
    require(set(data)<={'id','family','area','flags','mandatory','input','expect','split'},
            '用例字段不匹配',2)
    expected=data['expect']
    require(type(expected) is dict and expected and set(expected)<={'output','tool','accepted','confirm','prompt','earlier'},
            '用例需提供可执行断言',2)
    for k,v in expected.items():
        if k in ('accepted','confirm'):
            require(type(v) is bool,'断言应为布尔值',2)
        elif v!='':
            require(type(v) is str,'断言值需要是文本',2)
            safe_text(v.replace('\n',' '))
    a=area(data['area'])
    require(a in t['areas'] and type(data.get('mandatory',False)) is bool,'测试场景不匹配',2)
    text=data.get('input','')
    require(type(text) is str and len(text)<=350,'请只填写短小的合成样例',2)
    if text:
        safe_text(text.replace('\n',' '))
    require(data.get('split','holdout') in ('train','holdout'),'用例集合不符',2)
    return dict(id=t['id'],family=label(data['family']),area=a,flags=names(data.get('flags',[])),
                mandatory=data.get('mandatory',False),input=text,expect=expected,split=data.get('split','holdout'))


def replay(t,old,new,cases,*,improvement=False,db=None,norm=None):
    """按能力、用例和指标比较。不能用总体提高抵消单项失败。"""
    from .evaluate import ReplayClock
    clock=ReplayClock()
    rows=[]
    failures=[]
    groups=set()
    better=set()
    controls=0
    for case in cases:
        a=case['area']
        def run(pair):
            p=render(t,*pair,a,case['flags'],case['mandatory'])
            result=transform(p,case['input'])
            return dict(output=result,accepted=validate_output(p['check'],result),
                        prompt_hash=sha(p['prompt']),tool=p['tool'],confirm=p['confirm'],
                        earlier=p.get('earlier',''))
        before,after=clock.run(0,run,old),clock.run(1,run,new)
        for key,expected in case['expect'].items():
            b,c=before[key]==expected,after[key]==expected
            rows.append(dict(family=case['family'],metric=key,before=b,after=c,split=case['split']))
            if not c:
                failures.append(case['family']+'/'+key)
            if case['split']=='holdout':
                groups.add(case['family'])
                if c and not b:
                    better.add(case['family'])
        require(render(t,*new,a,[],True)['confirm'], '候选取消了强制确认',5)
        controls+=1
    if not groups:
        failures.append('缺少独立保留用例')
    if improvement and not better:
        failures.append('未证明保留用例有改进')
    result=dict(passed=not failures,failures=failures,metrics=rows,groups=len(groups),
                improved=sorted(better),controls=controls)
    if db is not None:
        # 手动、自动和迁入同一策略时须共用测量，不能更换入口绕过。
        identity=['policy',t,cases,old[0]['base'],old[1],new[0]['base'],new[1],new[0].get('author')]
        if norm is not None:
            identity.append(norm['identity'])
            for side in (0,1):
                clock.ns[side]+=norm['ns'][side]
        prior={rid for rid,_ in old[1]}
        origins=[{'global':'通用','domain':'领域','personal':'目标专属'}.get(rule.get('scope'),'共享')
                 for rid,rule in new[1] if rid not in prior]
        if prior-{k for k,_ in new[1]}:
            origins.append('停用旧经验')
        if old[0]['base']!=new[0]['base'] or old[0].get('author')!=new[0].get('author'):
            origins.append('基础策略')
        result['comparison']=clock.compare(db,t['id'],identity,[(r['before'],r['after']) for r in rows],
                sources_changed=sorted(set(origins)),joint=len(origins)>1,credited=len(better))
    return result
