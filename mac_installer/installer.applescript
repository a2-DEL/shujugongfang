-- =====================================================================
-- 数据工坊 Mac 安装助手（v1.1.0）
-- 双击运行：自动识别芯片 → 匹配安装包（同目录优先，否则在线下载）→ 校验 →
--          解压 → 安装到「应用程序」→ 打开，全程弹窗一步一步引导。
-- 无人值守自测：环境变量 SJGF_AUTOTEST=1
--   SJGF_AUTOTEST_DEST=<安装目录，默认 /Applications>
--   SJGF_AUTOTEST_ZIP=<指定 zip，可选>
-- =====================================================================

property APP_TITLE : "数据工坊 v1.1.0 · 安装助手"
property VER : "1.1.0"
property WORK_DIR : "/tmp/sjgf_installer"
property HASH_ARM64 : "b71cb12a17b841c34cc4721f400a47ef98033faf649cb49951f81c66d4ee6a01"
property HASH_X86 : "75536128084f61e77ce357b73923a96bbfef6170d6d5f41f438585430123327a"
property SIZE_ARM64 : 204069569
property SIZE_X86 : 168739900
property REL_PAGE : "https://github.com/a2-DEL/shujugongfang/releases/tag/accept-13"
property DL_BASE : "https://github.com/a2-DEL/shujugongfang/releases/download/accept-13/"

property gAuto : false

on run
    -- ---------- 0. 运行模式 ----------
    set gAuto to false
    try
        set v to system attribute "SJGF_AUTOTEST"
        if v is not missing value then
            if (v as text) is "1" then set gAuto to true
        end if
    end try
    set appsDir to "/Applications"
    try
        set d to system attribute "SJGF_AUTOTEST_DEST"
        if d is not missing value then
            if (d as text) is not "" then set appsDir to (d as text)
        end if
    end try
    set forcedZip to ""
    try
        set z to system attribute "SJGF_AUTOTEST_ZIP"
        if z is not missing value then set forcedZip to (z as text)
    end try

    if not gAuto then
        try
            activate
        end try
    end if
    try
        do shell script "mkdir -p " & quoted form of WORK_DIR
    end try

    -- ---------- 1. 读系统与芯片信息 ----------
    set osVer to ""
    try
        set osVer to do shell script "sw_vers -productVersion"
    end try
    set machineArch to ""
    try
        set armFlag to do shell script "sysctl -n hw.optional.arm64 2>/dev/null || echo 0"
        if armFlag is "1" then
            set machineArch to "arm64"
        else
            set machineArch to "x86_64"
        end if
    end try
    set chipRaw to ""
    try
        set chipRaw to do shell script "sysctl -n machdep.cpu.brand_string 2>/dev/null || true"
    end try
    if (length of chipRaw) > 42 then set chipRaw to (text 1 thru 42 of chipRaw)

    -- ---------- 2. 判定芯片，选包 ----------
    if machineArch is "arm64" then
        set archCode to "arm64"
        set archLabel to "Apple 芯片版（arm64）"
        set pkgFile to "数据工坊_v1.1.0_macos_arm64.zip"
        set relName to "shujugongfang_v1.1.0_macos_arm64.zip"
        set expectHash to HASH_ARM64
        set expectSize to SIZE_ARM64
        if chipRaw is "" then
            set chipShow to "Apple 芯片（arm64）"
        else
            set chipShow to "Apple 芯片（" & chipRaw & "）"
        end if
    else if machineArch is "x86_64" then
        set archCode to "x86_64"
        set archLabel to "Intel 芯片版（x86_64）"
        set pkgFile to "数据工坊_v1.1.0_macos_x86_64.zip"
        set relName to "shujugongfang_v1.1.0_macos_x86_64.zip"
        set expectHash to HASH_X86
        set expectSize to SIZE_X86
        if chipRaw is "" then
            set chipShow to "Intel 芯片（x86_64）"
        else
            set chipShow to "Intel 芯片（" & chipRaw & "）"
        end if
    else
        if gAuto then error "unsupported arch: " & machineArch
        my uiDialog("无法识别这台 Mac 的芯片类型（" & machineArch & "）。" & return & return & "请把这句话发给给您安装器的人：“我的 Mac 芯片显示为 " & machineArch & "”，让对方发对应的安装包。" & return & return & "也可以直接到发布页手动选择下载：" & return & REL_PAGE, {"退出"}, "退出", "", 0)
        return
    end if
    my autoLog("DETECT arch=" & archCode & " os=" & osVer & " chip=" & chipRaw)

    -- 系统版本要求 macOS 11+
    set verMajor to 0
    try
        set verParts to my splitBy(osVer, ".")
        set verMajor to (item 1 of verParts) as integer
    end try
    if verMajor > 0 and verMajor < 11 then
        if gAuto then error "macOS too old: " & osVer
        my uiDialog("这台 Mac 的系统是 macOS " & osVer & "。" & return & return & "「数据工坊」需要 macOS 11（Big Sur）或更新版本才能运行。请先升级系统（系统设置 → 通用 → 软件更新），再回来双击本安装器。", {"退出"}, "退出", "", 0)
        return
    end if

    -- ---------- 3. 确认开始 ----------
    set sizeText to my mbText(expectSize)
    set introTxt to "已检测到您的 Mac：" & return & "　· 芯片：" & chipShow & return & "　· 系统：macOS " & osVer & return & return & "将为您安装：数据工坊 v" & VER & "（" & archLabel & "，约 " & sizeText & "）" & return & return & "接下来只需要跟着弹窗点「继续」「安装」，系统若询问密码或触控 ID 时确认一下即可。"
    set btn to my uiDialog(introTxt, {"退出", "开始安装"}, "开始安装", "退出", 1)
    if btn is "退出" then return
    my autoLog("CONFIRMED")

    -- ---------- 4. 找安装包：同目录 zip 优先，否则在线下载 ----------
    set localZip to ""
    if forcedZip is not "" then
        if my fileExists(forcedZip) then set localZip to forcedZip
    end if
    if localZip is "" then
        set instFolder to ""
        try
            set mePosix to POSIX path of (path to me)
            set instFolder to do shell script "cd " & quoted form of mePosix & " && cd .. && pwd"
        end try
        if instFolder is not "" then
            set candList to {instFolder & "/" & pkgFile, instFolder & "/" & relName, instFolder & "/安装包/" & pkgFile, instFolder & "/安装包/" & relName}
            repeat with c in candList
                set cpath to c as text
                if my fileExists(cpath) then
                    set localZip to cpath
                    exit repeat
                end if
            end repeat
        end if
    end if

    set zipPath to ""
    set zipSource to ""
    if localZip is not "" then
        -- 本地已有 zip：先校验
        set localHash to ""
        try
            set localHash to my sha256Of(localZip)
        end try
        if localHash is expectHash then
            set zipPath to localZip
            set zipSource to "local"
            my autoLog("PKG source=local path=" & zipPath)
        else
            if gAuto then error "local zip hash mismatch: " & localZip & " got=" & localHash
            set btn to my uiDialog("安装器旁边找到的安装包校验不一致，可能文件没传完整或已损坏：" & return & localZip & return & return & "可以改为在线下载（约 " & sizeText & "）；或者退出后让对方重新发一次 zip。", {"退出", "改为在线下载"}, "改为在线下载", "退出", 2)
            if btn is "退出" then return
        end if
    end if

    if zipPath is "" then
        set dlFile to WORK_DIR & "/" & relName & ".part"
        set finalZip to WORK_DIR & "/" & relName
        my autoLog("PKG source=download url=" & (DL_BASE & relName))
        set dlOk to my downloadPkg(DL_BASE & relName, dlFile, expectSize, sizeText)
        if not dlOk then return
        -- 下载完校验
        set dlHash to ""
        try
            set dlHash to my sha256Of(dlFile)
        end try
        if dlHash is not expectHash then
            if gAuto then error "download hash mismatch got=" & dlHash
            set btn to my uiDialog("下载完的文件校验不一致（可能网络传输中损坏了）。" & return & return & "点「重新下载」再试一次；多次失败的话请点「用浏览器下载」手动下载。", {"退出", "用浏览器下载", "重新下载"}, "重新下载", "退出", 2)
            if btn is "用浏览器下载" then
                try
                    open location REL_PAGE
                end try
                return
            end if
            if btn is "退出" then return
            -- 重新下载一次
            set dlOk to my downloadPkg(DL_BASE & relName, dlFile, expectSize, sizeText)
            if not dlOk then return
            set dlHash to my sha256Of(dlFile)
            if dlHash is not expectHash then
                if gAuto then error "download hash mismatch (2nd)"
                my uiDialog("两次下载的文件都对不上，说明网络传输不稳定。" & return & return & "请点「确定」后用浏览器打开发布页手动下载：" & return & REL_PAGE, {"确定"}, "确定", "", 0)
                try
                    open location REL_PAGE
                end try
                return
            end if
        end if
        try
            do shell script "mv -f " & quoted form of dlFile & " " & quoted form of finalZip
        end try
        set zipPath to finalZip
        set zipSource to "download"
        my autoLog("PKG source=download done sha_ok=1")
    end if

    -- ---------- 5. 解压 ----------
    set unzipDir to WORK_DIR & "/unzip"
    try
        do shell script "rm -rf " & quoted form of unzipDir & " && mkdir -p " & quoted form of unzipDir
    end try
    set unzipOk to true
    try
        do shell script "ditto -x -k " & quoted form of zipPath & " " & quoted form of unzipDir
    on error em
        set unzipOk to false
    end try
    if not unzipOk then
        if gAuto then error "unzip failed: " & zipPath
        set btn to my uiDialog("解压安装包时出错，安装包可能不完整。" & return & return & "点「用浏览器下载」可以到发布页重新下载一份；或退出后重新运行安装器再试。", {"退出", "用浏览器下载"}, "用浏览器下载", "退出", 0)
        if btn is "用浏览器下载" then
            try
                open location REL_PAGE
            end try
        end if
        return
    end if
    my autoLog("UNZIP ok")

    set appInTmp to ""
    try
        set appInTmp to do shell script "find " & quoted form of unzipDir & " -maxdepth 3 -name '*.app' -type d 2>/dev/null | head -1"
    end try
    set exeReady to ""
    if appInTmp is not "" then
        try
            set exeReady to do shell script "if [ -x " & quoted form of (appInTmp & "/Contents/MacOS/数据工坊") & " ]; then echo yes; fi"
        end try
    end if
    if appInTmp is "" or exeReady is not "yes" then
        if gAuto then error "unzipped app invalid: " & appInTmp
        my uiDialog("解压出来的内容里没有找到可用的「数据工坊.app」，安装包可能不完整。" & return & return & "请退出后重新运行安装器；如果仍然如此，请让对方重新发一份安装包。", {"退出"}, "退出", "", 0)
        return
    end if

    -- ---------- 6. 安装到「应用程序」（必要时系统授权） ----------
    set destApp to appsDir & "/数据工坊.app"
    set hasOld to "no"
    try
        set hasOld to do shell script "if [ -d " & quoted form of destApp & " ]; then echo yes; else echo no; fi"
    end try
    set replacedFlag to 0
    if hasOld is "yes" then
        set btn to my uiDialog("检测到「应用程序」里已经装有「数据工坊」。” & return & return & "继续将把旧版本替换为 v" & VER & "（个人数据与设置不受影响）。", {"退出", "替换安装"}, "替换安装", "退出", 1)
        if btn is "退出" then return
        set replacedFlag to 1
    end if

    if not gAuto then
        set btn to my uiDialog("准备安装" & return & return & "接下来会把「数据工坊.app」放进：" & return & destApp & return & return & "点「开始安装」后，如果系统弹出密码或触控 ID 窗口，那是 macOS 的授权确认，照做即可。", {"退出", "开始安装"}, "开始安装", "退出", 1)
        if btn is "退出" then return
    end if

    try
        do shell script "mkdir -p " & quoted form of appsDir
    end try
    set copyCmd to "rm -rf " & quoted form of destApp & " && ditto " & quoted form of appInTmp & " " & quoted form of destApp & " && xattr -dr com.apple.quarantine " & quoted form of destApp & " 2>/dev/null; test -x " & quoted form of (destApp & "/Contents/MacOS/数据工坊")
    set copied to false
    try
        do shell script copyCmd
        set copied to true
    end try
    if not copied then
        repeat
            try
                do shell script copyCmd with administrator privileges
                set copied to true
                exit repeat
            on error em number en
                if gAuto then error "copy failed: " & em
                if en is -128 then
                    set btn to my uiDialog("已取消授权，还没有做任何更改。" & return & return & "点「重试」可以重新授权；点「退出」结束安装。", {"退出", "重试"}, "重试", "退出", 1)
                else
                    set btn to my uiDialog("安装到「应用程序」时出错：" & return & em & return & return & "点「重试」再试一次；点「退出」结束安装。", {"退出", "重试"}, "重试", "退出", 0)
                end if
                if btn is "退出" then return
            end try
        end repeat
    end if

    set instOk to ""
    try
        set instOk to do shell script "if [ -x " & quoted form of (destApp & "/Contents/MacOS/数据工坊") & " ]; then echo yes; fi"
    end try
    if instOk is not "yes" then
        if gAuto then error "install verify failed"
        my uiDialog("安装似乎没有完成：在「应用程序」里找不到可用的「数据工坊」。” & return & return & "请重新运行安装器再试一次；若仍不行，请联系发送者。", {"退出"}, "退出", "", 0)
        return
    end if
    my autoLog("INSTALLED dest=" & destApp & " replaced=" & replacedFlag)

    -- ---------- 7. 启动并确认进程 ----------
    set launched to false
    repeat
        set openErr to ""
        try
            do shell script "open " & quoted form of destApp
        on error em
            set openErr to em
        end try
        set pidTxt to ""
        repeat 8 times
            delay 1
            try
                set pidTxt to do shell script "pgrep -f 'Contents/MacOS/数据工坊' | head -1 || true"
            end try
            if pidTxt is not "" then exit repeat
        end repeat
        if pidTxt is not "" then
            set launched to true
            exit repeat
        end if
        if gAuto then error "launch failed openErr=" & openErr
        set btn to my uiDialog("「数据工坊」已经装进「应用程序」，但第一次打开被系统的安全设置拦住了。" & return & return & "放行一次就好，步骤如下：" & return & "1. 点下面的「打开系统设置」" & return & "2. 在「隐私与安全性」里往下滚，找到关于 数据工坊 的提示，点「仍要打开」，输入开机密码确认" & return & "3. 回到这里点「重试打开」" & return & return & "（也可以打开「应用程序」，右键 数据工坊 → 打开）", {"退出", "重试打开", "打开系统设置"}, "打开系统设置", "退出", 0)
        if btn is "退出" then return
        if btn is "打开系统设置" then
            try
                do shell script "open 'x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension'"
            on error
                try
                    do shell script "open 'x-apple.systempreferences:com.apple.preference.security?Privacy'"
                end try
            end try
            set btn2 to my uiDialog("「系统设置」已打开。" & return & return & "请在「隐私与安全性」里点「仍要打开」并确认；完成后点下面「重试打开」。", {"退出", "重试打开"}, "重试打开", "退出", 1)
            if btn2 is "退出" then return
        end if
    end repeat
    my autoLog("LAUNCHED pid=" & pidTxt)

    -- ---------- 8. 完成 ----------
    if gAuto then
        delay 1
        try
            do shell script "pkill -f 'Contents/MacOS/数据工坊' 2>/dev/null || true"
        end try
        my autoLog("AUTOTEST_OK arch=" & archCode & " source=" & zipSource & " dest=" & destApp & " replaced=" & replacedFlag)
        return
    end if
    set btn to my uiDialog("安装完成！" & return & return & "「数据工坊 v" & VER & "」已经装进「应用程序」，并已为您打开（第一次启动会慢几秒，请稍等）。" & return & return & "以后要用：在「启动台」或「访达 → 应用程序」里点「数据工坊」即可。", {"在访达中查看", "完成"}, "完成", "完成", 1)
    if btn is "在访达中查看" then
        try
            do shell script "open -R " & quoted form of destApp
        end try
    end if
end run

-- =====================================================================
-- 以下是辅助处理程序
-- =====================================================================

on uiDialog(theText, btnList, defaultBtn, cancelBtn, iconNum)
    if gAuto then return defaultBtn
    set iconVal to note
    if iconNum is 0 then set iconVal to stop
    if iconNum is 2 then set iconVal to caution
    if cancelBtn is "" then
        set dlg to display dialog theText buttons btnList default button defaultBtn with title APP_TITLE with icon iconVal
    else
        set dlg to display dialog theText buttons btnList default button defaultBtn cancel button cancelBtn with title APP_TITLE with icon iconVal
    end if
    return button returned of dlg
end uiDialog

on autoLog(t)
    if not gAuto then return
    try
        do shell script "mkdir -p " & quoted form of WORK_DIR & " && echo " & quoted form of t & " >> " & quoted form of (WORK_DIR & "/autotest.log")
    end try
end autoLog

on splitBy(theText, theDelim)
    set oldDelims to AppleScript's text item delimiters
    set AppleScript's text item delimiters to theDelim
    set theParts to text items of theText
    set AppleScript's text item delimiters to oldDelims
    return theParts
end splitBy

on fileExists(p)
    set hit to ""
    try
        set hit to do shell script "if [ -f " & quoted form of p & " ]; then echo yes; fi"
    end try
    return (hit is "yes")
end fileExists

on sha256Of(p)
    return do shell script "shasum -a 256 " & quoted form of p & " | awk '{print $1}'"
end sha256Of

on mbText(n)
    return do shell script "echo 'scale=1; " & (n as text) & " / 1048576' | bc"
end mbText

on readProgress(dlFile, expectSize)
    set outText to do shell script "( stat -f%z " & quoted form of dlFile & " 2>/dev/null || echo 0 ) | awk -v e=" & (expectSize as text) & " '{print $1, int($1*100/e)}'"
    set parts to my splitBy(outText, " ")
    set sz to (item 1 of parts) as integer
    set pct to (item 2 of parts) as integer
    if pct > 100 then set pct to 100
    if pct < 0 then set pct to 0
    return {sz, pct}
end readProgress

on downloadPkg(pkgURL, dlFile, expectSize, sizeText)
    -- 返回 true=下载完成；false=用户取消或放弃
    try
        do shell script "rm -f " & quoted form of dlFile & " " & quoted form of (WORK_DIR & "/curl.rc") & " " & quoted form of (WORK_DIR & "/curl.log")
    end try
    repeat
        try
            do shell script "rm -f " & quoted form of (WORK_DIR & "/curl.rc") & " " & quoted form of (WORK_DIR & "/curl.log")
        end try
        -- 注意：整个后台组都要重定向到 /dev/null；否则后台子 shell 一直占着 do shell script 的管道，命令要等到 curl 下载完才返回（进度窗永远出不来，看着像卡死）
        set cmd to "{ cd " & quoted form of WORK_DIR & " && { curl -fL --retry 3 --retry-delay 3 --connect-timeout 20 --speed-limit 1024 --speed-time 120 -o " & quoted form of dlFile & " " & quoted form of pkgURL & " > curl.log 2>&1 < /dev/null; echo $? > curl.rc; }; } < /dev/null > /dev/null 2>&1 & echo $!"
        set curlPid to ""
        try
            set curlPid to (do shell script cmd) as text
        end try
        if curlPid is "" then
            if gAuto then error "curl launch failed"
            my uiDialog("启动下载失败，请退出后重新运行安装器。", {"退出"}, "退出", "", 0)
            return false
        end if
        set cancelled to false
        repeat
            delay 1
            set rcText to ""
            try
                set rcText to do shell script "cat " & quoted form of (WORK_DIR & "/curl.rc") & " 2>/dev/null || true"
            end try
            if rcText is not "" then exit repeat
            if not gAuto then
                set pr to my readProgress(dlFile, expectSize)
                set sz to item 1 of pr
                set pct to item 2 of pr
                set msg to "正在下载安装包（需要联网）" & return & return & "已下载 " & my mbText(sz) & " / " & sizeText & "（约 " & pct & "%）" & return & return & "这个窗口每 2 秒自动刷新一次，请不要关闭它。网络慢时需要多等一会儿；想放弃可以点「取消下载」。"
                set dlg to display dialog msg buttons {"取消下载"} default button "取消下载" with title APP_TITLE with icon note giving up after 2
                try
                    if (gave up of dlg) is false then
                        if (button returned of dlg) is "取消下载" then
                            set cancelled to true
                            exit repeat
                        end if
                    end if
                end try
            end if
        end repeat
        if cancelled then
            try
                do shell script "pkill -P " & curlPid & " 2>/dev/null; kill " & curlPid & " 2>/dev/null; true"
            end try
            my uiDialog("已取消下载。" & return & return & "想安装时重新双击「数据工坊安装器」即可。", {"退出"}, "退出", "", 1)
            return false
        end if
        set rc to ""
        try
            set rc to do shell script "cat " & quoted form of (WORK_DIR & "/curl.rc")
        end try
        if rc is "0" then return true
        set errTail to ""
        try
            set errTail to do shell script "tail -n 2 " & quoted form of (WORK_DIR & "/curl.log") & " 2>/dev/null || true"
        end try
        if gAuto then error "download failed rc=" & rc & " log=" & errTail
        set btn to my uiDialog("下载没有成功（错误代码 " & rc & "）。” & return & return & "可能的原因：" & return & "· 网络连不上 GitHub，或中途断开（国内访问 GitHub 有时会慢）" & return & "· 电脑休眠或断网" & return & return & "可以点「再试一次」；或者点「用浏览器下载」，下载好 zip 后把它和安装器放在同一个文件夹，再双击安装器。", {"退出", "用浏览器下载", "再试一次"}, "再试一次", "退出", 0)
        if btn is "再试一次" then
            set retryAgain to true
        else if btn is "用浏览器下载" then
            try
                open location REL_PAGE
            end try
            return false
        else
            return false
        end if
    end repeat
end downloadPkg
