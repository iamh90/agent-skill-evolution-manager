import contextlib, hashlib, json, os, re, shutil, sqlite3, stat, subprocess, sys, tempfile, time, uuid
from pathlib import Path

# 现用和历代目录都受自身保护。旧标识只用于识别和保护历史文件。
MANAGER_ID = 'sesas'
LONG_ID = 'self-evolution-system-for-agents-and-skills'
PRIOR_ID = 'agent-skill-evolution-manager'
MANAGER_IDS = frozenset({MANAGER_ID, LONG_ID, PRIOR_ID, 'skill-evolution-manager'})
DATA_DIRECTORY = 'SelfEvolutionSystemForAgentsAndSkills'
PRIOR_DIRECTORIES = ('AgentSkillEvolutionManager', 'SkillEvolutionManager')

class Block(Exception):
    def __init__(self, message, code=4):
        super().__init__(message)
        self.code = code

def require(ok, message, code=4):
    if not ok:
        raise Block(message, code)

def pack(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',', ':'))

def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else pack(data).encode()).hexdigest()

def uid():
    return uuid.uuid4().hex

def atomic(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def linked(p):
    return p.is_symlink() or p.is_junction()

def trusted(p):
    p = Path(p).absolute()
    require(not any(linked(q) for q in (p,*p.parents)), '链接或联接点不可写')
    return p.resolve()

def metadata(body):
    """Small, non-executing frontmatter reader. Preserve opaque metadata for diffing."""
    lines=body.decode('utf-8-sig').splitlines()
    require(lines and lines[0]=='---' and '---' in lines[1:],'缺少元数据',5)
    end=lines.index('---',1)
    head={}
    n=1
    while n<end:
        line=lines[n]
        n+=1
        if not line.strip() or line.startswith('#'):
            continue
        name,sep,value=line.partition(':')
        value=value.strip()
        require(sep and re.fullmatch(r'[a-zA-Z0-9_-]+',name) and name not in head,
                '复杂或重复元数据需审阅',5)
        if re.fullmatch(r'[|>][-+]?',value) or (not value and name=='metadata'):
            chunks=[]
            while n<end and (lines[n].startswith(' ') or not lines[n].strip()):
                chunks.append(lines[n])
                n+=1
            require(chunks and any(t.strip() for t in chunks),'元数据块为空',5)
            if name=='metadata':
                value='\n'.join(chunks)
            else:
                value=(' ' if value.startswith('>') else '\n').join(t.strip() for t in chunks).strip()
        else:
            require(value and not value.startswith(('!','&','*','[','{','|','>')),'元数据格式不受支持',5)
            if value.startswith(("'",'"')):
                require(len(value)>1 and value[-1]==value[0],'元数据引号不完整',5)
                value=value[1:-1]
        require(value.strip() and not any(ord(ch)<32 and ch!='\n' for ch in value),'元数据值为空或包含控制字符',5)
        head[name]=value
    require(head.get('name') and head.get('description') and not re.search(r'[\s/\\:]',head['name']),
            '名称或描述不符合要求',5)
    return head

def scan(roots):
    seen=set()
    for root in roots:
        root=Path(root)
        if not root.is_dir():
            continue
        for folder,dirs,files in os.walk(root):
            p=Path(folder)
            dirs[:]=[d for d in dirs if d not in ('.git','node_modules') and not linked(p/d)]
            if 'SKILL.md' not in files or p.resolve() in seen:
                continue
            dirs.clear()
            seen.add(p.resolve())
            try:
                trusted(p/'SKILL.md')
                from .coordination import detect
                meta=metadata((p/'SKILL.md').read_bytes())
                yield dict(name=meta['name'],suggestions=detect(meta),path=str(p),owner='外部或受保护' if protected(p) else '待核对',
                           writable=bool(p.stat().st_mode & stat.S_IWUSR) and not protected(p),status='protected' if protected(p) else 'discovered')
            except (Block, OSError, UnicodeError):
                yield dict(name=p.name,path=str(p),status='invalid')

def protected(p):
    return bool(set(map(str.lower,p.parts)) & {'.system','plugins','plugin-cache','windowsapps','program files',*MANAGER_IDS})

def doctor():
    out={'python':sys.version.split()[0],'platform':sys.platform,'desktop':'未验证','CLI事件':'未验证','WSL':'未探测','user':Path.home().name,
         'HOME':str(Path.home()),'CODEX_HOME':os.environ.get('CODEX_HOME',str(Path.home()/'.codex'))}
    for tool in ('git','codex'):
        try:
            out[tool]=subprocess.run([tool,'--version'],capture_output=True,timeout=5,check=True).stdout.decode().strip()
        except (OSError,subprocess.SubprocessError):
            out[tool]='不可用'
    return out

class Store:
    def __init__(self, home, readonly=False):
        self.home=trusted(home)
        self.readonly=readonly
        file=trusted(self.home/'state.sqlite3')
        require(not file.exists() or file.stat().st_nlink==1,'拒绝使用硬链接资料库')
        if not readonly:
            self.home.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(file.as_uri()+'?mode='+('ro' if readonly else 'rwc'),uri=True,timeout=5)
        self.db.execute('pragma foreign_keys=on')
        self.db.execute('pragma secure_delete=on')
        self.db.row_factory=sqlite3.Row
        version=self.db.execute('pragma user_version').fetchone()[0]
        self.db.execute('pragma trusted_schema=off')
        require(version<=2,'数据库版本过新',6)
        if not version and not readonly:
            if file.stat().st_size:
                self.backup(self.home/('migration-'+uid()+'.db'))
            self.db.executescript("""
            BEGIN;
            CREATE TABLE instances(id TEXT PRIMARY KEY,path TEXT UNIQUE,info TEXT,active TEXT,learn TEXT,updating TEXT);
            CREATE TABLE releases(id TEXT PRIMARY KEY,i TEXT REFERENCES instances,parent TEXT,data TEXT);
            CREATE TABLE proposals(id TEXT PRIMARY KEY,i TEXT REFERENCES instances,state TEXT,data TEXT,seal TEXT);
            CREATE TABLE events(id TEXT PRIMARY KEY,i TEXT REFERENCES instances,task TEXT,kind TEXT,text TEXT,stamp REAL);
            CREATE TABLE rules(id TEXT PRIMARY KEY,data TEXT,state TEXT);
            CREATE TABLE jobs(id TEXT PRIMARY KEY,stamp REAL,data TEXT);
            CREATE TABLE audit(stamp REAL,i TEXT,action TEXT,detail TEXT);
            CREATE TABLE cases(id TEXT PRIMARY KEY,i TEXT REFERENCES instances,data TEXT);
            CREATE TABLE runs(id TEXT PRIMARY KEY,i TEXT REFERENCES instances,data TEXT);
            PRAGMA user_version=1;
            COMMIT;""")
        if version<2 and not readonly:
            if version==1:
                self.backup(self.home/('migration-'+uid()+'.db'))
            self.db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS insights(id TEXT PRIMARY KEY,i TEXT REFERENCES instances,scene TEXT,keyword TEXT,state TEXT,data TEXT);
            CREATE INDEX IF NOT EXISTS insight_lookup ON insights(i,scene,state);
            CREATE TABLE IF NOT EXISTS suppressed(i TEXT,key TEXT,reason TEXT,PRIMARY KEY(i,key));
            CREATE TABLE IF NOT EXISTS origins(i TEXT,signature TEXT,source TEXT,stage TEXT,PRIMARY KEY(i,signature,source));
            PRAGMA user_version=2;
            COMMIT;""")
        self.version=self.db.execute('pragma user_version').fetchone()[0]
    @classmethod
    def memory(cls,home,source=None,raw=None):
        """Preview or inspect a backup without putting database copies on disk."""
        obj=cls.__new__(cls)
        obj.home=trusted(home)
        obj.readonly=raw is not None
        obj.db=sqlite3.connect(':memory:')
        try:
            if obj.readonly:
                require(hasattr(obj.db,'deserialize'),'解释器缺少 SQLite 内存导入能力，不能安全预检',6)
                obj.db.deserialize(raw)
            else:
                source.db.backup(obj.db)
                obj.source=source.home
            obj.db.row_factory=sqlite3.Row
            obj.db.execute('pragma trusted_schema=off')
            obj.db.execute('pragma foreign_keys=on')
            obj.db.execute('pragma secure_delete=on')
            obj.db.execute('pragma temp_store=memory')
            if obj.readonly:
                obj.db.execute('pragma query_only=on')
            obj.version=obj.db.execute('pragma user_version').fetchone()[0]
            return obj
        except BaseException:
            obj.db.close()
            raise
    def backup(self,path):
        with contextlib.closing(sqlite3.connect(path)) as dest:
            self.db.backup(dest)
    def sql(self,q,*args):
        return self.db.execute(q,args)
    def one(self,q,*args):
        row=self.sql(q,*args).fetchone()
        require(row is not None,'找不到对应记录',2)
        return dict(row)
    def log(self,i,action,detail=''):
        self.sql('insert into audit values(?,?,?,?)',time.time(),i,action,detail)
    def close(self):
        self.db.close()

class FakeProvider:
    def suggest(self,text):
        return {'text':text,'provider':'offline'}
