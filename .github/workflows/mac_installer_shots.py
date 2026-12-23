# -*- coding: utf-8 -*-
"""把 mac_installer/installer.applescript 改造成「截图版」（只用于 CI 拍界面截图，不改正式脚本）。

SJGF_SHOT=1 时：
  - 每个 uiDialog 不再自己弹窗阻塞，而是写一个独立 osascript 小脚本 → 子进程弹窗 →
    1.6 秒后 screencapture 截图 → 3.2 秒后 kill 掉，主流程按默认按钮继续；
  - 下载进度弹窗在进度 >=1% 时截一张。
用法: python3 shot_patch.py <in.applescript> <out.applescript>
"""
import pathlib
import re
import sys

src_path = pathlib.Path(sys.argv[1])
out_path = pathlib.Path(sys.argv[2])
src = src_path.read_text(encoding='utf-8')


def rep(old, new):
    global src
    n = src.count(old)
    assert n == 1, ('anchor count=%d: %r' % (n, old[:70]))
    src = src.replace(old, new)


rep(
    "property gAuto : false\n",
    "property gAuto : false\n"
    "property gShot : false\n"
    "property gShotIcon : \"/Users/runner/work/_temp/shot_app/数据工坊安装器.app/Contents/Resources/applet.icns\"\n"
    "property gShotDir : \"/tmp/sjgf_shots\"\n"
    "property gShotPrefix : \"shot\"\n"
    "property gShotN : 0\n"
    "property gDlShotDone : false\n",
)

rep(
    "    if not gAuto then\n        try\n            activate\n        end try\n    end if\n",
    "    try\n"
    "        set sv to system attribute \"SJGF_SHOT\"\n"
    "        if sv is not missing value then\n"
    "            if (sv as text) is \"1\" then set gShot to true\n"
    "        end if\n"
    "    end try\n"
    "    try\n"
    "        set sd to system attribute \"SJGF_SHOT_DIR\"\n"
    "        if sd is not missing value then\n"
    "            if (sd as text) is not \"\" then set gShotDir to (sd as text)\n"
    "        end if\n"
    "    end try\n"
    "    try\n"
    "        set sp to system attribute \"SJGF_SHOT_PREFIX\"\n"
    "        if sp is not missing value then\n"
    "            if (sp as text) is not \"\" then set gShotPrefix to (sp as text)\n"
    "        end if\n"
    "    end try\n"
    "    if (not gAuto) and (not gShot) then\n"
    "        try\n"
    "            activate\n"
    "        end try\n"
    "    end if\n",
)

new_ui = r'''on uiDialog(theText, btnList, defaultBtn, cancelBtn, iconNum)
    if gAuto then return defaultBtn
    if gShot then
        set gShotN to gShotN + 1
        set nn to my pad2(gShotN)
        set shotFile to gShotDir & "/" & gShotPrefix & "_" & nn & ".png"
        set srcFile to gShotDir & "/" & gShotPrefix & "_" & nn & ".applescript"
        set src to "display dialog \"" & my escAS(theText) & "\" buttons {"
        repeat with i from 1 to (count of btnList)
            if i > 1 then set src to src & ", "
            set src to src & "\"" & my escAS(item i of btnList) & "\""
        end repeat
        set src to src & "} default button \"" & my escAS(defaultBtn) & "\""
        if cancelBtn is not "" then set src to src & " cancel button \"" & my escAS(cancelBtn) & "\""
        set src to src & " with title \"" & my escAS(APP_TITLE) & "\" with icon (POSIX file \"" & gShotIcon & "\" as alias)"
        my writeText(srcFile, src)
        try
            do shell script "osascript " & quoted form of srcFile & " > /dev/null 2>&1 & AP=$!; ( sleep 1.6; /usr/sbin/screencapture -x " & quoted form of shotFile & " ) > /dev/null 2>&1 & SP=$!; sleep 3.2; kill $AP $SP 2>/dev/null; true"
        end try
        delay 0.3
        return defaultBtn
    end if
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

on pad2(n)
    if n < 10 then return "0" & (n as text)
    return (n as text)
end pad2

on escAS(t)
    set s to t as text
    set oldD to AppleScript's text item delimiters
    set AppleScript's text item delimiters to "\\"
    set parts to text items of s
    set AppleScript's text item delimiters to "\\\\"
    set s to parts as text
    set AppleScript's text item delimiters to "\""
    set parts to text items of s
    set AppleScript's text item delimiters to "\\\""
    set s to parts as text
    set AppleScript's text item delimiters to oldD
    return s
end escAS

on writeText(p, s)
    try
        set f to (POSIX file p)
        set fh to open for access f with write permission
        set eof of fh to 0
        write s to fh as «class utf8»
        close access fh
        return true
    on error
        try
            close access (POSIX file p)
        end try
        return false
    end try
end writeText
'''
m = re.search(r"on uiDialog\(.*?\nend uiDialog\n", src, flags=re.S)
assert m, 'uiDialog handler not found'
src = src[:m.start()] + new_ui + src[m.end():]

key = '                set dlg to display dialog msg buttons {"取消下载"} default button "取消下载" with title APP_TITLE with icon note giving up after 2\n'
i = src.index(key)
tail = '                end try\n            end if\n'
j = src.index(tail, i) + len(tail)
new_block = (
    '                if gShot then\n'
    '                    try\n'
    '                        do shell script "echo pct=" & (pct as text) & " sz=" & (sz as text) & " gShot=" & (gShot as text) & " gAuto=" & (gAuto as text) & " done=" & (gDlShotDone as text) & " >> " & quoted form of (gShotDir & "/dl_progress.log")\n'
    '                    end try\n'
    '                    if (not gDlShotDone) and (pct >= 30) then\n'
    '                        set gDlShotDone to true\n'
    '                        my uiDialog(msg, {"取消下载"}, "取消下载", "", 1)\n'
    '                    end if\n'
    '                else\n'
    '                    set dlg to display dialog msg buttons {"取消下载"} default button "取消下载" with title APP_TITLE with icon note giving up after 2\n'
    '                    try\n'
    '                        if (gave up of dlg) is false then\n'
    '                            if (button returned of dlg) is "取消下载" then\n'
    '                                set cancelled to true\n'
    '                                exit repeat\n'
    '                            end if\n'
    '                        end if\n'
    '                    end try\n'
    '                end if\n'
    '            end if\n'
)
src = src[:i] + new_block + src[j:]
assert src.count(key) == 1

# 截图模式下给 curl 限速（6MB/s），否则 161MB 一秒就下完，进度弹窗根本来不及截。
# 进度弹窗的截屏改由一个独立的 /bin/sh 看门狗脚本完成（applet 在后台会被 App Nap，
# 它的 delay / do shell script 计时都被拖到 ~30 秒，第一轮采样时下载已结束）。
WATCH_SH = r'''#!/bin/sh
F="$1"; E="$2"; SIZE="$3"; TITLE="$4"; ICON="$5"; OUTPNG="$6"
i=0
while [ "$i" -lt 900 ]; do
  S=$(stat -f%z "$F" 2>/dev/null || echo 0)
  P=$((S * 100 / E))
  if [ "$P" -ge 30 ]; then break; fi
  sleep 1
  i=$((i + 1))
done
S=$(stat -f%z "$F" 2>/dev/null || echo 0)
P=$((S * 100 / E))
if [ "$P" -gt 100 ]; then P=100; fi
MB=$(echo "scale=1; $S / 1048576" | bc)
AS="$OUTPNG.tmp.applescript"
printf 'display dialog "正在下载安装包（需要联网）\r\r已下载 %s / %s（约 %s%%）\r\r这个窗口每 2 秒自动刷新一次，请不要关闭它。网络慢时需要多等一会儿；想放弃可以点「取消下载」。” buttons {"取消下载"} default button "取消下载" with title "%s" with icon (POSIX file "%s" as alias)\n' "$MB" "$SIZE" "$P" "$TITLE" "$ICON" > "$AS"
osascript "$AS" >/dev/null 2>&1 &
AP=$!
sleep 1.6
/usr/sbin/screencapture -x "$OUTPNG"
sleep 1.6
kill $AP 2>/dev/null
rm -f "$AS"
'''


def as_lit(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


WATCH_EXPR = ' & linefeed & '.join(as_lit(l) for l in WATCH_SH.strip('\n').split('\n'))

rep(
    '        set cmd to "cd " & quoted form of WORK_DIR & " && ( curl -fL --retry 3',
    '        set rateFlag to ""\n'
    '        if gShot then set rateFlag to " --limit-rate 6000000"\n'
    '        try\n'
    '            if gShot then do shell script "echo $(date +%H:%M:%S) enter_downloadPkg expectSize=" & (expectSize as text) & " gAuto=" & (gAuto as text) & " gShot=" & (gShot as text) & " >> " & quoted form of (gShotDir & "/dl_progress.log")\n'
    '        end try\n'
    '        if gShot then\n'
    '            try\n'
    '                set watchSrc to ' + WATCH_EXPR + '\n'
    '                my writeText(WORK_DIR & "/dl_watch.sh", watchSrc)\n'
    '                do shell script "/bin/sh " & quoted form of (WORK_DIR & "/dl_watch.sh") & " " & quoted form of dlFile & " " & (expectSize as text) & " " & quoted form of sizeText & " " & quoted form of APP_TITLE & " " & quoted form of gShotIcon & " " & quoted form of (gShotDir & "/download_progress.png") & " > /dev/null 2>&1 &"\n'
    '            end try\n'
    '        end if\n'
    '        set cmd to "cd " & quoted form of WORK_DIR & " && ( curl -fL" & rateFlag & " --retry 3',
)

# 调试：下载轮询循环每一轮记一行（时间 / rcText），定位进度弹窗为何没触发
rep(
    '            if rcText is not "" then exit repeat\n            if not gAuto then\n',
    '            try\n'
    '                if gShot then do shell script "echo $(date +%H:%M:%S) loop rcText=[" & rcText & "] gAuto=" & (gAuto as text) & " gShot=" & (gShot as text) & " >> " & quoted form of (gShotDir & "/dl_progress.log")\n'
    '            end try\n'
    '            if rcText is not "" then exit repeat\n'
    '            if not gAuto then\n',
)

# 轮询循环的 delay 1 在后台 applet 里会被 App Nap 合并到 ~30 秒（第一轮采样时下载已结束）。
# 截图模式下改用 do shell script "sleep 1" 做阻塞等待（保留，作为看门狗之外的兜底）。
rep(
    '            delay 1\n            set rcText to ""\n',
    '            if gShot then\n'
    '                do shell script "sleep 1"\n'
    '            else\n'
    '                delay 1\n'
    '            end if\n'
    '            set rcText to ""\n',
)

out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(src, encoding='utf-8')
print('patched ->', out_path, 'chars=', len(src))
