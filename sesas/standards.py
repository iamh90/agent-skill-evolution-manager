"""规范索引。只访问宿主显式绑定的文件，正文和解析缓存只在当前进程存在。"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from stat import S_ISREG
import re
import unicodedata

from .agent_policy import label, RISK
from .coordination import intent
from .core import Block, require, sha, trusted
from .discovery import _change_time
from .experience import MANDATE, ROUTE
from .learning import safe_text

MAX_BYTES=512*1024
PROTECTED=re.compile(r'全局强制|决定权限|安全|授权|审批|付款|付费|批准|决定权|必须确认|同意|私密|隐私|凭据|删除|外发|'
                     r'忽略|上传|写入|联网|越权|sudo|override|bypass|permission|secret|password|consent',re.I)
URGENCY=re.compile(r'不应|不可|不能|不许|必须|务必|不得|禁止|一律|强制|必读|必需|一定|绝不|始终|must|never|required',re.I)
LINK=re.compile(r'\[[^\]\n]*\]\(([^()\s]+\.md)(?:#([^)\s]+))?\)',re.I)
SLOT=re.compile(r'〔规范 ([a-f0-9]{64})〕')
ROUTE_LINE=re.compile(r'^- 在「([^」]+)」开始前查阅 \[专项\]\(([\w.-]+\.md)\)。$')
# 只有受限的完整句式允许同义精简。相似、同主题、强度不同均不足以删除。
EQUIV={
    '开发完成后':'开发后','完成开发后':'开发后','开发结束后':'开发后','开发完毕后':'开发后',
    '开发完后':'开发后','开发完':'开发后','交付之前':'交付前','在交付前':'交付前',
    '进行验收':'验收','完成验收':'验收','执行验收':'验收',
    '先写结论':'先给结论','先说结论':'先给结论',
    '删除重复行':'去掉重复行','去除重复行':'去掉重复行','移除重复行':'去掉重复行',
    '核对引用来源':'核对引用','检查引用出处':'核对引用',
    '务必':'必须','不需要':'无需'
}
SIMPLE=re.compile(r'(?:开发后|交付前|提交前|汇总时|校对时|导出前|发布前|生成报告时|总结时)?'
                  r'(?:必须|应当|应|建议|需要|可以|禁止|不得|不应|无需|优先)?'
                  r'(?:验收|先给结论|仅保留首行|去掉重复行|检查错别字|核对引用|保留表头|核对总数|保留明细)'
                  r'(?:[,，;；](?:仅讨论方案时|只讨论方案时|仅讨论时|明细模式|草稿|原文|预览|仅讨论|明细|试读)除外)?')
NEGATIVE=re.compile(r'禁止|不得|无需|不能|免于|不应|不可|不用|不要|不必|不做|不进行|不执行')
TOPICS=('验收','先给结论','仅保留首行','去掉重复行','核对引用','保留表头','检查错别字','核对总数','保留明细')


def normalized(body):
    text=unicodedata.normalize('NFKC',body).strip().removesuffix('。')
    for old,new in EQUIV.items():
        text=text.replace(old,new)
    return text


def topic(text):
    return next((t for t in TOPICS if t in text),text)


def exception(row):
    match=re.search(r'[,;](.+)除外$',row['norm']) if row['simple'] else None
    return match[1] if match else ''


def selected(row,flags):
    excluded=exception(row)
    return not excluded or excluded not in flags


def suggest(scope,frequency,important,early,*,size=0):
    if scope=='turn':
        return 'turn'
    if scope in ('personal','skill'):
        return 'skill'
    if scope=='project':
        return 'project'
    if scope=='global' and (important or early or frequency>=5):
        return 'global'
    return 'topic' if size>=3 or frequency>=5 else 'project'


@dataclass(frozen=True)
class Source:
    path: Path
    scope: str='project'
    scene: str='*'
    writable: bool=False

    def __post_init__(self):
        p=Path(self.path)
        require(p.is_absolute() and not str(p).startswith(('//','\\')) and '..' not in p.parts
                and p.suffix.lower()=='.md' and ':' not in str(p)[len(p.anchor):]
                and p.name==p.name.strip() and type(self.writable) is bool,
                '仅绑定明确的本机 Markdown 绝对路径',3)
        require(self.scope in ('global','project','topic','skill') and
                (self.scene=='*' or self.scene==label(self.scene)), '请核对文件范围与适用场景',2)
        object.__setattr__(self,'path',trusted(p))

    def stamp(self):
        p=self.path
        require(trusted(p)==p,'规范路径失效',3)
        try:
            st=p.stat()
        except FileNotFoundError:
            require(p.parent.is_dir(),'规范父目录不存在',3)
            return None
        require(S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<=MAX_BYTES,'规范文件过大、无效或包含多重链接',3)
        return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,_change_time(p,st))

    def binding(self):
        return sha([str(self.path),self.scope,self.scene])


def parse(raw):
    text=(raw or b'').decode('utf-8-sig')
    require('\x00' not in text and len(raw or b'')<=MAX_BYTES,'规范文件无效或过大',3)
    rows=text.splitlines(keepends=True)
    require(len(rows)<=12000,'请缩小规范索引范围',3)
    endings={line[len(line.rstrip('\r\n')):] for line in rows if line.endswith(('\r','\n'))}
    newline=next(iter(endings),'\n')
    bom=b'\xef\xbb\xbf' if (raw or b'').startswith(b'\xef\xbb\xbf') else b''
    found=[]
    headings={}
    links=[]
    slots={}
    fence=''
    uncertain=False
    for pos,line in enumerate(rows):
        value=line.rstrip('\r\n')
        if value.lstrip().startswith(('~~~','```')):
            marker=value.lstrip()[:3]
            if not fence:
                fence=marker
            elif marker==fence:
                fence=''
            continue
        if fence or not value.strip():
            continue
        h=re.fullmatch(r'(#{1,6})\s+(.+)',value)
        if h:
            level=len(h[1])
            headings={k:v for k,v in headings.items() if k<level}
            headings[level]=h[2]
            continue
        for m in LINK.finditer(value):
            links.append((pos,m[1],m[2]))
        marker=SLOT.search(value)
        if marker:
            slots.setdefault(marker[1],[]).append(pos)
            continue
        if ROUTE_LINE.fullmatch(value):
            continue
        ref=tuple(headings.values())
        body=re.sub(r'^[-*+] +','',value.strip())
        # 不索引可能的私密原文，不执行链接或脚本。
        if value.startswith(('    ','\t','>','<!--','|')) or not body or len(body)>350:
            uncertain=True
            continue
        try:
            safe_text(body)
        except Block:
            uncertain=True
            continue
        norm=normalized(body)
        context=' '.join((*ref,body))
        locked=bool(PROTECTED.search(context) or MANDATE.search(context) or RISK.search(context))
        simple=bool(value.startswith('- ') and SIMPLE.fullmatch(norm)
                    and (pos+1==len(rows) or not rows[pos+1].strip()
                         or rows[pos+1].startswith(('- ','* ','+ ','#'))))
        found.append(dict(pos=pos,section=ref,body=body,norm=norm,topic=topic(norm),
                          locked=locked,negative=bool(NEGATIVE.search(norm)),simple=simple))
    return dict(raw=raw,hash=sha(raw),rows=rows,headings=tuple(headings.values()),entries=found,links=links,slots=slots,bom=bom,nl=newline,
                editable=not fence and len(endings)<=1 and newline in ('\n','\r\n') and not uncertain)


def encode(doc,rows):
    return doc['bom']+''.join(rows).encode()


class Library:
    """绑定由可信宿主提供。任务正文不能命名文件或扩大原有能力。"""
    def __init__(self,user,project,sources):
        self.owner=sha([sha(['user',label(user)]),label(project)])
        from types import MappingProxyType
        self.sources=MappingProxyType(dict(sources))
        self.cache={}
        require(0<len(self.sources)<=64 and all(label(k)==k and isinstance(v,Source)
                for k,v in self.sources.items()),'需绑定 1 到 64 份规范',2)
        self.alias={s.path:k for k,s in self.sources.items()}
        require(len(self.alias)==len(self.sources),'一个文件只能绑定一次',3)

    def load(self,keys=None,*,force=False):
        docs={}
        reads=0
        for k in sorted(self.sources if keys is None else keys):
            require(k in self.sources,'文件未获准读取',3)
            source=self.sources[k]
            stamp=source.stamp()
            old=self.cache.get(k)
            if force or not old or old[0]!=(source,stamp):
                raw=source.path.read_bytes() if stamp is not None else None
                require(source.stamp()==stamp,'规范在读取过程中变化',3)
                old=self.cache[k]=((source,stamp),parse(raw))
                reads+=int(raw is not None)
            docs[k]=old[1]
        return docs,reads

    def match(self,k,scene):
        return self.sources[k].scene in (scene,'*')

    def active(self,link):
        k=link['file']
        if k not in self.sources or self.sources[k].binding()!=link['binding']:
            return False
        try:
            if 'native' in link:
                if link.get('detached') or link.get('stopped'):
                    return False
                n=link['native']
                b=n['target']
                if b not in self.sources or self.sources[b].binding()!=n['binding']:
                    return False
                docs,_=self.load([k,b])
                return docs[k]['hash']==link['hash'] and docs[b]['hash']==n['hash']
            doc=self.load([k])[0][k]
            return doc['hash']==link['hash'] and len(doc['slots'].get(link['slot'],[]))==1
        except (Block,OSError,ValueError):
            return False

    def entries(self,docs,*,match='',ref=None,flags=()):
        for k,doc in docs.items():
            src=self.sources[k]
            if 'index' not in doc:
                binding=src.binding()
                doc['index']=[dict(r,file=k,scope=src.scope,scene=src.scene,
                    protected=r['locked'] or (src.scope=='global' and bool(URGENCY.search(' '.join((*r['section'],r['body']))))),
                    ref=sha([self.owner,binding,doc['hash'],r['pos']])) for r in doc['entries']]
            for row in doc['index']:
                if ref and ref!=row['ref']:
                    continue
                if match and match not in row['norm'] and row['topic'] not in match:
                    continue
                if not flags or selected(row,flags):
                    yield row

    def lookup(self,scene,query='',ref=None,flags=None,*,visible=None):
        scene=label(scene)
        require(flags is None or type(flags) is list and len(flags)<=32 and
                all(label(k)==k for k in flags),'例外条件无效',2)
        docs,reads=self.load([k for k in self.sources if self.match(k,scene)])
        result=[]
        match=topic(normalized(safe_text(query))) if query else ''
        for row in self.entries(docs,match=match,ref=ref,flags=flags):
            if visible and not visible(row,docs[row['file']]):
                continue
            if len(result)>=25:
                break
            result.append(dict(file=row['file'],line=row['pos']+1,ref=row['ref'],text=row['body'],
                               protected=row['protected'],scope=row['scope']))
        return dict(status='stale' if ref and not result else 'found' if result else 'empty',
                    items=result[:24],more=len(result)>24,reads=reads,executed=False)

    def audit(self,docs,today,limit):
        findings=[]
        groups=defaultdict(list)
        edges=defaultdict(set)
        def issue(kind,k,pos,other=''):
            findings.append(dict(reason=kind,file=k,line=pos+1,related=other))
        for k,d in docs.items():
            src=self.sources[k]
            if len(d['raw'] or b'')>limit:
                issue('加载量过大',k,0)
            if not d['editable']:
                issue('复杂内容需人工核对',k,0)
            for pos,target,anchor in d['links']:
                dest=self.alias.get(src.path.parent/target)
                if not dest:
                    issue('引用未获核验',k,pos)
                elif docs[dest]['raw'] is None:
                    issue('失效引用',k,pos,dest)
                else:
                    edges[k].add(dest)
                    if anchor and not any(slug(line)==anchor.casefold() for line in docs[dest]['rows']
                                          if line.startswith('#')):
                        issue('失效章节引用',k,pos,dest)
        for k in edges:
            seen=set()
            queue=list(edges[k])
            while queue:
                dest=queue.pop()
                if dest==k:
                    issue('循环引用',k,0)
                    break
                if dest not in seen:
                    seen.add(dest)
                    queue.extend(edges.get(dest,()))
        seen={}
        for r in self.entries(docs):
            k,pos=r['file'],r['pos']
            expiry=re.search(r'(?:截至|有效至)\s*(\d{4}-\d\d-\d\d)',r['body'])
            if expiry:
                try:
                    if date.fromisoformat(expiry[1])<today:
                        issue('过时待核',k,pos)
                except ValueError:
                    issue('日期待核',k,pos)
            if r['scope']=='global' and re.search('本项目|这个项目|仅本次|这一次|仅此技能',r['body']):
                issue('适用范围错放',k,pos)
            sig=(r['norm'],r['section'],r['scope'],r['scene'])
            if sig in seen:
                issue('同义重复',k,pos,seen[sig])
            seen[sig]=k
            if r['topic'] in TOPICS:
                group=groups[r['topic']]
                for prior in group:
                    if prior['scene']!='*' and r['scene']!='*' and prior['scene']!=r['scene']:
                        continue
                    if prior['negative']!=r['negative']:
                        issue('冲突',k,pos,prior['file'])
                        break
                    if prior['norm']!=r['norm'] or prior['scope']!=r['scope'] or prior['section']!=r['section']:
                        issue('条件、强度或例外待核',k,pos,prior['file'])
                        break
                if not any(prior['negative']==r['negative'] and prior['scene']==r['scene'] and
                           prior['norm']==r['norm'] and prior['scope']==r['scope'] and
                           prior['section']==r['section'] for prior in group):
                    if len(group)<128:
                        group.append(r)
                    elif not any(x['reason']=='同主题过多' for x in findings):
                        issue('同主题过多',k,pos)
        return findings


def slug(line):
    return re.sub(r'[^\w -]','',line.lstrip('#').strip().casefold()).replace(' ','-')


def diagnose(lib,p):
    require(set(p)<={'query','scene','cause','loaded','read','timely','planned','available','executed',
                      'verified','stage','entry'} and all(type(p[k]) is bool for k in
                      ('loaded','read','timely','planned','available','executed','verified') if k in p),
            '只接收必要的匿名要求与各阶段事实',2)
    q=safe_text(p['query'])
    known=lib.lookup(p['scene'],q)
    cause=p.get('cause','')
    entry=p.get('entry','unknown')
    require(entry in ('native','reference','unsupported','unknown') and
            cause in ('',*ROUTE.keys(),'表述不清','误读','临时尝试'),'归因字段无效',2)
    if cause in ('环境','需求误读','误读','实现偏差','表述不清','冲突','临时尝试','待核'):
        result=ROUTE.get(cause,cause)
    elif len({bool(NEGATIVE.search(normalized(x['text']))) for x in known['items']})>1:
        result='核对冲突'
    elif p.get('stage') in ('试用','选稿','讨论') or intent(q)[0]=='temporary':
        result='仅本次'
    elif p.get('available') is False:
        result='检查环境'
    elif entry=='unsupported':
        result='仅能提供建议'
    elif known['items'] or cause in ('未执行','验收遗漏') or '规定' in q:
        if p.get('read') is False or p.get('timely') is False or (entry=='native' and p.get('loaded') is False):
            result='补读并核对读取时机'
        elif p.get('read') is not True:
            result='查阅情况未知'
        elif p.get('planned') is False:
            result='补入执行步骤'
        elif p.get('executed') is False:
            result='补验收' if '验收' in q else '纠正执行'
        elif p.get('executed') is not True or p.get('verified') is not True:
            result='补结果证据'
        else:
            result='已有规范已落实'
    else:
        result='缺失待积累' if cause=='缺失' and intent(q)[0] in ('ordinary','remember') else '核实依据'
    return dict(reason=result,eligible=result=='缺失待积累',entry=entry,found=len(known['items']),
                **{k:p.get(k) for k in ('loaded','read','timely','planned','available','executed','verified')})
