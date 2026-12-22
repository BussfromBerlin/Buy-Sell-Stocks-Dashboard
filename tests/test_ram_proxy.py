import unittest
from pathlib import Path

from stocks.ram_proxy import PUBLIC_PREFIX, rewrite_asset_paths, rewrite_html_paths, upstream_path


class RamProxyTests(unittest.TestCase):
    def test_upstream_path_strips_prefix(self):
        self.assertEqual(upstream_path("/cross-asset"), "/")
        self.assertEqual(upstream_path("/cross-asset/"), "/")
        self.assertEqual(upstream_path("/cross-asset/api/health"), "/api/health")
        self.assertEqual(upstream_path("/cross-asset/assets/app.js"), "/assets/app.js")

    def test_rewrite_html_paths(self):
        html = b'<html><script src="/@vite/client"></script><a href="/api/health">x</a></html>'
        out = rewrite_html_paths(html).decode()
        self.assertIn('src="/cross-asset/@vite/client"', out)
        self.assertIn('href="/cross-asset/api/health"', out)

    def test_rewrite_asset_paths_javascript(self):
        js = b'import "/src/main.ts"; fetch("/api/series"); import x from "/node_modules/vue/index.js";'
        out = rewrite_asset_paths(js).decode()
        self.assertIn('import "/cross-asset/src/main.ts"', out)
        self.assertIn('fetch("/cross-asset/api/series")', out)
        self.assertIn('from "/cross-asset/node_modules/vue/index.js"', out)

    def test_rewrite_asset_paths_shared_module(self):
        js = b'import("/shared/window.ts");'
        out = rewrite_asset_paths(js).decode()
        self.assertIn('import("/cross-asset/shared/window.ts")', out)

    def test_rewrite_asset_paths_css(self):
        css = b'@import "/assets/theme.css"; body { background: url("/favicon.ico"); }'
        out = rewrite_asset_paths(css).decode()
        self.assertIn('"/cross-asset/assets/theme.css"', out)
        self.assertIn('url("/cross-asset/favicon.ico")', out)

    def test_rewrite_skips_already_prefixed(self):
        js = b'import "/cross-asset/src/main.ts";'
        out = rewrite_asset_paths(js).decode()
        self.assertEqual(js.decode(), out)

    def test_rewrite_asset_paths_skips_production_embed_bundle(self):
        """EMBED_BASE=/cross-asset/ bundles must not be rewritten (avoids double prefix)."""
        js = (
            b'const base="/cross-asset/";'
            b'export async function load(){return fetch("/cross-asset/api/series");}'
        )
        out = rewrite_asset_paths(js).decode()
        self.assertEqual(js.decode(), out)
        self.assertNotIn("/cross-asset/cross-asset/", out)

    def test_dashboard_html_has_cross_assets_tab(self):
        page = Path(__file__).resolve().parents[1] / "static" / "index.html"
        text = page.read_text(encoding="utf-8")
        self.assertIn("panel-cross-assets", text)
        self.assertIn("main-tab-cross-assets", text)
        self.assertIn(PUBLIC_PREFIX, text)


if __name__ == "__main__":
    unittest.main()