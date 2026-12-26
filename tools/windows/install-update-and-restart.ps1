param([Parameter(Mandatory=$true)][string]$RequestPath,[switch]$CheckOnly)
$ErrorActionPreference='Stop'
$parentExited=$false
$stage=[IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($RequestPath))
$msi=Join-Path $stage 'payload.msi'
$ready=Join-Path $stage 'ready.json'
$go=Join-Path $stage 'go.json'
$abort=Join-Path $stage 'abort.json'
$done=Join-Path $stage 'done.json'
function Write-Result($path,$value){$value|ConvertTo-Json -Compress|Set-Content -LiteralPath $path -Encoding UTF8}
function Get-RegistryKey([string]$version){
    if($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+[a-z]+|-[a-z0-9.]+)?$'){throw 'Invalid release version'}
    $minor=($version.Split('.')[0..1] -join '.')
    $family=if($version.EndsWith('beta')){'Beta'}else{'Preview'}
    return "Software\RyoLume\$family$minor"
}
function Verified-Launcher([string]$version){
    $key='HKCU:\'+(Get-RegistryKey $version)
    $install=(Get-ItemProperty -LiteralPath $key -Name InstallFolder).InstallFolder
    $root=(Resolve-Path -LiteralPath $install -ErrorAction Stop).Path
    $info=Join-Path $root 'version_info.py'
    $entry=Join-Path $root 'RyoLumeLauncher.pyw'
    $python=Join-Path $root 'runtime\pythonw.exe'
    if(!(Test-Path -LiteralPath $entry -PathType Leaf) -or !(Test-Path -LiteralPath $python -PathType Leaf)){throw 'Installed launcher missing.'}
    $source=[IO.File]::ReadAllText($info)
    $pattern='(?m)^APP_VERSION\s*=\s*"'+[regex]::Escape($version)+'"\s*$'
    if($source -notmatch $pattern){throw 'Installed version did not match selected release.'}
    $native=Join-Path $root 'LumeGlide.exe';$nativeCfg=Join-Path $root 'LumeGlide.launcher.cfg'
    if((Test-Path -LiteralPath $native -PathType Leaf) -xor (Test-Path -LiteralPath $nativeCfg -PathType Leaf)){throw 'Incomplete native launcher.'}
    return @{root=$root;entry=$entry;python=$python;native=$native;useNative=(Test-Path -LiteralPath $native -PathType Leaf)}
}
function Start-Verified($v){
    $info=Verified-Launcher $v
    if($info.useNative){Start-Process -FilePath $info.native -WorkingDirectory $info.root}
    else{Start-Process -FilePath $info.python -ArgumentList @('-I','-B',('"'+$info.entry+'"')) -WorkingDirectory $info.root}
}
function Check-Payload{
    if(!(Test-Path -LiteralPath $msi -PathType Leaf)){throw 'Installer missing.'}
    $item=Get-Item -LiteralPath $msi
    if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Invalid installer path.'}
    $algorithm=[Security.Cryptography.SHA256]::Create()
    $stream=[IO.File]::OpenRead($msi)
    try{$digest=([BitConverter]::ToString($algorithm.ComputeHash($stream))).Replace('-','').ToLowerInvariant()}
    finally{$stream.Dispose();$algorithm.Dispose()}
    if($item.Length -ne $req.size -or $digest -ne $req.sha256){throw 'Installer SHA-256 verification failed.'}
}
try{
    $req=Get-Content -LiteralPath $RequestPath -Raw -Encoding UTF8|ConvertFrom-Json
    if($req.nonce -notmatch '^[0-9a-f]{48}$' -or $req.sha256 -notmatch '^[0-9a-f]{64}$' -or $req.parent -le 0 -or $req.size -le 0 -or (Get-RegistryKey $req.target) -ne $req.registry){throw 'Invalid update request.'}
    Check-Payload
    if($CheckOnly){Write-Result $ready @{status='ready';nonce=$req.nonce;checkOnly=$true};exit 0}
    $parent=Get-Process -Id $req.parent -ErrorAction Stop
    $null=$parent.Handle
    Write-Result $ready @{status='ready';nonce=$req.nonce}
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    while(!(Test-Path -LiteralPath $go) -and [DateTime]::UtcNow -lt $deadline){
        if(Test-Path -LiteralPath $abort){throw 'Update cancelled.'};Start-Sleep -Milliseconds 100
    }
    if(!(Test-Path -LiteralPath $go) -or (Test-Path -LiteralPath $abort)){throw 'Update not confirmed.'}
    $token=Get-Content -LiteralPath $go -Raw -Encoding UTF8|ConvertFrom-Json
    if($token.nonce -ne $req.nonce){throw 'Update handshake mismatch.'}
    if(!$parent.WaitForExit(45000)){throw 'Application did not exit; installer was not started.'}
    $parentExited=$true
    if(Test-Path -LiteralPath $abort){throw 'Update cancelled.'}
    Check-Payload
    $msiexec=Join-Path ([Environment]::GetFolderPath('System')) 'msiexec.exe'
    $log=Join-Path $stage 'msi.log'
    $proc=Start-Process -FilePath $msiexec -ArgumentList @('/i',('"'+$msi+'"'),'/passive','/norestart','/L*v',('"'+$log+'"')) -Wait -PassThru
    if($proc.ExitCode -ne 0){throw "Windows Installer exit code $($proc.ExitCode). No automatic restart on failure or reboot required."}
    Start-Verified $req.target
    Write-Result $done @{status='restarted';version=$req.target}
}catch{
    $errorText=$_.Exception.Message
    Write-Result $done @{status='failed';error=$errorText}
    if($parentExited){
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show("RyoLume update stopped: $errorText","RyoLume update",[System.Windows.Forms.MessageBoxButtons]::OK,[System.Windows.Forms.MessageBoxIcon]::Warning)
    }
    exit 1
}
