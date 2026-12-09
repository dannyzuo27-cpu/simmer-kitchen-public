"""Offline public-share extraction and egress regression coverage."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

TOOLS=Path(__file__).resolve().parents[1]/'pack-1-agent-orchestration/tools'
spec=importlib.util.spec_from_file_location('share_scraper',TOOLS/'scrape_recipe.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
PNG=b'\x89PNG\r\n\x1a\n'+b'\0\0\0\rIHDR'+b'\0'*20


def page(note):
    return '<script>window.__INITIAL_STATE__='+json.dumps({'note':{'noteDetailMap':{'id':{'note':note}}}},ensure_ascii=False)[:-1]+',"unused":undefined};</script>'


class ShareExtraction(unittest.TestCase):
    def test_first_share_url(self):
        for text,url in [('87 复制打开抖音，看看 https://v.douyin.com/iXXX/。 后缀','https://v.douyin.com/iXXX/'),('【干锅牛肉】复制本段打开小红书 https://xhslink.com/a/XXX，去看看！','https://xhslink.com/a/XXX'),('前 https://example.com/a?x=1&y=2）。 https://example.org','https://example.com/a?x=1&y=2')]:
            self.assertEqual(s.extract_share_url(text),url)
        with self.assertRaises(ValueError):s.extract_share_url('no link')

    def test_share_still_checks_first_url_for_ssrf(self):
        result=s.scrape('前 http://127.0.0.1/private 后 https://xhslink.com/a/safe')
        self.assertEqual(result['status'],'blocked')

    def test_xhs_images_state_and_downloads(self):
        document=page({'title':'牛肉','desc':'盐少许','type':'normal','imageList':[{'urlPre':'https://cdn.example/preview','urlDefault':'https://cdn.example/hd'},{'infoList':[{'imageScene':'WB_DFT','url':'https://cdn.example/second'}]}]})
        parsed=s.xhs_material(document)
        self.assertEqual(parsed['images'],['https://cdn.example/hd','https://cdn.example/second'])
        with tempfile.TemporaryDirectory() as home,patch.dict(os.environ,{'KITCHEN_AGENT_HOME':home}),patch.object(s,'fetch',return_value=(PNG,'image/png','https://cdn.example/hd')) as fetch:
            result=s.xhs_extract(document,'https://www.xiaohongshu.com/explore/1')
            self.assertEqual(result['tier'],'xhs_images')
            self.assertEqual(result['material']['cover_image'],result['material']['images'][0])
            self.assertEqual(result['material']['description'],'盐少许')
            self.assertEqual(fetch.call_count,2)
            for name in result['material']['images']:
                self.assertTrue(Path(name).is_relative_to(Path(home)/'imports'))
                self.assertEqual(Path(name).stat().st_mode&0o777,0o600)

    def test_xhs_meta_and_nine_image_limit(self):
        self.assertEqual(s.xhs_material('<meta property="og:image" content="https://cdn.example/1"><meta property="og:title" content="Soup">')['title'],'Soup')
        self.assertEqual(len(s.xhs_material(page({'imageList':[{'urlDefault':f'https://cdn.example/{i}'} for i in range(12)]}))['images']),9)

    def test_xhs_subtitles_before_video(self):
        document=page({'title':'煎蛋','desc':'做法','type':'video','video':{'masterUrl':'https://cdn.example/a.mp4','captions':[{'url':'https://cdn.example/a.srt?sig=1'},{'url':'https://cdn.example/a.vtt'}]}})
        with patch.object(s,'fetch',return_value=(b'1\n00:00:01,000 --> 00:00:02,000\nAdd salt','text/plain','https://cdn.example/a.srt')),patch.object(s,'video_material') as video:
            result=s.xhs_extract(document,'https://www.xiaohongshu.com/explore/1')
        self.assertEqual(result['tier'],'xhs_subtitles');self.assertEqual(len(result['subtitles']),2)
        self.assertTrue(result['needs_agent_extraction']);video.assert_not_called()

    def test_xhs_video_without_subtitle(self):
        with patch.object(s,'video_material',return_value={'status':'ok'}) as video:
            s.xhs_extract(page({'type':'video','video':{'masterUrl':'https://cdn.example/a.mp4'}}),'https://xiaohongshu.com/1')
        self.assertEqual(video.call_args.kwargs['media_url'],'https://cdn.example/a.mp4')

    def test_bad_image_cleans_files_and_private_media_is_rejected(self):
        with tempfile.TemporaryDirectory() as home,patch.dict(os.environ,{'KITCHEN_AGENT_HOME':home}):
            with patch.object(s,'fetch',return_value=(b'<html>not image','image/png','https://cdn.example/a')):
                with self.assertRaises(ValueError):s.xhs_extract(page({'imageList':[{'url':'https://cdn.example/a'}]}),'https://xiaohongshu.com/1')
            self.assertEqual(list((Path(home)/'imports').iterdir()),[])
            with self.assertRaises(ValueError):s.xhs_extract(page({'imageList':[{'url':'http://127.0.0.1/a'}]}),'https://xiaohongshu.com/1')

    def test_adaptive_frame_count(self):
        for duration,count in [(1,6),(24,6),(52,13),(144,36),(7200,36)]:self.assertEqual(s.target_frame_count(duration),count)

    def test_walls_precede_jsonld_or_media(self):
        for marker in ['CAPTCHA','请先登录','拖动滑块','安全验证','登录后观看','扫码登录']:
            with patch.object(s,'fetch',return_value=((marker+'<script type="application/ld+json">{"@type":"Recipe","name":"x"}</script>').encode(),'text/html','https://xiaohongshu.com/1')),patch.object(s,'xhs_extract') as extract,patch.object(s,'video_material') as video:
                self.assertEqual(s.scrape('分享 https://xhslink.com/a/x。')['reason'],'login_or_antibot')
                extract.assert_not_called();video.assert_not_called()

    def test_douyin_browser_wall_and_optional_unavailable(self):
        with tempfile.TemporaryDirectory() as home,patch.dict(os.environ,{'KITCHEN_AGENT_HOME':home}),patch.object(s,'browser_media',return_value=s.blocked('login_or_antibot')):
            self.assertEqual(s.video_material('https://v.douyin.com/1','','https://www.iesdouyin.com/1',0)['reason'],'login_or_antibot')
        with tempfile.TemporaryDirectory() as home,patch.dict(os.environ,{'KITCHEN_AGENT_HOME':home}),patch.object(s,'browser_media',return_value={'status':'unavailable'}):
            self.assertEqual(s.video_material('https://v.douyin.com/1','','https://douyin.com/1',0)['status'],'blocked')

    def test_browser_closes_on_wall_and_validates_video(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        runtime=MagicMock();browser=runtime.chromium.launch.return_value
        context=browser.new_context.return_value;page=context.new_page.return_value
        page.url='https://douyin.com/1';page.content.return_value='<div>拖动滑块</div>'
        manager=MagicMock();manager.__enter__.return_value=runtime
        module=SimpleNamespace(sync_playwright=lambda:manager)
        with patch.dict('sys.modules',{'playwright.sync_api':module}):
            self.assertEqual(s.public_browser(page.url)['reason'],'login_or_antibot')
        browser.close.assert_called_once();page.locator.assert_not_called()
        browser.close.reset_mock();page.content.return_value='<video></video>'
        page.locator.return_value.evaluate_all.return_value='http://127.0.0.1/private'
        with patch.dict('sys.modules',{'playwright.sync_api':module}):
            self.assertEqual(s.public_browser(page.url)['status'],'unavailable')
        browser.close.assert_called_once()

    def test_optional_browser_missing_and_http_wall(self):
        with patch.dict('sys.modules',{'playwright.sync_api':None}):
            self.assertEqual(s.public_browser('https://douyin.com/1')['status'],'unavailable')
        with patch.object(s,'fetch',side_effect=s.PublicAccessBlocked()):
            self.assertEqual(s.scrape('https://xhslink.com/1')['reason'],'login_or_antibot')

    def test_signed_media_and_undefined_wording_are_preserved(self):
        document=page({'title':'x','desc':'keep :undefined, verbatim','type':'video','video':{'masterUrl':'https://cdn.example/a.mp4?sig=a%2Fb'}})
        parsed=s.xhs_material(document)
        self.assertEqual(parsed['description'],'keep :undefined, verbatim')
        self.assertEqual(parsed['video'],'https://cdn.example/a.mp4?sig=a%2Fb')

    def test_douyin_render_and_router(self):
        state={'video':{'play_addr':{'url_list':['https://cdn.example/a.mp4']}}}
        from urllib.parse import quote
        self.assertEqual(s.douyin_media('<script id="RENDER_DATA">'+quote(json.dumps(state))+'</script>'),'https://cdn.example/a.mp4')
        self.assertEqual(s.douyin_media('<script>window._ROUTER_DATA = '+json.dumps(state)+';</script>'),'https://cdn.example/a.mp4')

if __name__=='__main__':unittest.main()
