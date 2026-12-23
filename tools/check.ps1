[CmdletBinding()]
param([switch]$Release)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    function Invoke-ReadPlateCheck {
        param([string]$Program, [string[]]$Arguments)
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE." }
    }
    function Read-ReadPlateGit {
        param([string[]]$Arguments)
        $result = & git @Arguments
        if ($LASTEXITCODE -ne 0) { throw 'Git could not read the repository state.' }
        return $result
    }
    $python = '.\.desktop\Scripts\python.exe'
    $distro = if ($env:READPLATE_WSL) { $env:READPLATE_WSL } else { 'Ubuntu' }
    $sourceTree = @('desktop.py', 'readplate', 'studio', 'tools', 'tests')
    if (Test-Path -LiteralPath 'validation/atlas') { $sourceTree += 'validation/atlas' }
    if (Test-Path -LiteralPath '.git') {
        Write-Host 'Checking Git and synthetic fixtures'
        Invoke-ReadPlateCheck 'git' @('diff','--check')
        Invoke-ReadPlateCheck 'git' @('diff','--cached','--check')
        Invoke-ReadPlateCheck $python @('-B','tools/repo_check.py','--all')
        if ($Release) {
            # Local qualification stays offline. The pre-push hook compares the numeric
            # repository ID and the expected visibility with GitHub separately.
            $remotes = Read-ReadPlateGit @('remote')
            if ($remotes) {
                $slug = Read-ReadPlateGit @('config','--local','--get','readplate.privateRepository')
                $repoId = Read-ReadPlateGit @('config','--local','--get','readplate.privateRepositoryId')
                $visibility = Read-ReadPlateGit @('config','--local','--default','private','--get','readplate.expectedVisibility')
                $url = "https://github.com/$slug.git"
                $fetchUrls = Read-ReadPlateGit @('remote','get-url','--all','origin')
                $pushUrls = Read-ReadPlateGit @('remote','get-url','--push','--all','origin')
                if (($remotes -join ',') -cne 'origin' -or
                    $slug -notmatch '^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$' -or $repoId -notmatch '^[0-9]+$' -or
                    $visibility -cnotin @('private','public') -or
                    ($fetchUrls -join ',') -cne $url -or ($pushUrls -join ',') -cne $url) {
                    throw 'Git destination is not authorized.'
                }
            }
            if (Read-ReadPlateGit @('status','--porcelain','--untracked-files=normal')) { throw 'Release checks require a clean Git working tree.' }
            if ((Read-ReadPlateGit @('config','--get','core.hooksPath')) -cne '.githooks') { throw 'The repository hooks are disabled.' }
            if ((Read-ReadPlateGit @('config','--get','push.default')) -ne 'nothing') { throw 'Set push.default to nothing before running release checks.' }
            if ((Read-ReadPlateGit @('rev-parse','--is-shallow-repository')) -ne 'false') { throw 'Release checks require full Git history.' }
            Invoke-ReadPlateCheck 'git' @('fsck','--full','--no-dangling')
        }
    } elseif ($Release) { throw 'Release checks require a Git checkout.' }
    if (Get-Command ruff -ErrorAction SilentlyContinue) {
        Invoke-ReadPlateCheck 'ruff' (@('check','--no-cache') + $sourceTree)
        Invoke-ReadPlateCheck 'ruff' (@('format','--check','--no-cache') + $sourceTree)
    } elseif ($Release) { throw 'Release checks require Ruff.' }
    if ($Release) {
        Invoke-ReadPlateCheck $python @('-B','tools/kit.py','--check-only')
        foreach ($item in @('.git','.private')) {
            if (-not (Get-Acl -LiteralPath $item).AreAccessRulesProtected) { throw "Review the access permissions on $item." }
        }
    }
    Write-Host 'Running WSL tests on synthetic data'
    Invoke-ReadPlateCheck 'wsl.exe' @('-d',$distro,'--cd',"$PWD",'--exec','.venv/bin/python','-m','unittest','discover','-s','tests','-q')
    Write-Host 'Rendering, replaying and verifying the same panel through the Windows launcher'
    Invoke-ReadPlateCheck $python @('-B','-X','utf8','tests/cli_flow.py')
    Write-Host 'Testing the Windows desktop with the WSL engine'
    foreach ($test in @('desktop_flow.py','studio_flow.py','inspection_flow.py')) {
        Invoke-ReadPlateCheck $python @('-B','-X','utf8',"tests/$test")
    }
    Invoke-ReadPlateCheck '.\ReadPlate.cmd' @('--diagnose','--json')
    Invoke-ReadPlateCheck '.\ReadPlate.cmd' @('--verify','examples\del64','--json')
    Invoke-ReadPlateCheck '.\ReadPlate.cmd' @('--batch','examples\batch.tsv','--validate-only')
    Write-Host 'ReadPlate checks passed.'
} finally {
    Pop-Location
}
