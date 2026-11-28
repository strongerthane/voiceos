"""Model-free desktop commands with immutable, expiring, one-use reviews."""
import copy
import os
import re
import threading
import time
import uuid

from input_worker import bridge
from screen_pointer_overlay import ScreenPointerOverlay

KEYS={'tab','shift+tab','escape','enter','space','backspace','delete','left','right','up','down','home','end','page up','page down',
      'ctrl+a','ctrl+s','ctrl+z','ctrl+y','ctrl+f','ctrl+l','ctrl+n','ctrl+o','ctrl+w','ctrl+tab','alt+left','alt+right'}


def parse_step(text):
    text=text.strip()
    point=re.fullmatch(r'click at\s+(\d{1,5})\s*[, ]\s*(\d{1,5})',text,re.I)
    if point:
        return {'action':'point','x':int(point[1]),'y':int(point[2]),'screen_pointer':True}
    target=re.fullmatch(r'(click|choose|activate|focus)\s+(.{1,240})',text,re.I)
    if target:
        name=target[2].strip().strip('"\'')
        if not name: raise ValueError('Name the control to click or focus.')
        return {'action':'focus' if target[1].lower()=='focus' else 'click','name':name}
    scroll=re.fullmatch(r'scroll\s+(up|down)',text,re.I)
    if scroll:
        return {'action':'scroll','direction':scroll[1].lower()}
    key=re.fullmatch(r'press\s+(.+)',text,re.I)
    if key:
        value=key[1].lower().replace('control','ctrl').replace(' plus ','+').replace(' + ','+')
        value={'return':'enter','esc':'escape','pageup':'page up','pagedown':'page down','shift tab':'shift+tab'}.get(value,value)
        if value not in KEYS: raise ValueError('Use a supported navigation/editing key. Windows/system shortcuts and arbitrary key sequences are not supported.')
        return {'action':'key','key':value}
    raise ValueError('Use “click Save”, “focus Search”, “scroll down”, “press tab”, or “click at 300, 200”.')


def desktop_intent(text):
    clean=text.strip()
    if clean.lower() in {'show controls','list controls','what can i click'}: return {'kind':'observe'}
    if clean.lower() in {'cancel desktop task','stop desktop task'}: return {'kind':'cancel'}
    if not re.match(r'^(click|choose|activate|focus|scroll|press)\b',clean,re.I): return None
    parts=re.split(r'\s+then\s+',clean,flags=re.I)
    if len(parts)>8: raise ValueError('Use at most eight desktop steps per request.')
    if len(parts)>1 and any(re.search(r'\b(?:control|item)\s+\d+\s*$',part,re.I) for part in parts):
        raise ValueError('Numbered controls are for a single observed step. Use names in multi-step tasks, or show controls again between numbered requests.')
    return {'kind':'steps','steps':[parse_step(part) for part in parts]}


class DesktopController:
    def __init__(self,transport=None,clock=None,overlay=None):
        self.transport=transport or bridge
        self.clock=clock or time.monotonic
        self._lock=threading.Lock()
        self._pending={}
        self._observation=None
        self._overlay=overlay

    def cancel(self,token=None):
        with self._lock:
            if token: self._pending.pop(token,None)
            else: self._pending.clear()

    def observe(self,context=None,expected_pid=None):
        payload={'owner':os.getpid(),'foreground':(context or {}).get('foreground',0)}
        found=self.transport.request('desktop_observe',payload)
        if not found.get('ok'): raise ValueError(found.get('error','Could not observe the active app.'))
        if expected_pid and found.get('pid')!=expected_pid: raise ValueError('The task opened a different app. Start a new reviewed request for that app.')
        found=copy.deepcopy(found)
        found['_observed_at']=self.clock()
        self._observation=found
        return found

    def prepare(self,steps,context=None,expected_pid=None):
        if not steps: raise ValueError('No desktop action was requested.')
        self.cancel()
        step=copy.deepcopy(steps[0])
        indexed=re.fullmatch(r'(?:control|item)\s+(\d+)',step.get('name',''),re.I)
        if indexed:
            found=copy.deepcopy(self._observation)
            if not found or self.clock()-found['_observed_at']>40: raise ValueError('Say “show controls” again; the numbered observation expired.')
            if (context or {}).get('foreground') and context['foreground']!=found.get('foreground'): raise ValueError('Activate the observed app before choosing its numbered control.')
            matches=[item for item in found.get('controls',[]) if str(item['id'])==indexed[1]]
        else:
            found=self.observe(context,expected_pid)
            wanted=step.get('name','').casefold()
            matches=[item for item in found.get('controls',[]) if item.get('name','').casefold()==wanted] if wanted else []
            if wanted and not matches:
                matches=[item for item in found.get('controls',[]) if wanted in item.get('name','').casefold()]
        screen_pointer=False
        if step['action'] in {'click','focus'}:
            if len(matches)!=1:
                raise ValueError('No unique visible control matched. Say “show controls”, activate the target app, then “click control 3” (using its actual number).')
            step['target']=str(matches[0]['id'])
            target=f"{matches[0]['role']}: {matches[0]['name']}"
        elif step['action']=='point':
            screen_pointer=bool((context or {}).get('screen_pointer') or step.get('screen_pointer'))
            if screen_pointer:
                # Absolute screen coordinates — no window-relative validation.
                step['screen_pointer']=True
                target=f"Screen coordinate ({step['x']}, {step['y']})"
            else:
                if step['x']>=found['rect'][2] or step['y']>=found['rect'][3]: raise ValueError('That coordinate is outside the active window.')
                target=f"Window-relative physical pixel ({step['x']}, {step['y']})"
        elif step['action']=='key': target='Key: '+step['key']
        else: target='Scroll '+step['direction']+' at the window center'
        token=uuid.uuid4().hex
        record={'step':step,'remaining':copy.deepcopy(steps[1:]),'snapshot':found['snapshot'],
                'pid':found.get('pid'),'expires':self.clock()+40,'app':found['app'],'title':found['title'],'target':target,
                'screen_x':step.get('x'),'screen_y':step.get('y'),'screen_pointer':screen_pointer}
        with self._lock: self._pending[token]=record
        return {'ok':True,'path':'desktop','ui_action':'desktop-review','detail':'Review the desktop action. Nothing executed yet.',
                'review':{'approval':token,'app':record['app'],'title':record['title'],'action':step['action'],
                          'target':target,'remaining':len(record['remaining']),'expires_in':40,
                          'screen_x':record['screen_x'],'screen_y':record['screen_y'],'screen_pointer':screen_pointer}}

    def approve(self,token):
        with self._lock: record=self._pending.pop(token,None)
        if not record or self.clock()>record['expires']: raise ValueError('This action review expired or was cancelled. Request it again.')
        step=record['step']
        payload={key:step[key] for key in ('action','target','x','y','key','direction') if key in step}
        if record.get('screen_pointer'):
            payload['screen_pointer']=True
        payload.update(snapshot=record['snapshot'],owner=os.getpid())
        result=self.transport.request('desktop_act',payload)
        if not result.get('ok'):
            raise ValueError(result.get('error','Action outcome is uncertain. Inspect the app before retrying.'))
        # Flash confirmation at the clicked screen coordinate.
        if record.get('screen_pointer') and self._overlay is not None:
            self._overlay.flash(record['screen_x'], record['screen_y'])
        if record['remaining']:
            # Never approve a future control from an old observation. Every step
            # resolves against the post-action app and gets its own review.
            try:
                return self.prepare(record['remaining'],expected_pid=record['pid'])
            except ValueError as error:
                return {'ok':False,'path':'desktop','completed_step':True,'detail':'The approved step executed. Stopped before the next step: '+str(error)}
        return dict(result,path='desktop')
