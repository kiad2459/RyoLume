param([Parameter(Mandatory=$true)][string]$RequestPath,[switch]$CheckOnly)
$ErrorActionPreference='Stop'
$stage=[IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($RequestPath))
$ready=Join-Path $stage 'ready.json';$go=Join-Path $stage 'go.json';$abort=Join-Path $stage 'abort.json';$done=Join-Path $stage 'done.json'
$parentExited=$false;$oldMoved=$false;$newMoved=$false
function Result($path,$value){$value|ConvertTo-Json -Compress|Set-Content -LiteralPath $path -Encoding UTF8}
function Clean-Path([string]$p){
    $full=[IO.Path]::GetFullPath($p)
    for($check=$full;$check;$check=[IO.Path]::GetDirectoryName($check)){
        if(Test-Path -LiteralPath $check){if((Get-Item -LiteralPath $check -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Update path contains a reparse point.'}}
    }
    return $full
}
function Current-Version([string]$dir,[string]$version){
    $v=[IO.File]::ReadAllText((Join-Path $dir 'version_info.py'))
    if($v -notmatch ('(?m)^APP_VERSION\s*=\s*"'+[regex]::Escape($version)+'"\s*$')){throw 'Unexpected installed version.'}
    foreach($name in @('RyoLumeLauncher.pyw','runtime\pythonw.exe','PUBLIC-MANIFEST.json')){if(!(Test-Path -LiteralPath (Join-Path $dir $name) -PathType Leaf)){throw 'Portable package is incomplete.'}}
}
function File-Digest([string]$p){
    $hash=[Security.Cryptography.SHA256]::Create();$fs=[IO.File]::OpenRead($p)
    try{return ([BitConverter]::ToString($hash.ComputeHash($fs))).Replace('-','').ToLowerInvariant()}finally{$fs.Dispose();$hash.Dispose()}
}
function Verify-Candidate{
    if((Get-Item -LiteralPath $source).Length -ne $req.size -or (File-Digest $source) -ne $req.sha256){throw 'Portable ZIP checksum changed.'}
    $rows=Get-Content -LiteralPath (Join-Path $stage 'files.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if($rows.Count -lt 4 -or $rows.Count -gt 20000){throw 'Invalid staged file manifest.'}
    $seen=New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $prefix=$candidate.TrimEnd('\')+'\'
    foreach($f in $rows){
        if($f.path -notmatch '^[^\\:]+$' -or $f.sha256 -notmatch '^[0-9a-f]{64}$' -or $f.size -lt 0){throw 'Invalid staged file record.'}
        $full=Clean-Path (Join-Path $candidate $f.path)
        if(!$full.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) -or !$seen.Add($full) -or !(Test-Path -LiteralPath $full -PathType Leaf)){throw 'Unsafe or missing staged file.'}
        if((Get-Item -LiteralPath $full).Length -ne $f.size -or (File-Digest $full) -ne $f.sha256){throw 'Staged file failed verification.'}
    }
    if(@(Get-ChildItem -LiteralPath $candidate -Recurse -Force -File).Count -ne $seen.Count){throw 'Unexpected staged content.'}
    Current-Version $candidate $req.target
}
function Launch-Current{
    $native=Join-Path $root 'LumeGlide.exe';$nativeCfg=Join-Path $root 'LumeGlide.launcher.cfg'
    if((Test-Path -LiteralPath $native -PathType Leaf) -xor (Test-Path -LiteralPath $nativeCfg -PathType Leaf)){throw 'Incomplete native launcher.'}
    if($launcher -eq (Join-Path $root 'RyoLumeLauncher.pyw') -and (Test-Path -LiteralPath $native -PathType Leaf)){
        $proc=Start-Process -FilePath $native -WorkingDirectory $root -PassThru
    }else{
        $proc=Start-Process -FilePath (Join-Path $root 'runtime\pythonw.exe') -ArgumentList @('-I','-B',('"'+$launcher+'"')) -WorkingDirectory $root -PassThru
    }
    if($proc.WaitForExit(2500)){throw 'New application exited during startup.'}
    return $proc
}
try{
    $req=Get-Content -LiteralPath $RequestPath -Raw -Encoding UTF8|ConvertFrom-Json
    if($req.nonce -notmatch '^[0-9a-f]{48}$' -or $req.sha256 -notmatch '^[0-9a-f]{64}$' -or $req.parent -le 0 -or $req.size -le 0){throw 'Invalid update request.'}
    $root=Clean-Path $req.root;$candidate=Clean-Path $req.candidate;$backup=Clean-Path $req.backup;$source=Clean-Path $req.source;$profile=Clean-Path $req.profile;$launcher=Clean-Path $req.launcher
    $parentDir=[IO.Path]::GetDirectoryName($root)
    if(!$parentDir -or $candidate -ne (Join-Path $parentDir ('.ryolume-staged-'+$req.nonce)) -or $backup -ne (Join-Path $parentDir ((Split-Path $root -Leaf)+'.backup-'+$req.nonce)) -or (Test-Path -LiteralPath $backup)){throw 'Unexpected portable update location.'}
    if($profile -eq $root -or $profile.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase) -or $root.StartsWith($profile+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Application and profile overlap.'}
    if($launcher -ne (Join-Path $root 'RyoLumeLauncher.pyw') -and ((Split-Path $launcher -Parent) -ne $parentDir -or (Split-Path $launcher -Leaf) -notmatch '^Launch-ChatGPT-Preview-[0-9]+\.pyw$')){throw 'Unexpected restart entry point.'}
    Current-Version $root $req.current
    Current-Version $candidate $req.target
    if($CheckOnly){Verify-Candidate;Result $ready @{status='ready';nonce=$req.nonce;checkOnly=$true};exit 0}
    $parent=Get-Process -Id $req.parent -ErrorAction Stop;$null=$parent.Handle
    Result $ready @{status='ready';nonce=$req.nonce}
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    while(!(Test-Path -LiteralPath $go) -and [DateTime]::UtcNow -lt $deadline){if(Test-Path -LiteralPath $abort){throw 'Update cancelled.'};Start-Sleep -Milliseconds 100}
    if(!(Test-Path -LiteralPath $go) -or (Test-Path -LiteralPath $abort)){throw 'Update not confirmed.'}
    if((Get-Content -LiteralPath $go -Raw -Encoding UTF8|ConvertFrom-Json).nonce -ne $req.nonce){throw 'Update handshake mismatch.'}
    if(!$parent.WaitForExit(45000)){throw 'Application did not exit; update not applied.'};$parentExited=$true
    Verify-Candidate
    if(Test-Path -LiteralPath $abort){throw 'Update cancelled.'}
    # Same directory, same volume, validated exact names; original payload is
    # retained intact as a recoverable backup, never removed recursively.
    [IO.Directory]::Move($root,$backup);$oldMoved=$true
    [IO.Directory]::Move($candidate,$root);$newMoved=$true
    Current-Version $root $req.target
    $null=Launch-Current
    Result $done @{status='restarted';version=$req.target;backup=$backup}
}catch{
    $errorText=$_.Exception.Message
    try{
        if($oldMoved){
            if($newMoved){[IO.Directory]::Move($root,$candidate)}
            [IO.Directory]::Move($backup,$root)
        }
        if($parentExited){Current-Version $root $req.current;$null=Launch-Current}
    }catch{$errorText+='; rollback/restart: '+$_.Exception.Message}
    Result $done @{status='failed';error=$errorText}
    if($parentExited){Add-Type -AssemblyName System.Windows.Forms;[void][System.Windows.Forms.MessageBox]::Show("LumeGlide update stopped: $errorText","LumeGlide update",[System.Windows.Forms.MessageBoxButtons]::OK,[System.Windows.Forms.MessageBoxIcon]::Warning)}
    exit 1
}
