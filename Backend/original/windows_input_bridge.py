"""Static UIA worker. Speech/model output is data, never executable source."""
from desktop_bridge import DESKTOP_SCRIPT
SCRIPT = r'''
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class VoiceOSInput {
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int key);
 [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr handle);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr handle);
 [DllImport("user32.dll")] public static extern int GetSystemMetrics(int index);
 [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr context);
 [DllImport("user32.dll", SetLastError=true)] public static extern uint SendInput(uint count, INPUT[] input, int size);
 [StructLayout(LayoutKind.Sequential)] public struct INPUT { public uint type; public UNION data; }
 [StructLayout(LayoutKind.Explicit)] public struct UNION {
  [FieldOffset(0)] public KEYBOARD key;
  [FieldOffset(0)] public MOUSE mouse;
 }
 [StructLayout(LayoutKind.Sequential)] public struct KEYBOARD {
  public ushort vk; public ushort scan; public uint flags; public uint time; public UIntPtr extra;
 }
 [StructLayout(LayoutKind.Sequential)] public struct MOUSE {
  public int x; public int y; public uint data; public uint flags; public uint time; public UIntPtr extra;
 }
 public static INPUT[] BuildInputs(string text) {
  INPUT[] events=new INPUT[text.Length*2];
  for(int i=0;i<text.Length;i++) {
   events[i*2].type=1; events[i*2].data.key.scan=text[i]; events[i*2].data.key.flags=4;
   events[i*2+1].type=1; events[i*2+1].data.key.scan=text[i]; events[i*2+1].data.key.flags=4|2;
  }
  return events;
 }
 public static int Insert(string text) {
  INPUT[] events=BuildInputs(text);
  return (int)SendInput((uint)events.Length,events,Marshal.SizeOf(typeof(INPUT)));
 }
 static INPUT Move(int x,int y) {
  INPUT i=new INPUT(); i.type=0;
  int left=GetSystemMetrics(76),top=GetSystemMetrics(77),width=GetSystemMetrics(78),height=GetSystemMetrics(79);
  i.data.mouse.x=(int)(((long)x-left)*65535/Math.Max(1,width-1));
  i.data.mouse.y=(int)(((long)y-top)*65535/Math.Max(1,height-1));
  i.data.mouse.flags=0x8000|0x4000|1; return i;
 }
 public static int Click(int x,int y) {
  INPUT[] events=new INPUT[3]; events[0]=Move(x,y);
  events[1].data.mouse.flags=2; events[2].data.mouse.flags=4;
  return (int)SendInput(3,events,Marshal.SizeOf(typeof(INPUT)));
 }
 public static int Wheel(int x,int y,int amount) {
  INPUT[] events=new INPUT[2]; events[0]=Move(x,y);
  events[1].data.mouse.flags=0x800; events[1].data.mouse.data=unchecked((uint)amount);
  return (int)SendInput(2,events,Marshal.SizeOf(typeof(INPUT)));
 }
 public static int Press(ushort key,ushort modifier) {
  INPUT[] events=new INPUT[modifier==0?2:4]; int p=0;
  if(modifier!=0) { events[p].type=1; events[p++].data.key.vk=modifier; }
  events[p].type=1; events[p++].data.key.vk=key;
  events[p].type=1; events[p].data.key.vk=key; events[p++].data.key.flags=2;
  if(modifier!=0) { events[p].type=1; events[p].data.key.vk=modifier; events[p].data.key.flags=2; }
  return (int)SendInput((uint)events.Length,events,Marshal.SizeOf(typeof(INPUT)));
 }
}
'@
try { [void][VoiceOSInput]::SetProcessDpiAwarenessContext([IntPtr](-4)) } catch { }
$sessions=@{}
function Get-InputForeground { return [VoiceOSInput]::GetForegroundWindow().ToInt64() }
function Get-InputRuntime {
 $focused=[System.Windows.Automation.AutomationElement]::FocusedElement
 if ($null -eq $focused) { throw 'The focused field is no longer available.' }
 return (@($focused.GetRuntimeId()) -join ',')
}
function Get-InputKeyState([int]$key) { return [int][VoiceOSInput]::GetAsyncKeyState($key) }
function Send-Literal([string]$text) { return [VoiceOSInput]::Insert($text) }
function Assert-InputTarget($before) {
 if ((Get-InputForeground) -ne $before.foreground -or (Get-InputRuntime) -ne $before.runtime) {
  throw 'The active app or focused field changed. Nothing was inserted.'
 }
}
function Fingerprint([string]$value) {
 return [Convert]::ToBase64String([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($value)))
}
function Read-Field {
 $e=[System.Windows.Automation.AutomationElement]::FocusedElement
 if ($null -eq $e) { throw 'No focused field. Click the text area and press Alt+V again.' }
 if ($e.Current.IsPassword) { throw 'Password fields are never captured or changed.' }
 if (-not $e.Current.IsEnabled -or $e.Current.IsOffscreen) { throw 'The field is disabled or hidden.' }
 $process=[Diagnostics.Process]::GetProcessById($e.Current.ProcessId).ProcessName
 if ($process -match '^(cmd|powershell|pwsh|WindowsTerminal|conhost|OpenConsole|CredentialUIBroker|LogonUI|consent|KeePass|1Password|Bitwarden)$') {
  throw 'Dictation is disabled in terminals, credential and security prompts.'
 }
 if ($e.Current.AutomationId -match 'terminal|password' -or $e.Current.ClassName -match 'terminal|xterm') {
  throw 'This surface is not a supported text editor.'
 }
 # Electron editors can expose an integrated terminal under the editor process.
 # Inspect only a bounded ancestor chain, never the whole desktop tree.
 $ancestor=$e
 for ($depth=0; $depth -lt 8 -and $null -ne $ancestor; $depth++) {
  if ($ancestor.Current.Name -match '^(Terminal|Terminal input|Terminal panel|Windows PowerShell|Command Prompt)$' -or
      $ancestor.Current.AutomationId -match 'terminal|xterm') { throw 'Dictation is disabled in terminal surfaces.' }
  $ancestor=[System.Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($ancestor)
 }
 $vp=$null; $tp=$null
 $hasValue=$e.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$vp)
 $hasText=$e.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$tp)
 $editable=$false; $value=''; $selection=''; $start=-1; $length=0
 if ($hasValue) { $editable=-not $vp.Current.IsReadOnly; $value=[string]$vp.Current.Value }
 if ($hasText) {
  $range=$tp.DocumentRange
  if (-not $hasValue) { $value=$range.GetText(200001) }
  $readonly=$range.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
  if ($readonly -is [bool] -and -not $readonly -and $e.Current.IsKeyboardFocusable) { $editable=$true }
  $ranges=$tp.GetSelection()
  if ($ranges.Count -eq 1) {
   $selection=$ranges[0].GetText(200001)
   if ($value.Length -le 200000 -and $range.GetText(200001) -eq $value) {
    $prefix=$range.Clone()
    $prefix.MoveEndpointByRange([System.Windows.Automation.Text.TextPatternRangeEndpoint]::End,$ranges[0],[System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start)
    $start=$prefix.GetText(200001).Length; $length=$selection.Length
   }
  }
 }
 $kind=$e.Current.ControlType.ProgrammaticName
 if ($kind -notin @('ControlType.Edit','ControlType.Document','ControlType.ComboBox','ControlType.Custom') -or $value.Length -gt 200000) { $editable=$false }
 if ($hasValue -and $vp.Current.IsReadOnly) { $editable=$false }
 return @{element=$e; vp=$vp; tp=$tp; editable=$editable; selection=$selection; value=$value; start=$start; length=$length;
  runtime=(@($e.GetRuntimeId()) -join ','); hash=(Fingerprint $value); foreground=(Get-InputForeground);
  process=$process; kind=$kind; class=$e.Current.ClassName}
}
function Verify-Field($before,$expected) {
 $after=$null
 for ($attempt=0; $attempt -lt 6; $attempt++) {
  Start-Sleep -Milliseconds 20
  try { $after=Read-Field } catch { return @{verified=$false; field=$null} }
  if ($after.foreground -ne $before.foreground -or $after.runtime -ne $before.runtime) { return @{verified=$false; field=$null} }
  if ($null -ne $expected -and $after.value -eq $expected) { return @{verified=$true; field=$after} }
 }
 return @{verified=$false; field=$after}
}
''' + DESKTOP_SCRIPT + r'''
function Handle-Request($request) {
 if ($request.operation -eq 'ping') { return @{ok=$true; ready=$true} }
 if ($request.operation -eq 'desktop_observe') { return Desktop-Observe $request.payload }
 if ($request.operation -eq 'desktop_act') { return Desktop-Act $request.payload }
 if ($request.operation -eq 'capture') {
  $now=[DateTime]::UtcNow
  foreach ($key in @($sessions.Keys)) { if (($now-$sessions[$key].created).TotalSeconds -gt 90) { $sessions.Remove($key) } }
  if ($sessions.Count -ge 8) { $sessions.Clear() }
  $field=Read-Field
  if ($request.payload.foreground -and $field.foreground -ne $request.payload.foreground) { throw 'The active app changed during activation. Try again.' }
  $token=[Guid]::NewGuid().ToString('N')
  # Keep only hashes/identity between capture and insertion, not the document
  # contents, provider objects, or the complete selected text.
  $snapshot=@{editable=$field.editable; foreground=$field.foreground; runtime=$field.runtime; hash=$field.hash;
   start=$field.start; length=$field.length; selectionHash=(Fingerprint $field.selection)}
  $sessions[$token]=@{field=$snapshot; created=$now}
  return @{ok=$true; token=$token; editable=$field.editable; selection=$field.selection.Substring(0,[Math]::Min(160,$field.selection.Length));
   foreground=$field.foreground; runtime=@($field.element.GetRuntimeId()); app=$field.process; kind=$field.kind}
 }
 if ($request.operation -ne 'insert') { throw 'Unsupported input operation.' }
 $token=[string]$request.payload.context.token
 if (-not $sessions.ContainsKey($token)) { throw 'The input target expired. Focus the field and press Alt+V again.' }
 $session=$sessions[$token]; $sessions.Remove($token)
 if (([DateTime]::UtcNow-$session.created).TotalSeconds -gt 90) { throw 'The input target expired. Try again.' }
 $before=$session.field; $current=Read-Field
 if (-not $before.editable -or -not $current.editable) { throw 'Focus an editable text field, not the page background.' }
 if ($current.foreground -ne $before.foreground -or $current.runtime -ne $before.runtime -or $current.hash -ne $before.hash -or
     $current.start -ne $before.start -or $current.length -ne $before.length -or (Fingerprint $current.selection) -ne $before.selectionHash) {
  throw 'The field, text or selection changed. Nothing was inserted. Focus the intended field and try again.'
 }
 $text=[string]$request.payload.text
 if ([string]::IsNullOrWhiteSpace($text) -or $text.Length -gt 10000 -or $text -match '[\x00-\x1f\x7f]') {
  throw 'Use 1-10000 printable characters. Control keys and automatic submission are not allowed.'
 }
 # Speech arrives without leading/trailing spaces. Join successive utterances
 # naturally at a known caret, but never rewrite a selected range or punctuation.
 if ($current.length -eq 0 -and $current.start -ge 0 -and $current.start -le $current.value.Length) {
  if ($current.start -gt 0 -and $current.value[$current.start-1] -notmatch '\s' -and $text[0] -match '[\p{L}\p{N}]') { $text=' '+$text }
  if ($current.start -lt $current.value.Length -and $current.value[$current.start] -match '[\p{L}\p{N}]' -and $text[$text.Length-1] -match '[\p{L}\p{N}]') { $text=$text+' ' }
 }
 $expected=$null
 if ($current.start -ge 0 -and $current.start+$current.length -le $current.value.Length) {
  $expected=$current.value.Substring(0,$current.start)+$text+$current.value.Substring($current.start+$current.length)
 } elseif ($current.value.Length -eq 0) { $expected=$text }
 if ($null -ne $current.vp -and $current.value.Length -eq 0 -and $null -ne $expected) {
  Assert-InputTarget $before
  $current.vp.SetValue($expected)
  $verification=Verify-Field $before $expected
  # SetValue can leave the caret at the start in Chromium. Collapse to the end
  # only after confirming this exact formerly-empty field contains our text.
  if ($verification.verified -and $null -ne $verification.field.tp) {
   try {
    $caret=$verification.field.tp.DocumentRange.Clone()
    $caret.MoveEndpointByRange([System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start,$caret,[System.Windows.Automation.Text.TextPatternRangeEndpoint]::End)
    $caret.Select()
   } catch { } # Text was inserted; do not retry it when caret APIs are absent.
  }
  return @{ok=$true; method='value-pattern'; verified=$verification.verified}
 }
 foreach ($key in @(16,17,18,91,92)) {
  if (((Get-InputKeyState $key) -band 0x8000) -ne 0) { throw 'Release keyboard modifiers, then dictate again. Nothing was inserted.' }
 }
 Assert-InputTarget $before
 $accepted=Send-Literal $text
 if ($accepted -ne $text.Length*2) { throw 'Windows blocked or partly accepted input. Check the field before retrying. Do not run VoiceOS as administrator.' }
 $verification=Verify-Field $before $expected
 return @{ok=$true; method='unicode-batch'; verified=$verification.verified}
}
[Console]::WriteLine('{"ready":true}')
while ($null -ne ($line=[Console]::ReadLine())) {
 try { $request=$line|ConvertFrom-Json; $result=Handle-Request $request }
 catch { $result=@{ok=$false; error=$_.Exception.Message} }
 [Console]::WriteLine((ConvertTo-Json -InputObject $result -Compress -Depth 5))
}
'''
