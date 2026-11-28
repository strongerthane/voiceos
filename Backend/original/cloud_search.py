"""Explicit read-only searches. Nothing is forwarded to an AI model or indexed on disk."""
import json
import re
from pathlib import Path
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor,wait
from urllib.parse import urlencode

import gmail_client
from secure_store import _crypt
from user_paths import user_dir


def notion_status():
    return (user_dir()/'notion-search.bin').is_file()


def save_notion_token(token):
    path=user_dir()/'notion-search.bin'
    path.parent.mkdir(parents=True,exist_ok=True)
    if not token:
        path.unlink(missing_ok=True)
        return
    if len(token)>4096 or any(character.isspace() for character in token):
        raise ValueError('Enter a valid Notion integration token, without whitespace.')
    encrypted=_crypt(token.encode('utf-8'))
    temporary=path.with_suffix('.tmp')
    temporary.write_bytes(encrypted)
    temporary.replace(path)


def _notion_search(query):
    path=user_dir()/'notion-search.bin'
    if not path.is_file():
        return {'results':[],'notice':'Notion is not connected. Add a read-only integration in Connections and share the pages with it.'}
    token=_crypt(path.read_bytes(),decrypt=True).decode('utf-8')
    request=urllib.request.Request('https://api.notion.com/v1/search',data=json.dumps({'query':query,'page_size':12,'sort':{'direction':'descending','timestamp':'last_edited_time'}}).encode('utf-8'),
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','Notion-Version':'2025-09-03'})
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    with urllib.request.build_opener(NoRedirect).open(request,timeout=8) as response:
        data=json.loads(response.read(512000))
    results=[]
    for item in data.get('results',[])[:12]:
        title=''
        for prop in item.get('properties',{}).values():
            if prop.get('type')=='title':
                title=''.join(fragment.get('plain_text','') for fragment in prop.get('title',[]))
                break
        title=title or ''.join(fragment.get('plain_text','') for fragment in item.get('title',[])) or 'Untitled page'
        results.append({'title':title,'source':'Notion','detail':'Shared page · '+item.get('last_edited_time',''),'url':item.get('url','')})
    return {'results':results,'notice':'Title matches only, limited to pages shared with this Notion integration.'}


def search(source,query):
    if not isinstance(query,str) or not query.strip() or len(query)>300:
        raise ValueError('Use a search query of 1–300 characters.')
    try:
        if source=='Notion':
            return _notion_search(query)
        account=gmail_client.status()
        permission={'Gmail':'gmail_search','Drive':'drive_search'}.get(source)
        if not permission:
            raise ValueError('Unknown search provider.')
        if not account.get('connected') or not account.get(permission):
            return {'results':[],'notice':f'{source} search is not connected. Enable its read permission explicitly in Ctrl+G settings.'}
        scope=gmail_client.READ_SCOPE if source=='Gmail' else gmail_client.DRIVE_SCOPE
        token,_=gmail_client._credentials([scope])
        if source=='Gmail':
            url='https://gmail.googleapis.com/gmail/v1/users/me/messages?'+urlencode({'q':query,'maxResults':8})
            data=gmail_client._json_request(url,token)
            def metadata(item):
                identifier=item.get('id','')
                if not re.fullmatch(r'[A-Za-z0-9_-]+',identifier):
                    return None
                meta=gmail_client._json_request(f'https://gmail.googleapis.com/gmail/v1/users/me/messages/{identifier}?format=metadata&metadataHeaders=Subject&metadataHeaders=From&metadataHeaders=Date',token)
                headers={header.get('name','').lower():header.get('value','') for header in meta.get('payload',{}).get('headers',[])}
                return {'title':headers.get('subject') or '(No subject)','source':'Gmail','detail':headers.get('from','')+' · '+headers.get('date',''),
                        'url':'https://mail.google.com/mail/?'+urlencode({'authuser':account['email']})+'#all/'+identifier}
            pool=ThreadPoolExecutor(max_workers=4)
            futures=[pool.submit(metadata,item) for item in data.get('messages',[])[:8]]
            completed,pending=wait(futures,timeout=3)
            results=[]
            for future in futures:
                if future in completed:
                    try:
                        row=future.result()
                        if row:
                            results.append(row)
                    except Exception:
                        pass
            for future in pending:
                future.cancel()
            pool.shutdown(wait=False,cancel_futures=True)
            return {'results':results,'notice':('Some headers did not arrive in time. Refresh to try again. ' if len(results)<len(futures) else '')+
                    'Gmail matches; only headers are displayed. No mail content was sent to an AI model.'}
        escaped=query.replace('\\','\\\\').replace("'","\\'")
        url='https://www.googleapis.com/drive/v3/files?'+urlencode({'q':f"trashed = false and name contains '{escaped}'",'pageSize':12,
            'fields':'files(id,name,mimeType,modifiedTime,webViewLink)','orderBy':'modifiedTime desc'})
        data=gmail_client._json_request(url,token)
        return {'results':[{'title':item.get('name','Untitled document'),'source':'Drive','detail':item.get('mimeType','')+' · '+item.get('modifiedTime',''),
                            'url':item.get('webViewLink') or 'https://drive.google.com/file/d/'+item['id']+'/view'} for item in data.get('files',[])[:12]],
                'notice':'Google Drive filename matches. File contents are not downloaded.'}
    except gmail_client.GmailError as error:
        return {'results':[],'notice':str(error)}
    except urllib.error.HTTPError as error:
        message='Permission expired or access was denied. Reconnect this provider.' if error.code in (401,403) else 'Provider search failed. Check the service and try again.'
        return {'results':[],'notice':message}
    except (OSError,ValueError,KeyError):
        return {'results':[],'notice':'Search could not finish. Check the connection and try again. No results were invented.'}
