"""Production desktop protocol with mocked OS boundaries; never sends input."""
import json
import subprocess
from windows_input_bridge import SCRIPT

FIXTURES=r'''
class DesktopFixturePattern {
 [int]$calls=0
 [bool]$fail=$false
 [void] Invoke() { $this.calls++; if ($this.fail) { throw 'Uncertain invocation' } }
}
class DesktopFixtureElement {
 [object]$Current
 [string]$runtime='7,8'
 [int]$focusCalls=0
 [DesktopFixturePattern]$pattern
 [int[]] GetRuntimeId() { return @($this.runtime.Split(',') | ForEach-Object {[int]$_}) }
 [bool] TryGetCurrentPattern([object]$id,[ref]$value) { $value.Value=$this.pattern; return $true }
 [void] SetFocus() { $this.focusCalls++ }
}
$script:checks=@()
function Check([bool]$value,[string]$name) { if (-not $value) {throw ('FAILED: '+$name)}; $script:checks+=,$name }
function Expect-Error($block,[string]$pattern,[string]$name) {
 $caught=$false; try { & $block | Out-Null } catch { $caught=$_.Exception.Message -match $pattern }
 Check $caught $name
}
function Get-InputForeground { return $script:foreground }
function Get-InputRuntime { return $script:runtime }
function Get-InputKeyState($key) { return $script:modifier }
function Desktop-Activate($handle) { $script:activated++; if ($script:activateOK) {$script:foreground=$handle}; return $script:activateOK }
function Desktop-Window($handle) { if ($handle -eq 42) {return $script:current}; return @{pid=$script:activePID} }
function Desktop-Blocked($element) { if ($element.Current.IsPassword) {throw 'Password blocked'}; return 'fixture' }
function Desktop-Rect($element) { return $script:nodeRect }
function Read-Field { if ($script:deniedField) {throw 'Protected focus'}; return @{} }
function Desktop-HitRoot($window,[int]$x,[int]$y) { return (-not $script:covered) }
function Desktop-SendClick($x,$y) {$script:sent++; $script:point=@($x,$y); return $script:count}
function Desktop-SendWheel($x,$y,$amount) {$script:sent++; $script:wheel=$amount; return $script:count}
function Desktop-SendKey($key,$modifier) {$script:sent++; $script:key=@($key,$modifier); return $script:count}
function Reset {
 $script:foreground=42; $script:activePID=100; $script:runtime='7,8'; $script:modifier=0
 $script:activated=0; $script:activateOK=$true; $script:sent=0; $script:count=3
 $script:covered=$false; $script:deniedField=$false; $script:nodeRect=@(20,20,80,30)
 $script:current=@{pid=200; started=123; title='Fixture'; rect=@(10,10,800,600); runtime='42'; handle=42}
 $script:e=[DesktopFixtureElement]::new(); $script:e.Current=@{IsEnabled=$true; IsOffscreen=$false; IsPassword=$false; Name='Test action'}
 $script:e.pattern=[DesktopFixturePattern]::new()
 $desktopSessions.Clear()
 $desktopSessions['test']=@{window=$script:current.Clone(); created=[DateTime]::UtcNow; focused='7,8';
  nodes=@{'1'=@{element=$script:e; name='Test action'; runtime='7,8'; rect=@(20,20,80,30)}}}
}
function Act([string]$action='click') { return Handle-Request @{operation='desktop_act';payload=@{snapshot='test'; owner=100; action=$action; target='1'; x=30; y=40; key='tab'; direction='down'}} }
Reset; $result=Act
Check ($result.ok -and $script:e.pattern.calls -eq 1 -and $script:sent -eq 0) 'exactly one UIA invoke without native fallback'
Expect-Error {Act} 'already used' 'one-use native snapshot'
Reset; $desktopSessions['test'].created=[DateTime]::UtcNow.AddSeconds(-46)
Expect-Error {Act} 'expired' 'expired snapshot rejected'
foreach ($part in @('pid','started','title','rect')) {
 Reset; switch ($part) {pid {$script:current.pid=999}; started {$script:current.started=999}; title {$script:current.title='Changed'}; rect {$script:current.rect=@(0,0,100,100)}}
 Expect-Error {Act} 'window changed' ('changed '+$part+' rejected')
 Check ($script:e.pattern.calls -eq 0 -and $script:sent -eq 0) ('no input after changed '+$part)
}
Reset; $script:foreground=99; $result=Act
Check ($result.ok -and $script:activated -eq 1 -and $script:foreground -eq 42) 'restore only from owning frontend'
Reset; $script:foreground=99; $script:activePID=999
Expect-Error {Act} 'another app' 'unrelated foreground never stolen'
Check ($script:activated -eq 0) 'no activation of unrelated foreground'
Reset; $script:foreground=99; $script:activateOK=$false
Expect-Error {Act} 'did not restore' 'Windows denied restore fails closed'
foreach ($part in @('name','runtime','rect','disabled','offscreen','password')) {
 Reset; switch ($part) {name {$script:e.Current.Name='Changed'}; runtime {$script:e.runtime='8,9'}; rect {$script:nodeRect=@(1,2,3,4)}; disabled {$script:e.Current.IsEnabled=$false}; offscreen {$script:e.Current.IsOffscreen=$true}; password {$script:e.Current.IsPassword=$true}}
 Expect-Error {Act} '(changed|Password)' ('changed node '+$part+' rejected')
 Check ($script:e.pattern.calls -eq 0 -and $script:sent -eq 0) ('no input after node '+$part)
}
Reset; $script:modifier=0x8000
Expect-Error {Act} 'modifiers' 'held modifiers block invoke'
Reset; $script:e.pattern.fail=$true
Expect-Error {Act} 'Uncertain invocation' 'uncertain invocation surfaced'
Check ($script:e.pattern.calls -eq 1 -and $script:sent -eq 0) 'uncertain invocation never retried'
Expect-Error {Act} 'already used' 'uncertain invocation consumes token'
Reset; $result=Act 'focus'
Check ($result.ok -and $script:e.focusCalls -eq 1) 'focus dispatch once'
Reset; $result=Act 'point'
Check ($result.ok -and $script:sent -eq 1) 'point dispatch once'
Reset; $script:covered=$true
Expect-Error {Act 'point'} 'covers' 'covered point never dispatched'
Reset; $result=Act 'point'
Check ($script:point[0] -eq 40 -and $script:point[1] -eq 50) 'window-relative coordinates become physical screen coordinates'
foreach ($xy in @(@(-1,0),@(0,-1),@(800,0),@(0,600))) {
 Reset
 Expect-Error {Desktop-Act @{snapshot='test';owner=100;action='point';x=$xy[0];y=$xy[1]}} 'outside' 'out-of-window point rejected'
 Check ($script:sent -eq 0) 'out-of-window point no dispatch'
}
Reset; $script:count=1
Expect-Error {Act 'point'} 'did not confirm' 'partial click reported without retry'
Check ($script:sent -eq 1) 'partial click once only'
Reset; $script:count=2; $result=Act 'scroll'
Check ($result.ok -and $script:wheel -eq -360 -and $script:sent -eq 1) 'scroll direction and one dispatch'
Reset; $script:deniedField=$true
Expect-Error {Act 'scroll'} 'Protected' 'protected scroll focus rejected'
Reset; $script:count=2; $result=Act 'key'
Check ($result.ok -and $script:key[0] -eq 9 -and $script:key[1] -eq 0) 'whitelisted key dispatch'
Reset; $script:runtime='different'
Expect-Error {Act 'key'} 'focused control changed' 'changed key focus rejected'
Check ($script:sent -eq 0) 'changed key focus no input'
Reset
Expect-Error {Desktop-Act @{snapshot='test';owner=100;action='key';key='win+r'}} 'not supported' 'system key rejected natively'
Reset; $script:deniedField=$true
Expect-Error {Act 'key'} 'Protected' 'protected key focus rejected'
Reset; $script:count=1
Expect-Error {Act 'key'} 'did not confirm' 'partial key reported without replay'
Check ($script:sent -eq 1) 'partial key once only'
Reset
Expect-Error {Act 'unknown'} 'Unsupported' 'unknown action rejected'
ConvertTo-Json -Compress -Depth 3 -InputObject @{passed=$true;count=$script:checks.Count;checks=$script:checks}
'''

def main():
    definitions=SCRIPT.split('[Console]::WriteLine(\'{"ready":true}\')',1)[0]
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                           definitions+'\nInvoke-Expression ([Console]::In.ReadToEnd())\n'],
                          input=FIXTURES,text=True,encoding='utf-8',capture_output=True,timeout=30,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:
        raise RuntimeError(result.stderr[-6000:])
    print(json.dumps(json.loads(result.stdout.strip().splitlines()[-1]),indent=2))

if __name__=='__main__': main()
