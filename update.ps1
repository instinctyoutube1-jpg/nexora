<#
  Nexora updater
  ==============
  بيقارن النسخة اللي عندك (version.json) بالنسخة اللي على GitHub، ولو فيه أحدث
  بيتأكد من بصمة الملف (SHA-256) قبل أي تسطيب، وبعد كده بيستبدل app/ ويسيب
  بياناتك زي ما هي، وبيشغّل البرنامج. مش محتاج git على الجهاز.

  التشغيل: دوس على update.bat
  أو:      powershell -NoProfile -ExecutionPolicy Bypass -File update.ps1

  خيارات:  -Check   يتأكد بس من غير ما ينزّل حاجة
           -Force   ينزّل حتى لو نفس النسخة

  قاعدة واحدة: لو مقدرناش نتأكد من بصمة الملف، مفيش تسطيب. بيوقف ويقول السبب.
#>
[CmdletBinding()]
param(
    [switch]$Check,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$Root    = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir  = Join-Path $Root 'logs'
$LogFile = Join-Path $LogDir 'update.log'
if (-not (Test-Path -LiteralPath $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }

function Write-Log {
    param([string]$Message, [string]$Level = 'INFO')
    $line = '[{0}] {1,-5} {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    Write-Host $line
    try { Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8 } catch { }
}

function Read-JsonFile {
    param([string]$Path)
    return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json)
}

function Stop-WithMessage {
    param([string]$Message)
    Write-Log $Message 'ERROR'
    Write-Log 'مش هسطّب أي حاجة. البرنامج اللي عندك زي ما هو.' 'ERROR'
    exit 1
}

# بياناتك: مبتتمسحش ولا بتتبدّل مع أي تحديث
$KeepNames = @(
    '.env',
    '.nexora_state.json',
    '.nexora_route.json',
    '.nexora_voice.json',
    '.nexora_translate.json',
    'nexora_files',
    'roles.json',
    'routing.json'
)
$RootFiles = @('version.json', 'update.ps1', 'update.bat', 'README.md', 'config.example.json', '.gitignore')

Write-Log '--- بداية فحص التحديث ---'

# ---------- 1) الإعدادات ----------
$ConfigPath = Join-Path $Root 'config.json'
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    Copy-Item -LiteralPath (Join-Path $Root 'config.example.json') -Destination $ConfigPath -Force
    Write-Log 'مفيش config.json، عملتلك واحد من config.example.json (الريبو عام، مش محتاج توكن).' 'WARN'
}

$Config = Read-JsonFile $ConfigPath
$Owner  = "$($Config.owner)".Trim()
$Repo   = "$($Config.repo)".Trim()
$Branch = "$($Config.branch)".Trim()
if (-not $Branch) { $Branch = 'main' }
$Token  = "$($Config.token)".Trim()
$StartCommand = "$($Config.start)".Trim()

if (-not $Owner -or -not $Repo) {
    Write-Log 'config.json ناقص: لازم owner و repo.' 'ERROR'
    exit 1
}

$Headers = @{
    'User-Agent' = 'Nexora-Updater'
    'Accept'     = 'application/vnd.github+json'
}
if ($Token) { $Headers['Authorization'] = "Bearer $Token" }

$ApiBase = "https://api.github.com/repos/$Owner/$Repo"
# البصمة بتتقرا من مكان مختلف عن مكان الملف نفسه (raw بدل codeload)
$RawBase = "https://raw.githubusercontent.com/$Owner/$Repo/$Branch"

# ---------- 2) النسخة اللي عندك ----------
$LocalVersion = '0.0.0'
$LocalPath = Join-Path $Root 'version.json'
if (Test-Path -LiteralPath $LocalPath) {
    try { $LocalVersion = "$((Read-JsonFile $LocalPath).version)".Trim() } catch { Write-Log "version.json المحلي مش مقروء: $($_.Exception.Message)" 'WARN' }
}
Write-Log "النسخة اللي عندك: $LocalVersion"

# ---------- 3) النسخة اللي على GitHub ----------
$RemoteVersion = $null
try {
    $file = Invoke-RestMethod -Uri "$ApiBase/contents/version.json?ref=$Branch" -Headers $Headers -UseBasicParsing -TimeoutSec 30
    $b64  = ($file.content -replace '\s', '')
    $text = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($b64))
    $RemoteVersion = "$(($text | ConvertFrom-Json).version)".Trim()
} catch {
    Write-Log "مقدرتش أقرا version.json من GitHub: $($_.Exception.Message)" 'ERROR'
    if (-not $Token) { Write-Log 'لو الريبو اتحول لخاص (private) لازم تحط توكن قراءة في config.json.' 'WARN' }
    exit 1
}

if (-not $RemoteVersion) {
    Write-Log 'version.json على GitHub مش فيه رقم نسخة.' 'ERROR'
    exit 1
}
Write-Log "النسخة اللي على GitHub: $RemoteVersion"

$isNewer = $false
try {
    $isNewer = ([version]$RemoteVersion -gt [version]$LocalVersion)
} catch {
    Write-Log 'رقم النسخة مش بالشكل الصح (مثال: 1.0.1).' 'ERROR'
    exit 1
}

if (-not $isNewer -and -not $Force) {
    Write-Log 'مفيش جديد. انت على آخر نسخة.'
    exit 0
}
if ($Check) {
    Write-Log "فيه تحديث متاح: $LocalVersion -> $RemoteVersion (مكنتش هعمل حاجة لأنك شغلتني بـ -Check)."
    exit 0
}

# ---------- 4) البصمة المعلنة (من مصدر منفصل عن الملف) ----------
Write-Log 'بجيب بصمة النسخة (SHA-256)...'
$Entry = $null
try {
    $checksums = Invoke-RestMethod -Uri "$RawBase/checksums.json" -Headers @{ 'User-Agent' = 'Nexora-Updater' } -UseBasicParsing -TimeoutSec 30
    $Entry = $checksums.versions | Where-Object { "$($_.version)" -eq $RemoteVersion } | Select-Object -First 1
} catch {
    Stop-WithMessage "مقدرتش أجيب ملف البصمات (checksums.json): $($_.Exception.Message). من غير البصمة مش هسطّب أي حاجة."
}

if (-not $Entry) {
    Stop-WithMessage "مفيش بصمة معلنة للنسخة $RemoteVersion في checksums.json. من غير البصمة مش هسطّب أي حاجة."
}

$ZipUrl    = "$($Entry.url)".Trim()
$WantHash  = "$($Entry.sha256)".Trim().ToLower()
$ZipName   = "$($Entry.file)".Trim()
if (-not $ZipUrl -or -not $WantHash) {
    Stop-WithMessage "البصمة المعلنة للنسخة $RemoteVersion ناقصة (url أو sha256 فاضي)."
}
if ($ZipUrl -notmatch '^https://') {
    Stop-WithMessage "رابط النسخة في checksums.json مش https: $ZipUrl"
}
Write-Log "البصمة المعلنة: $WantHash"
Write-Log "هتنزّل من: $ZipUrl"

# ---------- 5) تنزيل النسخة الجديدة ----------
$TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("nexora-update-" + [guid]::NewGuid().ToString('N'))
$ZipPath  = Join-Path $TempRoot 'release.zip'
New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null

Write-Log "بنزّل النسخة $RemoteVersion..."
try {
    Invoke-WebRequest -Uri $ZipUrl -Headers $Headers -OutFile $ZipPath -UseBasicParsing -TimeoutSec 300
} catch {
    Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    Stop-WithMessage "التنزيل فشل: $($_.Exception.Message)"
}

# ---------- 6) التحقق من البصمة قبل أي تسطيب ----------
$GotHash = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash.ToLower()
if ($GotHash -ne $WantHash) {
    Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    Stop-WithMessage "الملف اللي نزل مش مطابق للبصمة المعلنة. اللي نزل: $GotHash — والمعلن: $WantHash. ممكن يكون التنزيل اتغيّر في السكة أو النسخة على GitHub اتغيّرت بعد ما اتنشرت."
}
Write-Log 'البصمة مطابقة. الملف هو هو اللي اتنشر.'

# ---------- 7) فك الضغط وفحص المحتوى ----------
$ExtractDir = Join-Path $TempRoot 'x'
try {
    Expand-Archive -LiteralPath $ZipPath -DestinationPath $ExtractDir -Force
} catch {
    Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    Stop-WithMessage "فك الضغط فشل: $($_.Exception.Message)"
}

$Src = (Get-ChildItem -LiteralPath $ExtractDir -Directory | Select-Object -First 1).FullName
if (-not $Src -or -not (Test-Path -LiteralPath (Join-Path $Src 'app'))) {
    Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    Stop-WithMessage 'النسخة اللي نزلت مش شكلها صح (مفيش فولدر app). مش هلمس حاجة.'
}
$SrcVersion = ''
try { $SrcVersion = "$((Read-JsonFile (Join-Path $Src 'version.json')).version)".Trim() } catch { }
if ($SrcVersion -ne $RemoteVersion) {
    Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    Stop-WithMessage "النسخة اللي جوه الملف ($SrcVersion) مش هي اللي معلنة على GitHub ($RemoteVersion). مش هلمس حاجة."
}

# ---------- 8) نسخة احتياطية ----------
$AppDir     = Join-Path $Root 'app'
$BackupRoot = Join-Path $Root 'backups'
New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
if (Test-Path -LiteralPath $AppDir) {
    $stamp  = Get-Date -Format 'yyyyMMdd-HHmmss'
    $backup = Join-Path $BackupRoot ("app-" + $LocalVersion + '-' + $stamp)
    Write-Log "بعمل نسخة احتياطية في $backup"
    Copy-Item -LiteralPath $AppDir -Destination $backup -Recurse -Force
}

# ---------- 9) استبدال app/ مع الحفاظ على بياناتك ----------
$KeepDir = Join-Path $TempRoot 'keep'
New-Item -ItemType Directory -Path $KeepDir -Force | Out-Null
foreach ($name in $KeepNames) {
    $path = Join-Path $AppDir $name
    if (Test-Path -LiteralPath $path) {
        Copy-Item -LiteralPath $path -Destination (Join-Path $KeepDir $name) -Recurse -Force
    }
}

if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }
Copy-Item -LiteralPath (Join-Path $Src 'app') -Destination $AppDir -Recurse -Force

foreach ($name in $KeepNames) {
    $path = Join-Path $KeepDir $name
    if (Test-Path -LiteralPath $path) {
        Copy-Item -LiteralPath $path -Destination (Join-Path $AppDir $name) -Recurse -Force
        Write-Log "سيبت بياناتك زي ما هي: app\$name"
    }
}

# ---------- 10) ملفات المعرفة (بتتضاف، ومبتتمسحش حاجة من عندك) ----------
$SrcKnowledge = Join-Path $Src 'knowledge'
if (Test-Path -LiteralPath $SrcKnowledge) {
    $DstKnowledge = Join-Path $Root 'knowledge'
    New-Item -ItemType Directory -Path $DstKnowledge -Force | Out-Null
    Copy-Item -Path (Join-Path $SrcKnowledge '*') -Destination $DstKnowledge -Recurse -Force
}

# ---------- 11) ملفات الجذر ----------
foreach ($name in $RootFiles) {
    $from = Join-Path $Src $name
    if (Test-Path -LiteralPath $from) {
        Copy-Item -LiteralPath $from -Destination (Join-Path $Root $name) -Force
    }
}

# ---------- 12) تنضيف النسخ الاحتياطية القديمة (بنسيب آخر ٣) ----------
try {
    Get-ChildItem -LiteralPath $BackupRoot -Directory |
        Sort-Object LastWriteTime -Descending |
        Select-Object -Skip 3 |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue }
} catch { }

Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
Write-Log "خلصت: بقت النسخة $RemoteVersion"

# ---------- 13) تشغيل البرنامج ----------
if ($StartCommand) {
    $target = Join-Path $Root $StartCommand
    if (Test-Path -LiteralPath $target) {
        Write-Log 'بقفل أي نسخة قديمة شغالة...'
        try {
            Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction Stop |
                Where-Object { $_.CommandLine -and $_.CommandLine -match 'nexora' } |
                ForEach-Object {
                    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
                    Write-Log "قفلت عملية قديمة (PID $($_.ProcessId))"
                }
            Start-Sleep -Seconds 2
        } catch { Write-Log "مقدرتش أشوف العمليات الشغالة: $($_.Exception.Message)" 'WARN' }

        Write-Log "بشغّل البرنامج: $target"
        Start-Process -FilePath $target
    } else {
        Write-Log "مسار التشغيل مش موجود: $target" 'WARN'
    }
}

exit 0
