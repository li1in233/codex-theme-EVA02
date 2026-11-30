"""Browser regression checks. Run with existing Playwright and installed Edge."""
from pathlib import Path
import importlib.util
import json
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_theme', ROOT / 'tools/build_theme.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
PNG = __import__('base64').b64decode(builder.TRANSPARENT_PNG.split(',', 1)[1])


@unittest.skipIf(sync_playwright is None, 'Browser checks require the optional Playwright development dependency')
class ImagePreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel='msedge', headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.page = self.browser.new_page(viewport={'width': 960, 'height': 720})
        self.requests = []
        self.page.route('https://images.example.test/**', self.image_response)
        self.page.set_content('<!doctype html><html data-eva-theme="r7"><body></body></html>')
        css = (ROOT / 'native/runtime/theme.css').read_text('utf8')
        self.page.add_style_tag(content=css)
        self.page.evaluate('window.adapter = ' + (ROOT / 'native/runtime/image-preview.js').read_text('utf8'))

    def tearDown(self):
        self.page.close()

    def image_response(self, route):
        self.requests.append(route.request.url)
        if route.request.url.endswith('/broken.png'):
            route.fulfill(status=404, body='not an image')
        else:
            route.fulfill(status=200, content_type='image/png', body=PNG)

    def placeholder(self, src, policy='allow', blocked=False):
        self.page.evaluate('''({src,policy,blocked}) => {
          const paragraph=document.createElement('p'); paragraph.dataset.wideMarkdownBlockKind='image';
          const button=document.createElement('button');button.disabled=true;button.setAttribute('aria-label','Test image');
          button.__reactFiber$test={memoizedProps:{},return:{memoizedProps:{src,blockRemoteMedia:blocked},
            return:{memoizedProps:{externalResourcePolicy:policy}}}};
          paragraph.append(button);document.body.append(paragraph);window.adapter.refresh();
        }''', {'src': src, 'policy': policy, 'blocked': blocked})

    def test_composer_image_ring_stays_transparent(self):
        self.page.evaluate('''src => {const tile=document.createElement('div');
          tile.className='composer-attachment-surface';tile.style='position:relative;width:122px;height:122px';
          const image=document.createElement('img');image.src=src;image.style='width:100%;height:100%';
          const ring=document.createElement('span');ring.className='composer-attachment-surface';
          ring.setAttribute('aria-hidden','true');ring.style='position:absolute;inset:0';
          tile.append(image,ring);document.body.append(tile); }''', builder.TRANSPARENT_PNG)
        ring = self.page.locator('.composer-attachment-surface[aria-hidden=true]')
        self.assertEqual(ring.evaluate('e=>getComputedStyle(e).backgroundColor'), 'rgba(0, 0, 0, 0)')

    def test_file_card_shows_name_and_windows_icon_without_covering_native_preview(self):
        self.page.evaluate("""() => {
          document.body.innerHTML = `<span class="composer-attachment-surface" style="position:relative;display:block;width:122px">
            <span data-attachment-thumbnail-state="fallback"><svg aria-hidden="true"></svg></span>
            <span><svg aria-hidden="true"></svg><span class="truncate">测试报告.PDF</span></span>
            <button class="composer-attachment-surface" aria-label="测试报告.PDF" style="position:absolute;inset:0;background:transparent"></button>
          </span>`;
        }""")
        css = (ROOT / 'native/runtime/theme.css').read_text('utf8')
        theme = (ROOT / 'native/runtime/theme.js').read_text('utf8')
        theme = theme.replace('__EVA_CONFIG__', '{}').replace('__EVA_CSS__', json.dumps(css))
        theme = theme.replace('__EVA_IMAGE_PREVIEW__', 'window.adapter')
        self.page.evaluate(theme)
        button = self.page.get_by_role('button', name='测试报告.PDF')
        self.assertEqual(button.evaluate('e=>getComputedStyle(e).backgroundColor'), 'rgba(0, 0, 0, 0)')
        self.assertEqual(self.page.evaluate('window.__evaTheme.fileIcons()'), ['pdf'])
        self.page.evaluate('src=>window.__evaTheme.fileIcons({pdf:src})', builder.TRANSPARENT_PNG)
        for kind in ('label', 'thumbnail'):
            self.page.locator(f'[data-eva-file-icon-ready] > [data-eva-file-icon={kind}]').wait_for()
        self.page.locator('[data-attachment-thumbnail-state]').evaluate("e=>e.dataset.attachmentThumbnailState='loaded'")
        self.page.locator('[data-eva-file-icon=thumbnail]').wait_for(state='detached')
        self.assertEqual(self.page.locator('.truncate').inner_text(), '测试报告.PDF')
        self.page.evaluate('window.__evaTheme.destroy()')
        self.assertEqual(self.page.locator('[data-eva-file-icon]').count(), 0)

    def test_allowed_remote_image_previews_zoom_and_cleanup(self):
        self.placeholder('https://images.example.test/good.png')
        button = self.page.get_by_role('button', name='放大查看：Test image')
        button.wait_for(state='visible')
        self.assertEqual(self.page.locator('[data-eva-media-fallback] img').evaluate('e=>e.naturalWidth'), 1)
        button.focus()
        self.page.keyboard.press('Enter')
        dialog = self.page.locator('dialog:modal')
        dialog.wait_for(state='visible')
        self.assertEqual(self.page.locator(':focus').inner_text(), '关闭')
        self.page.get_by_role('button', name='放大', exact=True).click()
        self.assertTrue(dialog.locator('img').evaluate('e=>e.style.width.endsWith("px")'))
        self.page.get_by_role('button', name='适应窗口').click()
        self.assertEqual(dialog.locator('img').get_attribute('style'), None)
        self.page.keyboard.press('Escape')
        self.assertEqual(dialog.count(), 0)
        self.assertTrue(button.evaluate('e=>document.activeElement===e'))
        self.page.evaluate('window.adapter.destroy()')
        self.assertEqual(self.page.locator('[data-eva-media-fallback],[data-eva-media-replaced]').count(), 0)

    def test_denied_unknown_and_unsafe_sources_stay_native(self):
        for source, policy, blocked in [
            ('https://images.example.test/deny.png', 'deny', False),
            ('https://images.example.test/unknown.png', None, False),
            ('https://images.example.test/blocked.png', 'allow', True),
            ('javascript:alert(1)', 'allow', False),
            ('file:///C:/private.png', 'allow', False),
            ('https://user:password@images.example.test/a.png', 'allow', False),
            ('https://127.0.0.1/private.png', 'allow', False),
            ('https://localhost/private.png', 'allow', False),
        ]:
            self.placeholder(source, policy, blocked)
        self.assertEqual(self.page.locator('[data-eva-media-fallback]').count(), 0)
        self.assertEqual(self.requests, [])
        self.page.evaluate('''() => {
          const button=document.querySelector('button:disabled');
          button.__reactFiber$test.memoizedProps.externalResourcePolicy='deny';
          button.__reactFiber$test.return.return.memoizedProps.externalResourcePolicy='allow';
          window.adapter.refresh();
        }''')
        self.assertEqual(self.page.locator('[data-eva-media-fallback]').count(), 0)
        self.assertEqual(self.requests, [])

    def test_failed_source_and_recycled_placeholder(self):
        self.placeholder('https://images.example.test/broken.png')
        self.page.get_by_role('status').filter(has_text='图片暂时无法加载').wait_for(state='visible')
        self.assertEqual(self.page.get_by_role('link', name='打开图片链接').get_attribute('href'),
                         'https://images.example.test/broken.png')
        self.page.evaluate('''() => {document.querySelector('button:disabled').__reactFiber$test.return.memoizedProps.src=
          'https://images.example.test/replaced.png';window.adapter.refresh();}''')
        self.page.get_by_role('button', name='放大查看：Test image').wait_for(state='visible')
        self.assertEqual(self.page.locator('[data-eva-media-fallback]').count(), 1)
        self.page.evaluate('''() => {document.querySelector('p').remove();window.adapter.refresh();}''')
        self.assertEqual(self.page.locator('[data-eva-media-fallback]').count(), 0)


if __name__ == '__main__':
    unittest.main()
