# simframe.ps1: PowerShell front end for the simframe Makefile targets.
# The simulators (Icarus 12, Verilator 5.020) run in WSL Ubuntu; this script forwards to `make`
# there. On Ryan's machine the tools are under ~/crac-tools (sourced if present).
#
#   .\scripts\windows\simframe.ps1 framecheck-all
#   .\scripts\windows\simframe.ps1 framecheck -Scene assets/scenes/one_tri.txt -Mode backdoor
#   .\scripts\windows\simframe.ps1 simframe|framegolden|framecheck -Scene <file> [-Mode backdoor|scanout|both]
#                  [-Sim auto|icarus|verilator] [-Frames N] [-Corner max|min]
param(
  [Parameter(Position = 0)][ValidateSet('simframe', 'framegolden', 'framecheck', 'framecheck-all')]
  [string]$Target = 'framecheck-all',
  [string]$Scene = 'assets/scenes/one_tri.txt',
  [ValidateSet('backdoor', 'scanout', 'both')][string]$Mode = 'both',
  [ValidateSet('auto', 'icarus', 'verilator')][string]$Sim = 'auto',
  [int]$Frames = 1,
  [ValidateSet('max', 'min')][string]$Corner = 'max'
)
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$drive = $repo.Substring(0, 1).ToLower()
$wslRepo = '/mnt/' + $drive + ($repo.Substring(2) -replace '\\', '/')
$cmd = "if [ -f ~/crac-tools/env.sh ]; then . ~/crac-tools/env.sh; fi; cd '$wslRepo' && " +
       "make $Target SCENE='$Scene' MODE=$Mode SIM=$Sim FRAMES=$Frames CORNER=$Corner"
wsl.exe -d Ubuntu -e bash -lc $cmd
exit $LASTEXITCODE
