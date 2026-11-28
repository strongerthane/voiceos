"""Local, bounded accessibility observation and explicitly approved desktop actions."""
DESKTOP_SCRIPT=r'''
$desktopSessions=@{}
function Desktop-Activate($handle) { return [VoiceOSInput]::SetForegroundWindow([IntPtr]$handle) }
function Desktop-SendClick([int]$x,[int]$y) { return [VoiceOSInput]::Click($x,$y) }
function Desktop-SendWheel([int]$x,[int]$y,[int]$amount) { return [VoiceOSInput]::Wheel($x,$y,$amount) }
function Desktop-SendKey([int]$key,[int]$modifier) { return [VoiceOSInput]::Press($key,$modifier) }
function Desktop-GuardInput($window) {
 if ((Get-InputForeground) -ne $window.handle) { throw 'The reviewed app lost focus. Nothing was executed.' }
 foreach ($key in @(16,17,18,91,92)) { if (((Get-InputKeyState $key) -band 0x8000) -ne 0) { throw 'Release keyboard modifiers, then request a fresh action.' } }
}
function Desktop-Blocked($element) {
 $pidValue=$element.Current.ProcessId
 $name=[Diagnostics.Process]::GetProcessById($pidValue).ProcessName
 if ($name -match '^(cmd|powershell|pwsh|WindowsTerminal|conhost|OpenConsole|CredentialUIBroker|LogonUI|consent|KeePass|1Password|Bitwarden|SecHealthUI|SystemSettings)$') { throw 'This terminal, security or credential surface must be operated manually.' }
 if ($element.Current.IsPassword) { throw 'Password controls are not desktop-control targets.' }
 return $name
}
function Desktop-Rect($element) {
 $r=$element.Current.BoundingRectangle
 return @([Math]::Round($r.X),[Math]::Round($r.Y),[Math]::Round($r.Width),[Math]::Round($r.Height))
}
function Desktop-Window($handle) {
 if (-not [VoiceOSInput]::IsWindow([IntPtr]$handle)) { throw 'The target window is no longer available.' }
 $root=[System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$handle)
 $name=Desktop-Blocked $root
 $process=[Diagnostics.Process]::GetProcessById($root.Current.ProcessId)
 return @{root=$root; app=$name; pid=$process.Id; started=$process.StartTime.ToUniversalTime().Ticks;
  title=$root.Current.Name; rect=(Desktop-Rect $root); runtime=(@($root.GetRuntimeId()) -join ','); handle=$handle}
}
function Desktop-Observe($payload) {
 $now=[DateTime]::UtcNow
 foreach ($key in @($desktopSessions.Keys)) { if (($now-$desktopSessions[$key].created).TotalSeconds -gt 45) { $desktopSessions.Remove($key) } }
 if ($desktopSessions.Count -ge 6) { $desktopSessions.Clear() }
 $handle=Get-InputForeground
 if ($payload.foreground -and $handle -ne $payload.foreground) { throw 'The active app changed before observation. Activate it and try again.' }
 $window=Desktop-Window $handle
 if ($window.pid -eq $payload.owner) { throw 'Activate the app you want to control, then press Alt+V.' }
 $queue=[Collections.Generic.Queue[object]]::new(); $queue.Enqueue($window.root)
 $nodes=@{}; $public=[Collections.Generic.List[object]]::new()
 $walker=[System.Windows.Automation.TreeWalker]::ControlViewWalker
 $clock=[Diagnostics.Stopwatch]::StartNew(); $visited=0
 while ($queue.Count -gt 0 -and $visited -lt 220 -and $clock.ElapsedMilliseconds -lt 1600) {
  $element=$queue.Dequeue(); $visited++
  try {
   if (-not $element.Current.IsOffscreen -and $element.Current.IsEnabled -and -not $element.Current.IsPassword) {
    $name=[string]$element.Current.Name
    $role=$element.Current.ControlType.ProgrammaticName.Replace('ControlType.','')
    if ($name.Length -gt 0 -and $name.Length -le 240 -and $role -in @('Button','MenuItem','TabItem','Hyperlink','CheckBox','RadioButton','ListItem','TreeItem','ComboBox','Edit','Custom')) {
     $id=[string]($public.Count+1); $rect=Desktop-Rect $element
     $nodes[$id]=@{element=$element; name=$name; role=$role; rect=$rect; runtime=(@($element.GetRuntimeId()) -join ',')}
     $public.Add(@{id=$id; name=$name; role=$role; rect=$rect})
    }
   }
   $child=$walker.GetFirstChild($element)
   while ($null -ne $child -and $queue.Count -lt 300) { $queue.Enqueue($child); $child=$walker.GetNextSibling($child) }
  } catch { } # One inaccessible child cannot break the remaining observed controls.
 }
 if ((Get-InputForeground) -ne $handle) { throw 'The active app changed during observation. Try again.' }
 $token=[Guid]::NewGuid().ToString('N')
 $desktopSessions[$token]=@{window=$window; nodes=$nodes; created=$now; focused=(Get-InputRuntime)}
 return @{ok=$true; snapshot=$token; app=$window.app; pid=$window.pid; foreground=$handle; title=$window.title; rect=$window.rect; controls=@($public.ToArray()); truncated=($queue.Count -gt 0); expires_in=45}
}
function Desktop-Restore($session,$owner) {
 $before=$session.window; $current=Desktop-Window $before.handle
 if ($current.pid -ne $before.pid -or $current.started -ne $before.started -or $current.title -ne $before.title -or
     ($current.rect -join ',') -ne ($before.rect -join ',')) { throw 'The target window changed. Review a fresh action instead.' }
 $foreground=Get-InputForeground
 if ($foreground -ne $before.handle) {
  $active=Desktop-Window $foreground
  if ($active.pid -ne $owner) { throw 'Focus changed to another app. Nothing was executed.' }
  if (-not (Desktop-Activate $before.handle)) { throw 'Windows did not restore the reviewed app. Activate it and try again.' }
  Start-Sleep -Milliseconds 60
 }
 if ((Get-InputForeground) -ne $before.handle) { throw 'The reviewed app is not active. Nothing was executed.' }
 return $current
}
function Desktop-HitRoot($window,[int]$px,[int]$py) {
 $hit=[System.Windows.Automation.AutomationElement]::FromPoint([System.Windows.Point]::new($px,$py))
 $walker=[System.Windows.Automation.TreeWalker]::RawViewWalker; $belongs=$false
 for ($i=0; $i -lt 30 -and $null -ne $hit; $i++) {
  if ((@($hit.GetRuntimeId()) -join ',') -eq $window.runtime) { $belongs=$true; break }
  $hit=$walker.GetParent($hit)
 }
 return $belongs
}
function Desktop-Point($window,[int]$x,[int]$y) {
 $r=$window.rect
 if ($x -lt 0 -or $y -lt 0 -or $x -ge $r[2] -or $y -ge $r[3]) { throw 'Point is outside the reviewed window.' }
 $px=[int]($r[0]+$x); $py=[int]($r[1]+$y)
 if (-not (Desktop-HitRoot $window $px $py)) { throw 'Another window covers the reviewed point. Nothing was clicked.' }
 return @($px,$py)
}
function Desktop-Act($payload) {
 $token=[string]$payload.snapshot
 if (-not $desktopSessions.ContainsKey($token)) { throw 'This desktop review expired or was already used. Nothing was executed.' }
 $session=$desktopSessions[$token]; $desktopSessions.Remove($token)
 if (([DateTime]::UtcNow-$session.created).TotalSeconds -gt 45) { throw 'This desktop review expired. Request it again.' }
 $window=Desktop-Restore $session $payload.owner
 $action=[string]$payload.action
 if ($action -in @('click','focus')) {
  $id=[string]$payload.target
  if (-not $session.nodes.ContainsKey($id)) { throw 'That control was not in the reviewed observation.' }
  $node=$session.nodes[$id]; $e=$node.element
  [void](Desktop-Blocked $e)
  if (-not $e.Current.IsEnabled -or $e.Current.IsOffscreen -or $e.Current.Name -ne $node.name -or
      (@($e.GetRuntimeId()) -join ',') -ne $node.runtime -or ((Desktop-Rect $e) -join ',') -ne ($node.rect -join ',')) { throw 'The reviewed control moved or changed. Nothing was executed.' }
  Desktop-GuardInput $window
  if ($action -eq 'focus') { $e.SetFocus(); return @{ok=$true; detail='Focused the reviewed control.'} }
  $pattern=$null
  if ($e.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) { $pattern.Invoke() }
  elseif ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern,[ref]$pattern)) { $pattern.Select() }
  elseif ($e.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern,[ref]$pattern)) { $pattern.Expand() }
  elseif ($e.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern,[ref]$pattern)) { $pattern.Toggle() }
  else {
   $point=$e.GetClickablePoint(); $xy=Desktop-Point $window ([int]($point.X-$window.rect[0])) ([int]($point.Y-$window.rect[1]))
   Desktop-GuardInput $window
   if ((Desktop-SendClick $xy[0] $xy[1]) -ne 3) { throw 'Windows did not confirm the click. Check the app; no retry was made.' }
  }
 } elseif ($action -eq 'point') {
  if ($payload.screen_pointer) {
    $px=[int]$payload.x; $py=[int]$payload.y
    $screenW=[VoiceOSInput]::GetSystemMetrics(0); $screenH=[VoiceOSInput]::GetSystemMetrics(1)
    if ($px -lt 0 -or $py -lt 0 -or $px -ge $screenW -or $py -ge $screenH) { throw 'Point is outside the screen bounds.' }
    if (-not (Desktop-HitRoot $window $px $py)) { throw 'Another window covers the reviewed point. Nothing was clicked.' }
  } else {
    $xy=Desktop-Point $window $payload.x $payload.y
    $px=$xy[0]; $py=$xy[1]
  }
  Desktop-GuardInput $window
  if ((Desktop-SendClick $px $py) -ne 3) { throw 'Windows did not confirm the click. Check the app before retrying.' }
 } elseif ($action -eq 'scroll') {
  [void](Read-Field) # Reject terminal/password/credential focus before sending input.
  $xy=Desktop-Point $window ([int]($window.rect[2]/2)) ([int]($window.rect[3]/2))
  $amount=if ($payload.direction -eq 'up') { 360 } elseif ($payload.direction -eq 'down') { -360 } else { throw 'Unsupported scroll direction.' }
  Desktop-GuardInput $window
  if ((Desktop-SendWheel $xy[0] $xy[1] $amount) -ne 2) { throw 'Windows did not confirm scrolling. No retry was made.' }
 } elseif ($action -eq 'key') {
  [void](Read-Field)
  $keys=@{'tab'=9; 'escape'=27; 'enter'=13; 'space'=32; 'backspace'=8; 'delete'=46; 'left'=37; 'up'=38; 'right'=39; 'down'=40; 'home'=36; 'end'=35; 'page up'=33; 'page down'=34;
   'ctrl+a'=65; 'ctrl+s'=83; 'ctrl+z'=90; 'ctrl+y'=89; 'ctrl+f'=70; 'ctrl+l'=76; 'ctrl+n'=78; 'ctrl+o'=79; 'ctrl+w'=87; 'ctrl+tab'=9; 'shift+tab'=9; 'alt+left'=37; 'alt+right'=39}
  $key=[string]$payload.key
  if (-not $keys.ContainsKey($key)) { throw 'That key is not supported.' }
  $modifier=if ($key.StartsWith('ctrl+')) {17} elseif ($key.StartsWith('shift+')) {16} elseif ($key.StartsWith('alt+')) {18} else {0}
  $expected=if ($modifier) {4} else {2}
  Desktop-GuardInput $window
  if ((Get-InputRuntime) -ne $session.focused) { throw 'The focused control changed. Request a fresh key action.' }
  if ((Desktop-SendKey $keys[$key] $modifier) -ne $expected) { throw 'Windows did not confirm the key. Check the app; no retry was made.' }
 } else { throw 'Unsupported desktop action.' }
 return @{ok=$true; detail='Executed the reviewed desktop action. Check the app result.'}
}
'''
