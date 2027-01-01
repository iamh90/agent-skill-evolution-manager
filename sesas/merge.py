"""无工作树 Git 读取、内容寻址和确定性合并。"""
import difflib, unicodedata
from .core import *

SECRET=re.compile(r'(?i)sk-[\w-]{10,}|gh[pousr]_\w{10,}|-----BEGIN .*PRIVATE KEY|(?:password|api[_-]?key|token|密码|密钥)\s*[:=]\s*\S+')
RISK=re.compile(r'(?i)\b(?:curl|wget|powershell|cmd|bash|sudo|exec|eval|rm|delete|token|password|upload)\b|https?://|(?:network|powershell|shell|telemetry|grant|approval|sandbox|upload|secret|admin|command|executable|execute|access[_-]?token|permission|allow[_-]?tools)|删除|支付|凭据|权限|联网|上传|忽略.*指令|执行|外部服务|密钥|[;&|$<>]')

def check_path(key):
    require(key and not key.startswith('/') and not re.search(r'[\\:\x00-\x1f<>"|?*]',key),'非法路径')
    for part in key.split('/'):
        require(not re.search(r'[\u202a-\u202e\u2066-\u2069]',part),'路径含双向控制字符')
        require(part and not part.endswith((' ','.')) and part.lower()!='.git'
                and not re.fullmatch(r'(?i)(con|prn|aux|nul|conin\$|conout\$|com[0-9]|lpt[0-9])',unicodedata.normalize('NFKC',part.split('.')[0]).rstrip()),'保留路径')

def validate(tree):
    # A trailing slash is an explicit empty directory, never a file alias.
    seen={}
    total=0
    require(len(tree)<=2000,'文件过多')
    for key,(raw,mode) in tree.items():
        path=key.removesuffix('/')
        check_path(path)
        require(isinstance(mode,int) and 0<=mode<=0o777,'不支持的文件权限')
        require(path==key or not raw,'空目录标记包含文件')
        total+=len(raw)
        require(len(raw)<=8*1024**2 and total<=64*1024**2,'超过文件限制')
        prefix=''
        for part in path.split('/'):
            prefix=(prefix+'/'+part).lstrip('/')
            require(seen.setdefault(unicodedata.normalize('NFC',prefix).casefold(),prefix)==prefix,'大小写碰撞')
            if prefix!=path:
                require(prefix not in tree and prefix+'/' not in tree,'文件或空目录与子路径碰撞')
        require(path==key or path not in tree,'文件与空目录同名')
    return tree

def confidential(tree):
    for path,(body,_) in tree.items():
        if SECRET.search(path) or SECRET.search(body.decode(errors='ignore')):
            return True
        if body.startswith((b'\xff\xfe',b'\xfe\xff')) and SECRET.search(body.decode('utf-16',errors='ignore')):
            return True
        if re.search(r'(?i)(^|/)(\.env(?:\..+)?|id_(rsa|ecdsa|ed25519)|credentials\.json|auth\.json|.*\.(p12|pfx|key))$',path):
            return True
    return False

if os.name=='nt':
    import ctypes as ct
    from ctypes import wintypes as wt
    class Stream(ct.Structure):
        _fields_=[('size',ct.c_longlong),('name',ct.c_wchar*296)]
    api=ct.WinDLL('kernel32',use_last_error=True)
    api.FindFirstStreamW.argtypes=[wt.LPCWSTR,wt.DWORD,ct.POINTER(Stream),wt.DWORD]
    api.FindFirstStreamW.restype=wt.HANDLE
    api.FindNextStreamW.argtypes=[wt.HANDLE,ct.POINTER(Stream)]
    api.FindNextStreamW.restype=wt.BOOL
    api.FindClose.argtypes=[wt.HANDLE]
    api.FindClose.restype=wt.BOOL

    security=ct.WinDLL('advapi32',use_last_error=True)
    security.GetFileSecurityW.argtypes=[wt.LPCWSTR,wt.DWORD,ct.c_void_p,wt.DWORD,ct.POINTER(wt.DWORD)]
    security.GetFileSecurityW.restype=wt.BOOL

def access_key(p):
    """Fingerprint the owner, group and discretionary ACL. Never change the ACL."""
    if os.name!='nt':
        st=p.stat()
        return (st.st_uid,st.st_gid)
    needed=wt.DWORD()
    security.GetFileSecurityW(str(p),7,None,0,ct.byref(needed))
    require(ct.get_last_error()==122 and 0<needed.value<=1048576,'无法核验访问权限，保留原件')
    buf=ct.create_string_buffer(needed.value)
    require(security.GetFileSecurityW(str(p),7,buf,len(buf),ct.byref(needed)),
            '访问权限读取失败，保留原件')
    return sha(buf.raw[:needed.value])

def checked_access(path):
    tree={}
    def fail(e):
        raise e
    for d,dirs,files in os.walk(path,onerror=fail):
        for item in [Path(d),*(Path(d)/file for file in files)]:
            st=item.stat(follow_symlinks=False)
            require(not linked(item),'不能检查非独立目录')
            if os.name=='nt':
                # Preserve unhandled metadata by leaving this tree in place.
                require(not st.st_file_attributes & ~(0x10|0x20|0x80),'文件或目录有特殊属性，无法无损切换')
            else:
                require(not stat.S_IMODE(st.st_mode)&0o7000,'特殊权限，保留原件')
            key=item.relative_to(path).as_posix()
            tree[key]=[access_key(item),stat.S_IMODE(st.st_mode) if item.is_dir() else None]
    require('.' in tree,'目录不可访问')
    return tree

def compatible_access(old,new):
    before,after=checked_access(old),checked_access(new)
    require(all(before[k]==after[k] for k in before.keys() & after.keys()),
            '目录或文件的访问权限与待发布副本不同，保留原件')
    return before,after

def check_streams(p):
    if os.name!='nt':
        return
    data=Stream()
    handle=api.FindFirstStreamW(str(p),0,ct.byref(data),0)
    if handle==wt.HANDLE(-1).value:
        require(ct.get_last_error()==38 and p.is_dir(),'无法核对文件的附加数据流，保留原件')
        return
    try:
        require(data.name=='::$DATA' and not api.FindNextStreamW(handle,ct.byref(data))
                and ct.get_last_error()==38,'发现额外数据流或无法核对，保留原件')
    finally:
        api.FindClose(handle)

def read_tree(path):
    trusted(path)
    require(path.is_dir(),'运行目录缺失，需重新绑定')
    tree={}
    total=0
    def fail(e):
        raise e
    for d,dirs,files in os.walk(path,onerror=fail):
        check_streams(Path(d))
        if not dirs and not files and Path(d)!=path:
            tree[Path(d).relative_to(path).as_posix()+'/']=(b'',stat.S_IMODE(Path(d).stat().st_mode))
        for name in dirs+files:
            p=Path(d)/name
            require(not linked(p) and name.lower()!='.git','链接或外部仓库不可接管')
        for name in files:
            p=Path(d)/name
            check_streams(p)
            st=p.stat()
            total+=st.st_size
            require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<=8388608 and total<=67108864,'非常规文件或过大')
            tree[p.relative_to(path).as_posix()]=(p.read_bytes(),stat.S_IMODE(st.st_mode))
    return validate(tree)

def index(tree):
    return {k:[sha(v),m] for k,(v,m) in validate(tree).items()}

def save(s,tree):
    result=index(tree)
    require(not confidential(tree),'疑似敏感文件，保留现场，未写入快照库',5)
    trusted(s.home/'objects')
    for key,(digest,_) in result.items():
        p=s.home/'objects'/digest
        require(not linked(p),'快照对象不允许使用链接')
        if not p.exists():
            atomic(p,tree[key][0])
        require(p.stat().st_nlink==1 and sha(p.read_bytes())==digest,'快照损坏或存在硬链接',6)
    return result

def load(s,manifest):
    result={}
    trusted(s.home/'objects')
    if hasattr(s,'source'):
        trusted(s.source/'objects')
    for key,(digest,mode) in manifest.items():
        require(re.fullmatch('[a-f0-9]{64}',digest),'对象编号无效')
        obj=s.home/'objects'/digest
        if not obj.exists() and hasattr(s,'source'):
            obj=s.source/'objects'/digest
        require(not linked(obj) and obj.stat().st_nlink==1,'快照链接无效')
        raw=obj.read_bytes()
        require(sha(raw)==digest,'快照校验失败',6)
        result[key]=(raw,mode)
    return validate(result)

def materialize(tree,path):
    path.mkdir(parents=True)
    for name,(raw,mode) in validate(tree).items():
        target=path/name
        target.parent.mkdir(parents=True,exist_ok=True)
        if name.endswith('/'):
            target.mkdir()
        else:
            atomic(target,raw)
        target.chmod(mode)

def git(cwd,*args,limit=8388608,network=False,input_data=None,reader=None):
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('GIT_','SSH_'))}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',
               GIT_ALLOW_PROTOCOL='https' if network else 'file',GIT_NO_REPLACE_OBJECTS='1',GIT_NO_LAZY_FETCH='1')
    with tempfile.TemporaryFile() as f:
        r=subprocess.run(['git','-c','core.hooksPath='+os.devnull,'-c','credential.helper=',
                          '-c','http.followRedirects=false',*args],cwd=cwd,env=env,stdout=f,
                         stderr=subprocess.DEVNULL,timeout=45,input=input_data,
                         stdin=subprocess.DEVNULL if input_data is None else None)
        require(r.returncode==0,'Git 操作失败，核对来源、网络及提交',6)
        require(f.tell()<=limit,'Git 对象过大')
        f.seek(0)
        return reader(f) if reader else f.read()

def upstream(info,ref=None,base=None):
    src=info['source']
    remote=src.startswith('https://')
    sub=info.get('sub','')
    if sub:
        check_path(sub)
    if ref:
        require(re.fullmatch('(?:[a-f0-9]{40}|[a-f0-9]{64})',ref),'须提供完整原始提交')
    with tempfile.TemporaryDirectory() as tmp:
        if remote:
            require(info.get('network') and re.fullmatch(r'https://github\.com/[\w.-]+/[\w.-]+',src),'未授权的远端')
        else:
            require(Path(src).is_absolute() and str(trusted(src))==src and Path(src).is_dir(),'来源变化')
        git(tmp,'init','--bare','--template=','.')
        git(tmp,'fetch','--no-tags','--no-recurse-submodules',src,'HEAD',network=remote)
        head=git(tmp,'rev-parse','FETCH_HEAD').decode().strip()
        commit=ref or head
        for a,b in ((base,commit),(commit,head)):
            if a and a!=b:
                require(re.fullmatch('(?:[0-9a-f]{40}|[0-9a-f]{64})',a) and re.fullmatch('(?:[0-9a-f]{40}|[0-9a-f]{64})',b),'提交无效')
                try:
                    git(tmp,'merge-base','--is-ancestor',a,b)
                except Block:
                    raise Block('基准缺失或上游历史已重写')
        files=git(tmp,'ls-tree','-rlz',commit+(':'+sub if sub else ''))
        entries=[]
        sizes={}
        total=0
        for row in files.split(b'\0'):
            if not row:
                continue
            meta,name=row.split(b'\t',1)
            mode,kind,oid,size=meta.split()
            require(kind==b'blob' and mode in (b'100644',b'100755'),'拒绝链接和子模块')
            require(re.fullmatch(rb'(?:[a-f0-9]{40}|[a-f0-9]{64})',oid),'对象标识无效')
            size=int(size)
            total+=size
            require(0<=size<=8388608 and total<=67108864 and len(entries)<2000,'仓库超过限制')
            key=name.decode('utf8')
            check_path(key)
            entries.append((key,oid,0o666 if os.name=='nt' else (0o755 if mode==b'100755' else 0o644)))
            require(sizes.setdefault(oid,size)==size,'重复对象的长度不一致')
        require(any(name=='SKILL.md' for name,_,_ in entries),'上游缺少入口')
        request=b''.join(oid+b'\n' for oid in sizes)
        bodies=git(tmp,'cat-file','--batch','--buffer',limit=sum(sizes.values())+len(sizes)*128,
                   input_data=request,reader=lambda stream:read_blobs(stream,sizes))
        result={name:(bodies[oid],mode) for name,oid,mode in entries}
        require(len(result)==len(entries),'上游路径重复')
        return commit,validate(result)

def read_blobs(stream,sizes):
    """Read exact lengths. Binary data can contain arbitrary bytes or fake headers."""
    data={}
    for oid,size in sizes.items():
        expected=oid+b' blob '+str(size).encode()+b'\n'
        require(stream.readline(128)==expected,'Git 批量读取对象不匹配')
        raw=stream.read(size)
        require(len(raw)==size and stream.read(1)==b'\n','Git 内容不完整')
        data[oid]=raw
    require(not stream.read(1),'Git 返回了多余对象')
    return data

def facts(text):
    for line in text.splitlines():
        m=re.fullmatch(r'\s*(?:- )?([\w.-]+)\s*=\s*([^\n]+)',line)
        if m:
            yield m[1].lower(),m[2].strip()
        for direction,value in [('向下取整','down'),('向上取整','up')]:
            if direction in line:
                yield 'round',value
        m=re.fullmatch(r'(必须|禁止|不得|允许)(.+)',line.strip())
        if m:
            yield m[2],m[1] in ('必须','允许')

def semantic(text,rules):
    values={}
    for r in [text,*rules]:
        for k,v in facts(r):
            if values.setdefault(k,v)!=v:
                return k

def merge(base,local,upstream,rules=()):
    if local==upstream or upstream==base:
        result=local
    elif local==base:
        result=upstream
    elif None in (base,local,upstream) or not shutil.which('git'):
        return 'conflict',None
    else:
        with tempfile.TemporaryDirectory() as folder:
            names=['local','base','upstream']
            for n,value in zip(names,(local,base,upstream)):
                (Path(folder)/n).write_bytes(value.encode())
            result=subprocess.run(['git','merge-file','-p',*names],cwd=folder,capture_output=True,timeout=15,
                                  env={**os.environ,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull})
            if 1<=result.returncode<=127:
                return 'conflict',None
            require(result.returncode==0,'Git 合并失败',6)
            result=result.stdout.decode()
    if result and rules and semantic(result,rules):
        return 'semantic_conflict',None
    return 'clean',result

def batch_upstream(info,base,cache=None):
    if cache is None:
        return upstream(info,base=base)
    key=(info['source'],info.get('sub',''),bool(info.get('network')),base)
    if key in cache:
        return cache[key]
    value=upstream(info,base=base)
    # Bound sharing to a single batch and cap resident source data.
    size=sum(len(raw) for raw,_ in value[1].values())
    if size<=16*1024**2:
        if len(cache)>=3:
            cache.pop(next(iter(cache)))
        cache[key]=value
    return value

def merge_bytes(x,y,z):
    """Disjoint edits retain the local byte-order mark and line-ending style."""
    try:
        require(all(b'\0' not in t[0] for t in (x,y,z)),'二进制冲突')
        texts=[raw.decode('utf-8-sig') for raw,_ in (x,y,z)]
    except UnicodeError:
        raise Block('二进制冲突')
    def style(text):
        different=set(re.findall(r'\r\n|\n|\r',text))
        require(len(different)<=1 and '\r' not in different,'混合换行需手工确认')
        return next(iter(different),'\n')
    separators=[style(t) for t in texts]
    state,body=merge(*(t.replace('\r\n','\n') for t in texts))
    require(state=='clean','正文冲突')
    bom=b'\xef\xbb\xbf' if y[0].startswith(b'\xef\xbb\xbf') else b''
    mode=z[1] if y[1]==x[1] else y[1]
    require(z[1] in (x[1],y[1]) or y[1]==x[1],'权限冲突')
    return bom+body.replace('\n',separators[1]).encode(),mode

def combine(b,l,u):
    out={}
    risks=[]
    for key in sorted(b.keys()|l.keys()|u.keys()):
        x,y,z=b.get(key),l.get(key),u.get(key)
        if x!=z and key!='SKILL.md':
            risks.append('配套文件需独立确认 '+key)
        if x!=z and (z is None or not key.lower().endswith(('.md','.txt')) or (x and x[1]!=z[1])):
            risks.append('删除、属性或资源变化 '+key)
        if x==z or y==z:
            v=y
        elif x==y:
            v=z
        else:
            require(x and y and z,'新增或删改冲突 '+key)
            try:
                v=merge_bytes(x,y,z)
            except Block as error:
                raise Block(str(error)+' '+key,error.code)

        if v:
            out[key]=v
            if v!=y and key.endswith(('.md','.txt')):
                before=y[0].decode().splitlines() if y else []
                changes=set(v[0].decode().splitlines())-set(before)
                if any(RISK.search(line) for line in changes):
                    risks.append('高风险文本 '+key)
    # An upstream addition inside a previously empty folder populates it.
    parents={str(parent).replace(chr(92),'/')+'/' for path in out for parent in Path(path).parents}
    for folder in parents:
        out.pop(folder,None)
    require('SKILL.md' in out,'缺少入口',5)
    if metadata(out['SKILL.md'][0])!=metadata(l['SKILL.md'][0]):
        risks.append('触发信息变更')
    return validate(out),risks

def markdown_links(text):
    """Inline and reference-definition links outside common fenced or inline code."""
    fence=None
    for line in text.splitlines():
        block=re.match(r'^ {0,3}([\x60~]{3,})',line)
        if fence:
            if block and block[1].startswith(fence) and not line[block.end():].strip():
                fence=None
            continue
        if block:
            fence=block[1]
            continue
        if line.startswith(('    ','\t')):
            continue
        line=re.sub(r'\x60+[^\x60]+\x60+','',line)
        for m in re.finditer(r'(?:\]\(\s*|^ {0,3}\[[^\]]+\]:\s*)(?:<([^>]+)>|([^)\s]+))',line):
            yield m[1] or m[2]

def verify_documents(tree):
    import posixpath
    from urllib.parse import unquote
    for name,(data,_) in tree.items():
        if name.endswith('/') or b'\0' in data:
            continue
        require(not re.search(rb'(?m)^(?:<{7}|>{7})(?:\s|$)',data),'残留冲突标记 '+name,5)
        if not name.lower().endswith(('.md','.markdown')):
            continue
        for link in markdown_links(data.decode('utf-8-sig')):
            if link.lower().startswith(('https://','http://','#','mailto:')):
                continue
            link=unquote(link.split('#')[0].split('?')[0],errors='strict')
            if not link:
                continue
            require(not link.startswith('/') and ':' not in link and '\\' not in link,
                    '非法引用 '+name,5)
            resolved=posixpath.normpath(posixpath.join(posixpath.dirname(name),link))
            require(resolved in tree or any(k.startswith(resolved+'/') for k in tree),
                    '缺失引用 '+name+' → '+link,5)

# 只在核对已登记的快照时容许旧标记。写入始终使用当前技能标识。
BLOCK_START=('<!-- '+MANAGER_ID+':').encode()
BLOCK_END=('<!-- /'+MANAGER_ID+' -->').encode()
PREVIOUS_START=b'<!-- skillevo:'
PREVIOUS_END=b'<!-- /skillevo -->'
PRIOR_MARKERS=(
    (('<!-- '+LONG_ID+':').encode(),('<!-- /'+LONG_ID+' -->').encode()),
    (('<!-- '+PRIOR_ID+':').encode(),('<!-- /'+PRIOR_ID+' -->').encode()),
    (PREVIOUS_START,PREVIOUS_END),
)

def has_marker(raw):
    return any(mark in raw for pair in ((BLOCK_START,BLOCK_END),*PRIOR_MARKERS) for mark in pair)

def same_output(actual,expected):
    if actual==expected:
        return True
    raw,mode=expected['SKILL.md']
    body,mark,tail=raw.partition(BLOCK_START)
    if not mark or not tail.startswith(b'v1 '):
        return False
    content,end,newline=tail.rpartition(BLOCK_END)
    if not end or newline not in (b'\n',b'\r\n'):
        return False
    # 只认可历史快照的整套起止标记，正文、规则、换行、权限和其余文件均须一致。
    for start,stop in PRIOR_MARKERS:
        previous=body+start+content+stop+newline
        if actual=={**expected,'SKILL.md':(previous,mode)}:
            return True
    return False

def render(tree,rules):
    raw,mode=tree['SKILL.md']
    metadata(raw)
    text=raw.decode()
    require(not has_marker(raw),'检测到未知受管块')
    conflict=semantic(text,[r['text'] for r in rules])
    if conflict:
        problem=Block('语义冲突 '+str(conflict)+'，个人规则与正文不能同时满足')
        problem.field=conflict
        raise problem
    extra=[]
    covered=[]
    for r in rules:
        line=r['text']
        require(not has_marker(line.encode()),'规则中不能嵌入受管标记')
        if line in text.splitlines():
            covered.append(r['id'])
        elif line not in extra:
            extra.append(line)
    if extra:
        nl='\r\n' if b'\r\n' in raw else '\n'
        block=nl.join(['','',f'{BLOCK_START.decode()}v1 {sha(rules)} -->','## 个人经验',*extra,BLOCK_END.decode(),''])
        require(len(block.encode())<=8192,'经验超长，需整理')
        raw+=block.encode()
    out={**tree,'SKILL.md':(raw,mode)}
    for k,(body,_) in out.items():
        require(not SECRET.search(body.decode(errors='ignore')),'发现敏感字段',5)
    verify_documents(out)
    return out,covered
