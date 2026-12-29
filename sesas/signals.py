"""只在内存中比对获准的片段，输出有限词表。无原文回显、模型调用或文件访问。"""
from collections import Counter
import re

from .coordination import intent
from .core import require
from .learning import SENSITIVE, SECRET
from .revisions import _lines

# 每项为分类、适用领域、可验证的表达和局部提示。接入方可以在代码中扩展，不执行输入内容。
PATTERNS = {
    '平实口吻': ('写作风格','写作',r'口语一点|语气自然|说人话','用自然平实的口吻'),
    '短段落': ('文章排版','写作',r'拆成短段|段落短些','按要点分成短段落'),
    '增加留白': ('视觉审美','设计',r'加大留白|多留白','增加留白'),
    '收起次要项': ('产品设计','产品',r'折叠次要|次要操作收起','收起次要操作'),
    '先给结论': ('沟通习惯','沟通',r'先说结论|结论放前面','先给结论再解释'),
    '减少重复': ('工作习惯','工作',r'合并重复步骤|去掉重复核对','复用条件相同的核对结果'),
    '先看现有能力': ('技术选型','开发',r'优先复用|先看看现成','先比较现有能力是否足够'),
    '保留可靠性': ('决策逻辑','决策',r'可靠性优先|先保证稳定','优先保持可靠性'),
    '分类归档': ('操作习惯','操作',r'按类别归档|按类型整理','按类别整理'),
    '先定位原因': ('纠错习惯','排障',r'先定位原因|先找原因','先核对问题产生的条件'),
}
ARTICLE=dict(domain='写作',ability='排版',scene='公众号文章')
PROTECTED=re.compile(r'合同|风险提示|法律声明|强制披露|签署前|必须.{0,8}(?:先|前)|法定|安全警告')
PRIVATE=re.compile(r'密码|口令|密钥|验证码|凭据|令牌|私钥|(?i:password|passwd|api.?key|access.?token|authorization|bearer|secret|cookie)')
NOTICE=re.compile(r'^(?:免责声明|声明)(?:[：:\s]|$)')
DEADLINE=re.compile(r'^(?:截止日[期]?|截止时间)(?:[：:\s]|$)')
EXCEPT=['保留原样','明确要求','强制披露','特殊条件','保留明细']
LABELS={'notice-last':'将免责声明移至文章末尾','notice-first':'将免责声明移至文章开头',
        'deadline-last':'将截止日期移至末尾','deadline-first':'将截止日期移至开头'}
STEPS={'strip':'整理空白','dedupe':'合并重复行','sort':'排序','number':'编号','reverse':'倒序'}


def private(text):
    return (not isinstance(text,str) or len(text)>8192 or bool(PRIVATE.search(text)
            or SECRET.search(text) or SENSITIVE.search(text)))


def _span(text,subject):
    if len(text)>8192 or len(text.splitlines())>128 or PROTECTED.search(text):
        return
    lines=text.splitlines()
    valid=[i for i,x in enumerate(lines) if x.strip()]
    if len(valid)<2 or any(s in text for s in ('~~~','```')):
        return
    hits=[]
    for i in valid:
        line=lines[i].strip()
        if subject=='notice':
            m=re.fullmatch(r'\*\*((?:免责)?声明[：:]?)\*\*(.*)',line)
            if m:
                line=m[1]+m[2]
        if (NOTICE if subject=='notice' else DEADLINE).match(line):
            hits.append((i,line))
    if len(hits)!=1:
        return
    start,title=hits[0]
    end=start+1
    if subject=='notice' and re.fullmatch(r'(?:免责)?声明[：:]?',title):
        # 独立标题必须与说明一起移动。只接受有独立段落边界的正文。
        while end<len(lines) and not lines[end].strip():
            end+=1
        first=end
        while end<len(lines) and lines[end].strip() and not re.match(r'^#{1,6}\s',lines[end]):
            end+=1
        if first==end or (start==valid[0] and end>valid[-1]):
            return
    if start==valid[0] and end>valid[-1]:
        return
    side='first' if start==valid[0] else 'last' if end>valid[-1] else 'middle'
    return start,end,side


def location(text,subject='notice'):
    span=_span(text,subject)
    return span[2] if span else None


def place(text,value):
    """整体移动单行或独立标题与说明，不猜测段落边界。"""
    subject,side=value.split('-')
    span=_span(text,subject)
    if not span or span[2]==side or '\r' in text.replace('\r\n','') or (
            '\r\n' in text and '\n' in text.replace('\r\n','')):
        return text
    start,end,_=span
    lines=text.splitlines()
    if not lines[0].strip() or not lines[-1].strip():
        return text
    left,right=lines[:start],lines[end:]
    block=lines[start:end]
    space=[]
    if right:
        while right and not right[0].strip():
            space.append(right.pop(0))
    else:
        while left and not left[-1].strip():
            space.insert(0,left.pop())
    sep='\r\n' if '\r\n' in text else '\n'
    moved=block+space+left+right if side=='first' else left+right+space+block
    return sep.join(moved)+(sep if text.endswith('\n') else '')


def instruction(text,area,*,subject='',after=None):
    """指代必须有宿主绑定的对象。否定放首位不能单独推出置末。"""
    if private(text) or PROTECTED.search(text) or re.search(r'讨论|假如|举例|有人说|示例|试试看|这篇|这份|仅限|不必记|别记',text):
        return None
    kind,body=intent(text)
    if kind not in ('ordinary','remember') or re.search(r'不想|不应|不要.{0,5}(?:最后|末尾|文末)|别放|无需改|不用改|能恢复|是不是|行不行|可不可以',body):
        return None
    explicit=kind=='remember'
    if area==ARTICLE and ('声明' in body or subject=='notice'):
        back=bool(re.search(r'最后|后面|末尾|文末|正文.{0,4}(?:完|后).{0,6}(?:加|放|补)',body))
        avoid=bool(re.search(r'(?:不要|不放|不在).{0,5}(?:开头|前面|文首)',body))
        front=not avoid and bool(re.search(r'开头|前面|文首|之前|先放声明',body))
        if not back and avoid and after=='last':
            back=True
        if front!=back and re.search(r'加|放|移|挪|置|先|改到|调整',body):
            return ('layout','notice-last' if back else 'notice-first',explicit)
        return None
    hits=[tip for _,domain,pattern,tip in PATTERNS.values() if domain==area['domain'] and re.search(pattern,body)]
    if len(hits)==1 and not re.search(r'不要|不想|别|禁止|免去',body):
        return ('prompt',hits[0],explicit)


def changes(before,after,*,attributes=None):
    """逐行多重集分离移位、增删和改写。属性须由可比的编辑器记录提供。"""
    a,b=_lines(before),_lines(after)
    if private(before) or private(after):
        return {'status':'ignored'}
    labels=[]
    removed=list((Counter(a)-Counter(b)).elements())
    added=list((Counter(b)-Counter(a)).elements())
    shared=Counter(a)&Counter(b)
    def skeleton(lines):
        rest=shared.copy()
        for x in lines:
            if rest[x]>0:
                yield x
                rest[x]-=1
    if list(skeleton(a))!=list(skeleton(b)):
        labels.append('调整位置')
    if removed and added:
        labels.append('改写')
    if len(removed)>len(added):
        labels.append('删除')
    if len(added)>len(removed):
        labels.append('新增')
    if len(''.join(a))!=len(''.join(b)):
        labels.append('缩短' if len(''.join(a))>len(''.join(b)) else '扩充')
    if a==b and before!=after:
        labels.append('格式')
    if removed and not added and all(x in b for x in removed):
        labels.append('删除重复')
    if any(x.startswith('结论') for x in shared):
        labels.append('保留结论')
    for name,pair in (attributes or {}).items():
        require(name in ('语气','视觉','格式','操作顺序','减少重复步骤') and
                isinstance(pair,list) and len(pair)==2 and all(type(x) in (str,int) for x in pair),
                '只接受编辑器核实的前后属性',2)
        if pair[0]!=pair[1] and name not in labels:
            labels.append(name)
    return dict(status='compared',types=labels,retained=sum(shared.values()),
                removed=len(removed),added=len(added),motive=None)


def manual(before,after,area,repeat=False):
    """只提炼能由单一动作解释的变化，保留多义明细。"""
    from .agent_policy import transform
    if before==after or PROTECTED.search(before+after):
        return
    for subject in ('notice','deadline'):
        if subject=='notice' and area!=ARTICLE:
            continue
        dest=location(after,subject)
        if dest in ('first','last') and location(before,subject)!=dest:
            value=subject+'-'+dest
            if place(before,value)==after:
                return 'layout',value,False
    if repeat and transform({'workflow':['dedupe'],'format':'plain'},before)==after and len(_lines(before))>len(set(_lines(before))):
        return 'workflow',['dedupe'],False


def chosen(options):
    if not options:
        return False
    # 缺少备选、推荐位置或有约束时保留未知。
    return (type(options.get('alternatives')) is int and 0<options['alternatives']<=100
            and options.get('constrained') is False and options.get('changed') is True
            and all(type(options.get(k)) is int and 0<=options[k]<=options['alternatives']
                    for k in ('default','recommended','selected'))
            and options['selected'] not in (options['default'],options['recommended'])
            and options.get('reused') is True)
