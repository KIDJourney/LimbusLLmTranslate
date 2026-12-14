#Requires -Version 5.1
<#
.SYNOPSIS
    Limbus Company Chinese Translation Updater GUI
.DESCRIPTION
    Native WinForms graphical updater for Limbus Company Chinese translation mod.
    Uses WinForms.Timer on UI thread, EncodedCommand, and temp log files.
#>

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

[System.Windows.Forms.Application]::EnableVisualStyles()

# Global colors
$bgColor = [System.Drawing.Color]::FromArgb(28, 28, 30)
$cardColor = [System.Drawing.Color]::FromArgb(38, 38, 42)
$inputBgColor = [System.Drawing.Color]::FromArgb(48, 48, 54)
$textColor = [System.Drawing.Color]::FromArgb(240, 240, 242)
$textDimColor = [System.Drawing.Color]::FromArgb(160, 160, 165)
$accentColor = [System.Drawing.Color]::FromArgb(158, 42, 43)        # Crimson
$accentHoverColor = [System.Drawing.Color]::FromArgb(186, 54, 56)
$accentDisabledColor = [System.Drawing.Color]::FromArgb(80, 40, 42)
$borderColor = [System.Drawing.Color]::FromArgb(60, 60, 68)

$fontTitle = New-Object System.Drawing.Font("Segoe UI", 14, [System.Drawing.FontStyle]::Bold)
$fontSub = New-Object System.Drawing.Font("Segoe UI", 9, [System.Drawing.FontStyle]::Regular)
$fontLabel = New-Object System.Drawing.Font("Microsoft YaHei", 9.5, [System.Drawing.FontStyle]::Regular)
$fontBold = New-Object System.Drawing.Font("Microsoft YaHei", 9.5, [System.Drawing.FontStyle]::Bold)
$fontBtn = New-Object System.Drawing.Font("Microsoft YaHei", 10, [System.Drawing.FontStyle]::Bold)
$fontLog = New-Object System.Drawing.Font("Consolas", 9, [System.Drawing.FontStyle]::Regular)

# Main Form
$form = New-Object System.Windows.Forms.Form
$form.Text = "Limbus 汉化更新器"
$form.Size = New-Object System.Drawing.Size(620, 660)
$form.MinimumSize = New-Object System.Drawing.Size(580, 560)
$form.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
$form.BackColor = $bgColor
$form.ForeColor = $textColor
$form.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::FixedDialog
$form.MaximizeBox = $false

# Header Panel
$headerPanel = New-Object System.Windows.Forms.Panel
$headerPanel.Dock = [System.Windows.Forms.DockStyle]::Top
$headerPanel.Height = 70
$headerPanel.BackColor = $cardColor
$headerPanel.Padding = New-Object System.Windows.Forms.Padding(20, 12, 20, 10)
$form.Controls.Add($headerPanel)

$lblTitle = New-Object System.Windows.Forms.Label
$lblTitle.Text = "边狱公司 · 社区汉化更新器"
$lblTitle.Font = $fontTitle
$lblTitle.ForeColor = $textColor
$lblTitle.AutoSize = $true
$lblTitle.Location = New-Object System.Drawing.Point(20, 12)
$headerPanel.Controls.Add($lblTitle)

$lblSubTitle = New-Object System.Windows.Forms.Label
$lblSubTitle.Text = "Limbus Company Chinese Localization Patch"
$lblSubTitle.Font = $fontSub
$lblSubTitle.ForeColor = $textDimColor
$lblSubTitle.AutoSize = $true
$lblSubTitle.Location = New-Object System.Drawing.Point(22, 42)
$headerPanel.Controls.Add($lblSubTitle)

# Content Container Panel
$contentPanel = New-Object System.Windows.Forms.Panel
$contentPanel.Location = New-Object System.Drawing.Point(20, 85)
$contentPanel.Size = New-Object System.Drawing.Size(565, 520)
$form.Controls.Add($contentPanel)

# Path Selection Section
$lblPathTitle = New-Object System.Windows.Forms.Label
$lblPathTitle.Text = "游戏根目录 (包含 LimbusCompany.exe)"
$lblPathTitle.Font = $fontBold
$lblPathTitle.ForeColor = $textColor
$lblPathTitle.Location = New-Object System.Drawing.Point(0, 5)
$lblPathTitle.Size = New-Object System.Drawing.Size(300, 20)
$contentPanel.Controls.Add($lblPathTitle)

$cboGamePath = New-Object System.Windows.Forms.ComboBox
$cboGamePath.Location = New-Object System.Drawing.Point(0, 30)
$cboGamePath.Size = New-Object System.Drawing.Size(465, 26)
$cboGamePath.Font = $fontLabel
$cboGamePath.BackColor = $inputBgColor
$cboGamePath.ForeColor = $textColor
$cboGamePath.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat
$contentPanel.Controls.Add($cboGamePath)

$btnBrowse = New-Object System.Windows.Forms.Button
$btnBrowse.Text = "浏览..."
$btnBrowse.Font = $fontLabel
$btnBrowse.Location = New-Object System.Drawing.Point(475, 29)
$btnBrowse.Size = New-Object System.Drawing.Size(88, 28)
$btnBrowse.BackColor = $cardColor
$btnBrowse.ForeColor = $textColor
$btnBrowse.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat
$btnBrowse.FlatAppearance.BorderColor = $borderColor
$contentPanel.Controls.Add($btnBrowse)

# Version Info Card
$versionCard = New-Object System.Windows.Forms.Panel
$versionCard.Location = New-Object System.Drawing.Point(0, 70)
$versionCard.Size = New-Object System.Drawing.Size(565, 60)
$versionCard.BackColor = $cardColor
$contentPanel.Controls.Add($versionCard)

$lblLocalVerTitle = New-Object System.Windows.Forms.Label
$lblLocalVerTitle.Text = "当前本地版本:"
$lblLocalVerTitle.Font = $fontLabel
$lblLocalVerTitle.ForeColor = $textDimColor
$lblLocalVerTitle.Location = New-Object System.Drawing.Point(15, 10)
$lblLocalVerTitle.Size = New-Object System.Drawing.Size(100, 20)
$versionCard.Controls.Add($lblLocalVerTitle)

$lblLocalVer = New-Object System.Windows.Forms.Label
$lblLocalVer.Text = "未检测"
$lblLocalVer.Font = $fontBold
$lblLocalVer.ForeColor = $textColor
$lblLocalVer.Location = New-Object System.Drawing.Point(120, 10)
$lblLocalVer.Size = New-Object System.Drawing.Size(420, 20)
$versionCard.Controls.Add($lblLocalVer)

$lblRemoteVerTitle = New-Object System.Windows.Forms.Label
$lblRemoteVerTitle.Text = "云端最新版本:"
$lblRemoteVerTitle.Font = $fontLabel
$lblRemoteVerTitle.ForeColor = $textDimColor
$lblRemoteVerTitle.Location = New-Object System.Drawing.Point(15, 32)
$lblRemoteVerTitle.Size = New-Object System.Drawing.Size(100, 20)
$versionCard.Controls.Add($lblRemoteVerTitle)

$lblRemoteVer = New-Object System.Windows.Forms.Label
$lblRemoteVer.Text = "点击[检查更新]获取"
$lblRemoteVer.Font = $fontBold
$lblRemoteVer.ForeColor = $accentHoverColor
$lblRemoteVer.Location = New-Object System.Drawing.Point(120, 32)
$lblRemoteVer.Size = New-Object System.Drawing.Size(420, 20)
$versionCard.Controls.Add($lblRemoteVer)

# Action Buttons
$btnCheck = New-Object System.Windows.Forms.Button
$btnCheck.Text = "检查更新"
$btnCheck.Font = $fontBtn
$btnCheck.Location = New-Object System.Drawing.Point(0, 142)
$btnCheck.Size = New-Object System.Drawing.Size(150, 42)
$btnCheck.BackColor = $cardColor
$btnCheck.ForeColor = $textColor
$btnCheck.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat
$btnCheck.FlatAppearance.BorderColor = $borderColor
$contentPanel.Controls.Add($btnCheck)

$btnInstall = New-Object System.Windows.Forms.Button
$btnInstall.Text = "安装 / 更新汉化"
$btnInstall.Font = $fontBtn
$btnInstall.Location = New-Object System.Drawing.Point(160, 142)
$btnInstall.Size = New-Object System.Drawing.Size(405, 42)
$btnInstall.BackColor = $accentColor
$btnInstall.ForeColor = [System.Drawing.Color]::White
$btnInstall.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat
$btnInstall.FlatAppearance.BorderSize = 0
$contentPanel.Controls.Add($btnInstall)

# Status & Progress Section
$lblStatus = New-Object System.Windows.Forms.Label
$lblStatus.Text = "就绪。请确认游戏路径并点击安装或检查更新。"
$lblStatus.Font = $fontLabel
$lblStatus.ForeColor = $textColor
$lblStatus.Location = New-Object System.Drawing.Point(0, 195)
$lblStatus.Size = New-Object System.Drawing.Size(565, 22)
$contentPanel.Controls.Add($lblStatus)

$progressBar = New-Object System.Windows.Forms.ProgressBar
$progressBar.Location = New-Object System.Drawing.Point(0, 222)
$progressBar.Size = New-Object System.Drawing.Size(565, 14)
$progressBar.Style = [System.Windows.Forms.ProgressBarStyle]::Blocks
$progressBar.Value = 0
$contentPanel.Controls.Add($progressBar)

# Instructions Banner
$instructPanel = New-Object System.Windows.Forms.Panel
$instructPanel.Location = New-Object System.Drawing.Point(0, 245)
$instructPanel.Size = New-Object System.Drawing.Size(565, 34)
$instructPanel.BackColor = [System.Drawing.Color]::FromArgb(44, 44, 48)
$contentPanel.Controls.Add($instructPanel)

$lblInstruction = New-Object System.Windows.Forms.Label
$lblInstruction.Text = "提示：安装后请在游戏设置中选择语言「LLC_zh-CN」，基础语言保持为 English。"
$lblInstruction.Font = $fontLabel
$lblInstruction.ForeColor = [System.Drawing.Color]::FromArgb(255, 215, 0)
$lblInstruction.Location = New-Object System.Drawing.Point(10, 8)
$lblInstruction.Size = New-Object System.Drawing.Size(545, 20)
$instructPanel.Controls.Add($lblInstruction)

# Log Section
$lblLogTitle = New-Object System.Windows.Forms.Label
$lblLogTitle.Text = "运行日志"
$lblLogTitle.Font = $fontBold
$lblLogTitle.ForeColor = $textDimColor
$lblLogTitle.Location = New-Object System.Drawing.Point(0, 288)
$lblLogTitle.Size = New-Object System.Drawing.Size(200, 18)
$contentPanel.Controls.Add($lblLogTitle)

$txtLog = New-Object System.Windows.Forms.TextBox
$txtLog.Location = New-Object System.Drawing.Point(0, 310)
$txtLog.Size = New-Object System.Drawing.Size(565, 205)
$txtLog.Multiline = $true
$txtLog.ReadOnly = $true
$txtLog.ScrollBars = [System.Windows.Forms.ScrollBars]::Vertical
$txtLog.Font = $fontLog
$txtLog.BackColor = $inputBgColor
$txtLog.ForeColor = $textColor
$txtLog.BorderStyle = [System.Windows.Forms.BorderStyle]::FixedSingle
$contentPanel.Controls.Add($txtLog)

# State Variables
$script:isWorking = $false
$script:workerProcess = $null
$script:logTempFile = $null
$script:logReadOffset = 0
$script:currentTaskMode = $null
$scriptDir = $PSScriptRoot

# Polling timer on UI thread
$pollTimer = New-Object System.Windows.Forms.Timer
$pollTimer.Interval = 200

function Append-Log([string]$msg) {
    if ($form.IsDisposed) { return }
    $time = (Get-Date).ToString("HH:mm:ss")
    $line = "[$time] $msg" + [Environment]::NewLine
    $txtLog.AppendText($line)
}

function Set-ControlsBusy([bool]$busy) {
    $script:isWorking = $busy
    $btnCheck.Enabled = -not $busy
    $btnInstall.Enabled = -not $busy
    $btnBrowse.Enabled = -not $busy
    $cboGamePath.Enabled = -not $busy
    if ($busy) {
        $btnInstall.BackColor = $accentDisabledColor
    } else {
        $btnInstall.BackColor = $accentColor
    }
}

function Refresh-LocalVersion([string]$gamePath) {
    if ([string]::IsNullOrWhiteSpace($gamePath)) { return }
    try {
        $cleanPath = $gamePath.TrimEnd('\').ToLowerInvariant()
        $hash = (Get-FileHash -InputStream ([System.IO.MemoryStream]::new([System.Text.Encoding]::UTF8.GetBytes($cleanPath))) -Algorithm MD5).Hash
        $appData = Join-Path $env:LOCALAPPDATA "LimbusTranslationUpdater"
        $verFile = Join-Path $appData "version_$hash.json"
        if (Test-Path $verFile) {
            $data = Get-Content $verFile -Raw | ConvertFrom-Json
            $lblLocalVer.Text = "$($data.version)"
        } else {
            $langDir = Join-Path $gamePath "LimbusCompany_Data\Lang\LLC_zh-CN"
            if (Test-Path $langDir) {
                $lblLocalVer.Text = "已安装(版本待同步)"
            } else {
                $lblLocalVer.Text = "未安装"
            }
        }
    } catch {
        $lblLocalVer.Text = "读取失败"
    }
}

# Event: Form Load
$form.Add_Load({
    Append-Log "启动更新器，正在探测游戏安装目录..."
    $backendScript = Join-Path $scriptDir "Update-LimbusTranslation.ps1"

    $detected = @()
    if (Test-Path $backendScript) {
        try {
            . $backendScript -LibraryOnly
            $detected = @(Find-LimbusGamePath)
        } catch {
            Append-Log "探测逻辑提示: $_"
        }
    }

    $cboGamePath.Items.Clear()
    if ($detected.Count -eq 1) {
        $cboGamePath.Items.Add($detected[0]) | Out-Null
        $cboGamePath.SelectedIndex = 0
        Append-Log "自动识别到游戏目录: $($detected[0])"
        Refresh-LocalVersion $cboGamePath.Text
    } elseif ($detected.Count -gt 1) {
        foreach ($p in $detected) {
            $cboGamePath.Items.Add($p) | Out-Null
        }
        $cboGamePath.SelectedIndex = -1
        $cboGamePath.Text = ""
        $lblStatus.Text = "检测到多个游戏目录，请在下拉列表中选择要更新的目录。"
        Append-Log "检测到 $($detected.Count) 个有效安装目录，请手动在下拉列表中选择。"
    } else {
        $appData = Join-Path $env:LOCALAPPDATA "LimbusTranslationUpdater"
        $lastFile = Join-Path $appData "last_game_path.txt"
        if (Test-Path $lastFile) {
            $last = (Get-Content $lastFile -Raw).Trim()
            if (Test-Path (Join-Path $last "LimbusCompany.exe")) {
                $cboGamePath.Items.Add($last) | Out-Null
                $cboGamePath.SelectedIndex = 0
                Append-Log "使用历史记录路径: $last"
                Refresh-LocalVersion $cboGamePath.Text
            }
        }
    }

    if ($cboGamePath.Items.Count -eq 0) {
        Append-Log "未能自动检测到游戏目录，请点击「浏览...」手动选择包含 LimbusCompany.exe 的文件夹。"
        $lblStatus.Text = "未检测到游戏目录，请手动浏览选择。"
    }
})

$cboGamePath.Add_SelectedIndexChanged({
    Refresh-LocalVersion $cboGamePath.Text
})
$cboGamePath.Add_TextChanged({
    Refresh-LocalVersion $cboGamePath.Text
})

$btnBrowse.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = "请选择 Limbus Company 游戏根目录"
    $dlg.ShowNewFolderButton = $false
    if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        $selected = $dlg.SelectedPath
        if (Test-Path (Join-Path $selected "LimbusCompany.exe")) {
            $cboGamePath.Text = $selected
            Refresh-LocalVersion $selected
            Append-Log "已选择游戏路径: $selected"
        } else {
            [System.Windows.Forms.MessageBox]::Show("所选目录未包含 LimbusCompany.exe，请重新选择！", "路径无效", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Warning)
        }
    }
})

# Polling timer tick
$pollTimer.Add_Tick({
    if ($null -ne $script:logTempFile -and (Test-Path $script:logTempFile)) {
        try {
            $fs = [System.IO.File]::Open($script:logTempFile, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
            if ($fs.Length -gt $script:logReadOffset) {
                $fs.Seek($script:logReadOffset, [System.IO.SeekOrigin]::Begin) | Out-Null
                $reader = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
                while (-not $reader.EndOfStream) {
                    $line = $reader.ReadLine()
                    if (-not [string]::IsNullOrEmpty($line)) {
                        Append-Log $line
                        if ($line.StartsWith("STATUS:CHECKING_MANIFEST")) {
                            $lblStatus.Text = "正在连接并获取云端版本元数据..."
                        } elseif ($line.StartsWith("INFO:REMOTE_VERSION=")) {
                            $ver = $line.Substring("INFO:REMOTE_VERSION=".Length)
                            $lblRemoteVer.Text = $ver
                        } elseif ($line.StartsWith("INFO:NEEDS_INSTALL=True")) {
                            $lblStatus.Text = "检查完成：检测到新版本，可点击「安装 / 更新汉化」。"
                        } elseif ($line.StartsWith("INFO:NEEDS_INSTALL=False") -or $line.StartsWith("STATUS:ALREADY_UP_TO_DATE")) {
                            $lblStatus.Text = "检查完成：当前已是最新版本。"
                        } elseif ($line.StartsWith("STATUS:CHECK_ONLY_FINISHED")) {
                            if ($lblStatus.Text.StartsWith("正在")) {
                                $lblStatus.Text = "检查完成。"
                            }
                        } elseif ($line.StartsWith("STATUS:DOWNLOADING")) {
                            $lblStatus.Text = "正在下载最新汉化包..."
                        } elseif ($line.StartsWith("STATUS:VERIFYING")) {
                            $lblStatus.Text = "正在校验安装包哈希及安全性..."
                        } elseif ($line.StartsWith("STATUS:EXTRACTING")) {
                            $lblStatus.Text = "正在解压汉化文件..."
                        } elseif ($line.StartsWith("STATUS:INSTALLING")) {
                            $lblStatus.Text = "正在执行安装与备份替换..."
                        } elseif ($line.StartsWith("STATUS:SUCCESS")) {
                            $lblStatus.Text = "汉化更新成功！请进入游戏选择语言。"
                        } elseif ($line.StartsWith("ERROR:")) {
                            $lblStatus.Text = "执行出错: " + $line.Substring(6)
                        }
                    }
                }
                $script:logReadOffset = $fs.Position
                $reader.Dispose()
            }
            $fs.Dispose()
        } catch {}
    }

    if ($null -ne $script:workerProcess -and $script:workerProcess.HasExited) {
        $pollTimer.Stop()
        $exitCode = $script:workerProcess.ExitCode
        $progressBar.Style = [System.Windows.Forms.ProgressBarStyle]::Blocks
        $progressBar.Value = if ($exitCode -eq 0) { 100 } else { 0 }
        Set-ControlsBusy $false
        Refresh-LocalVersion $cboGamePath.Text

        $mode = $script:currentTaskMode
        $script:workerProcess = $null

        if ($exitCode -eq 0) {
            Append-Log "操作顺利完成 (ExitCode=0)"
            if ($mode -ne "CheckOnly") {
                [System.Windows.Forms.MessageBox]::Show("Limbus 汉化安装/更新已完成！`n`n请进入游戏，在设置中将语言切换为「LLC_zh-CN」，并将基础语言保持为 English。", "更新完成", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Information)
            }
        } else {
            Append-Log "操作未完成或失败 (ExitCode=$exitCode)"
            [System.Windows.Forms.MessageBox]::Show("操作未能成功完成 (退出代码: $exitCode)。`n详情请查看运行日志。", "更新提示", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Warning)
        }

        if ($null -ne $script:logTempFile -and (Test-Path $script:logTempFile)) {
            try { Remove-Item $script:logTempFile -Force } catch {}
            $script:logTempFile = $null
        }
    }
})

function Start-BackendTask([string]$mode) {
    $gamePath = $cboGamePath.Text.Trim()
    if ([string]::IsNullOrWhiteSpace($gamePath) -or -not (Test-Path (Join-Path $gamePath "LimbusCompany.exe"))) {
        [System.Windows.Forms.MessageBox]::Show("请指定有效的 Limbus Company 游戏根目录！", "路径错误", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Error)
        return
    }

    # Only Install blocks when game is running. CheckOnly is allowed.
    if ($mode -eq "Install" -and (Get-Process -Name 'LimbusCompany' -ErrorAction SilentlyContinue)) {
        [System.Windows.Forms.MessageBox]::Show("检测到游戏进程 LimbusCompany.exe 正在运行！`n请先退出游戏后再执行汉化安装或更新。", "游戏正在运行", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Warning)
        Append-Log "提示: 游戏正在运行，安装操作已取消。"
        return
    }

    Set-ControlsBusy $true
    $progressBar.Style = [System.Windows.Forms.ProgressBarStyle]::Marquee
    $progressBar.MarqueeAnimationSpeed = 30

    $script:currentTaskMode = $mode
    $script:logTempFile = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), ("limbus_upd_" + [guid]::NewGuid().ToString("N") + ".log"))
    $script:logReadOffset = 0

    $backendScript = Join-Path $scriptDir "Update-LimbusTranslation.ps1"
    $modeFlag = if ($mode -eq "CheckOnly") { "-CheckOnly" } else { "" }

    # Robust command builder: escape single quotes for literal PS strings
    $escapedBackend = $backendScript.Replace("'", "''")
    $escapedGame = $gamePath.Replace("'", "''")
    $escapedLog = $script:logTempFile.Replace("'", "''")

    $rawPsCode = @"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
`$ErrorActionPreference = 'Stop'
`$ec = 0
try {
    & '$escapedBackend' -GamePath '$escapedGame' -NonInteractive $modeFlag *>&1 | Out-File -FilePath '$escapedLog' -Encoding UTF8
    if (`$LASTEXITCODE -ne `$null -and `$LASTEXITCODE -ne 0) {
        `$ec = `$LASTEXITCODE
    } elseif (-not `$?) {
        `$ec = 1
    }
} catch {
    `$_ | Out-File -FilePath '$escapedLog' -Append -Encoding UTF8
    `$ec = 1
}
exit `$ec
"@
    $bytes = [System.Text.Encoding]::Unicode.GetBytes($rawPsCode)
    $encodedCommand = [Convert]::ToBase64String($bytes)

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "powershell.exe"
    $psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -EncodedCommand $encodedCommand"
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true

    if ($mode -eq "CheckOnly") {
        $lblStatus.Text = "正在检查云端最新版本..."
        Append-Log "开始检查更新..."
    } else {
        $lblStatus.Text = "正在下载与安装汉化补丁..."
        Append-Log "开始执行安装/更新..."
    }

    try {
        $proc = [System.Diagnostics.Process]::Start($psi)
        if ($null -eq $proc) {
            throw "无法启动 PowerShell 后台进程。"
        }
        $script:workerProcess = $proc
        $pollTimer.Start()
    } catch {
        Set-ControlsBusy $false
        $progressBar.Style = [System.Windows.Forms.ProgressBarStyle]::Blocks
        $progressBar.Value = 0
        $lblStatus.Text = "启动更新进程失败。"
        Append-Log "错误: 启动更新进程异常: $_"
        [System.Windows.Forms.MessageBox]::Show("启动后台更新进程失败：$_", "错误", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Error)
        if ($null -ne $script:logTempFile -and (Test-Path $script:logTempFile)) {
            try { Remove-Item $script:logTempFile -Force } catch {}
            $script:logTempFile = $null
        }
    }
}

$btnCheck.Add_Click({
    Start-BackendTask "CheckOnly"
})

$btnInstall.Add_Click({
    Start-BackendTask "Install"
})

# Form Closing: protect transaction, refuse close without killing process
$form.Add_FormClosing({
    param($sender, $e)
    if ($script:isWorking) {
        $e.Cancel = $true
        [System.Windows.Forms.MessageBox]::Show(
            "更新程序正在后台进行写入或安装，为防止文件损坏，请等待当前操作完成后再关闭窗口。",
            "正在进行中",
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Warning
        )
    }
})

[System.Windows.Forms.Application]::Run($form)
