"""One-shot focused-field dictation; no clipboard changes or automatic submission."""
from input_worker import bridge


def _run(operation,payload=None):
    return bridge.request(operation,payload)


def warmup():
    return _run('ping').get('ok',False)


def capture_context(foreground=None):
    result=_run('capture',{'foreground':foreground})
    return result if result.get('ok') else {'editable':False,'selection':'','capture_failed':True,'reason':result.get('error','Unsupported field.')}


def insert_text(context,text):
    if not context.get('editable') or not context.get('runtime') or not context.get('token'):
        raise ValueError(context.get('reason') or 'Click the intended text field, press Alt+V and say “dictate” followed by your text. Passwords, terminals and read-only surfaces are not changed.')
    if not text.strip() or len(text)>10000 or any(ord(char)<32 or ord(char)==127 for char in text):
        raise ValueError('Use 1-10000 printable characters. VoiceOS never inserts control keys or submits the field.')
    result=_run('insert',{'context':context,'text':text})
    if not result.get('ok'):
        raise ValueError(result.get('error','Insertion could not be confirmed. Check the field before retrying.'))
    verified=bool(result.get('verified'))
    return {'ok':True,'path':'direct-field','method':result.get('method'),'verified':verified,
            'detail':'Text inserted. Nothing was submitted.' if verified else 'Text input delivered. Check the field before sending; nothing was submitted.'}
