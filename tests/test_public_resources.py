import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend.adapters.catalog.snapshot import Print
from backend.application import public_resources as resources


class PublicResourceTests(unittest.TestCase):
    def test_catalog_order_independent(self):
        a=Print("x","001","en","Atlas","Demo","DVA",50,"s")
        b=Print("x","001","es","Atlas","Demo","DVA",50,"s")
        self.assertEqual(resources.canonical_catalog([a,b]),resources.canonical_catalog([b,a]))
        self.assertEqual(len(json.loads(resources.canonical_catalog([a,b]))["prints"]),2)

    def test_archive_only_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/"source.tar.gz"; target=root/"metadata"; target.mkdir()
            with tarfile.open(archive,"w:gz") as t:
                for path,payload in [("source/data/s/x/001.ts",b"metadata"),
                                     ("source/data/s/x/image.png",b"not metadata"),
                                     ("source/private.csv",b"not metadata")]:
                    info=tarfile.TarInfo(path); info.size=len(payload); t.addfile(info,io.BytesIO(payload))
            resources.extract_metadata(archive,target)
            self.assertEqual((target/"data/s/x/001.ts").read_bytes(),b"metadata")
            self.assertFalse((target/"data/s/x/image.png").exists())
            self.assertFalse((target/"private.csv").exists())

    def test_existing_wrong_digest_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"catalog.json"; p.write_bytes(b"previous")
            with self.assertRaises(ValueError): resources.install_verified(p,b"new",resources.digest(b"new"))
            self.assertEqual(p.read_bytes(),b"previous")

    def test_wrong_digest_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"catalog.json"
            with self.assertRaises(ValueError): resources.install_verified(p,b"bad",resources.digest(b"good"))
            self.assertFalse(p.exists())

    def test_valid_install_and_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"catalog.json"; payload=b"valid"; h=resources.digest(payload)
            resources.install_verified(p,payload,h)
            resources.install_verified(p,payload,h)
            self.assertEqual(p.read_bytes(),payload)


if __name__=="__main__": unittest.main()
