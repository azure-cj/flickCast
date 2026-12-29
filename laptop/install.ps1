# Starts the flickCast listener now and at every login, lets the phone reach it, and puts
# the app that turns it on and off on the desktop and in the Start menu.
#
#   powershell -ExecutionPolicy Bypass -File laptop\install.ps1              install or update
#   powershell -ExecutionPolicy Bypass -File laptop\install.ps1 -ByHand      the same, but don't start at login
#   powershell -ExecutionPolicy Bypass -File laptop\install.ps1 -Shortcuts   only add the shortcuts
#   powershell -ExecutionPolicy Bypass -File laptop\install.ps1 -Remove      undo everything
#
# If the start at login was switched off, it stays off. To get it back, use -Remove first.
#
# Run it again after changing config.ini or moving this folder. The firewall rule
# needs administrator rights, so Windows asks for those; the rest does not.

[CmdletBinding(SupportsShouldProcess)]
param(
    [switch]$Remove,
    [switch]$ByHand,
    [switch]$Shortcuts,
    [switch]$FirewallOnly,  # these two are for the script itself, for the administrator part
    [string]$Pythonw
)

$ErrorActionPreference = 'Stop'
trap { Write-Host "Error: $_" -ForegroundColor Red; exit 1 }
$name = 'flickCast'
$listener = Join-Path $PSScriptRoot 'listener.py'
$config = Join-Path (Split-Path $PSScriptRoot) 'config.ini'
$log = Join-Path (Split-Path $PSScriptRoot) 'logs\listener.log'

function Get-Setting($key) {
    $line = Get-Content -LiteralPath $config -Encoding UTF8 |
        Where-Object { $_ -match "^\s*$key\s*=\s*(\S+)" } | Select-Object -First 1
    if (-not $line) { throw "config.ini has no value for $key. Run: python laptop\listener.py pair" }
    ($line -split '=', 2)[1].Trim()
}

function Get-Pythonw {
    # The real program, not the Store shortcut or a virtual environment's launcher:
    # the firewall rule is tied to its path.
    $folder = & python -c 'import sys; print(sys.base_prefix)'
    $path = Join-Path "$folder" 'pythonw.exe'
    if (-not (Test-Path -LiteralPath $path)) { throw "pythonw.exe was not found next to python ($folder)." }
    $path
}

function Set-Firewall {
    if (-not $PSCmdlet.ShouldProcess('Windows Firewall', $(if ($Remove) { "Remove rule $name" } else { "Add rule $name" }))) { return }
    Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    if ($Remove) { return }
    $port = Get-Setting 'port'
    $phone = [ipaddress](Get-Setting 'phone_ip')
    $null = New-NetFirewallRule -Name $name -DisplayName 'flickCast listener (phone only)' `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port `
        -RemoteAddress $phone.ToString() -Program $Pythonw -Profile Any
}

function Set-Shortcuts {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($place in 'Desktop', 'Programs') {
        $file = Join-Path ([Environment]::GetFolderPath($place)) "$name.lnk"
        if (-not $PSCmdlet.ShouldProcess($file, $(if ($Remove) { 'Remove shortcut' } else { 'Add shortcut' }))) { continue }
        if ($Remove) {
            Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
            continue
        }
        $link = $shell.CreateShortcut($file)
        $link.TargetPath = $Pythonw
        $link.Arguments = "`"$(Join-Path $PSScriptRoot 'app.py')`""
        $link.WorkingDirectory = $PSScriptRoot
        $link.IconLocation = "$(Join-Path $PSScriptRoot 'flickCast.ico'),0"
        $link.Description = 'Turns flickCast on and off, and shows what is connected.'
        $link.Save()
    }
}

if ($Shortcuts) {
    $Pythonw = Get-Pythonw
    Set-Shortcuts
    if (-not $WhatIfPreference) { Write-Host 'flickCast is on the desktop and in the Start menu.' }
    exit 0
}

if ($FirewallOnly) {
    try { Set-Firewall; exit 0 } catch { Write-Host "Error: $_" -ForegroundColor Red; Read-Host 'Press Enter to close'; exit 1 }
}

if (-not $Remove) {
    if (-not (Test-Path -LiteralPath $config)) { throw 'config.ini does not exist. Run: python laptop\listener.py init' }
    $phone = Get-Setting 'phone_ip'
    $null = Get-Setting 'phone_serial'  # only there once the phone has been paired
    $Pythonw = Get-Pythonw
}

# --- firewall, as administrator ---

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin -or $WhatIfPreference) {
    Set-Firewall
} else {
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -FirewallOnly"
    # The administrator window could find another Python, so it is told which one.
    if ($Remove) { $arguments += ' -Remove' } else { $arguments += " -Pythonw `"$Pythonw`"" }
    Write-Host 'Windows will ask for permission to change the firewall.'
    try {
        $admin = Start-Process powershell -Verb RunAs -ArgumentList $arguments -PassThru -Wait
    } catch { throw 'The firewall was not changed, because permission was refused.' }
    if ($admin.ExitCode -ne 0) { throw 'The firewall rule could not be changed.' }
}

# --- start at login ---

$task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
$atLogin = -not $ByHand -and -not ($task -and $task.Triggers -and -not $task.Triggers[0].Enabled)
if ($task -and $PSCmdlet.ShouldProcess("Scheduled task $name", 'Stop and remove')) {
    try {
        Stop-ScheduledTask -TaskName $name -ErrorAction Stop
        Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction Stop
    } catch {
        throw "The login task could not be replaced ($_). If it was installed from an administrator window, run this from one too."
    }
}
Set-Shortcuts
if ($Remove) {
    if (-not $WhatIfPreference) { Write-Host 'flickCast no longer starts at login. Its firewall rule and its shortcuts are gone.' }
    exit 0
}

$me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$definition = @{
    Action    = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"$listener`" serve" -WorkingDirectory $PSScriptRoot
    Trigger   = New-ScheduledTaskTrigger -AtLogOn -User $me
    Principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    # The defaults would stop it on battery and after three days, and run it (and
    # scrcpy with it) below normal priority.
    Settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -Priority 5 `
        -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
}
$definition.Trigger.Enabled = $atLogin
$when = if ($atLogin) { 'starts at login' } else { "doesn't start at login" }
if ($PSCmdlet.ShouldProcess("Scheduled task $name", "Run $Pythonw, which $when")) {
    $null = Register-ScheduledTask -TaskName $name -Description 'Shows the phone on this laptop when it is flicked.' @definition
    Start-ScheduledTask -TaskName $name
    Start-Sleep -Seconds 3
    if ((Get-ScheduledTask -TaskName $name).State -ne 'Running') {
        Get-Content -LiteralPath $log -Tail 3 -ErrorAction SilentlyContinue
        throw "The listener stopped right away. The reason is in $log"
    }
    Write-Host "flickCast is running, $when, and accepts requests from $phone only. Turn it on and off with flickCast on the desktop."
}
