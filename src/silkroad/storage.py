"""Uploads: images only, at most 1 MB each.

The total quota on the upload directory is FastStudio's own
(``LocalStorage(root, quota_bytes=...)``, 1.1, ADR-0031 §4), set in
``silkroad.app``. The reset restores the directory every 30 minutes and
drops the quota's count file so FastStudio recounts the restored files
(``silkroad.reset.sync_tree``).
"""

from __future__ import annotations

from faststudio.storage import Upload

#: Every image field of the demo: PNG, JPEG, GIF or WebP judged by content.
IMAGE = Upload(kind="image", max_bytes=1_000_000)
