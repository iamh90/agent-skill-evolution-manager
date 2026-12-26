from skillevo.core import *
import unittest

class Lab(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='演示 空格 ')
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.env=os.environ.copy()
        def restore():
            for k in ('HOME','USERPROFILE','CODEX_HOME','GIT_CONFIG_GLOBAL','GIT_CONFIG_NOSYSTEM','GIT_AUTHOR_NAME','GIT_COMMITTER_NAME','GIT_AUTHOR_EMAIL','GIT_COMMITTER_EMAIL'):
                if k in self.env:
                    os.environ[k]=self.env[k]
                else:
                    os.environ.pop(k,None)
        self.addCleanup(restore)
        os.environ.update(HOME=str(self.root),USERPROFILE=str(self.root),CODEX_HOME=str(self.root/'codex'),
                          GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_AUTHOR_NAME='test',
                          GIT_COMMITTER_NAME='test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_EMAIL='test@example.invalid')
        self.home=self.root/'state'
        self.db=Store(self.home)
        self.addCleanup(self.db.close)
        self.live=self.root/'skills'/'a'
        self.repo=self.root/'remote'
        self.repo.mkdir()
        self.git('init','-q')
        self.git('config','core.autocrlf','false')
        self.body=b'---\nname: demo\ndescription: test\n---\nterm=old\n\n## Output\nformat=text\n\n## Style\ntone=draft\n\n## Notes\nkeep\n'
        self.first=self.commit(self.body)
        for n in ('a','b'):
            p=self.live.with_name(n)
            p.mkdir(parents=True)
            (p/'SKILL.md').write_bytes(self.body)
    def git(self,*args):
        return subprocess.check_output(['git',*args],cwd=self.repo).decode().strip()
    def commit(self,body):
        (self.repo/'SKILL.md').write_bytes(body)
        self.git('add','.')
        self.git('commit','-qm','fixture')
        return self.git('rev-parse','HEAD')
