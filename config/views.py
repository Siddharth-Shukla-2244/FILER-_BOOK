"""Serve the React shell using Vite's generated asset manifest."""

import json

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.shortcuts import render


def index(request):
    manifest_path = settings.BASE_DIR / "static" / "frontend" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text())
        entry = manifest["index.html"]
    except (OSError, ValueError, KeyError) as error:
        raise ImproperlyConfigured(
            "React assets are missing. Run 'npm ci --prefix frontend' and "
            "'npm run build --prefix frontend', or use 'make rn'."
        ) from error

    # Include styles from imported chunks if the build is split in the future.
    styles, visited = [], set()

    def collect_styles(chunk):
        for dependency in chunk.get("imports", []):
            if dependency not in visited:
                visited.add(dependency)
                collect_styles(manifest[dependency])
        for stylesheet in chunk.get("css", []):
            path = "frontend/" + stylesheet
            if path not in styles:
                styles.append(path)

    collect_styles(entry)
    return render(request, "index.html", {
        "frontend_script": "frontend/" + entry["file"],
        "frontend_styles": styles,
    })
