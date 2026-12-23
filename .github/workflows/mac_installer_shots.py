# -*- coding: utf-8 -*-
"""把 mac_installer/installer.applescript 改造成「截图版」：
   SJGF_SHOT=1 时，每个 uiDialog 弹窗显示 2 秒、后台 1.3 秒时 screencapture 一张 PNG 后自动按默认按钮继续；
   下载进度弹窗在进度 >=1% 时截一张。仅用于 CI 里在真 Mac 上拍界面截图，不改变正式脚本。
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
    "    if not gAuto then\n"
    "        try\n"
    "            activate\n"
    "        end try\n"
    "    end if\n",
)

new_ui = (
    "on uiDialog(theText, btnList, defaultBtn, cancelBtn, iconNum)\n"
    "    if gAuto then return defaultBtn\n"
    "    set iconVal to note\n"
    "    if iconNum is 0 then set iconVal to stop\n"
    "    if iconNum is 2 then set iconVal to caution\n"
    "    if gShot then\n"
    "        set gShotN to gShotN + 1\n"
    "        set shotFile to gShotDir & \"/\" & gShotPrefix & \"_\" & my pad2(gShotN) & \".png\"\n"
    "        try\n"
    "            do shell script \"( sleep 1.3; /usr/sbin/screencapture -x \" & quoted form of shotFile & \" ) > /dev/null 2>&1 < /dev/null &\"\n"
    "        end try\n"
    "        if cancelBtn is \"\" then\n"
    "            display dialog theText buttons btnList default button defaultBtn with title APP_TITLE with icon iconVal giving up after 2\n"
    "        else\n"
    "            display dialog theText buttons btnList default button defaultBtn cancel button cancelBtn with title APP_TITLE with icon iconVal giving up after 2\n"
    "        end if\n"
    "        delay 0.5\n"
    "        return defaultBtn\n"
    "    end if\n"
    "    if cancelBtn is \"\" then\n"
    "        set dlg to display dialog theText buttons btnList default button defaultBtn with title APP_TITLE with icon iconVal\n"
    "    else\n"
    "        set dlg to display dialog theText buttons btnList default button defaultBtn cancel button cancelBtn with title APP_TITLE with icon iconVal\n"
    "    end if\n"
    "    return button returned of dlg\n"
    "end uiDialog\n"
    "\n"
    "on pad2(n)\n"
    "    if n < 10 then return \"0\" & (n as text)\n"
    "    return (n as text)\n"
    "end pad2\n"
)
m = re.search(r"on uiDialog\(.*?\nend uiDialog\n", src, flags=re.S)
assert m, 'uiDialog handler not found'
src = src[:m.start()] + new_ui + src[m.end():]

rep(
    '                set dlg to display dialog msg buttons {"取消下载"} default button "取消下载" with title APP_TITLE with icon note giving up after 2\n',
    "                if gShot and (not gDlShotDone) and pct >= 1 then\n"
    "                    set gDlShotDone to true\n"
    "                    set gShotN to gShotN + 1\n"
    "                    set shotFile to gShotDir & \"/\" & gShotPrefix & \"_\" & my pad2(gShotN) & \".png\"\n"
    "                    try\n"
    "                        do shell script \"( sleep 1.2; /usr/sbin/screencapture -x \" & quoted form of shotFile & \" ) > /dev/null 2>&1 < /dev/null &\"\n"
    "                    end try\n"
    "                end if\n"
    '                set dlg to display dialog msg buttons {"取消下载"} default button "取消下载" with title APP_TITLE with icon note giving up after 2\n',
)

out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(src, encoding='utf-8')
print('patched ->', out_path, 'chars=', len(src))
