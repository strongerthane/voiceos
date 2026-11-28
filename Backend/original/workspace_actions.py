"""Explicit filename search and durable reminder notifications. No file-content ingestion."""
from datetime import datetime, timedelta
from pathlib import Path
import os
import re
import sqlite3
import threading
import time
import uuid
from urllib.parse import quote_plus, urlsplit

from user_paths import user_dir

DOCUMENT_TYPES={'.txt','.md','.pdf','.docx','.xlsx','.pptx','.csv','.rtf','.png','.jpg','.jpeg','.webp'}
SKIP_DIRS={'node_modules','.git','.venv','venv','__pycache__','appdata','.codex','$recycle.bin','windows','program files'}


def search_terms(query):
    query=re.sub(r"\blast year(?:'s)?\b",str(datetime.now().year-1),query.lower())
    terms=re.findall(r'[\w-]+',query)
    ignore={'find','search','for','the','my','a','an','file','files','document','documents','please','named','called'}
    return [word.rstrip('s') if len(word)>4 else word for word in terms if word not in ignore][:12]


def default_search_roots():
    home=Path.home()
    candidates=[home/name for name in ('Documents','Desktop','Downloads')]
    if os.environ.get('OneDrive'):
        candidates += [Path(os.environ['OneDrive'])/name for name in ('Documents','Desktop')]
    return list(dict.fromkeys(path.resolve() for path in candidates if path.is_dir()))


class LocalFileIndex:
    def __init__(self,roots=None):
        self.roots=[Path(root).expanduser().resolve() for root in (roots if roots is not None else default_search_roots())]
        self._rows=[]
        self._lock=threading.Lock()
        self._ready=threading.Event()
        self._building=False
        self._stamp=0
        self._limited=False

    def refresh(self):
        with self._lock:
            if self._building:
                return
            self._building=True
            self._ready.clear()
        threading.Thread(target=self._build,name='VoiceOS-file-index',daemon=True).start()

    def _build(self):
        rows=[]
        deadline=time.monotonic()+4
        limited=False
        try:
            for base in self.roots:
                for directory,dirs,files in os.walk(base,followlinks=False):
                    dirs[:]=[name for name in dirs if not name.startswith('.') and name.lower() not in SKIP_DIRS and not (Path(directory)/name).is_symlink()]
                    if time.monotonic()>deadline or len(rows)>=50000:
                        limited=True
                        break
                    for name in files:
                        path=Path(directory)/name
                        if name.startswith('.') or path.suffix.lower() not in DOCUMENT_TYPES or re.search(r'password|credential|secret|token',name,re.I):
                            continue
                        try:
                            if path.is_symlink():
                                continue
                            stat=path.stat()
                            rows.append({'title':name,'path':str(path),'modified':stat.st_mtime,'bytes':stat.st_size,'source':'Files'})
                        except OSError:
                            pass
                if limited:
                    break
            with self._lock:
                self._rows=rows
                self._stamp=time.monotonic()
                self._limited=limited
        finally:
            with self._lock:
                self._building=False
            self._ready.set()

    def search(self,query):
        terms=search_terms(query)
        if not terms:
            return {'results':[],'notice':'Say part of a filename, such as tax returns or project notes.'}
        if time.monotonic()-self._stamp>60:
            self.refresh()
        self._ready.wait(.15)
        with self._lock:
            rows=list(self._rows)
            building,limited=self._building,self._limited
        ranked=[]
        for row in rows:
            title=row['title'].lower()
            hits=sum(term in title for term in terms)
            if hits:
                ranked.append((hits, row['modified'],row))
        ranked.sort(key=lambda item:(-item[0],-item[1],item[2]['title'].lower()))
        return {'results':[dict(row,detail=str(Path(row['path']).parent)) for _,_,row in ranked[:12]],
                'notice':'Indexing filenames. Refresh results in a moment.' if building else
                'Partial filename index: scan reached its time/file limit. Narrow your search folders.' if limited else
                'Filename matches in Documents, Desktop and Downloads (or your configured folders). File contents were not read.'}

    def open(self,result):
        path=Path(result['path']).resolve()
        if not any(path.is_relative_to(root) for root in self.roots) or path.suffix.lower() not in DOCUMENT_TYPES or not path.is_file():
            raise ValueError('That result is no longer an allowed document. Search again.')
        os.startfile(str(path))


def parse_reminder(text,now=None):
    now=now or datetime.now()
    match=re.match(r'^remind me\s+(.+)$',text.strip(),re.I)
    if not match:
        return None
    content=match.group(1)
    words={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'eleven':11,'twelve':12}
    relative=re.search(r'\bin\s+(\d+|'+ '|'.join(words) +r')\s+(minute|hour|day)s?\b',content,re.I)
    due=None
    if relative:
        amount=relative.group(1).lower()
        count=words[amount] if amount in words else int(amount)
        if not 1<=count<=365:
            raise ValueError('Choose a reminder delay between 1 and 365 units.')
        unit=relative.group(2).lower()
        due=(now+timedelta(**{unit+'s':count})).timestamp()
        content=(content[:relative.start()]+' '+content[relative.end():]).strip()
    else:
        at=re.search(r'\b(today|tomorrow)?\s*at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b',content,re.I)
        if at:
            hour,minute=int(at.group(2)),int(at.group(3) or 0)
            period=(at.group(4) or '').lower()
            if minute>59 or (period and not 1<=hour<=12) or (not period and hour>23):
                raise ValueError('Use a valid time, for example tomorrow at 9 am.')
            if period:
                hour=hour%12+(12 if period=='pm' else 0)
            when=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
            if at.group(1) and at.group(1).lower()=='tomorrow':
                when+=timedelta(days=1)
            if when<=now:
                raise ValueError('That time has passed. Specify tomorrow or a future time.')
            due=when.timestamp()
            content=(content[:at.start()]+' '+content[at.end():]).strip()
    content=re.sub(r'^to\s+','',content,flags=re.I).strip(' .,')
    if not content or len(content)>500:
        raise ValueError('Use a reminder message of 1–500 characters.')
    return {'text':content,'due':due}


class ReminderStore:
    def __init__(self,path=None):
        path=Path(path) if path else user_dir()/'reminders.sqlite'
        path.parent.mkdir(parents=True,exist_ok=True)
        self._lock=threading.Lock()
        self._db=sqlite3.connect(path,check_same_thread=False)
        self._db.row_factory=sqlite3.Row
        with self._db:
            self._db.execute('CREATE TABLE IF NOT EXISTS reminders (id TEXT PRIMARY KEY, text TEXT NOT NULL, due REAL, state TEXT NOT NULL)')
            self._db.execute("UPDATE reminders SET state='pending' WHERE state='shown'")

    def add(self,text,due=None):
        if not text.strip() or len(text)>500:
            raise ValueError('A reminder needs 1–500 characters.')
        item={'id':uuid.uuid4().hex,'text':text,'due':due,'state':'pending'}
        with self._lock,self._db:
            self._db.execute('INSERT INTO reminders VALUES (:id,:text,:due,:state)',item)
        return item

    def list(self):
        with self._lock:
            return [dict(row) for row in self._db.execute("SELECT * FROM reminders WHERE state!='done' ORDER BY due IS NULL,due LIMIT 100")]

    def claim_due(self,now=None):
        with self._lock,self._db:
            row=self._db.execute("SELECT * FROM reminders WHERE state='pending' AND due IS NOT NULL AND due<=? ORDER BY due LIMIT 1",(time.time() if now is None else now,)).fetchone()
            if row:
                self._db.execute("UPDATE reminders SET state='shown' WHERE id=?",(row['id'],))
                return dict(row)

    def complete(self,identifier):
        with self._lock,self._db:
            self._db.execute("UPDATE reminders SET state='done' WHERE id=?",(identifier,))

    def schedule(self,identifier,due):
        if due<=time.time():
            raise ValueError('Choose a future reminder time.')
        with self._lock,self._db:
            self._db.execute("UPDATE reminders SET state='pending',due=? WHERE id=?",(due,identifier))

    def close(self):
        with self._lock:
            self._db.close()


def workspace_intent(text):
    reminder=parse_reminder(text)
    if reminder:
        return {'kind':'reminder','reminder':reminder}
    if text.strip().lower() in {'show reminders','my reminders','show tasks'}:
        return {'kind':'reminders'}
    patterns=[(r'^(?:find|search(?: for)?)\s+(?:my\s+)?(?:files?|documents?)\s+(?:for\s+|named\s+|called\s+)?(.+)$','Files'),
              (r'^(?:find|search(?: for)?)\s+(?:my\s+)?(?:emails?|gmail)\s+(?:for\s+|about\s+)?(.+)$','Gmail'),
              (r'^(?:find|search)\s+(?:google\s+)?drive\s+(?:for\s+)?(.+)$','Drive'),
              (r'^(?:find|search)\s+notion\s+(?:for\s+)?(.+)$','Notion'),
              (r'^(?:find|search(?: for)?)\s+(.+?)\s+in\s+(?:my\s+)?(files|documents|gmail|email|drive|notion)$',None)]
    for pattern,source in patterns:
        match=re.match(pattern,text.strip(),re.I)
        if match:
            source=source or {'files':'Files','documents':'Files','gmail':'Gmail','email':'Gmail','drive':'Drive','notion':'Notion'}[match.group(2).lower()]
            return {'kind':'search','source':source,'query':match.group(1).strip()[:300]}
    match=re.match(r'^(?:find|search for)\s+(?:my\s+)?(.+)$',text.strip(),re.I)
    if match and re.search(r'\b(tax|returns?|notes?|documents?|invoices?|decks?|files?)\b',match.group(1),re.I):
        return {'kind':'search','source':'Files','query':match.group(1)[:300]}
    if re.search(r'\b(this|that|selected)\s+(person|name)\b',text,re.I) and re.search(r'linkedin',text,re.I):
        return {'kind':'context_linkedin'}
    return None


def linkedin_url(selection):
    if not selection or not selection.strip() or len(selection)>160 or len(selection.split())>12:
        raise ValueError('Select the person’s name first, then press Alt+V and ask for their LinkedIn.')
    return 'https://www.linkedin.com/search/results/people/?keywords='+quote_plus(selection.strip())


def open_cloud_result(result):
    url=result.get('url','')
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.username or parsed.password or parsed.hostname not in {'mail.google.com','drive.google.com','docs.google.com','www.notion.so','notion.so','app.notion.com'}:
        raise ValueError('The provider returned an unsupported result link.')
    import webbrowser
    if not webbrowser.open(url):
        raise OSError('Windows could not open that result.')
