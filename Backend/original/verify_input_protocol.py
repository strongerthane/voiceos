"""Exercise the production Windows worker's protocol without reading/moving any app.

Native C# structs and UIA enums are compiled. Only the OS boundary functions
and field provider are replaced by fixtures; SendInput is never invoked here.
"""
import json
import os
from pathlib import Path
import subprocess
from windows_input_bridge import SCRIPT

FIXTURES = r'''
class FixtureRange {
 [bool]$collapsed=$false
 [bool]$selected=$false
 [FixtureRange] Clone() { return $this }
 [void] MoveEndpointByRange([System.Windows.Automation.Text.TextPatternRangeEndpoint]$endpoint,[FixtureRange]$other,[System.Windows.Automation.Text.TextPatternRangeEndpoint]$target) {
  if ($endpoint -ne [System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start -or $target -ne [System.Windows.Automation.Text.TextPatternRangeEndpoint]::End) { throw 'Wrong caret endpoint' }
  $this.collapsed=$true
 }
 [void] Select() { $this.selected=$true }
}
class FixtureElement { [int[]] GetRuntimeId() { return @(42,7) } }
class FixtureValue {
 [string]$Value=''
 [int]$writes=0
 [void] SetValue([string]$text) { $this.Value=$text; $this.writes++ }
}
$script:fixtures=@()
$script:sent=@()
$script:foreground=42
$script:modifier=0
function Get-InputForeground { return $script:foreground }
function Get-InputRuntime { if ($script:runtimeOverride) { return $script:runtimeOverride }; return $script:field.runtime }
function Get-InputKeyState([int]$key) { return $script:modifier }
function Read-Field {
 $copy=$script:field.Clone()
 if ($null -ne $copy.vp) {
  $copy.value=$copy.vp.Value
  $copy.hash=Fingerprint $copy.value
 }
 return $copy
}
function Send-Literal([string]$text) {
 $script:sent+=,$text
 $f=$script:field
 $f.value=$f.value.Substring(0,$f.start)+$text+$f.value.Substring($f.start+$f.length)
 $f.hash=Fingerprint $f.value
 $f.start=$f.start+$text.Length; $f.length=0; $f.selection=''
 if ($script:partial) { return 1 }
 return $text.Length*2
}
function New-Field([string]$text='', [int]$start=-1, [int]$length=0, [bool]$valuePattern=$false) {
 if ($start -lt 0) { $start=$text.Length }
 $range=[FixtureRange]::new()
 $vp=$null
 if ($valuePattern) { $vp=[FixtureValue]::new(); $vp.Value=$text }
 $script:field=@{element=[FixtureElement]::new(); editable=$true; value=$text; hash=(Fingerprint $text);
  start=$start; length=$length; selection=$text.Substring($start,$length); foreground=42; runtime='42,7';
  vp=$vp; tp=@{DocumentRange=$range}; process='Fixture'; kind='ControlType.Edit'; class='Edit'}
 $script:sent=@(); $script:foreground=42; $script:modifier=0; $script:partial=$false; $script:runtimeOverride=$null
}
function Capture { return Handle-Request @{operation='capture';payload=@{foreground=42}} }
function Insert($capture,[string]$text) { return Handle-Request @{operation='insert';payload=@{context=$capture;text=$text}} }
function Check([bool]$condition,[string]$name) {
 if (-not $condition) { throw ('FAILED: '+$name) }
 $script:fixtures+=,$name
}
function Expect-Error($operation,[string]$pattern,[string]$name) {
 $caught=$false
 try { & $operation | Out-Null } catch { $caught=$_.Exception.Message -match $pattern }
 Check $caught $name
}
New-Field '' 0 0 $true
$capture=Capture
Check (-not $sessions[$capture.token].field.ContainsKey('value') -and -not $sessions[$capture.token].field.ContainsKey('element') -and -not $sessions[$capture.token].field.ContainsKey('selection')) 'target snapshot stores hashes, not document contents'
$result=Insert $capture 'First sentence.'
Check ($result.verified -and $result.method -eq 'value-pattern') 'empty field verified'
Check ($script:field.tp.DocumentRange.collapsed -and $script:field.tp.DocumentRange.selected) 'caret collapsed at end after SetValue'
Check ($script:field.vp.writes -eq 1 -and $script:sent.Count -eq 0) 'single SetValue without input fallback'
Expect-Error { Insert $capture 'duplicate' } 'expired' 'one-use token rejects duplicate'

New-Field 'First sentence.'
$capture=Capture; $result=Insert $capture 'Second sentence.'
Check ($script:field.value -eq 'First sentence. Second sentence.' -and $result.verified) 'successive utterance spacing'
New-Field 'helloWorld' 5
$capture=Capture; $result=Insert $capture 'new'
Check ($script:field.value -eq 'hello new World') 'middle caret spacing'
New-Field 'Hello'
$capture=Capture; $result=Insert $capture ', world!'
Check ($script:field.value -eq 'Hello, world!') 'punctuation has no extra prefix space'
New-Field 'old phrase' 0 10
$capture=Capture; $result=Insert $capture 'café 你好'
Check ($script:field.value -eq 'café 你好' -and $result.verified) 'selected range literal replacement'

foreach ($change in @('runtime','foreground','hash','start','length','selection')) {
 New-Field 'hello' 5
 $capture=Capture
 switch ($change) {
  runtime {$script:field.runtime='different'}
  foreground {$script:field.foreground=99}
  hash {$script:field.hash='changed'}
  start {$script:field.start=4}
  length {$script:field.length=1}
  selection {$script:field.selection='changed'}
 }
 Expect-Error { Insert $capture 'No' } 'changed' ('changed '+$change+' rejected')
 Check ($script:sent.Count -eq 0) ('changed '+$change+' never sends input')
}
New-Field 'hello'
$capture=Capture; $script:field.editable=$false
Expect-Error { Insert $capture 'No' } 'editable' 'read-only revalidation'
New-Field 'hello'
$capture=Capture; $sessions[$capture.token].created=[DateTime]::UtcNow.AddSeconds(-91)
Expect-Error { Insert $capture 'No' } 'expired' '90-second expiry'
New-Field 'hello'
$capture=Capture; $script:modifier=32768
Expect-Error { Insert $capture 'No' } 'modifiers' 'held modifiers block batch input'
Check ($script:sent.Count -eq 0) 'held modifiers do not inject'
New-Field 'hello'
$capture=Capture; $script:foreground=99
Expect-Error { Insert $capture 'No' } 'active app or focused field changed' 'last-moment foreground guard'
Check ($script:sent.Count -eq 0) 'foreground race does not inject'
New-Field 'hello'
$capture=Capture; $script:runtimeOverride='different-field'
Expect-Error { Insert $capture 'No' } 'focused field changed' 'last-moment same-window field guard'
Check ($script:sent.Count -eq 0) 'same-window focus race does not inject'
New-Field '' 0 0 $true
$capture=Capture; $script:runtimeOverride='different-field'
Expect-Error { Insert $capture 'No' } 'focused field changed' 'last-moment SetValue field guard'
Check ($script:field.vp.writes -eq 0) 'SetValue focus race does not overwrite'
New-Field 'hello'
$capture=Capture; $script:partial=$true
Expect-Error { Insert $capture 'No' } 'partly accepted' 'partial input is uncertain, not retried'
Check ($script:sent.Count -eq 1) 'partial input only attempted once'
foreach ($text in @("a`nb", "a`tb", ('x'*10001))) {
 New-Field 'hello'; $capture=Capture
 Expect-Error { Insert $capture $text } 'printable' 'unsafe text rejected in native worker'
 Check ($script:sent.Count -eq 0) 'unsafe text never injected'
}
New-Field '' 0 0 $true
$capture=Capture; $script:field.foreground=99
Expect-Error { Insert $capture 'No' } 'changed' 'SetValue also guards focus'
Check ($script:field.vp.writes -eq 0) 'changed field not overwritten'
$events=[VoiceOSInput]::BuildInputs('A😀')
Check ($events.Length -eq 6) 'UTF-16 supplementary character input pairs'
Check ($events[0].type -eq 1 -and $events[0].data.key.vk -eq 0 -and $events[0].data.key.scan -eq 65 -and $events[0].data.key.flags -eq 4 -and $events[1].data.key.flags -eq 6) 'literal Unicode input flags and zero virtual keys'
Check ([Runtime.InteropServices.Marshal]::SizeOf([type][VoiceOSInput+INPUT]) -eq 40) 'Windows x64 INPUT struct ABI'
ConvertTo-Json -Compress -Depth 3 -InputObject @{passed=$true; count=$script:fixtures.Count; checks=$script:fixtures}
'''


def main():
    if os.name!='nt':
        raise SystemExit('This protocol check requires Windows x64; it never controls an app.')
    definitions=SCRIPT.split('[Console]::WriteLine(\'{"ready":true}\')',1)[0]
    # PowerShell parses class method parameter types before executing Add-Type.
    # Load the assemblies separately, then invoke the fixed fixture script.
    script=definitions+"\nInvoke-Expression ([Console]::In.ReadToEnd())\n"
    completed=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
        input=FIXTURES,text=True,encoding='utf-8',capture_output=True,timeout=30,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if completed.returncode:
        raise RuntimeError(completed.stderr[-6000:])
    result=json.loads(completed.stdout.strip().splitlines()[-1])
    output=Path(__file__).resolve().parents[2]/'.impeccable/review/cross-app'
    output.mkdir(parents=True,exist_ok=True)
    (output/'protocol-check.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__': main()
