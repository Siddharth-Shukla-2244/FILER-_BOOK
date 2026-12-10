import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings


class ReactShellTests(SimpleTestCase):
    @override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
    def test_shell_uses_vite_manifest_including_shared_styles(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "static" / "frontend"
            assets.mkdir(parents=True)
            (assets / "manifest.json").write_text(json.dumps({
                "index.html": {"file": "assets/main.js", "css": ["assets/main.css"], "imports": ["shared"]},
                "shared": {"file": "assets/shared.js", "css": ["assets/shared.css"]},
            }))
            with self.settings(BASE_DIR=root):
                response = self.client.get("/")
            self.assertContains(response, '<div id="root"></div>')
            self.assertContains(response, '/static/frontend/assets/main.js')
            self.assertContains(response, '/static/frontend/assets/main.css')
            self.assertContains(response, '/static/frontend/assets/shared.css')
            self.assertNotContains(response, '/static/app.js')

    def test_missing_build_explains_how_to_build(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            with self.assertRaisesMessage(ImproperlyConfigured, 'npm run build --prefix frontend'):
                self.client.get('/')
