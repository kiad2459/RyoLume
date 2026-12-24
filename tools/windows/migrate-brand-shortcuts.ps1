# Best-effort migration of exactly recognized per-user shortcut names. No pins,
# global shortcut folders, external target, custom launch args, or overwrite.
param([Parameter(Mandatory=$true)][string]$Root,[Parameter(Mandatory=$true)][string]$Version,
      [string]$Desktop,[string]$Programs)
$ErrorActionPreference='Stop'
function Clean([string]$path) {
    $full=[IO.Path]::GetFullPath($path)
    for($p=$full;$p;$p=[IO.Path]::GetDirectoryName($p)) {
        if(Test-Path -LiteralPath $p) {
            if((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Unsafe shortcut path.'}
        }
    }
    return $full
}
function EqualPath([string]$a,[string]$b) {
    if(!$a -or !$b -or ![IO.Path]::IsPathRooted($a)){return $false}
    try { return [string]::Equals((Clean $a),(Clean $b),[StringComparison]::OrdinalIgnoreCase) } catch { return $false }
}
function IsOwned([string]$link) {
    try {
        if(!(Test-Path -LiteralPath $link -PathType Leaf)){return $false}
        $link=Clean $link
        $s=$shell.CreateShortcut($link)
        if((EqualPath $s.TargetPath (Join-Path $Root 'Start RyoLume.cmd')) -and !$s.Arguments.Trim()){return $true}
        if(!(EqualPath $s.TargetPath (Join-Path $Root 'runtime\pythonw.exe')) -and !(EqualPath $s.TargetPath (Join-Path $Root 'runtime\python.exe'))){return $false}
        # Only the shipped, no-argument launcher entry points. Never follow or
        # rewrite arbitrary .lnk targets or command-line expressions.
        if($s.Arguments -notmatch '^\s*-I\s+(?:-B\s+)?(?:"([^"\r\n]+)"|([^\s"\r\n]+))\s*$'){return $false}
        $launch=if($Matches[1]){$Matches[1]}else{$Matches[2]}
        return (EqualPath $launch (Join-Path $Root 'RyoLumeLauncher.pyw')) -or (EqualPath $launch (Join-Path $Root 'bootstrap.pyw'))
    } catch { return $false }
}
function Move-Owned([string]$from,[string]$to) {
    try {
        $from=Clean $from;$to=Clean $to
        if(!(IsOwned $from) -or (Test-Path -LiteralPath $to)){return}
        # Move the original bytes; preserve icon, properties, and launch args.
        # File.Move without overwrite also fails safely on a concurrent collision.
        [IO.File]::Move($from,$to)
    } catch { } # optional branding must never block or fail startup
}
try {
    $Root=Clean $Root
    if($Version -notmatch '^(\d+)\.(\d+)\.\d+(?:\.[0-9]+(?:\.[0-9]+)?(?:alpha|beta|beat|rc|release)?|-[A-Za-z0-9.-]+)?$'){return}
    $minor=$Matches[1]+'.'+$Matches[2]
    $v=[IO.File]::ReadAllText((Join-Path $Root 'version_info.py'))
    if($v -notmatch ('(?m)^APP_VERSION\s*=\s*"'+[regex]::Escape($Version)+'"\s*$')){return}
    foreach($f in @('runtime\pythonw.exe','RyoLumeLauncher.pyw','PUBLIC-MANIFEST.json','Start RyoLume.cmd')){
        if(!(Test-Path -LiteralPath (Clean (Join-Path $Root $f)) -PathType Leaf)){return}
    }
    if(!$Desktop){$Desktop=[Environment]::GetFolderPath('DesktopDirectory')}
    if(!$Programs){$Programs=[Environment]::GetFolderPath('Programs')}
    $flavor=if($Version.EndsWith('beta',[StringComparison]::OrdinalIgnoreCase)){'Beta'}else{'Preview'}
    $names=@('RyoLume',"RyoLume $flavor","RyoLume $minor $flavor")
    $shell=New-Object -ComObject WScript.Shell
    foreach($folder in @($Desktop,$Programs)){
        if(!$folder){continue}
        try {$folder=Clean $folder;if(!(Test-Path -LiteralPath $folder -PathType Container)){continue}}catch{continue}
        foreach($old in $names){
            $new='LumeGlide'+$old.Substring(7)
            Move-Owned (Join-Path $folder ($old+'.lnk')) (Join-Path $folder ($new+'.lnk'))
        }
    }
    # Legacy Start menu installation convention: Programs/<family>/<family>.lnk.
    # Move only the known link, never an entire directory (which may contain
    # other custom items); skip if the destination folder already exists.
    if($Programs){
        $Programs=Clean $Programs
        foreach($old in $names){
            $new='LumeGlide'+$old.Substring(7)
            $oldDir=Clean (Join-Path $Programs $old);$newDir=Clean (Join-Path $Programs $new)
            $source=Clean (Join-Path $oldDir ($old+'.lnk'))
            if(!(IsOwned $source) -or (Test-Path -LiteralPath $newDir)){continue}
            try {
                $null=New-Item -ItemType Directory -Path $newDir -ErrorAction Stop
                Move-Owned $source (Join-Path $newDir ($new+'.lnk'))
                if(!(Test-Path -LiteralPath $source) -and !(Get-ChildItem -LiteralPath $oldDir -Force | Select-Object -First 1)) {
                    [IO.Directory]::Delete($oldDir,$false)
                }
                if(!(Get-ChildItem -LiteralPath $newDir -Force | Select-Object -First 1)){[IO.Directory]::Delete($newDir,$false)}
            } catch { }
        }
    }
} catch { }
