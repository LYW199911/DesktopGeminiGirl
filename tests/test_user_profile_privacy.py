"""The profile is sent to the AI with every reply: personal details must never stay in it."""
import os
import tempfile
import unittest
from unittest import mock

import brain.user_profile as up


class CleanItems(unittest.TestCase):
    def test_ordinary_interests_kept(self):
        keep = ["喜欢UI design inspiration", "关心老百姓生活", "研究密码学", "学习IP地址和网络", "常开电话会议",
                "常用Outlook写周报", "在玩原神", "爱看猫猫视频"]
        self.assertEqual(up.clean_items(keep), keep)

    def test_personal_lines_dropped(self):
        drop = ["姓林", "银行卡尾号1234", "住址在东京", "电话 090-1234", "账号密码是abc", "申请在留资格", "Gmail收件箱"]
        self.assertEqual(up.clean_items(drop), [])

class FakeCfg:
    def __init__(self, **kw):
        self.config = {"enable_persistent_memory": True, "activity_blocklist": []}
        self.config.update(kw)

    def get(self, k, d=None):
        return self.config.get(k, d)

    def save(self, n=None):
        raise AssertionError("must not write the config")


class RunNow:
    def __init__(self, target=None, daemon=None):
        self.target = target

    def start(self):
        self.target()


class FakeClient:
    provider = "gemini"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def _call_gemini_native(self, sys_p, prompt, img, tag):
        self.prompts.append(prompt)
        return self.reply


class ProfilePrivacy(unittest.TestCase):
    def make(self, text=None, **cfg):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "user_profile_skill.md")
        if text:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        up.UserProfileManager._instance = None
        self.addCleanup(setattr, up.UserProfileManager, "_instance", None)
        with mock.patch.object(up, "USER_PROFILE_FILE", path), mock.patch.object(up, "ConfigManager", lambda: FakeCfg(**cfg)):
            return up.UserProfileManager(), path

    def test_clean_items(self):
        keep = ["看B站AI与xQc足球视频", "常玩原神和明日方舟", "夜猫子，常在23点后活跃", "爱看影视review", "爱看病娇动漫"]
        drop = ["姓张，持日本信用卡", "每月需报销交通费", "正在申请签证", "邮箱是someone@example.com",
                "Visa application pending", "住在东京练马区某地址", "最近生病在吃药"]
        self.assertEqual(up.clean_items(keep + drop), keep)

    def test_load_removes_old_lines(self):
        text = ("# 主人画像\n\n## 基本信息与身份特征\n- 姓张，持日本信用卡\n- 注重细节有强迫症\n- 正在申请签证\n\n"
                "## 喜好与兴趣\n- 看B站AI视频\n\n## 技能与工具习惯\n\n## 时间段行为规律\n")
        p, path = self.make(text)
        self.assertEqual(p.sections["基本信息与身份特征"], ["注重细节有强迫症"])
        with open(path, encoding="utf-8") as f:
            saved = f.read()
        self.assertNotIn("信用卡", saved)
        self.assertNotIn("签证", saved)
        self.assertIn("看B站AI视频", saved)

    def test_private_windows_not_recorded(self):
        p, _ = self.make(activity_blocklist=["秘密项目"])
        client = FakeClient("喜好兴趣: 看猫猫")
        with mock.patch.object(up.threading, "Thread", RunNow):
            for title in ("收件箱 (12) - someone@example.com - Gmail", "某银行＞オンライン入会 - 信用卡",
                          "秘密项目 - Antigravity", "InPrivate - Microsoft Edge"):
                for _ in range(5):
                    p.record_observation("general", title, "chrome.exe", "喵", client)
        self.assertEqual(p._obs_count, 0)
        self.assertEqual(client.prompts, [])

    def test_ai_reply_filtered_and_prompt_forbids(self):
        p, path = self.make()
        client = FakeClient("基本信息: 姓张；注重细节\n喜好兴趣: 看B站AI视频；持有某银行信用卡\n技能习惯: 暂无\n时间规律: 夜猫子")
        with mock.patch.object(up.threading, "Thread", RunNow):
            for _ in range(5):
                p.record_observation("video", "猫猫视频_哔哩哔哩_bilibili", "chrome.exe", "喵", client)
        self.assertEqual(len(client.prompts), 1)
        self.assertIn("严禁写入", client.prompts[0])
        self.assertEqual(p.sections["基本信息与身份特征"], ["注重细节"])
        self.assertEqual(p.sections["喜好与兴趣"], ["看B站AI视频"])
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("信用卡", f.read())


if __name__ == "__main__":
    unittest.main()
